"""Short films cut from a long recording: picked, framed, captioned, made loud enough, in one go.

    media shorts talk.mp4 out/ --count 3                     # 9:16, for TikTok, Reels and Shorts
    media shorts talk.mp4 out/ --aspect original --longest 90

The fast way, and the cheap one: no model is asked anything. The script of the recording (what
`media transcript` writes, made once and kept beside the shorts) says who said what and when, and
the picks come from what can be counted in it:

- a stretch of whole lines, between `shortest` and `longest` seconds, that is not a run of silence;
- talk going back and forth between people, and questions asked;
- an opening that starts a thought ("The first version shipped in...") rather than continues one ("And so...");
- words that carry a claim: numbers, firsts, "never", "actually", "the problem";
- talk at a lively pace.

Each short is one stretch, cut with one pass of ffmpeg: framed for its size (a 9:16 frame is set
on the faces found in three frames of the stretch, held still; with none, the middle), captioned
(each line in pieces of a few words, timed by their length, drawn as pictures by Pillow, since an
ffmpeg built without libass draws no text), and made as loud as a phone expects (-14 LUFS).

What is written in `folder`:

    short-01-postgres-was-built-for.mp4   ...   each short
    short-01-postgres-was-built-for.jpg   ...   a still from it
    short-01-postgres-was-built-for.conv  ...   its script: edit it and make it again with
                                                `media shorts render` (see shorts/edit.py)
    shorts.json                                 every short: where it came from, its title, why it was picked
    index.md                                    the same, to read
    script.conv                                 the recording's script, when it was made here

Better picks (a model reading the conversation), a frame that follows whoever is talking, and
captions a word at a time come from `media highlights`, `media reframe` and `media captions`.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import shutil
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from . import shots

ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "original": None}
#: How loud a short is made, in LUFS: what phones and the apps on them expect.
LOUD = -14.0
#: Words that start a line by carrying on from the last one, so make a weak opening.
CARRIED = {"and", "so", "but", "or", "because", "then", "um", "uh", "yeah", "well", "like", "also", "which", "that"}
#: Words that tend to carry a claim.
STRONG = {"never", "always", "first", "best", "worst", "biggest", "secret", "mistake", "problem", "actually", "why",
          "how", "wrong", "surprise", "surprising", "crazy", "remember", "story", "built", "invented", "nobody",
          "everyone", "only", "fail", "failed", "bug", "bugs", "fast", "faster", "million", "billion"}
#: The most words a caption shows at once.
CAPTION_WORDS = 5


class ShortsError(RuntimeError):
    """Shorts could not be made from a recording."""


def lines_of(script: str | Path) -> list[dict[str, Any]]:
    """The placed lines of a script, in time order: who, start, end, text."""
    from ..audio.adr import placed_lines

    return sorted(placed_lines(script), key=lambda line: line["start"])


def windows(lines: Sequence[dict[str, Any]], shortest: float, longest: float) -> list[list[dict[str, Any]]]:
    """Every run of whole lines that lasts from `shortest` to `longest` seconds, starting where a sentence does."""
    found = []
    for first in range(len(lines)):
        if not _starts(lines, first):
            continue
        latest = 0.0
        for last in range(first, len(lines)):
            # The end is the latest any of its lines ends: lines spoken over each other can end out of order.
            latest = max(latest, lines[last]["end"])
            span = latest - lines[first]["start"]
            if span > longest:
                break
            if span >= shortest:
                found.append(list(lines[first:last + 1]))
    return found


def _starts(lines: Sequence[dict[str, Any]], at: int) -> bool:
    """A line that starts a sentence: a capital first letter, after a line that ended one (or none)."""
    text = lines[at]["text"].lstrip()
    if not text or not text[0].isupper():
        return False
    return at == 0 or lines[at - 1]["text"].rstrip().endswith((".", "!", "?"))


def score(window: Sequence[dict[str, Any]], *, aim: float) -> tuple[float, list[str]]:
    """How likely a stretch is to stand on its own and hold a viewer, from what can be counted, and why."""
    text = " ".join(line["text"] for line in window)
    words = re.findall(r"[A-Za-z0-9']+", text.lower())
    span = max(line["end"] for line in window) - window[0]["start"]
    said, why = 0.0, []
    turns = sum(1 for a, b in zip(window, window[1:]) if a["who"] != b["who"])
    if turns:
        said += 0.6 * min(turns, 4)
        why.append(f"{turns} change{'s' if turns != 1 else ''} of speaker")
    asked = text.count("?")
    if asked:
        said += 0.4 * min(asked, 3)
        why.append(f"{asked} question{'s' if asked != 1 else ''}")
    opening = re.findall(r"[A-Za-z']+", window[0]["text"].lower())[:1]
    if opening and opening[0] not in CARRIED:
        said += 0.6
        why.append("opens a thought")
    else:
        said -= 0.4
    strong = sorted({w for w in words if w in STRONG} | {w for w in words if any(c.isdigit() for c in w)})
    if strong:
        said += 0.25 * min(len(strong), 6)
        why.append("claims: " + ", ".join(strong[:6]))
    pace = len(words) / span if span else 0.0
    if 2.2 <= pace <= 3.8:
        said += 0.5
        why.append(f"lively ({pace:.1f} words a second)")
    gaps = sum(1 for a, b in zip(window, window[1:]) if b["start"] - a["end"] > 2.0)
    said -= 1.0 * gaps
    if any(line["who"].upper().startswith("UNKNOWN") for line in window):
        said -= 0.5
    said -= abs(span - aim) / aim
    if window[-1]["text"].rstrip().endswith((".", "!", "?")):
        said += 0.3
        why.append("ends on a full stop")
    return round(said, 3), why


def pick(lines: Sequence[dict[str, Any]], count: int, *, shortest: float, longest: float) -> list[dict[str, Any]]:
    """The `count` best stretches that do not overlap, best first."""
    aim = (shortest + longest) / 2
    ranked = sorted(((score(w, aim=aim), w) for w in windows(lines, shortest, longest)), key=lambda s: -s[0][0])
    chosen: list[dict[str, Any]] = []
    for (said, why), window in ranked:
        start, end = window[0]["start"], max(line["end"] for line in window)
        if any(start < c["end"] and c["start"] < end for c in chosen):
            continue
        chosen.append({"start": round(start, 2), "end": round(end, 2), "score": said, "why": why,
                       "speakers": sorted({line["who"] for line in window}), "lines": list(window),
                       "title": _title(window[0]["text"])})
        if len(chosen) == count:
            break
    return chosen


def _title(text: str) -> str:
    """The first sentence of a stretch, or its first words when that runs long."""
    sentence = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].rstrip(".!?")
    words = sentence.split()
    return " ".join(words[:9]) + ("..." if len(words) > 9 else "")


def make(
    video: str | Path, folder: str | Path, *, script: str | Path | None = None, count: int = 3, aspect: str = "9:16",
    shortest: float = 25.0, longest: float = 60.0, captions: bool = True, font: str | Path | None = None,
    loud: float = LOUD, finder: Any = None, speaker: bool = True, settings: Settings | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Make `count` shorts from `video` into `folder`, and say what was made. With `speaker`, following
    whoever is talking (`constructive_media.reframe`) is one of the framings tried."""
    source, out = Path(video).expanduser(), Path(folder).expanduser()
    if not source.is_file():
        raise ShortsError(f"{source}: no such video")
    if aspect not in ASPECTS:
        raise ShortsError(f"the size is {', '.join(ASPECTS)}, not {aspect}")
    if count <= 0 or shortest <= 0 or longest < shortest:
        raise ShortsError("count is above 0, and the longest is no shorter than the shortest")
    shown = ffmpeg.probe(source)
    if shown is None or shown.medium != "video" or not shown.width:
        raise ShortsError(f"{source} holds no picture")
    out.mkdir(parents=True, exist_ok=True)
    if script is None:
        script = out / "script.conv"
        if not script.is_file():
            from ..conv import written

            if progress:
                progress("writing the recording's script (once; it is kept as script.conv)")
            written.write(source, script, settings=settings)
    lines = lines_of(script)
    characters = _characters(script)
    picks = pick(lines, count, shortest=shortest, longest=longest)
    if not picks:
        raise ShortsError(f"no stretch of whole lines lasts {shortest:g} to {longest:g} s in {Path(script).name}")
    shown_w, shown_h = _shown_size(source, shown)
    size = ASPECTS[aspect] or (shown_w // 2 * 2, shown_h // 2 * 2)
    finder = finder if finder is not None or aspect == "original" else _finder(settings)
    made = []
    for number, chosen in enumerate(picks, start=1):
        name = f"short-{number:02d}-" + (re.sub(r"[^a-z0-9]+", "-", chosen["title"].lower()).strip("-")[:40] or "clip")
        if progress:
            progress(f"{name}: {chosen['start']:.1f}-{chosen['end']:.1f} s, {', '.join(chosen['why'][:3])}")
        target = out / f"{name}.mp4"
        from . import edit

        note = f"picked for: {'; '.join(chosen['why'][:4])}"
        planned = _shots(source, shown, chosen, aspect, finder, settings, speaker) if finder is not None else None
        if planned is not None:
            # Shot by shot: the script says each shot's framing, and the short is made from the script.
            if progress:
                progress(f"{name}: framed shot by shot: {shots.told(planned, chosen['start'])}")
            width, height = _shown_size(source, shown)
            written = edit.write(out / f"{name}.conv", video=source, chosen=chosen, characters=characters,
                                 aspect=aspect, size=size, loud=loud, captions=captions, framing="shots", note=note,
                                 font=font, shots=planned, picture=(width, height),
                                 window=edit._window(width, height, size), heard=_words_beside(source))
            edit.render(written, target, finder=finder, captions=captions, settings=settings)
            crop = {"how": f"shot by shot ({shots.told(planned, chosen['start'])})", "grades": [],
                    "shots": [s.told() for s in planned]}
        else:
            crop = _crop(source, shown, chosen, aspect, finder, sheet=out / f"{name}.framings.png",
                         speaker=speaker, settings=settings)
            written = edit.write(out / f"{name}.conv", video=source, chosen=chosen, characters=characters,
                                 aspect=aspect, size=size, loud=loud, captions=captions, framing=crop["framing"],
                                 note=note, font=font)
            with tempfile.TemporaryDirectory(prefix="shorts-") as work:
                overlay = _captions(chosen, size, Path(work), font) if captions else None
                _cut(source, target, chosen, crop, size, overlay, loud)
        still = out / f"{name}.jpg"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{min(1.0, (chosen['end'] - chosen['start']) / 2):.3f}", "-i", target,
                   "-frames:v", "1", "-q:v", "3", still)
        made.append({"file": str(target), "still": str(still), "title": chosen["title"], "start": chosen["start"],
                     "end": chosen["end"], "seconds": round(chosen["end"] - chosen["start"], 2),
                     "score": chosen["score"], "why": chosen["why"], "speakers": chosen["speakers"],
                     "framed": crop["how"], "framings": crop["grades"], "shots": crop.get("shots", []),
                     "script": str(written),
                     "text": " ".join(line["text"] for line in chosen["lines"])})
    told = {"video": str(source), "script": str(script), "folder": str(out), "aspect": aspect, "size": list(size),
            "picked_by": "counting (no model)", "shorts": made}
    (out / "shorts.json").write_text(json.dumps(told, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "index.md").write_text(_index(told), encoding="utf-8")
    return told


def _characters(script: str | Path) -> dict[str, Any]:
    """The characters a recording's script declares, as written there."""
    from ..conv import parse

    try:
        return parse(Path(script).expanduser().read_text(encoding="utf-8"), source=str(script), strict=False)["characters"]
    except Exception:
        return {}


def _finder(settings: Settings | None) -> Any:
    try:
        from .. import faces

        return faces.finder(settings=settings)
    except Exception:
        return None


def _shots(source: Path, shown: Any, chosen: dict[str, Any], aspect: str, finder: Any,
           settings: Settings | None, speaker: bool = True) -> list[shots.Shot] | None:
    """The stretch framed shot by shot (`shots`), when that is what it wants: when the recording cuts inside
    it, or its one shot has no face to frame on or one too small. None when one framing for the whole stretch
    does (a single shot of faces big enough: then the framings below are graded), or for the whole picture."""
    if aspect == "original":
        return None
    width, height = _shown_size(source, shown)
    from . import edit

    window = edit._window(width, height, ASPECTS[aspect])
    try:
        planned = shots.frame(source, chosen["start"], chosen["end"] - chosen["start"], picture=(width, height),
                              window=window, finder=finder, settings=settings, talker=speaker, glance=True)
    except Exception:   # noqa: BLE001 - framing shot by shot is a refinement: without it, the framings below
        return None
    if not planned or (len(planned) == 1 and planned[0].how == "face"):
        return None
    return planned


def _words_beside(source: Path) -> list[dict[str, Any]] | None:
    """The recording's words, from the words file beside it, when there is one: to split a line between them."""
    from . import edit
    from .. import captions as said

    try:
        kept = edit.words_file(source)
        return said.load_words(kept) if kept.is_file() else None
    except Exception:   # noqa: BLE001 - without them a line's time is spread over its letters
        return None


#: How often frames are pulled to find the faces in a stretch, in seconds.
LOOK_EVERY = 0.5
#: How far a face may drift from the middle of the frame, as a share of the frame's width, before it moves.
DEAD_ZONE = 0.15
#: What each move of the frame costs a framing's grade.
MOVE_COST = 0.04
FRAMINGS = ("middle", "face", "group", "fit")


def _looked(source: Path, chosen: dict[str, Any], finder: Any, work: Path) -> list[tuple[float, list[Any], Path]]:
    """The faces in frames pulled every LOOK_EVERY seconds of a stretch: (time from its start, faces, frame)."""
    span = chosen["end"] - chosen["start"]
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{chosen['start']:.3f}",
               "-t", f"{span:.3f}", "-i", source, "-vf", f"fps={1 / LOOK_EVERY:g},scale=640:-2", "-q:v", "4",
               work / "%04d.jpg")
    frames = sorted(work.glob("*.jpg"))
    try:
        found = finder.find(frames) if finder is not None and frames else [[] for _ in frames]
    except Exception:
        found = [[] for _ in frames]
    return [(k * LOOK_EVERY, faces, frame) for k, (faces, frame) in enumerate(zip(found, frames))]


