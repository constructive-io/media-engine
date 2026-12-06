"""A finished cut checked by machine, before a person looks at it: `media shorts check CUT.conv|RUN`.

    media shorts check short-01.conv              # the short made from it (short-01.mp4, or its small copy)
    media shorts check short-01.conv short-01.mp4
    media shorts check out/                       # every cut of a run not checked yet
    media shorts check out/ --no-model            # only what needs no model

Each check looks for a fault that needs no taste, and gives a finding: which check, when in the cut, and why.

- **mid-word** A cut that starts, ends or jumps inside a word. Two things must agree: the words of the recording
  the line is heard through (kept beside it, `RECORDING.words.json`, or a take's own) put the cut point at least
  `INSIDE_WORD` seconds inside a word (one no longer than `LONGEST_WORD`), and the cut's own sound is at speech level right there (within `EDGE_DB` of
  the level of its speech, over `EDGE_S`). Word times alone are a tenth of a second out as often as not, and most
  cuts start loud because they start on a word, so neither says it alone. Not checked without the words.
- **face cut off**, **no face** A frame is looked at in the middle of each line (`FRAMES` at most) by the face
  finder (the `faces` slot). A face at least `FACE_TALL` of the frame's height whose box reaches the frame's edge
  is cut off; a frame with no face, in a cut that shows one in at least half the frames looked at, has lost who it
  followed. A slide or a cutaway shown on purpose is flagged too: it is a frame worth a look.
- **captions** The cut is heard (the `transcription` slot, kept by `transcription.hearings` so it is heard once)
  and the words heard are set against the words its captions show. Under `CAPTIONS_HEARD` of them heard is a
  finding, with the longest stretch that differs: the captions are wrong, or the sound is too poor to hear the
  words in. Under `CAPTIONS_HOLD` the cut is held back.
- **silent**, **loudness**, **dark** No sound, or none for `SILENT_S`; more than `LOUD_OFF` LU from the loudness
  the script asks for; frames nearly all black for `DARK_S` (ffmpeg's `blackdetect`; a slide designed dark is
  flagged too).

A check that needs a model none is set for is not made, and a line says so (`not_checked`); the rest still are.
What the engine already warns of when it makes a cut (money, words off the record, a camera's own sound, carried
framing) is not looked for again here: those stay notes of the render, and `run.score` counts them.

A run keeps each cut's findings with the cut (`findings` in jobs.json, beside its score, which they take from:
`COSTS`); a cut with a finding that holds it back (`hold`) is left out of the top of a review. The run checks a
cut in the process that made it, all but hearing it: the run itself hears it after, holding its lock. Checked afterwards,
they go in `checks.jsonl` in the run's folder, a line a cut, the last line for a cut being the one that counts.
"""

from __future__ import annotations

import array
import json
import math
import re
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, nullcontext
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from . import ShortsError

#: Where a run's findings go when its cuts are checked after they were made.
FILE = "checks.jsonl"
#: What each kind of finding takes off a cut's score.
COSTS = {"silent": 40, "captions": 15, "face cut off": 8, "no face": 8, "mid-word": 5, "loudness": 5, "dark": 5}
#: The checks, in the order they are told, and the kinds of finding each gives.
CHECKS = {"mid-word": ("mid-word",), "faces": ("face cut off", "no face"), "captions": ("captions",),
          "sound": ("silent", "loudness"), "picture": ("dark",)}
