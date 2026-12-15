"""`media shorts frame SHORT.conv`: a hand-picked short's framing written into its script, shot by shot.

`media shorts` writes the framing of the shorts it picks into their scripts, in plain numbers: each line split
where the recording cuts, each part saying its framing (`follow:fit`, or `follow:centre` with `zoom:` and
`offset:`), under a note saying why (`edit.write`). A short whose lines were picked by hand gets the same here, so
an editor changes numbers instead of writing them. Each line is framed as `media shorts render` would frame it
(`edit._paths`: the faces, or the character it follows), then written out:

- a line is split where the recording cuts, between the words either side of the cut (`edit._split`);
- a line that starts or ends a sliver from a cut (a frame or two of the other camera) is moved onto the cut when
  no word is lost by it, by the words heard (the words file beside the recording) or, without them, by the sound
  being quiet there; one that can't be moved is framed in two, the sliver its own way (`ease:hold` keys);
- a line someone framed by hand (`zoom:`, `offset:`, `x:`, `y:`, `follow:` to the middle, the whole picture or the
  group, a key or a frame at a word) is left as it is, unless `every`;
- everything else in the script (its marks, notes, joins, the lines' other settings) is kept as written.

A short cut from a take is framed line by line through the camera each is seen through, in that camera's own time;
one cut from several recordings (`[source FILE]` again), each line through its own.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from . import edit
from . import shots as shooting

#: The framing a line carries that `frame` writes, and replaces.
FRAMING = ("follow", "zoom", "x", "y", "offset", "ease")
#: The times a line carries, which `frame` writes again.
TIMES = ("start", "end", "in", "out")
#: Who a line may follow and still be framed here: the faces, or a character, found as the render finds them.
FOUND = ("faces",)
#: A stretch at a line's edge is quiet, no word in it, when it is this many dB below the line's loud level.
QUIET = 24.0
_LINE = re.compile(r"^(?P<who>[^\s\[\]#<>:]+)\[(?P<said>[^\]]*)\]:\s?(?P<text>.*)$")


class FrameError(RuntimeError):
    """A short's framing could not be written."""