#: How much two pulled frames may differ (mean of 0 to 255) before it is taken as a cut in the recording.
CUT = 28.0


def cuts(looked: Sequence[tuple[float, list[Any], Path]]) -> set[int]:
    """The frames looked at that come just after a cut in the recording: where a frame may move for free."""
    from PIL import Image, ImageChops, ImageStat

    found, before = set(), None
    for k, (_, _, frame) in enumerate(looked):
        small = Image.open(frame).convert("L").resize((64, 36))
        if before is not None and ImageStat.Stat(ImageChops.difference(small, before)).mean[0] > CUT:
            found.add(k)
        before = small
    return found


def _target(faces: Sequence[Any], how: str, share: float) -> float | None:
    """Where a framing wants the middle of its frame, as a share of the width, or None for nowhere."""
    if not faces:
        return None
    if how == "group":
        left, right = min(f.x for f in faces), max(f.x + f.w for f in faces)
        if right - left <= share * 0.9:
            return (left + right) / 2
    biggest = max(faces, key=lambda f: f.area)
    return biggest.x + biggest.w / 2


def _path(looked: Sequence[tuple[float, list[Any], Path]], how: str, share: float,
          cut_at: set[int] = frozenset(), settle: int = 2) -> list[float]:
    """A framing's middle at each frame looked at, as an operator holds a camera: it stays with whoever it is on,
    moves only when they have been out of the middle for two looks running, and changes who it is on only at a
    cut in the recording, or when they are gone, or when someone much bigger is there."""
    base = "group" if how.startswith("group") else how
    if how == "middle":
        return [0.5] * len(looked)
    first = next((_target(faces, base, share) for _, faces, _ in looked if faces), None)
    at = 0.5 if first is None else min(max(first, share / 2), 1 - share / 2)
    middles, away = [], 0
    for k, (_, faces, _) in enumerate(looked):
        if faces:
            middle = lambda f: f.x + f.w / 2  # noqa: E731
            here = min(faces, key=lambda f: abs(middle(f) - at))
            biggest = max(faces, key=lambda f: f.area)
            want = _target(faces, base, share) if k in cut_at or base == "group" else middle(here)
            if base != "group" and k not in cut_at and abs(middle(here) - at) > share / 2:
                want = middle(biggest)          # whoever it was on is gone
            elif base != "group" and biggest.area > 1.5 * here.area and k not in cut_at:
                want = middle(biggest)
            if abs(want - at) > DEAD_ZONE * share:
                away += 1
                if away >= settle or k in cut_at:
                    at, away = want, 0
            else:
                away = 0
        at = min(max(at, share / 2), 1 - share / 2)
        middles.append(at)
    return middles