#: A cut point this far inside a word, from both its ends, is inside it: nearer an end is the recogniser's slack.
#: A word heard as lasting longer than the second number was timed across a pause, and says nothing.
INSIDE_WORD, LONGEST_WORD = 0.08, 1.0
#: The sound right at a cut point is taken over this long, in seconds, and is speech when it is within this many
#: decibels of the cut's speech level (the level its louder quarter reaches).
EDGE_S, EDGE_DB = 0.06, 12.0
#: Samples a second the sound is read at, and how long each level is taken over, in seconds.
RATE, STEP_S = 8000, 0.01
#: Sound under this level, in dB below full scale, is silence; a cut with this long of it has a hole.
SILENT_DB, SILENT_S = -50.0, 3.0
#: How far from the loudness asked for, in LU, is worth saying.
LOUD_OFF = 3.0
#: Frames nearly all black for this long, in seconds, are a finding.
DARK_S = 0.15
#: How many frames are looked at for faces, at most.
FRAMES = 8
#: A face this share of the frame's height or more counts; smaller is someone in the background.
FACE_TALL = 0.10
#: A face's box this near the frame's edge, as a share of the frame, reaches it.
FACE_EDGE = 0.01
#: The share of the words shown that must be heard; under the second, the cut is held back.
CAPTIONS_HEARD, CAPTIONS_HOLD = 0.6, 0.4
#: Fewer words shown than this are too few to compare.
CAPTIONS_LEAST = 8


class CheckError(ShortsError):
    """A cut could not be checked at all."""


def clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def finding(check: str, at: float, why: str, *, hold: bool = False) -> dict[str, Any]:
    return {"check": check, "at": round(max(float(at), 0.0), 2), "why": why, **({"hold": True} if hold else {})}


# ------------------------------------------------------------------------------------------------ the sound