def frame(script: str | Path, target: str | Path | None = None, *, every: bool = False, finder: Any = None,
          words: Any = None, settings: Settings | None = None,
          progress: Callable[[str], None] | None = None, shoot: Any = None,
          text: str | None = None) -> dict[str, Any]:
    """Write the framing of a short's lines into its script (`target`, by default the script itself, the old one
    kept beside it as SHORT.before.conv), and say what was done to each line.

    `text` is the script as it was read already: that is what is framed, whatever the file says by now, and the
    path then only says where the recordings it names are looked for.

    A short cut from a take (`[source take:NAME]`) has each line framed through the camera it is seen through
    (`edit.plan`: its `camera:`, or the one the renderer chooses), in that camera's own time, and split where that
    camera cuts; the times written are still the take's, and each part keeps its `camera:` and `sound:`. `shoot` is
    the take, as `edit.plan` takes it (by default read from the engine's database)."""
    from ..conv.written import _clock

    path = Path(script).expanduser()
    target = Path(target).expanduser() if target is not None else path
    notes: list[str] = []
    made = _planned(path, words, settings, progress, notes, shoot, text)
    take = made["shoot"]
    if take is None:
        for named in made["videos"]:
            if not Path(named).is_file():
                raise FrameError(f"{named}: no such video (the script's `[source]`)")
    from . import _finder, _shown_size

    probed: dict[Path, tuple[tuple[int, int], tuple[float, float]]] = {}

    def picture_of(file: Path) -> tuple[tuple[int, int], tuple[float, float]]:
        """A recording's size as shown, and the frame's size in it before any zoom; each looked at once."""
        if file not in probed:
            if not file.is_file():
                raise FrameError(f"{file}: no such video" + (f" (a camera of take {made['take']})" if take else ""))
            found = ffmpeg.probe(file)
            if found is None or found.medium != "video" or not found.width:
                raise FrameError(f"{file} holds no picture")
            width, height = (side // 2 * 2 for side in _shown_size(file, found))
            size = made["size"] or edit.SIZES.get(made["aspect"]) or (width, height)
            probed[file] = ((width, height), edit._window(width, height, size))
        return probed[file]

    def camera_of(clip: dict[str, Any]) -> tuple[Path, float]:
        """The recording a line is seen through, and where its own time is in the take: its `[source]` (one of
        several, when the script names more than one), or the camera of the take it is seen through."""
        if take is None:
            return Path(clip["recording"]), 0.0
        seen = clip["seen"]["recording"]
        return Path(seen.file), float(seen.offset)

    for named in made["videos"]:
        picture_of(Path(named))
    notes += made["notes"]
    lines = (path.read_text(encoding="utf-8") if text is None else text).splitlines()
    clips, keys = made["clips"], made["keys"]
    for k, clip in enumerate(clips):
        clip["index"] = k
    chosen = [clip for clip in clips if every or not _by_hand(clip, keys)]
    left = [clip for clip in clips if clip not in chosen]
    finder = finder if finder is not None else _finder(settings)
    # The words heard, in the script's time: the recording's, or for a take those of each line's microphone.
    heard_take = _take_words(take, chosen) if take is not None else None
    known: dict[tuple[Path, float], Any] = {}

    def who_is_who(file: Path, offset: float) -> Callable[[], dict[str, Any]]:
        def told() -> dict[str, Any]:
            if (file, offset) not in known:
                mine = [_own(c, offset) for c in chosen if camera_of(c) == (file, offset)]
                known[(file, offset)] = edit.people(file, {"clips": mine}, progress, finder, settings)
            return known[(file, offset)]
        return told

    told: list[dict[str, Any]] = [{"line": c["line"], "what": "left as framed by hand"} for c in left]
    replaced: dict[int, list[str]] = {}
    for run in _runs(chosen):
        placed: list[tuple[float, float, Any]] = []
        cut_at: list[float] = []            # where the recording cuts: inside a line's shots, not between lines
        file, offset = camera_of(run[0])
        picture, window = picture_of(file)
        heard = heard_take if take is not None else made["heard"].get(file)
        for clip in run:
            whom = _whom(clip, keys)
            if progress:
                progress(f"line {clip['line']} ({clip['who']}): {clip['a']:.2f}-{clip['b']:.2f} s, framed on {whom}"
                         + (f", seen through {clip['seen']['recording'].shown}" if take is not None else ""))
            paths = edit._paths(file, _own(clip, offset) if take is not None else clip, {whom}, picture, window,
                                clip["hold"], finder, who_is_who(file, offset), notes, settings)
            held = paths.get(whom, {})
            if "shots" not in held:
                notes.append(f"line {clip['line']}: not framed shot by shot, so left as it was")
                placed = []
                break
            mine = [(clip["a"] + s["start"], clip["a"] + s["end"], _shot(s)) for s in held["shots"]]
            cut_at += [b for _, b, _ in mine[:-1]]
            placed += mine
        if not placed:
            told += [{"line": c["line"], "what": "left as it was"} for c in run]
            continue
        entries = [_entry(clip, lines[clip["line"] - 1]) for clip in run]
        if any(e is None for e in entries):
            for clip, entry in zip(run, entries):
                if entry is None:
                    notes.append(f"line {clip['line']}: its words could not be told apart from its marks; left whole")
            told += [{"line": c["line"], "what": "left as it was"} for c in run]
            continue
        placed = _joined(placed, cut_at)
        moved = _slivers(entries, placed, file, heard, offset)
        for at in cut_at:
            edit._split(entries, at, heard)
        framed = edit._framed(entries, placed, picture, window)
        # Each part of a line: which of its words it begins at, and whether it is its last.
        counted: dict[int, int] = {}
        parts = [e for e in framed if "note" not in e]
        for n, entry in enumerate(parts):
            entry["first"] = counted.get(entry["line"], 0)
            counted[entry["line"]] = entry["first"] + len(entry["words"])
            entry["last"] = n + 1 == len(parts) or parts[n + 1]["line"] != entry["line"]
        for entry in framed:
            if "note" not in entry:
                entry["framing"] = _two_ways(entry, placed, picture, window) or entry["framing"]
        by_line: dict[int, list[str]] = {}
        pending: list[str] = []
        for entry in framed:
            if "note" in entry:
                pending.append(f"# {entry['note']}")
                continue
            by_line.setdefault(entry["line"], []).extend([*pending, _written(entry, _clock)])
            pending = []
        replaced.update(by_line)
        for clip in run:
            pieces = sum(1 for e in framed if "note" not in e and e["line"] == clip["line"])
            what = f"framed shot by shot, in {pieces} part{'s' if pieces != 1 else ''}"
            if clip["line"] in moved:
                what += f"; {moved[clip['line']]}"
            told.append({"line": clip["line"], "what": what})
    out = []
    for number, text in enumerate(lines, start=1):
        out.extend(replaced.get(number, [text]))
    written = "\n".join(out) + "\n"
    if Path(os.path.abspath(target.parent)) != Path(os.path.abspath(path.parent)):
        written = _resourced(written, path, target)
    before = None
    if target.is_file() and target.read_text(encoding="utf-8") != written:
        before = target.with_name(target.stem + ".before.conv")
        target.replace(before)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(written, encoding="utf-8")
    return {"script": str(path), "output": str(target), "before": str(before) if before else None,
            "lines": sorted(told, key=lambda t: t["line"]), "notes": notes}


def _planned(path: Path, words: Any, settings: Settings | None, progress: Callable[[str], None] | None,
             notes: list[str], shoot: Any = None, text: str | None = None) -> dict[str, Any]:
    """The script, planned as the render plans it, with each recording's words (`heard`, by its path) when they are
    known."""
    kept: dict[str, Any] = {}

    def hear(recording: Path) -> list[dict[str, Any]] | None:
        if words is False or not recording.is_file():
            return None
        kept[recording] = edit._heard(recording, words, False, None, settings, progress, notes)
        return kept[recording]

    try:
        made = edit.plan(path, words=hear, shoot=shoot, text=text)
    except edit.EditError as error:
        raise FrameError(str(error)) from None
    made["heard"] = kept
    return made


def _own(clip: dict[str, Any], offset: float) -> dict[str, Any]:
    """A line of a take in its camera's own time, its shots still told in the take's (`told_at`), as the render
    frames it."""
    return {**clip, **{key: clip[key] - offset for key in ("a", "b", "start", "end")}, "told_at": clip["a"]}


def _take_words(take: Any, clips: Sequence[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The words heard through the recordings a take's lines are heard through, in take time, to split a line
    between them and to know a sliver has no word in it."""
    found: dict[tuple[float, float, str], dict[str, Any]] = {}
    for clip in clips:
        recording = (clip.get("heard") or {}).get("recording")
        for word in (take.words_of(recording) if recording is not None else None) or ():
            if word["start"] < clip["b"] + 1 and word["end"] > clip["a"] - 1:
                found[(word["start"], word["end"], str(word.get("text", "")))] = word
    return sorted(found.values(), key=lambda w: w["start"]) or None


def _by_hand(clip: dict[str, Any], keys: Sequence[dict[str, Any]]) -> bool:
    """Whether a line was framed by hand: its own zoom or offset, a key or a frame at a word, or following what no
    face is found for (the middle, the whole picture, the group)."""
    if clip["inline"] or any(k["property"] in ("zoom", "x", "y") or
                             (k["property"] == "follow" and "word" in k["at"]) for k in clip["keys"]):
        return True
    spans = edit.follows(keys, clip)
    return len({who for _, _, who in spans}) > 1 or spans[0][2] in ("centre", "wide", "fit", "group")


def _whom(clip: dict[str, Any], keys: Sequence[dict[str, Any]]) -> str:
    return edit.follows(keys, clip)[0][2]


def _runs(clips: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Lines that play on from one another (the pause between them played through) are framed as one stretch."""
    runs: list[list[dict[str, Any]]] = []
    for clip in clips:
        last = runs[-1][-1] if runs else None
        if last is not None and last["index"] + 1 == clip["index"] and abs(last["b"] - clip["a"]) < 1e-6 \
                and last["b"] != last["said_b"] and _seen(last) == _seen(clip):
            runs[-1].append(clip)
        else:
            runs.append([clip])
    return runs


def _seen(clip: dict[str, Any]) -> Any:
    """What a line is seen through: the camera of a take, or its recording."""
    return (clip.get("seen") or {}).get("recording") or clip.get("recording")


def _joined(placed: list[tuple[float, float, Any]], cut_at: Sequence[float]) -> list[tuple[float, float, Any]]:
    """A sliver at the end of one line's stretch that runs on into the next line's first shot, with no cut between
    them, is that shot (and the same at a start): two lines played through are one picture there."""
    out = list(placed)
    n = 0
    while n < len(out):
        a, b, shot = out[n]
        joined = all(abs(b - at) > 1e-6 for at in cut_at) and n + 1 < len(out)
        if shooting.sliver((a, b)) and joined:
            out[n:n + 2] = [(a, out[n + 1][1], out[n + 1][2])]
            continue
        if n and shooting.sliver((a, b)) and all(abs(a - at) > 1e-6 for at in cut_at):
            out[n - 1:n + 1] = [(out[n - 1][0], b, out[n - 1][2])]
            continue
        n += 1
    return out


def _shot(told: dict[str, Any]) -> Any:
    return shooting.Shot(told["start"], told["end"], told["how"], told["zoom"],
                         [tuple(p) for p in told["path"]], told["face"], told["why"])


def _entry(clip: dict[str, Any], raw: str) -> dict[str, Any] | None:
    """A line as `edit._split` and `edit._framed` take it, with what is needed to write it again: its settings
    other than its times and framing, as written, and its words with any marks before them."""
    found = _LINE.match(raw.strip())
    if not found:
        return None
    kept = [part.strip() for part in found["said"].split(",")
            if part.strip() and part.split(":", 1)[0].strip() not in (*TIMES, *FRAMING)]
    tokens = _tokens(found["text"])
    if len([t for t in tokens if t[1]]) != len(clip["words"]):
        return None
    # `end` is where the line stops playing (its `out:`, when it has one), as `edit._split` reads it.
    return {"who": clip["who"], "start": clip["start"], "end": clip["said_b"],
            "written_end": clip["end"] if clip["said_b"] < clip["end"] else None,
            "in": clip["a"] if clip["a"] != clip["start"] else None, "words": list(clip["words"]), "line": clip["line"],
            "kept": kept, "tokens": tokens}


def _tokens(text: str) -> list[tuple[str, bool]]:
    """A line's text as pieces: each word with the marks written before it, and marks after the last word."""
    out: list[tuple[str, bool]] = []
    marks = ""
    for piece in re.findall(r"<[^>]*>|[^\s<]+", text):
        if piece.startswith("<"):
            marks += piece + " "
        else:
            out.append((marks + piece, True))
            marks = ""
    if marks:
        out.append((marks.strip(), False))
    return out


def _written(entry: dict[str, Any], clock: Callable[[float], str]) -> str:
    """A line written again: its times, its other settings as they were, its framing, its words. The last part of a
    line trimmed with `out:` keeps its `end:` and its `out:`."""
    out = entry.get("written_end") if entry.get("last") else None
    said = [f"start:{clock(entry['start'])}", f"end:{clock(max(out, entry['end']) if out is not None else entry['end'])}"]
    if entry["in"] is not None:
        said.append(f"in:{clock(entry['in'])}")
    if out is not None and entry["end"] < out:
        said.append(f"out:{clock(entry['end'])}")
    said += entry["kept"]
    framing = entry.get("framing", "")
    words = _words_of(entry)
    return f"{entry['who']}[{', '.join(said)}{framing}]: {words}"


def _words_of(entry: dict[str, Any]) -> str:
    """The piece of a line's text its words are: the words split off with the marks before them."""
    tokens = entry["tokens"]
    spoken = [t for t, word in tokens if word]
    first = entry.get("first", 0)
    mine = spoken[first:first + len(entry["words"])]
    if first + len(entry["words"]) >= len(spoken):
        mine += [t for t, word in tokens if not word]
    return " ".join(mine)


def _slivers(entries: list[dict[str, Any]], placed: Sequence[tuple[float, float, Any]], source: Path,
             heard: Sequence[dict[str, Any]] | None, offset: float = 0.0) -> dict[int, str]:
    """A stretch that starts or ends a sliver from a cut (a shot under SHORTEST at its edge) moved onto the cut,
    when no word is said in the sliver: by the words heard, or else by its sound being quiet. What was moved, by
    line. `offset` is where `source`'s own time is in the script's (a camera of a take)."""
    moved: dict[int, str] = {}
    if len(placed) < 2:
        return moved
    first, last = entries[0], entries[-1]
    a, b, _ = placed[0]
    if shooting.sliver((a, b)) and b < last["end"] \
            and _silent(source, _played(first) - offset, b - offset, heard, offset):
        if first["in"] is not None:
            first["in"] = b
        else:
            first["start"] = b
        moved[first["line"]] = f"starts {b - a:.2f} s later, on the cut"
    a, b, _ = placed[-1]
    if shooting.sliver((a, b)) and a > _played(first) \
            and _silent(source, a - offset, last["end"] - offset, heard, offset):
        last["end"] = a
        moved[last["line"]] = (moved[last["line"]] + "; " if last["line"] in moved else "") \
            + f"ends {b - a:.2f} s sooner, on the cut"
    return moved


def _played(entry: dict[str, Any]) -> float:
    return entry["in"] if entry["in"] is not None else entry["start"]


def _silent(source: Path, a: float, b: float, heard: Sequence[dict[str, Any]] | None, offset: float = 0.0) -> bool:
    """Whether nothing is said from `a` to `b` (in `source`'s own time): no word heard there (`heard` in the
    script's time, `offset` after it), or, without words, the sound quiet there (QUIET dB under the loud level of
    the second around it)."""
    if b <= a:
        return True
    if heard:
        return not any(w["start"] < b + offset and w["end"] > a + offset for w in heard)
    try:
        import numpy as np
    except ImportError:
        return False
    rate = 16000
    around = max(a - 0.5, 0.0)
    try:
        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{around:.3f}", "-t", f"{b - around + 0.5:.3f}",
                         "-i", source, "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-", binary=True).stdout
    except ffmpeg.FfmpegError:
        return False
    samples = np.frombuffer(raw, dtype=np.int16).astype(float)
    if not len(samples):
        return False
    frame = max(1, int(rate * 0.02))
    levels = [float(np.sqrt(np.mean(samples[i:i + frame] ** 2)) + 1e-9) for i in range(0, len(samples) - frame + 1, frame)]
    if not levels:
        return False
    loud = sorted(levels)[int(len(levels) * 0.95) - 1 if len(levels) > 1 else 0]
    inside = levels[int((a - around) * rate / frame):max(int((b - around) * rate / frame), int((a - around) * rate / frame) + 1)]
    return bool(inside) and 20 * np.log10(max(inside) / loud) < -QUIET


def _two_ways(entry: dict[str, Any], placed: Sequence[tuple[float, float, Any]], picture: tuple[int, int],
              window: tuple[float, float]) -> str | None:
    """A line that a sliver of another shot still plays in (it could not be moved off it without losing a word):
    framed as each shot is, each held from where the shot starts (`ease:hold`). None when one shot is all it shows."""
    start, end = _played(entry), entry["end"]
    inside = [(a, b, s) for a, b, s in placed if min(b, end) - max(a, start) > shooting.SLIVER / 2]
    if len(inside) < 2 or not any(shooting.sliver((max(a, start), min(b, end))) for a, b, _ in inside):
        return None
    zooms, offsets = [], []
    for a, _, shot in inside:
        place = shooting.literal(shot, picture, window)
        zoom, x, y = (1.0, 0.0, 0.0) if place["follow"] == "fit" else (place["zoom"], place["x"], place["y"])
        at = max(round(a - start, 2), 0.0)
        zooms.append(f"{edit._n(zoom)}@{edit._n(at)}")
        offsets.append(f"{edit._n(x)}/{edit._n(y)}@{edit._n(at)}")
    return f", follow:centre, ease:hold, zoom:{' '.join(zooms)}, offset:{' '.join(offsets)}"


def _resourced(text: str, script: Path, target: Path) -> str:
    """A script written to another folder: its `[source]` named from there, so it still finds the recording."""
    from ..conv.plugins import name_in_source

    def moved(found: re.Match[str]) -> str:
        named = found[1].strip()
        if named.startswith("take:") or os.path.isabs(named):
            return found[0]
        where = os.path.relpath(os.path.abspath(script.parent / named), os.path.abspath(target.parent))
        return f"[source {name_in_source(where)}]"

    return re.sub(r"^\[source\s+([^\]]+)\]", moved, text, flags=re.MULTILINE)