def _inside(face: Any, left: float, share: float, top: float = 0.0, tall: float = 1.0) -> float:
    """How much of a face is inside a frame, from 0 to 1, across and down."""
    across = max(0.0, min(face.x + face.w, left + share) - max(face.x, left)) / face.w if face.w else 0.0
    down = max(0.0, min(face.y + face.h, top + tall) - max(face.y, top)) / face.h if face.h else 0.0
    return across * down


def _grade_frame(faces: Sequence[Any], left: float, share: float, top: float = 0.0, tall: float = 1.0) -> float:
    """How well a frame from `left` to `left + share` (and `top` to `top + tall`) holds the faces: whole faces
    count, cut ones count against."""
    if not faces:
        return 0.0
    grade = 0.0
    for face in faces:
        inside = _inside(face, left, share, top, tall)
        grade += 1.0 if inside >= 0.95 else (-0.7 if inside > 0.2 else 0.0)
    biggest = max(faces, key=lambda f: f.area)
    return grade / len(faces) + (0.5 if _inside(biggest, left, share, top, tall) >= 0.95 else 0.0)


#: What a frame fitted whole inside the frame, over a blur, is worth beside a well-framed face: a fallback.
FITTED = 0.35


def framings(looked: Sequence[tuple[float, list[Any], Path]], share: float, top: float = 0.0,
             tall: float = 1.0, settle: int = 2) -> list[dict[str, Any]]:
    """Each way of framing the stretch, graded on every frame looked at, best first. A move at a cut in the
    recording is free; any other costs MOVE_COST. A face out of the middle for `settle` looks running is
    moved to."""
    graded = []
    empty = [not faces for _, faces, _ in looked]
    cut_at = cuts(looked)
    for how in FRAMINGS:
        if how == "fit":
            frames = [FITTED if faces else 0.0 for _, faces, _ in looked]
            middles = [0.5] * len(looked)
            fitted = [True] * len(looked)
        else:
            middles = _path(looked, how, share, cut_at, settle)
            # Every framing shows the whole picture where no one has been for a second or more.
            fitted = [_empty_run(empty, k) for k in range(len(looked))]
            frames = [FITTED if fitted[k] and faces else (0.0 if fitted[k] else _grade_frame(faces, m - share / 2, share, top, tall))
                      for k, ((_, faces, _), m) in enumerate(zip(looked, middles))]
        moves = sum(1 for k, (a, b) in enumerate(zip(middles, middles[1:]), start=1)
                    if abs(a - b) > 1e-6 and k not in cut_at)
        grade = (sum(frames) / len(frames) if frames else 0.0) - MOVE_COST * moves
        graded.append({"framing": how, "grade": round(grade, 3), "moves": moves, "middles": middles,
                       "fitted": fitted, "with_face": round(sum(1 for f in frames if f > 0) / max(len(frames), 1), 2)})
    # Alike in grade, following a face is preferred: it is what the eye wants from a vertical frame.
    return sorted(graded, key=lambda g: (-g["grade"], FRAMINGS.index(g["framing"]) if g["framing"] != "face" else -1))