def levels(video: str | Path) -> list[float]:
    """The level of a file's sound every `STEP_S`, in dB below full scale; nothing when it has no sound."""
    held = array.array("h")
    for piece in ffmpeg.samples(video, rate=RATE):
        held.frombytes(piece[:len(piece) // 2 * 2])
    size = int(RATE * STEP_S)
    out = []
    for k in range(0, len(held) - size + 1, size):
        power = sum(x * x for x in held[k:k + size]) / size
        out.append(10 * math.log10(power / 32768.0 ** 2 + 1e-12))
    return out


def speech_level(heard: Sequence[float]) -> float | None:
    """The level a cut's speech reaches: what its louder quarter is at or above."""
    return sorted(heard)[int(len(heard) * 0.75)] if heard else None


def loud_at(heard: Sequence[float], at: float, *, after: bool) -> bool:
    """Whether the sound is at speech level right after (or right before) `at`."""
    speech = speech_level(heard)
    if speech is None or speech < SILENT_DB:
        return False
    first = round(at / STEP_S)
    steps = max(1, round(EDGE_S / STEP_S))
    window = heard[max(first, 0):first + steps] if after else heard[max(first - steps, 0):max(first, 0)]
    return bool(window) and max(window) >= speech - EDGE_DB


def silences(heard: Sequence[float], least: float = SILENT_S) -> list[tuple[float, float]]:
    """The stretches of silence at least `least` seconds long, (from, to)."""
    out, k = [], 0
    while k < len(heard):
        if heard[k] >= SILENT_DB:
            k += 1
            continue
        end = k
        while end < len(heard) and heard[end] < SILENT_DB:
            end += 1
        if (end - k) * STEP_S >= least:
            out.append((round(k * STEP_S, 2), round(end * STEP_S, 2)))
        k = end
    return out


def sound_findings(heard: Sequence[float], loudness: float | None, asked: float | None) -> list[dict[str, Any]]:
    """What is wrong with a cut's sound: none of it, a hole in it, or not as loud as asked."""
    if not heard:
        return [finding("silent", 0.0, "the cut has no sound", hold=True)]
    if max(heard) < SILENT_DB:
        return [finding("silent", 0.0, f"nothing is heard in it (never above {SILENT_DB:g} dB)", hold=True)]
    out = [finding("silent", a, f"no sound for {b - a:.1f} s") for a, b in silences(heard)]
    if loudness is not None and asked is not None and abs(loudness - asked) > LOUD_OFF:
        out.append(finding("loudness", 0.0, f"{loudness:.1f} LUFS, {abs(loudness - asked):.1f} LU "
                           f"{'under' if loudness < asked else 'over'} the {asked:g} asked for"))
    return out


def measured(video: str | Path) -> tuple[float | None, list[tuple[float, float]]]:
    """A cut's loudness in LUFS (None when it has no sound or cannot be told) and its stretches of nearly black
    frames, in one pass of ffmpeg."""
    probed = ffmpeg.probe(video)
    sound = ["-af", "ebur128=framelog=quiet"] if probed is not None and probed.has_audio else ["-an"]
    try:
        said = ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-nostats", "-i", video, "-vf",
                          f"blackdetect=d={DARK_S:g}:pix_th=0.10", *sound, "-f", "null", "-").stderr or ""
    except ffmpeg.FfmpegError:
        return None, []
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", said)
    loud = float(found[-1]) if found else None
    dark = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", said)]
    return (loud if loud is not None and loud > -70 else None), dark


def dark_findings(dark: Sequence[tuple[float, float]]) -> list[dict[str, Any]]:
    if not dark:
        return []
    total = sum(b - a for a, b in dark)
    return [finding("dark", dark[0][0], f"nearly black for {total:.1f} s"
                    + (f", {len(dark)} times" if len(dark) > 1 else ""))]


# ------------------------------------------------------------------------------------------------ the cut points


def cut_points(clips: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Where a short cuts into and out of what was said: its start, its end, and each jump between two lines that
    do not follow each other in the recording. Each is a clip, the time in its recording, the time in the short,
    and whether the short plays on from there (`into`) or stops there."""
    out = [{"clip": clips[0], "source": clips[0]["a"], "at": clips[0]["at"], "into": True, "what": "starts"}]
    for before, after in zip(clips, clips[1:]):
        same = before.get("recording") == after.get("recording") and before.get("take") == after.get("take")
        if same and abs(after["a"] - before["b"]) < 0.02:
            continue                                    # plays through
        out.append({"clip": before, "source": before["b"], "at": after["at"], "into": False, "what": "cuts away"})
        out.append({"clip": after, "source": after["a"], "at": after["at"], "into": True, "what": "cuts in"})
    last = clips[-1]
    out.append({"clip": last, "source": last["b"], "at": last["at"] + last["seconds"], "into": False, "what": "ends"})
    return out


def inside_word(words: Sequence[dict[str, Any]], at: float) -> dict[str, Any] | None:
    """The word a moment of a recording is inside, by at least `INSIDE_WORD` from both its ends."""
    for word in words:
        if word["end"] - word["start"] <= LONGEST_WORD and word["start"] + INSIDE_WORD <= at <= word["end"] - INSIDE_WORD:
            return word
    return None


def mid_word(points: Sequence[dict[str, Any]], words_of: Callable[[dict[str, Any]], Sequence[dict[str, Any]] | None],
             heard: Sequence[float]) -> tuple[list[dict[str, Any]], int]:
    """The cut points inside a word, by the words and by the sound; and how many points had words to tell by."""
    out, told = [], 0
    for point in points:
        words = words_of(point["clip"])
        if not words:
            continue
        told += 1
        word = inside_word(words, point["source"])
        if word is None or not loud_at(heard, point["at"], after=point["into"]):
            continue
        out.append(finding("mid-word", point["at"], f"{point['what']} inside \"{word['text'].strip()}\" "
                           f"({point['source'] - word['start']:.2f} s into it, {word['end'] - point['source']:.2f} s "
                           "before its end), and the sound is at speech level there"))
    return out, told


# ------------------------------------------------------------------------------------------------ the faces


def face_findings(looked: Sequence[tuple[float, Sequence[Any]]]) -> list[dict[str, Any]]:
    """What the faces in the frames looked at say: (time in the cut, the faces found there) for each frame."""
    if not looked:
        return []
    cut_off = []
    for at, faces in looked:
        for face in faces:
            if face.h < FACE_TALL:
                continue
            sides = [name for name, near in (("left", face.x <= FACE_EDGE), ("right", face.x + face.w >= 1 - FACE_EDGE),
                                             ("top", face.y <= FACE_EDGE), ("bottom", face.y + face.h >= 1 - FACE_EDGE))
                     if near]
            if sides:
                cut_off.append((at, sides[0]))
                break
    out = []
    if cut_off:
        out.append(finding("face cut off", cut_off[0][0], f"a face reaches the frame's {cut_off[0][1]} edge"
                           + (f" in {len(cut_off)} of the {len(looked)} frames looked at: "
                              + ", ".join(clock(at) for at, _ in cut_off) if len(cut_off) > 1
                              else f" (1 of the {len(looked)} frames looked at)")))
    empty = [at for at, faces in looked if not faces]
    if empty and len(looked) - len(empty) >= len(looked) / 2:
        out.append(finding("no face", empty[0], f"no face in the frame at {', '.join(clock(at) for at in empty)}; "
                           f"the other {len(looked) - len(empty)} frames looked at show one"))
    return out


def frame_times(clips: Sequence[dict[str, Any]] | None, seconds: float, most: int = FRAMES) -> list[float]:
    """When to look at a cut: the middle of each line long enough to see, thinned evenly to `most`; with no lines
    known, `most` moments spread evenly."""
    if clips:
        times = [clip["at"] + clip["seconds"] / 2 for clip in clips if clip["seconds"] >= 0.4]
    else:
        times = [seconds * (k + 0.5) / most for k in range(most)] if seconds > 0 else []
    if len(times) > most:
        times = [times[round(k * (len(times) - 1) / (most - 1))] for k in range(most)]
    return [round(t, 2) for t in dict.fromkeys(times)]


def look(video: Path, times: Sequence[float], finder: Any) -> list[tuple[float, list[Any]]]:
    """The faces the finder sees in the cut's frames at `times`."""
    with tempfile.TemporaryDirectory(prefix="media-checks-") as work:
        frames = []
        for k, at in enumerate(times):
            still = Path(work) / f"{k:02d}.jpg"
            try:
                ffmpeg.frame(video, at, still=still, size=(16, 16))
            except ffmpeg.FfmpegError:
                continue
            if still.is_file():
                frames.append((at, still))
        found = finder.find([still for _, still in frames]) if frames else []
        return [(at, list(faces)) for (at, _), faces in zip(frames, found)]


# ------------------------------------------------------------------------------------------------ the captions


def _bare(word: str) -> str:
    return re.sub(r"[^\w]", "", str(word).lower())


def shown_words(clips: Sequence[dict[str, Any]], style: str) -> list[tuple[str, float]]:
    """The words a short's captions show, each with when in the short: none for lines whose captions are off."""
    from .edit import captioned

    out = []
    for clip in clips:
        own = clip.get("caption")
        if (own or style) == "off":
            continue
        for word, start, _ in captioned(clip):
            if _bare(word):
                out.append((word, clip["at"] + min(max(start - clip["a"], 0.0), clip["seconds"])))
    return out


def caption_findings(shown: Sequence[tuple[str, float]], heard: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The words shown set against the words heard in the cut: a finding when too few of them were heard."""
    if len(shown) < CAPTIONS_LEAST:
        return []
    said = [w for w in heard if _bare(w["text"])]
    matched = SequenceMatcher(None, [_bare(w) for w, _ in shown], [_bare(w["text"]) for w in said], autojunk=False)
    same = sum(block.size for block in matched.get_matching_blocks())
    share = same / len(shown)
    if share >= CAPTIONS_HEARD:
        return []
    worst = max((op for op in matched.get_opcodes() if op[0] != "equal" and op[2] > op[1]),
                key=lambda op: op[2] - op[1], default=None)
    at, example = 0.0, ""
    if worst is not None:
        _, a0, a1, b0, b1 = worst
        at = shown[a0][1]
        example = (f"; at {clock(at)} it shows \"{' '.join(w for w, _ in shown[a0:a1][:8])}\" and "
                   + (f"\"{' '.join(w['text'].strip() for w in said[b0:b1][:8])}\" is heard" if b1 > b0
                      else "nothing like it is heard"))
    return [finding("captions", at, f"{len(shown) - same} of the {len(shown)} words shown were not heard "
                    f"({share:.0%} were){example}", hold=share < CAPTIONS_HOLD)]


# ------------------------------------------------------------------------------------------------ one cut


def video_of(script: Path) -> Path | None:
    """The short made from a script: beside it, by its name, the full size or else its small copy."""
    for name in (f"{script.stem}.mp4", f"{script.stem}.small.mp4", f"{script.stem}.mov", f"{script.stem}.m4v"):
        if (script.with_name(name)).is_file():
            return script.with_name(name)
    return None


def check(script: str | Path | None, video: str | Path, *, models: bool = True, hear: bool | str = True, finder: Any = None,
          transcriber: Any = None, settings: Settings | None = None, shoot: Any = None,
          hearing: Callable[[], Any] | None = None, say: Callable[[str], None] | None = None,
          taken: Sequence[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A finished cut's findings: `{"findings": [...], "not_checked": [...], "seconds": ...}`.

    `script` is the `.conv` it was made from (None, or another kind of script, for a cut with no lines, as a reel
    is: only its sound and picture are checked). With `models` off, what needs a model is not checked; with `hear`
    off, the cut is not heard, so its captions are not checked; with `hear="later"`, the words its captions show are
    given back as `shown`, for `heard_findings` to check when it is heard. `finder` and `transcriber` stand in for
    the configured face finder and transcriber; `shoot` is a take, as `edit.plan` takes it; `hearing` is a context
    to hold while the cut is heard (a lock). `taken` is what was taken out of it as it was made (its render's
    `fillers`), so its lines are found where they are; by default read from the result.json beside the script."""
    from . import edit

    video = Path(video).expanduser()
    probed = ffmpeg.probe(video) if video.is_file() else None
    if probed is None:
        raise CheckError(f"{video}: no such video to check")
    seconds = float(probed.duration_s or 0.0)
    findings: list[dict[str, Any]] = []
    not_checked: list[str] = []
    made = None
    script = Path(script).expanduser() if script else None
    heard = levels(video) if probed.has_audio else []
    found, told = [], 0
    if script is not None and script.suffix == ".conv":
        try:
            from . import _words_beside

            made = edit.plan(script, words=lambda recording: _words_beside(recording), shoot=shoot,
                             fillers=taken if taken is not None else taken_beside(script))
            found, told = mid_word(cut_points(made["clips"]), _words_of(made), heard)
        except Exception as error:  # noqa: BLE001 - a script that cannot be planned: its sound and picture only
            made = None
            not_checked.append("mid-word, faces, captions: the script could not be read "
                               f"({str(error).splitlines()[0][:160]})")
    loudness, dark = measured(video)
    findings += sound_findings(heard, loudness, made["loud"] if made else None)
    findings += dark_findings(dark)
    later = None
    if made is not None:
        clips = made["clips"]
        findings += found
        if not told:
            not_checked.append("mid-word: the words of the recording are not kept beside it (RECORDING.words.json)")
        if not models:
            not_checked.append("faces, captions: asked not to use a model")
        else:
            findings += _faces(video, clips, seconds, finder, settings, not_checked)
            shown = shown_words(clips, str(made["captions"].get("style") or "pop"))
            if len(shown) < CAPTIONS_LEAST:
                not_checked.append("captions: none are shown" if not shown
                                   else "captions: too few words shown to compare")
            elif hear == "later":
                later = [[word, round(at, 2)] for word, at in shown]
            elif hear:
                findings += heard_findings(video, shown, transcriber, settings, hearing, say, not_checked)
            else:
                not_checked.append("captions: asked not to hear the cut")
    findings.sort(key=lambda f: (f["at"], f["check"]))
    return {"findings": findings, "not_checked": not_checked, "seconds": round(seconds, 2),
            **({"shown": later} if later is not None else {})}


def taken_beside(script: Path) -> list[dict[str, Any]]:
    """What was taken out of a run's cut as it was made (`shorts.fillers`), from the result.json beside its script."""
    try:
        made = json.loads((script.parent / "result.json").read_text(encoding="utf-8"))
        taken = (made.get("fillers") or {}).get("taken") or []
        return [h for h in taken if isinstance(h, dict) and {"start", "end"} <= set(h)]
    except (OSError, ValueError, AttributeError):
        return []


def _words_of(made: dict[str, Any]) -> Callable[[dict[str, Any]], Sequence[dict[str, Any]] | None]:
    """A function giving the words near a line, in the times its lines are written in: a take's, from the
    recording the line is heard through; a recording's, from the words file beside it."""
    from . import _words_beside

    kept: dict[Any, Any] = {}

    def words(clip: dict[str, Any]) -> Sequence[dict[str, Any]] | None:
        if made.get("shoot") is not None:
            from . import shoot as shooting

            try:
                return shooting.words(made["shoot"], clip["heard"]["recording"], clip["a"] - 2.0, clip["b"] + 2.0)
            except Exception:  # noqa: BLE001 - no words for this line: not told by them
                return None
        recording = clip.get("recording")
        if recording not in kept:
            kept[recording] = _words_beside(recording) if recording is not None else None
        near = kept[recording]
        return [w for w in near if w["end"] >= clip["a"] - 2.0 and w["start"] <= clip["b"] + 2.0] if near else None

    return words


def _faces(video: Path, clips: Sequence[dict[str, Any]], seconds: float, finder: Any, settings: Settings | None,
           not_checked: list[str]) -> list[dict[str, Any]]:
    if finder is None:
        from . import _finder

        finder = _finder(settings)
    if finder is None:
        not_checked.append("faces: no face finder is set (the `faces` slot)")
        return []
    try:
        return face_findings(look(video, frame_times(clips, seconds), finder))
    except Exception as error:  # noqa: BLE001 - a finder that fails is a check not made, never a failed cut
        not_checked.append(f"faces: the face finder failed ({str(error).splitlines()[0][:160] if str(error) else error!r})")
        return []


def heard_findings(video: str | Path, shown: Sequence[Sequence[Any]], transcriber: Any = None,
                   settings: Settings | None = None, hearing: Callable[[], Any] | None = None,
                   say: Callable[[str], None] | None = None, not_checked: list[str] | None = None
                   ) -> list[dict[str, Any]]:
    """A cut heard (the `transcription` slot, a cut heard before not heard again) and the words heard set against
    the words its captions show (`shown`: each word and when). `hearing` is a context held while it is heard; one
    that gives False (a lock not had) leaves it unheard. What stops it being heard is added to `not_checked`."""
    not_checked = not_checked if not_checked is not None else []
    try:
        from .. import captions as said
        from ..transcription import clean, hearings
        from ..transcription import transcriber as configured

        listens = transcriber if transcriber is not None else configured(settings=settings)
        with (hearing() if hearing is not None else nullcontext(True)) as mine:
            if mine is False:
                not_checked.append("captions: the cut was not heard (the lock was not had)")
                return []
            heard = hearings.hear(video, transcriber=listens, settings=settings, say=say or (lambda line: None))
        words = said.words_in(clean(heard))
    except Exception as error:  # noqa: BLE001 - no transcriber, or one that fails: not checked, and said
        not_checked.append("captions: the cut could not be heard (the `transcription` slot): "
                           f"{str(error).splitlines()[0][:160] if str(error) else error!r}")
        return []
    return caption_findings([(str(word), float(at)) for word, at in shown], words)


@contextmanager
def own_connection() -> Iterator[None]:
    """A database connection of this thread's own while the block runs, when the engine has a database: the one
    the engine shares is one thread's at a time."""
    from .. import db

    try:
        conn = db.connect()
    except Exception:  # noqa: BLE001 - no database: nothing here needs one
        yield
        return
    try:
        with db.use(conn):
            yield
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------------------------------------ what they cost


def penalty(findings: Any) -> tuple[int, list[str]]:
    """What a cut's findings take off its score (each kind once), and their names, as `run.score` tells checks."""
    kinds: dict[str, int] = {}
    for found in findings or []:
        if isinstance(found, dict) and found.get("check"):
            kinds[str(found["check"])] = kinds.get(str(found["check"]), 0) + 1
    names = [kind + (f" x{n}" if n > 1 else "") for kind, n in kinds.items()]
    return sum(COSTS.get(kind, 5) for kind in kinds), names


def held(findings: Any) -> bool:
    """Whether a cut's findings hold it back from the top of a review."""
    return any(isinstance(f, dict) and f.get("hold") for f in findings or [])


def lines(findings: Any) -> list[str]:
    """Each finding as a line: when, which check, why."""
    return [f"{clock(float(f.get('at') or 0))} {f.get('check')}: {f.get('why')}"
            + (" (held back)" if f.get("hold") else "") for f in findings or [] if isinstance(f, dict)]


# ------------------------------------------------------------------------------------------------ a run's cuts


def kept(folder: str | Path, file: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """What a run's cuts were found to have when checked after they were made: each cut's last line of
    `checks.jsonl` (or `file`); a line that does not read is passed over."""
    path = Path(file).expanduser() if file else Path(folder).expanduser() / FILE
    out: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if isinstance(said, dict) and said.get("cut"):
            out[str(said["cut"])] = said
    return out


def findings_of(job: dict[str, Any], later: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """A run's cut's findings and what was not checked: as checked afterwards, else as the run kept them; None for
    findings when it was never checked."""
    made = job.get("made") or {}
    said = later.get(str(job.get("id")))
    if said is not None:
        return list(said.get("findings") or []), list(said.get("not_checked") or [])
    if isinstance(made.get("findings"), list):
        return list(made["findings"]), list(made.get("not_checked") or [])
    return None, []


def score_of(job: dict[str, Any], later: dict[str, dict[str, Any]]) -> Any:
    """A run's cut's score: as the run scored it, with what was found when it was checked after that in place of
    what the run found."""
    made = job.get("made") or {}
    score = made.get("score")
    said = later.get(str(job.get("id")))
    if said is not None and isinstance(score, (int, float)):
        return max(0, min(100, score + penalty(made.get("findings"))[0] - penalty(said.get("findings"))[0]))
    return score


def of_run(folder: str | Path, *, file: str | Path | None = None, again: bool = False, count: int | None = None,
           models: bool = True, hear: bool = True, workers: int = 1, finder: Any = None, transcriber: Any = None,
           settings: Settings | None = None, say: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Check the cuts of a run that have no findings yet (all of them with `again`; `count` of them at most), each
    a line added to `checks.jsonl` in the run's folder (or `file`). The run's own files are only read."""
    from concurrent.futures import ThreadPoolExecutor

    from .review import _found, cuts

    where = Path(folder).expanduser().resolve()
    path = Path(file).expanduser() if file else where / FILE
    jobs = {j["id"]: j for j in json.loads((where / "jobs.json").read_text(encoding="utf-8")).get("jobs", [])} \
        if (where / "jobs.json").is_file() else {}
    every = cuts(where)                                    # refuses a folder that is no run
    later = kept(where, path)
    todo = [c for c in every if again or findings_of(jobs.get(c["id"], {}), later)[0] is None]
    todo = todo[:count] if count else todo
    say = say or (lambda line: None)
    path.parent.mkdir(parents=True, exist_ok=True)

    def one(cut: dict[str, Any]) -> dict[str, Any]:
        video = cut["small"]
        script = _found(where, cut.get("conv"), cut["id"])
        if video is None:
            return {"cut": cut["id"], "findings": [], "not_checked": ["everything: no small copy of this cut"]}
        try:
            with own_connection() if workers > 1 else nullcontext():
                told = check(script, video, models=models, hear=hear, finder=finder, transcriber=transcriber,
                             settings=settings)
        except Exception as error:  # noqa: BLE001 - one cut that cannot be checked is said, and the rest go on
            told = {"findings": [], "not_checked": [f"everything: {str(error).splitlines()[0][:200]}"]}
        return {"cut": cut["id"], **told}

    done = flagged = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool, open(path, "a", encoding="utf-8") as out:
        for told in pool.map(one, todo):
            out.write(json.dumps(told, ensure_ascii=False) + "\n")
            out.flush()
            done += 1
            flagged += bool(told["findings"])
            say(f"{told['cut']}: " + ("; ".join(lines(told["findings"])) or "nothing found")
                + "".join(f" [not checked: {n}]" for n in told["not_checked"]))
    return {"folder": str(where), "file": str(path), "cuts": len(every), "checked": done, "flagged": flagged,
            "left": len([c for c in every if again or findings_of(jobs.get(c["id"], {}), later)[0] is None]) - done}


def for_run(plan: Any, job: dict[str, Any], result: dict[str, Any],
            say: Callable[[str], None] | None = None) -> dict[str, Any]:
    """The findings of a cut a run has just made, to keep with it: `{"findings": ..., "not_checked": ...}`, and
    `shown`, the words its captions show, for the run to hear the cut by (`heard_for_run`): it is not heard here,
    in the cut's own process, which may be stopped while it holds a lock. The plan's `[run] checks` says how
    much: `all` (the default), `quick` (the cut is not heard, so its captions are not checked) or `off`. A check
    that fails is said, never a failed cut."""
    how = mode(plan)
    if how == "off":
        return {}
    video = result.get("small") or result.get("full")
    if not video:
        return {"findings": [], "not_checked": ["everything: no video of this cut"]}
    shoot = None
    if job.get("kind") == "take" or job.get("take"):
        def shoot(name: str) -> Any:
            from .shoot import Shoot

            return Shoot.load(name, fetch=not plan.local_only, camera_sound=plan.camera_sound)
    try:
        told = check(result.get("conv"), video, shoot=shoot, hear=False if how == "quick" else "later", say=say,
                     taken=(result.get("fillers") or {}).get("taken") or [])
    except Exception as error:  # noqa: BLE001
        return {"findings": [], "not_checked": [f"everything: {str(error).splitlines()[0][:200]}"]}
    return {k: told[k] for k in ("findings", "not_checked", "shown") if k in told}


def mode(plan: Any) -> str:
    """How much a plan has its cuts checked: its `[run] checks` as it was loaded (`run.load`), `all` when it does
    not say. For a plan that was not loaded, the file it names is read."""
    if getattr(plan, "checks", None) in ("all", "quick", "off"):
        return plan.checks
    try:
        import tomllib

        said = str((tomllib.loads(Path(plan.path).read_text(encoding="utf-8")).get("run") or {}).get("checks", "all"))
    except Exception:  # noqa: BLE001 - a plan that does not say is checked in full
        return "all"
    return said if said in ("all", "quick", "off") else "all"


def heard_for_run(result: dict[str, Any], hearing: Callable[[], Any] | None = None,
                  say: Callable[[str], None] | None = None, transcriber: Any = None) -> None:
    """A run's cut heard, and its captions checked, by the run itself: what `for_run` left to do (`shown`) is taken
    out of `result`, and what is found is added to its findings. `hearing` is the run's lock, held while it hears;
    the hearing is kept through a database connection of this thread's own."""
    shown = result.pop("shown", None)
    video = result.get("small") or result.get("full")
    if not shown or not video:
        return
    not_checked = result.setdefault("not_checked", [])
    try:
        from ..transcription import hearings
        from ..transcription import transcriber as configured

        listens = transcriber if transcriber is not None else configured()
        # A hearing that is kept is kept through a connection of this thread's own.
        with own_connection() if hearings.remembers(listens) else nullcontext():
            found = heard_findings(video, shown, listens, hearing=hearing, say=say, not_checked=not_checked)
    except Exception as error:  # noqa: BLE001 - a check that fails is said, never a failed cut
        not_checked.append("captions: the cut could not be heard (the `transcription` slot): "
                           f"{str(error).splitlines()[0][:160] if str(error) else error!r}")
        return
    result["findings"] = sorted([*(result.get("findings") or []), *found], key=lambda f: (f["at"], f["check"]))