def _empty_run(empty: Sequence[bool], k: int, length: int = 2) -> bool:
    """Whether frame k is in a run of at least `length` frames with no face."""
    if not empty[k]:
        return False
    run_start = k
    while run_start > 0 and empty[run_start - 1]:
        run_start -= 1
    run_end = k
    while run_end + 1 < len(empty) and empty[run_end + 1]:
        run_end += 1
    return run_end - run_start + 1 >= length


def _crop(source: Path, shown: Any, chosen: dict[str, Any], aspect: str, finder: Any,
          sheet: Path | None = None, speaker: bool = False, settings: Settings | None = None) -> dict[str, Any]:
    """How a stretch is framed: each framing tried on frames pulled from it, graded, and the best taken."""
    width, height = _shown_size(source, shown)
    if aspect == "original":
        return {"w": width // 2 * 2, "h": height // 2 * 2, "y": 0, "segments": [(0.0, None, 0)], "fit": [],
                "how": "the whole picture", "grades": [], "framing": "middle"}
    want_w, want_h = ASPECTS[aspect]
    crop_h = height // 2 * 2
    crop_w = min(width, int(round(crop_h * want_w / want_h))) // 2 * 2
    if crop_w == width:
        crop_h = min(height, int(round(width * want_h / want_w))) // 2 * 2
    share, tall = crop_w / width, crop_h / height
    with tempfile.TemporaryDirectory(prefix="shorts-look-") as work:
        looked = _looked(source, chosen, finder, Path(work))
        # When the frame is shorter than the picture (a tall picture made square, say), it sits on the faces'
        # height, with room above them, rather than in the middle.
        top = (1 - tall) / 2
        if tall < 0.999:
            heights = [max(faces, key=lambda f: f.area) for _, faces, _ in looked if faces]
            if heights:
                eyes = statistics.median(f.y + f.h * 0.4 for f in heights)
                top = min(max(eyes - tall * 0.38, 0.0), 1 - tall)
        graded = framings(looked, share, top, tall) if looked else []
        followed = (_speaker(source, chosen, aspect, finder, settings, looked, width, height, crop_w, top, tall)
                    if speaker and looked and (width, height) == (int(shown.width), int(shown.height)) else None)
        if followed is not None:
            graded = _with_speaker(graded, followed)
        best = graded[0] if graded else {"framing": "middle", "middles": [0.5], "fitted": [False], "grade": 0.0,
                                          "with_face": 0.0, "moves": 0}
        if sheet is not None and looked and graded:
            _sheet(looked, graded[:4], share, sheet, top, tall)
    segments, fit = [], []
    for k, (middle, fitted) in enumerate(zip(best["middles"], best["fitted"])):
        at = k * LOOK_EVERY
        x = int(round(min(max(middle * width - crop_w / 2, 0), width - crop_w))) // 2 * 2
        if not segments or segments[-1][2] != x:
            segments.append([at, None, x])
        if fitted:
            if fit and abs(fit[-1][1] - at) < 1e-6:
                fit[-1][1] = at + LOOK_EVERY
            else:
                fit.append([at, at + LOOK_EVERY])
    for a, b in zip(segments, segments[1:]):
        a[1] = b[0]
    how = (f"{best['framing']} (graded {best['grade']:.2f}, a face in {round(100 * best['with_face'])}% of "
           f"frames, {best['moves']} move{'s' if best['moves'] != 1 else ''})")
    told = {"w": crop_w, "h": crop_h, "y": int(round(top * height)) // 2 * 2 if tall < 0.999 else 0,
            "segments": [tuple(s) for s in segments], "fit": [tuple(f) for f in fit], "how": how,
            "framing": best["framing"],
            "grades": [{k: g[k] for k in ("framing", "grade", "with_face", "moves")} for g in graded]}
    if best["framing"] == "speaker":
        told.update(lefts=best["lefts"], fps=best["fps"], how=how + "; " + best["note"])
    return told


#: How much lower than the best other framing following the speaker may grade and still be taken: it frames
#: the person talking, which the face counts alone do not see.
SPEAKER_SLACK = 0.15


def _speaker(source: Path, chosen: dict[str, Any], aspect: str, finder: Any, settings: Settings | None,
             looked: Sequence[tuple[float, list[Any], Path]], width: int, height: int, crop_w: int,
             top: float, tall: float) -> dict[str, Any] | None:
    """Following whoever is talking, planned by `reframe` from the stretch's lines, graded like the others on
    the same frames; None when it cannot be planned here."""
    from .. import reframe

    if aspect not in reframe.ASPECTS:
        return None
    said = [{"start": line["start"], "end": line["end"], "speaker": line["who"]} for line in chosen["lines"]]
    try:
        planned = reframe.plan(source, aspect=aspect, start=chosen["start"], end=chosen["end"], follow="speaker",
                               words=said, finder=finder, settings=settings)
    except (reframe.ReframeError, OSError, ValueError):
        return None
    window_w, fps, lefts = planned["window"][0], planned["fps"], planned["lefts"]
    if not lefts:
        return None
    share = crop_w / width
    # The crop is centred where reframe's window is, kept inside the picture.
    xs = [int(round(min(max(x + window_w / 2 - crop_w / 2, 0), width - crop_w))) // 2 * 2 for x in lefts]
    middles = [(xs[min(len(xs) - 1, int(round(at * fps)))] + crop_w / 2) / width for at, _, _ in looked]
    # As with the other framings: the whole picture where no one has been for a second or more.
    empty = [not faces for _, faces, _ in looked]
    fitted = [_empty_run(empty, k) for k in range(len(looked))]
    frames = [FITTED if fitted[k] and faces else (0.0 if fitted[k] else _grade_frame(faces, m - share / 2, share, top, tall))
              for k, ((_, faces, _), m) in enumerate(zip(looked, middles))]
    # A pan eased over several looks is one move, and a move at a cut in the recording is free, as for the others.
    cut_at, moves, moving = cuts(looked), 0, False
    for k, (a, b) in enumerate(zip(middles, middles[1:]), start=1):
        changed = abs(a - b) > 1e-6
        if changed and not moving and k not in cut_at:
            moves += 1
        moving = changed
    grade = sum(frames) / len(frames) - MOVE_COST * moves
    return {"framing": "speaker", "grade": round(grade, 3), "moves": moves, "middles": middles, "fitted": fitted,
            "with_face": round(sum(1 for f in frames if f > 0) / max(len(frames), 1), 2),
            "lefts": xs, "fps": fps, "note": planned["note"]}


def _with_speaker(graded: list[dict[str, Any]], followed: dict[str, Any]) -> list[dict[str, Any]]:
    """The framings with following the speaker among them: first when it grades within SPEAKER_SLACK of the
    best, otherwise in its place by grade."""
    if not graded or followed["grade"] >= graded[0]["grade"] - SPEAKER_SLACK:
        return [followed, *graded]
    return sorted([*graded, followed], key=lambda g: -g["grade"])


def _shown_size(source: Path, shown: Any) -> tuple[int, int]:
    """The picture's size as it is shown: a phone's video stored sideways with a turn of 90 degrees is tall."""
    width, height = int(shown.width), int(shown.height)
    try:
        told = json.loads(ffmpeg.run(ffmpeg.FFPROBE, "-v", "quiet", "-print_format", "json", "-select_streams", "v:0",
                                     "-show_streams", source).stdout)
        stream = (told.get("streams") or [{}])[0]
        turn = stream.get("tags", {}).get("rotate")
        for side in stream.get("side_data_list") or []:
            if "rotation" in side:
                turn = side["rotation"]
        if turn is not None and int(float(turn)) % 180 != 0:
            return height, width
    except Exception:
        pass
    return width, height


def _sheet(looked: Sequence[tuple[float, list[Any], Path]], graded: Sequence[dict[str, Any]], share: float,
           target: Path, top: float = 0.0, tall: float = 1.0) -> None:
    """A contact sheet: each framing, on the same few frames, with its grade."""
    from PIL import Image, ImageDraw

    picks = sorted({0, len(looked) // 3, 2 * len(looked) // 3, len(looked) - 1})
    first = Image.open(looked[0][2])
    fw, fh = first.size
    cw = int(fw * share)
    cell_w = max(cw, fh * 9 // 16)
    rows = []
    for g in graded:
        row = Image.new("RGB", (cell_w * len(picks), fh + 28), (20, 20, 24))
        for col, k in enumerate(picks):
            frame = Image.open(looked[k][2]).convert("RGB")
            if g["fitted"][k]:
                scale = cell_w / fw
                small = frame.resize((cell_w, int(fh * scale)))
                cell = frame.resize((cell_w, fh)).resize((cell_w // 8, fh // 8)).resize((cell_w, fh))
                cell.paste(small, (0, (fh - small.height) // 2))
            else:
                left = int(min(max(g["middles"][k] * fw - cw / 2, 0), fw - cw))
                upper = int(top * fh) if tall < 0.999 else 0
                lower = upper + int(tall * fh) if tall < 0.999 else fh
                cell = frame.crop((left, upper, left + cw, lower)).resize((cell_w, fh))
            row.paste(cell, (col * cell_w, 28))
        ImageDraw.Draw(row).text((6, 6), f"{g['framing']}: grade {g['grade']:.2f}, a face in "
                                        f"{round(100 * g['with_face'])}% of frames, {g['moves']} moves",
                                 fill=(240, 240, 240))
        rows.append(row)
    sheet = Image.new("RGB", (rows[0].width, sum(r.height for r in rows)), (0, 0, 0))
    y = 0
    for row in rows:
        sheet.paste(row, (0, y))
        y += row.height
    sheet.save(target)


def pieces(chosen: dict[str, Any], most: int = CAPTION_WORDS) -> list[tuple[float, float, str]]:
    """Each line of a stretch in pieces of a few words, each timed by its share of the line's letters, from 0."""
    out = []
    origin = chosen["start"]
    for line in chosen["lines"]:
        words = line["text"].split()
        if not words:
            continue
        groups = [words[i:i + most] for i in range(0, len(words), most)]
        letters = sum(len(w) + 1 for w in words)
        at = line["start"] - origin
        span = line["end"] - line["start"]
        for group in groups:
            share = sum(len(w) + 1 for w in group) / letters
            out.append((round(at, 3), round(at + span * share, 3), " ".join(group)))
            at += span * share
    return out


def _font(font: str | Path | None, size: int) -> Any:
    from PIL import ImageFont

    tried = [str(font)] if font else []
    tried += ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/System/Library/Fonts/Helvetica.ttc"]
    for path in tried:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _captions(chosen: dict[str, Any], size: tuple[int, int], work: Path, font: str | Path | None) -> Path:
    """The captions of a stretch as a list of pictures and how long each shows, for ffmpeg's concat."""
    return caption_track(pieces(chosen), chosen["end"] - chosen["start"], size, work, font)


def caption_track(timed: Sequence[tuple[float, float, str]], span: float, size: tuple[int, int], work: Path,
                  font: str | Path | None, *, px: int | None = None, colour: tuple[int, int, int] = (255, 255, 255),
                  highlight: tuple[int, int, int] | None = None, at: float | None = None, upper: bool = False,
                  under: Any = None, over: Sequence[tuple[float, float, Any]] = ()) -> Path:
    """Captions (start, end, words; seconds from 0) as pictures and how long each shows, for ffmpeg's concat.
    With `highlight`, the longest word of each is drawn in that colour; `at` is where their middle is, as a share
    of the height. `under` and `over` are as `overlay_track` takes them."""
    from PIL import Image, ImageDraw

    width, height = size
    face = _font(font, int(px) if px else max(28, int(width * 0.078)))
    middle = at if at is not None else (0.68 if height > width else 0.80)

    def drawer(words: str) -> Callable[[], Any]:
        def drawn() -> Any:
            picture = Image.new("RGBA", size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(picture)
            text = _wrapped(draw, words, face, int(width * 0.86))
            box = draw.multiline_textbbox((0, 0), text, font=face, align="center", stroke_width=7)
            top = height * middle - (box[3] - box[1]) / 2
            bright = max(words.split(), key=len) if highlight else None
            step = (box[3] - box[1]) / max(len(text.splitlines()), 1)
            for row, line in enumerate(text.splitlines()):
                x = (width - draw.textlength(line, font=face)) / 2
                for word in line.split(" "):
                    draw.text((x, top + row * step), word, font=face,
                              fill=(*(highlight if word == bright else colour), 255),
                              stroke_width=7, stroke_fill=(0, 0, 0, 255))
                    x += draw.textlength(word + " ", font=face)
            return picture
        return drawn

    shown = [(start, end, drawer(words.upper() if upper else words)) for start, end, words in timed]
    return overlay_track(shown, span, size, work, under=under, over=over)


def overlay_track(shown: Sequence[tuple[float, float, Callable[[], Any]]], span: float, size: tuple[int, int],
                  work: Path, *, under: Any = None, over: Sequence[tuple[float, float, Any]] = ()) -> Path:
    """Pictures to lay over a video, as a list for ffmpeg's concat of each picture and how long it shows.

    `shown` (start, end, draw; seconds from 0) are shown one at a time: each from its own start, and one that is
    still showing when the next starts (lines spoken over each other) gives way to it there. `draw()` makes its
    picture, the size of the video, when it is first needed. `under` (a picture) is beneath them from 0 to `span`;
    `over` (start, end, picture) are on top of them while they last."""
    from PIL import Image

    placed, reached = [], 0.0
    shown = sorted(shown, key=lambda piece: piece[0])
    for number, (start, end, drawn) in enumerate(shown):
        following = shown[number + 1][0] if number + 1 < len(shown) else span
        start, end = max(start, 0.0, reached), min(end, span, max(following, start))
        if end <= start:
            continue
        placed.append((start, end, drawn))
        reached = end
    on_top = [(max(a, 0.0), min(b, span), p) for a, b, p in over if min(b, span) > max(a, 0.0)]
    times = sorted({0.0, span, *(t for a, b, _ in placed for t in (a, b)), *(t for a, b, _ in on_top for t in (a, b))})
    made: dict[tuple[int | None, tuple[int, ...]], Path] = {}
    listed: list[list[Any]] = []
    for a, b in zip(times, times[1:]):
        if b - a <= 1e-6 or a >= span:
            continue
        middle = (a + b) / 2
        showing = next((n for n, (s, e, _) in enumerate(placed) if s <= middle < e), None)
        above = tuple(n for n, (s, e, _) in enumerate(on_top) if s <= middle < e)
        key = (showing, above)
        if key not in made:
            picture = under.copy() if under is not None else Image.new("RGBA", size, (0, 0, 0, 0))
            drawn = placed[showing][2]() if showing is not None else None
            if drawn is not None:
                picture = Image.alpha_composite(picture, drawn)
            for n in above:
                picture = Image.alpha_composite(picture, on_top[n][2])
            made[key] = work / ("blank.png" if key == (None, ()) else f"c{len(made):04d}.png")
            picture.save(made[key])
        if listed and listed[-1][0] == made[key]:
            listed[-1][1] += b - a
        else:
            listed.append([made[key], b - a])
    if not listed:
        blank = work / "blank.png"
        (under.copy() if under is not None else Image.new("RGBA", size, (0, 0, 0, 0))).save(blank)
        listed.append([blank, max(span, 0.001)])
    plan = work / "captions.txt"
    text = "".join(f"file '{p}'\nduration {d:.3f}\n" for p, d in listed)
    plan.write_text(text + f"file '{listed[-1][0]}'\n", encoding="utf-8")   # concat holds the last only when listed twice
    return plan


def _wrapped(draw: Any, words: str, face: Any, room: int) -> str:
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=face) > room:
            lines.append(line)
            line = word
        else:
            line = trial
    return "\n".join([*lines, line])


def _cut(source: Path, target: Path, chosen: dict[str, Any], crop: dict[str, Any], size: tuple[int, int],
         overlay: Path | None, loud: float) -> None:
    span = chosen["end"] - chosen["start"]
    if crop.get("lefts"):
        # Following the speaker: the left edge frame by frame, sent to the crop as the frames go by.
        moves, before = [], None
        for frame, left in enumerate(crop["lefts"]):
            if left != before:
                moves.append(f"{frame / crop['fps']:.4f} crop@follow x {left};")
                before = left
        held = Path(tempfile.mkdtemp(prefix="shorts-follow-")) / "moves.txt"
        held.write_text("\n".join(moves) + "\n", encoding="utf-8")
        from ..reframe import _escaped

        cropped = (f"sendcmd=f='{_escaped(held)}',crop@follow=w={crop['w']}:h={crop['h']}:x={crop['lefts'][0]}:"
                   f"y={crop['y']},scale={size[0]}:{size[1]},setsar=1")
    else:
        # Where the frame's left edge is, stretch by stretch, as one expression of the time.
        x = str(crop["segments"][-1][2])
        for start, _, left in reversed(crop["segments"][:-1]):
            x = f"if(lt(t\\,{crop['segments'][crop['segments'].index((start, _, left)) + 1][0]:.3f})\\,{left}\\,{x})"
        cropped = f"crop={crop['w']}:{crop['h']}:'{x}':{crop['y']},scale={size[0]}:{size[1]},setsar=1"
    graph = f"[0:v]split=2[a][b];[a]{cropped}[framed]"
    if crop["fit"]:
        # Where no one is there, the whole picture, fitted inside the frame over a blur of itself.
        when = "+".join(f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in crop["fit"])
        graph += (f";[b]split=2[c][d];[c]scale={size[0]}:{size[1]}:force_original_aspect_ratio=increase,"
                  f"crop={size[0]}:{size[1]},boxblur=24:2[blur];"
                  f"[d]scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease[whole];"
                  f"[blur][whole]overlay=(W-w)/2:(H-h)/2[fitted];[framed][fitted]overlay=0:0:enable='{when}'[pic]")
    else:
        graph += ";[b]nullsink;[framed]null[pic]"
    inputs = ["-ss", f"{chosen['start']:.3f}", "-t", f"{span:.3f}", "-i", source]
    if overlay is not None:
        inputs += ["-f", "concat", "-safe", "0", "-i", overlay]
        graph += ";[1:v]format=rgba[c1];[pic][c1]overlay=0:0:shortest=1[out]"
    else:
        graph += ";[pic]null[out]"
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                   "-map", "[out]", "-map", "0:a:0?", "-af", f"loudnorm=I={loud:g}:TP=-1.0:LRA=11",
                   "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{span:.3f}", "-movflags", "+faststart",
                   target)
    finally:
        if crop.get("lefts"):
            shutil.rmtree(held.parent, ignore_errors=True)


def _index(told: dict[str, Any]) -> str:
    out = [f"# Shorts from {Path(told['video']).name}", "",
           f"{len(told['shorts'])} shorts at {told['aspect']} ({told['size'][0]}x{told['size'][1]}), picked by "
           f"{told['picked_by']}.", ""]
    for number, short in enumerate(told["shorts"], start=1):
        minutes = lambda s: f"{int(s // 60)}:{s % 60:04.1f}"  # noqa: E731
        out += [f"## {number}. {short['title']}", "",
                f"- **File:** `{Path(short['file']).name}` ({short['seconds']:.0f} s, from "
                f"{minutes(short['start'])} to {minutes(short['end'])})",
                f"- **Why:** {'; '.join(short['why'])}",
                f"- **Speakers:** {', '.join(short['speakers'])}; framed {short['framed']}", "",
                f"> {short['text']}", ""]
    return "\n".join(out)
