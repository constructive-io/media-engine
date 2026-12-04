"""A short as a script: the `.conv` a short is made from, edited by hand and made again.

    media shorts render short-01-postgres.conv short-01-postgres.mp4

`media shorts` writes one beside each short it makes. It is an ordinary script (the format's §11.5, Edit):

    [source ../talk.mp4]
    [output 9:16 loud:-14]
    [captions card accent:#e4572e]
    [name Jo Example | Guest, Example Labs for:3]
    [frame follow:faces]
    GUEST[start:1:02.5, end:1:09, zoom:1->1.3]: Postgres was built at Berkeley.      # a push-in
    [join dissolve for:0.4]
    HOST[start:70, end:74.25, offset:-0.2/0->0.2/0]: Why does that still matter?      # a pan
    [cut lead:0.4]                                                                    # a J-cut
    GUEST[start:80, end:92]: Because the first <key zoom:1.25> version <key zoom:1.6 ease:hold> never had one.

How it is made, in one pass of ffmpeg:

- **The cut list.** The lines, in the order written, each from its `in:` (or `start:`) to its `out:` (or
  `end:`). Two lines that follow each other in the recording, with no join written between them, play
  through the pause between them (up to BRIDGE seconds), so a short plays as it was said; `[cut]` between
  them cuts the pause out.
- **Framing.** `zoom`, `x` and `y` are keys on one timeline across the short (a value holds until the
  next key), each reached from the last with its ease. A key at a word is timed by when the word was said
  (see Words), or else by spreading the line's time over its letters. The frame is a window of the output's shape moved over the picture each frame (a
  `perspective` warp evaluated per frame, so moves are smooth to the sub-pixel). `follow` says where the
  window's middle is: `faces` (the face path `media shorts` grades best), `group`, `centre`, `wide` and
  `fit` (the whole picture over a blur of itself), or a character: their face, when the engine can tell
  whose face is whose (`constructive_media.reframe`); otherwise the faces. `x` and `y` move the window from
  there: by half its own size per unit when it follows someone, across the room it has when it doesn't.
- **Joins.** Cuts, and xfade's transitions for the rest: dissolve (`fade`), fade (`fadegrays`), dip
  (`fadeblack`, `fadewhite`), whip (`smoothleft`, `smoothright`), slide, wipe, zoom (`zoomin`), circle,
  radial, blur (`hblur`) and pixelize. A transition overlaps the two lines' pictures by its length.
- **Sound.** Laid out on its own: each line's sound runs to the middle of its join, moved by `lead:`
  (the next line is heard first, a J-cut) or `trail:` (this one runs on, an L-cut), with a crossfade the
  length of the join (or a few hundredths of a second at a cut). Then made as loud as `[output loud:]`.
- **Captions.** Each line's words, drawn by Pillow, in the script's words (so a word mended in the script is
  mended on screen). `pop` and `lines`: pieces of three and of eight words, the longest word of each in
  `highlight:`. `card` and `chip` (constructive_media.captions): up to three words at a time, the word being
  said in `accent:`, with `box:`, `upper`, `at:` and `shade:`. Then `size:`, `colour:` and `font:` for all.
- **Name cards.** `[name TITLE | SUBTITLE]` shows a name card from where it is written (`<name …>` in a line:
  from that word) for `for:` seconds (3), at `at:` (`upper`), in `accent:` (the captions' accent).
- **Overlays.** `[overlay logo.png at:top-right size:0.12]` lays a picture (a PNG keeps its clear parts clear)
  over the short from where it is written (`<overlay …>` in a line: from that word), for `for:` seconds or to
  the end; `[overlay off]` ends those showing. Drawn by Pillow over the captions, under the name cards.
- **Looks.** `[look ../looks/show.look]` reads a file of `[captions]`, `[names]` and `[overlay]` marks as if
  they were written there (`looks`), so the marks after it win. `[names …]` is how the name cards after it
  look. A file a mark names is found from the folder of the file it is written in.
- **Words.** A line's words are timed by when each was said when the recording's words are known: a words
  file (`captions.save_words`), by default RECORDING.words.json beside it, or heard once with `transcribe=True`
  and kept there. The words heard are matched to the script's; those that don't match are spread over the
  time between their neighbours. With no words, each line's time is spread over its letters.
"""

from __future__ import annotations

import math
import os
import re
import statistics
import tempfile
from collections.abc import Callable, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings

#: Two lines that follow each other in the recording, with no join written between them, play through a
#: pause up to this long; `[cut]` between them cuts it out.
BRIDGE = 5.0
#: Each join's xfade transition, by kind and way.
XFADE = {
    ("dissolve", None): "fade", ("fade", None): "fadegrays", ("dip", "black"): "fadeblack",
    ("dip", "white"): "fadewhite", ("whip", "left"): "smoothleft", ("whip", "right"): "smoothright",
    ("slide", "left"): "slideleft", ("slide", "right"): "slideright", ("slide", "up"): "slideup",
    ("slide", "down"): "slidedown", ("wipe", "left"): "wipeleft", ("wipe", "right"): "wiperight",
    ("wipe", "up"): "wipeup", ("wipe", "down"): "wipedown", ("zoom", None): "zoomin",
    ("circle", "open"): "circleopen", ("circle", "close"): "circleclose", ("radial", None): "radial",
    ("blur", None): "hblur", ("pixelize", None): "pixelize",
}
#: The crossfade of the sound at a plain cut, and at a J- or L-cut, in seconds.
CUT_FADE, OVERLAP_FADE = 0.02, 0.08
#: Words in a caption, by style.
CAPTION_WORDS = {"pop": 3, "lines": 8, "card": 3, "chip": 3}
#: Letters in a caption, at most, in the styles drawn a word at a time.
CAPTION_LETTERS = 18
#: How long a name card shows, unless its `for:` says.
NAME_FOR = 3.0
#: Where an overlay goes, and how much of the picture's width it takes, unless its mark says.
OVERLAY_AT, OVERLAY_SIZE = "top-right", 0.15
#: A pause shorter than this between two pieces of a caption is covered by the first.
PAUSE = 0.6
#: How long the last piece of a line stays after its last word, inside the line.
HOLD = 0.35
#: The least time a word not heard is given when the words heard either side of it leave none.
MIN_WORD = 0.12
#: The least time between the starts of two words heard, so each has a caption of its own.
NEXT_WORD = 0.03
#: Where a face sits in a window that follows it and is zoomed in: its middle this share of the window below
#: the window's middle (a little above it, as a camera operator frames a head).
HEADROOM = 0.1
DEFAULTS = {"zoom": 1.0, "x": 0.0, "y": 0.0}
SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}


class EditError(RuntimeError):
    """A short could not be made from its script."""


# --------------------------------------------------------------------------------------------- the plan


def plan(script: str | Path, *, video: str | Path | None = None,
         words: Sequence[dict[str, Any]] | Callable[[Path], Sequence[dict[str, Any]] | None] | None = None,
         font: str | Path | None = None) -> dict[str, Any]:
    """What a script asks for: the recording, the lines (clips) in order, how each joins the last, the keys
    on the short's timeline, the captions, the name cards and what is made. Times are worked out; nothing is
    made. `words` are the recording's words, with when each was said (`captions.words_of`): a line's words are
    timed by them, else by its letters. `words` may be a function of the recording that gives them, so they are
    the words of the recording this script names, read with it."""
    from ..conv import ConvError, parse

    path = Path(script).expanduser()
    try:
        scene = parse(path.read_text(encoding="utf-8"), source=str(path))
    except ConvError as error:
        raise EditError(str(error)) from None
    except OSError as error:
        raise EditError(f"{path}: {error.strerror or error}") from None
    from .looks import LookError, expand

    try:
        items, looked = expand(scene["items"], path, captions_font=font is None)
    except LookError as error:
        raise EditError(str(error)) from None
    source, output, captions = None, {}, {"style": "pop"}
    clips: list[dict[str, Any]] = []
    frames: list[tuple[int, dict[str, Any]]] = []          # each [frame], with the clip it comes before
    names: list[tuple[int, dict[str, Any]]] = []           # each [name], with the clip it comes before
    named: dict[str, Any] = {}                              # how name cards look, from [names]
    overlays: list[tuple[int, int, dict[str, Any]]] = []    # each [overlay], with the clip it comes before
    written = 0                                             # overlays so far, in the order written
    join: dict[str, Any] | None = None
    hold = 1.0
    for item in items:
        if item["type"] == "mark":
            kind, data = item["kind"], item["data"]
            if kind == "source":
                source = data["file"]
            elif kind == "output":
                output.update(data)
            elif kind == "captions":
                captions = {**captions, **data}
            elif kind == "frame":
                frames.append((len(clips), data))
                hold = float(data.get("hold", hold))
            elif kind in ("cut", "join"):
                join = data
            elif kind == "name":
                names.append((len(clips), {**named, **data}))
            elif kind == "names":
                named = {**named, **data}
            elif kind == "overlay":
                overlays.append((len(clips), written, data))
                written += 1
            continue
        if item["type"] != "line":
            continue
        o = item["overrides"]
        if "start" not in o or "end" not in o:
            raise EditError(f"{path.name}, line {item['line']}: a line in a short says where it was said "
                            "(`start:` and `end:`)")
        said = " ".join(s["text"] for s in item["segments"] if s["type"] == "text").split()
        clips.append({"line": item["line"], "who": item["speaker"], "start": float(o["start"]),
                      "end": float(o["end"]), "a": float(o.get("in", o["start"])),
                      "b": float(o.get("out", o["end"])), "words": said, "keys": item.get("keys", []),
                      "inline": _inline_frames(item),
                      "overlays": [(word, written + k, data)
                                   for k, (word, data) in enumerate(_inline_frames(item, "overlay"))],
                      "names": [(word, {**named, **data}) for word, data in _inline_frames(item, "name")],
                      "join": join or {"kind": "cut", "written": False},
                      "hold": float(o.get("hold", hold))})
        join = None
        written += len(clips[-1]["overlays"])
    if not clips:
        raise EditError(f"{path.name}: no line to cut; a short is lines placed in a recording (`start:`, `end:`)")
    if video is not None:
        recording = Path(video).expanduser()
    elif source is None:
        raise EditError(f"{path.name}: say which recording with `[source FILE]`, or give the video")
    else:
        recording = Path(source).expanduser()
        if not recording.is_absolute():
            # Absolute, but not through links: the words kept beside it are looked for where it is named.
            recording = Path(os.path.abspath(path.parent / recording))
    aspect = output.get("aspect") or next((d["aspect"] for _, d in frames if "aspect" in d), None)
    if aspect is None and "width" in output:
        aspect = next((a for a, s in SIZES.items() if s[0] * output["height"] == s[1] * output["width"]), "custom")
    aspect = aspect or "9:16"
    if callable(words):
        words = words(recording)
    for clip in clips:
        clip["timed"] = timed(clip["words"], clip["start"], clip["end"], words)
    _bridge(clips)
    _place(clips)
    keys = _keys(clips, frames)
    end = clips[-1]["at"] + clips[-1]["seconds"]
    shown = [{**data, "from": clips[index]["at"] if index < len(clips) else end} for index, data in names]
    shown += [{**data, "from": round(word_time(clip, word), 4)} for clip in clips for word, data in clip["names"]]
    laid = _overlaid(clips, overlays, end)
    if font is not None:
        captions["font"] = str(font)                        # in place of the script's or its look's
    return {"script": str(path), "video": str(recording), "characters": list(scene["characters"]),
            "aspect": aspect, "size": (output["width"], output["height"]) if "width" in output else None,
            "loud": float(output.get("loud", -14.0)), "captions": captions, "clips": clips, "keys": keys,
            "names": sorted(shown, key=lambda n: n["from"]), "overlays": laid, "looks": looked,
            "timed_by": "words" if words else "letters",
            "seconds": round(clips[-1]["at"] + clips[-1]["seconds"], 3)}


def _overlaid(clips: list[dict[str, Any]], marks: list[tuple[int, int, dict[str, Any]]],
              end: float) -> list[dict[str, Any]]:
    """Each overlay with when it shows in the short, `from` and `until`: from where its mark is written, for its
    `for:` or to the end, unless an `[overlay off]` after it ends it sooner. Marks are taken in the order written."""
    told = [(clips[index]["at"] if index < len(clips) else end, order, data) for index, order, data in marks]
    told += [(round(word_time(clip, word), 4), order, data) for clip in clips for word, order, data in clip["overlays"]]
    laid: list[dict[str, Any]] = []
    for at, _, data in sorted(told, key=lambda t: (t[0], t[1])):
        if data.get("off"):
            for shown in laid:
                shown["until"] = min(shown["until"], at)
            continue
        until = min(at + float(data["for"]), end) if "for" in data else end
        laid.append({**data, "from": at, "until": round(until, 4)})
    return [shown for shown in laid if shown["until"] - shown["from"] > 1e-3]


def _inline_frames(item: dict[str, Any], kind: str = "frame") -> list[tuple[int, dict[str, Any]]]:
    """The `<frame …>` marks (or another kind) inside a line, with the word each stands before."""
    found, said = [], 0
    for segment in item["segments"]:
        if segment["type"] == "text":
            said += len(segment["text"].split())
        elif segment["type"] == "mark" and segment["kind"] == kind:
            found.append((said, segment["data"]))
    return found


def _bridge(clips: list[dict[str, Any]]) -> None:
    """The pause between two lines that follow each other in the recording, untrimmed and with no join written
    between them, is played, so a conversation is not chopped."""
    clips[0]["join"].pop("written", None)
    for before, after in zip(clips, clips[1:]):
        unwritten = after["join"].pop("written", True) is False
        if unwritten and before["b"] == before["end"] and after["a"] == after["start"] and 0 <= after["a"] - before["b"] <= BRIDGE:
            before["b"] = after["a"]


def _place(clips: list[dict[str, Any]]) -> None:
    """Where each clip's picture starts in the short (a transition overlaps two), and its sound's stretch."""
    at = 0.0
    for k, clip in enumerate(clips):
        clip["seconds"] = round(clip["b"] - clip["a"], 3)
        if clip["seconds"] <= 0:
            raise EditError(f"line {clip['line']}: it plays for no time")
        join = clip["join"]
        overlap = float(join.get("for", 0.0)) if k and join["kind"] != "cut" else 0.0
        overlap = min(overlap, clip["seconds"] / 2, clips[k - 1]["seconds"] / 2) if k else 0.0
        clip["overlap"] = round(overlap, 3)
        at = at - overlap if k else 0.0
        clip["at"] = round(at, 3)
        at += clip["seconds"]
    # The sound: each join's edit point is the middle of its transition, moved by lead: and trail:.
    edits, fades = [0.0], [0.0]
    for k in range(1, len(clips)):
        clip, join = clips[k], clips[k]["join"]
        middle = clip["at"] + clip["overlap"] / 2
        moved = float(join.get("trail", 0.0)) - float(join.get("lead", 0.0))
        room = min(clips[k - 1]["seconds"], clip["seconds"]) * 0.9
        edits.append(min(max(middle + moved, clips[k - 1]["at"] + 0.05, middle - room), middle + room))
        fades.append(clip["overlap"] or (OVERLAP_FADE if moved else CUT_FADE))
    end = clips[-1]["at"] + clips[-1]["seconds"]
    edits.append(end)
    fades.append(0.0)
    # Edit points never cross: each line keeps at least a moment of its own sound, whatever leads and trails ask.
    for k in range(1, len(edits)):
        if edits[k] <= edits[k - 1]:
            edits[k] = min(edits[k - 1] + 0.02, end)
    for k, clip in enumerate(clips):
        first = max(edits[k] - fades[k] / 2, 0.0)
        last = min(edits[k + 1] + fades[k + 1] / 2, end)
        source = clip["a"] + first - clip["at"]
        if source < 0:                      # a lead asks for sound before the recording starts: start later
            first, source = first - source, 0.0
        clip["sound"] = {"at": round(first, 3), "seconds": round(max(last - first, 0.0), 3),
                         "from": round(source, 3),
                         "fade_in": round(fades[k], 3), "fade_out": round(fades[k + 1], 3)}


def _bare(word: str) -> str:
    return re.sub(r"[^\w]", "", word.lower())


def timed(words: Sequence[str], start: float, end: float,
          heard: Sequence[dict[str, Any]] | None = None) -> list[tuple[float, float]]:
    """When each of a line's words is said in the recording, (start, end): from the words heard there where
    they match the line's, the rest spread by their letters over the time between their neighbours. With none
    heard, the line's time spread over its letters."""
    from difflib import SequenceMatcher

    found: list[tuple[float, float] | None] = [None] * len(words)
    near = [w for w in heard or () if start <= (w["start"] + w["end"]) / 2 <= end]
    if near:
        matched = SequenceMatcher(None, [_bare(w) for w in words], [_bare(w["text"]) for w in near], autojunk=False)
        for block in matched.get_matching_blocks():
            for k in range(block.size):
                said = near[block.b + k]
                found[block.a + k] = (min(max(said["start"], start), end), min(max(said["end"], start), end))
    k = 0
    while k < len(words):
        if found[k] is not None:
            k += 1
            continue
        j = k
        while j < len(words) and found[j] is None:
            j += 1
        low = found[k - 1][1] if k else start            # type: ignore[index]
        high = found[j][0] if j < len(words) else end    # type: ignore[index]
        # Words heard over each other leave no room between them: the words between are given a little anyway,
        # from inside their neighbours, so each is still shown.
        room = MIN_WORD * (j - k)
        if high - low < room:
            floor = found[k - 1][0] if k else start                     # type: ignore[index]
            ceiling = found[j][1] if j < len(words) else end            # type: ignore[index]
            low = max(min(low, high - room), floor)
            high = max(min(max(high, low + room), ceiling), low)
        letters = [len(w) + 1 for w in words[k:j]]
        at = low
        for n, count in enumerate(letters):
            step = (high - low) * count / sum(letters)
            found[k + n] = (at, at + step)
            at += step
        k = j
    if near:
        # Each word starts a moment after the one before and a moment before the line ends, however the words were
        # heard (two at one time, one inside another, all at the very end), so each has a caption of its own.
        starts = [a for a, _ in found]                                  # type: ignore[misc]
        for k in range(1, len(starts)):
            starts[k] = max(starts[k], starts[k - 1] + NEXT_WORD)
        for k in reversed(range(len(starts))):
            starts[k] = max(min(starts[k], (starts[k + 1] if k + 1 < len(starts) else end) - NEXT_WORD), start)
        found = [(a, min(max(b, a + NEXT_WORD), end)) for a, (_, b) in zip(starts, found)]  # type: ignore[misc]
    return found  # type: ignore[return-value]


def word_time(clip: dict[str, Any], word: int) -> float:
    """When, in the short, word `word` of a line starts: when it was said (`timed`), and at the line's end
    after its last word."""
    said = clip.get("timed") or timed(clip["words"], clip["start"], clip["end"])
    when = said[word][0] if word < len(said) else (clip["end"] if said else clip["start"])
    return clip["at"] + min(max(when - clip["a"], 0.0), clip["seconds"])


def _keys(clips: list[dict[str, Any]], frames: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Every key on the short's timeline: from `[frame]` marks, from lines and from words, in time order."""
    keys: list[dict[str, Any]] = []

    def add(prop: str, value: Any, at: float, ease: str) -> None:
        keys.append({"property": prop, "value": value, "at": round(at, 4), "ease": ease})

    end = clips[-1]["at"] + clips[-1]["seconds"]
    for n, (index, data) in enumerate(frames):
        at = clips[index]["at"] if index < len(clips) else end
        until_index = frames[n + 1][0] if n + 1 < len(frames) else len(clips)
        until = clips[until_index - 1]["at"] + clips[until_index - 1]["seconds"] if until_index > index else at
        for prop in ("zoom", "x", "y"):
            value = data.get(prop)
            if isinstance(value, dict):
                add(prop, value["from"], at, "hold")
                add(prop, value["to"], until, value["ease"])
            elif value is not None:
                add(prop, value, at, "hold")
        if "follow" in data:
            add("follow", data["follow"], at, "hold")
    for clip in clips:
        for key in clip["keys"]:
            where = key["at"]
            if "word" in where:
                at = word_time(clip, where["word"])
            elif "end" in where:
                at = clip["at"] + clip["seconds"]
            else:
                at = clip["at"] + min(float(where["seconds"]), clip["seconds"])
            add(key["property"], key["value"], at, key["ease"])
        for word, data in clip["inline"]:            # <frame zoom:1.6> inside a line: a punch-in, a cut
            at = word_time(clip, word)
            for prop in ("zoom", "x", "y"):
                value = data.get(prop)
                if value is not None:
                    add(prop, value["to"] if isinstance(value, dict) else value, at, "hold")
            if "follow" in data:
                add("follow", data["follow"], at, "hold")
    return sorted(keys, key=lambda k: k["at"])        # a stable sort: keys at one moment keep their order


# --------------------------------------------------------------------------------------- values in time


def ease(how: str, p: float) -> float:
    """How far along a move is, from 0 to 1, a share `p` of the way through its time."""
    p = min(max(p, 0.0), 1.0)
    if how == "in":
        return p * p
    if how == "out":
        return 1 - (1 - p) * (1 - p)
    if how == "in-out":
        return p * p * (3 - 2 * p)
    return p


def stretches(keys: Sequence[dict[str, Any]], prop: str) -> list[tuple[float, float, Any, Any, str]]:
    """A property's value through the short as stretches (from, to, value at from, value at to, ease); the
    last runs on forever. Before its first key it has its default."""
    mine = [k for k in keys if k["property"] == prop]
    value = DEFAULTS.get(prop)
    out, at = [(-math.inf, 0.0, value, value, "hold")], 0.0
    for key in mine:
        if key["ease"] == "hold" or key["at"] <= at or not isinstance(value, (int, float)):
            out.append((at, key["at"], value, value, "hold"))
        else:
            out.append((at, key["at"], value, key["value"], key["ease"]))
        at, value = key["at"], key["value"]
    out.append((at, math.inf, value, value, "hold"))
    return [s for s in out if s[1] > s[0]]


def value_at(keys: Sequence[dict[str, Any]], prop: str, t: float) -> Any:
    for a, b, v0, v1, how in stretches(keys, prop):
        if a <= t < b:
            return v0 if how == "hold" or not math.isfinite(a) else v0 + (v1 - v0) * ease(how, (t - a) / (b - a))
    return DEFAULTS.get(prop)


def expression(keys: Sequence[dict[str, Any]], prop: str, origin: float, span: float, t: str) -> str:
    """A property through one clip as an ffmpeg expression of `t`, seconds from the clip's start."""
    parts = []
    for a, b, v0, v1, how in stretches(keys, prop):
        a, b = a - origin, b - origin
        if b <= 0 or a >= span:
            continue
        if how == "hold" or v0 == v1:
            body = f"{v0:.6g}"
        else:
            p = f"clip(({t}-({a:.4f}))/{b - a:.4f}\\,0\\,1)"
            curve = {"in": f"pow({p}\\,2)", "out": f"(1-pow(1-{p}\\,2))",
                     "in-out": f"(pow({p}\\,2)*(3-2*{p}))"}.get(how, p)
            body = f"({v0:.6g}+({v1 - v0:.6g})*{curve})"
        parts.append((b, body))
    if not parts:
        return f"{DEFAULTS.get(prop, 0):.6g}"
    return _choose([b for b, _ in parts[:-1]], [body for _, body in parts], t)


def _choose(breaks: Sequence[float], bodies: Sequence[str], t: str) -> str:
    """bodies[i] while `t` is before breaks[i] (the last after them all), as a balanced tree of if(), so its
    depth grows with the log of their number: ffmpeg parses no deeper than 100."""
    if len(bodies) == 1:
        return bodies[0]
    middle = len(bodies) // 2
    return (f"if(lt({t}\\,{breaks[middle - 1]:.4f})\\,{_choose(breaks[:middle - 1], bodies[:middle], t)}\\,"
            f"{_choose(breaks[middle:], bodies[middle:], t)})")


def steps(points: Sequence[tuple[float, float]], t: str, default: float) -> str:
    """Values that hold from each time to the next, as an ffmpeg expression."""
    kept = [p for n, p in enumerate(points) if n == 0 or abs(p[1] - points[n - 1][1]) > 1e-9]
    if not kept:
        return f"{default:.6g}"
    return _choose([at for at, _ in kept[1:]], [f"{value:.6g}" for _, value in kept], t)


# ------------------------------------------------------------------------------------------- framing


def _window(width: int, height: int, size: tuple[int, int]) -> tuple[int, int]:
    """The largest window of the output's shape in the picture, at zoom 1."""
    crop_h = height
    crop_w = min(width, crop_h * size[0] / size[1])
    if crop_w >= width:
        crop_w, crop_h = width, min(height, width * size[1] / size[0])
    return int(crop_w), int(crop_h)


def follows(keys: Sequence[dict[str, Any]], clip: dict[str, Any]) -> list[tuple[float, float, str]]:
    """Who the frame follows through a clip, as (from, to, whom), in the clip's own seconds."""
    out = []
    for a, b, v0, _, _ in stretches(keys, "follow"):
        a, b = max(a - clip["at"], 0.0), min(b - clip["at"], clip["seconds"])
        if b > a:
            out.append((a, b, v0 or "faces"))
    return out or [(0.0, clip["seconds"], "faces")]


def _paths(source: Path, clip: dict[str, Any], wanted: set[str], share: float, hold: float, finder: Any,
           people: Callable[[], dict[str, list[Any]]], notes: list[str]) -> dict[str, tuple[float, list[float], list[float], list[bool]]]:
    """For each way a clip is followed: how often it was looked at, and where the window's middle is at each
    look (x and y, as shares of the picture) and whether no one is there."""
    from . import LOOK_EVERY, _looked, framings

    out: dict[str, tuple[float, list[float], list[float], list[bool]]] = {}
    for who in sorted(w for w in wanted if w not in ("faces", "group")):
        found = people().get(who, {}).get(clip["index"])
        if found:
            out[who] = found
        else:
            notes.append(f"line {clip['line']}: {who} followed by the faces in the picture: "
                         + ("who is who needs the engine's reframing (constructive_media.reframe)"
                            if not people() else f"{who}'s face was not told from the others here"))
    rest = {w for w in wanted if w not in out}
    if not rest:
        return out
    with tempfile.TemporaryDirectory(prefix="shorts-edit-") as work:
        # A line of a word or two is looked at for a second, so there is a frame to find a face in.
        try:
            looked = _looked(source, {"start": clip["a"], "end": max(clip["b"], clip["a"] + 1.0)}, finder, Path(work))
        except ffmpeg.FfmpegError:
            looked = []
        settle = max(1, round(hold / LOOK_EVERY))
        graded = {g["framing"]: g for g in framings(looked, share, settle=settle)} if looked else {}
    for how in rest:
        g = graded.get("group" if how == "group" else "face")
        if not g:
            out[how] = (LOOK_EVERY, [0.5], [0.5], [False])
            continue
        ys = []
        for (_, faces, _), middle in zip(looked, g["middles"]):
            near = min(faces, key=lambda f: abs(f.x + f.w / 2 - middle), default=None)
            if near:
                ys.append(near.y + near.h / 2)
        steady = statistics.median(ys) if ys else 0.5
        out[how] = (LOOK_EVERY, g["middles"], [steady] * len(g["middles"]), g["fitted"])
    return out


#: Looks a second when telling who is who: mouths are seen to move.
WHO_RATE = 4.0
#: A followed face moves the window when it is this share of the window's width from where the window is.
DEAD_ZONE = 0.12


def people(source: Path, made: dict[str, Any], share: float, progress: Callable[[str], None] | None = None,
           finder: Any = None, settings: Settings | None = None
           ) -> dict[str, dict[int, tuple[float, list[float], list[float], list[bool]]]]:
    """Where each character's face is, clip by clip, when the engine can tell whose face is whose: faces are
    followed across every line of the short, and each voice is matched to the face whose mouth moves while
    it speaks (constructive_media.reframe), so someone can be followed while they listen. Empty when the
    engine can't tell."""
    import importlib

    try:
        reframe = importlib.import_module(__name__.rsplit(".", 2)[0] + ".reframe")
    except ImportError:
        return {}
    try:
        shown = ffmpeg.probe(source)
        if progress:
            progress("telling who is who: each voice matched to the face whose mouth moves with it")
        looks, said, where = [], [], []
        for k, clip in enumerate(made["clips"]):
            seen = reframe._look(source, clip["a"], clip["seconds"], WHO_RATE, int(shown.width), int(shown.height),
                                 finder, None, settings)
            offset = len(looks) / WHO_RATE
            where.append((k, len(looks), len(seen)))
            looks += seen
            said.append({"start": offset, "end": offset + clip["seconds"], "speaker": clip["who"]})
        reframe._tracks(looks)
        reframe._mouths(looks)
        voices = reframe._voices(looks, said, WHO_RATE)
    except Exception:
        return {}
    out: dict[str, dict[int, Any]] = {}
    for who, tracks in voices.items():
        mine = set(tracks or ())
        for k, first, count in where:
            xs, ys, last, held = [], [], None, None
            for look in looks[first:first + count]:
                # As reframe follows a speaker: of the faces matched to the voice, the biggest in view.
                face = max((s for s in look if s.track in mine), key=lambda s: s.w * s.h, default=None)
                last = face or last
                if last is not None and (held is None or abs(last.cx - held) > DEAD_ZONE * share):
                    held = last.cx          # the window stays put while they stay near its middle
                xs.append(min(max(held, share / 2), 1 - share / 2) if held is not None else math.nan)
                ys.append(last.y + last.h / 2 if last else math.nan)
            seen_at = [n for n, x in enumerate(xs) if not math.isnan(x)]
            if not seen_at:
                continue
            first_x, first_y = xs[seen_at[0]], ys[seen_at[0]]
            xs = [first_x if math.isnan(x) else x for x in xs]
            ys = [first_y if math.isnan(y) else y for y in ys]
            out.setdefault(who, {})[k] = (1.0 / WHO_RATE, xs, ys, [False] * len(xs))
    return out


# -------------------------------------------------------------------------------------------- making


#: The largest side a short is made at.
LARGEST = 4096


def words_file(recording: str | Path) -> Path:
    """Where a recording's words are kept, beside it: talk.mp4's in talk.words.json."""
    held = Path(recording).expanduser()
    return held.with_name(held.stem + ".words.json")


def _heard(source: Path, words: Any, transcribe: bool, transcriber: Any, settings: Settings | None,
           progress: Callable[[str], None] | None, notes: list[str]) -> list[dict[str, Any]] | None:
    """The recording's words, with when each was said: given, read from a words file, or heard once and kept."""
    from .. import captions as said

    if words is False:
        return None
    if isinstance(words, (list, tuple)):
        return list(words)
    if words is not None:
        try:
            return said.load_words(words)
        except said.CaptionError as error:
            raise EditError(str(error)) from None
    kept = words_file(source)
    if kept.is_file():
        try:
            return said.load_words(kept)
        except said.CaptionError as error:
            notes.append(f"captions timed by letters: {error}")
            return None
    if not transcribe:
        return None
    if progress:
        progress(f"hearing {source.name} once for its words (kept as {kept.name})")
    try:
        heard = said.words_of(source, settings=settings, transcriber=transcriber)
    except Exception as error:   # noqa: BLE001 - no transcription here means letters, as before
        notes.append(f"captions timed by letters: the words could not be heard ({error})")
        return None
    try:
        said.save_words(heard, kept)
    except OSError as error:
        notes.append(f"the words were not kept beside the recording ({error.strerror or error})")
    return heard


def render(script: str | Path, target: str | Path, *, video: str | Path | None = None, finder: Any = None,
           font: str | Path | None = None, captions: bool = True, settings: Settings | None = None,
           progress: Callable[[str], None] | None = None, words: Any = None, transcribe: bool = False,
           transcriber: Any = None) -> dict[str, Any]:
    """Make the short a script describes into `target`, and say what was made. `font` and `captions=False`
    win over the script's `[captions]`.

    `words` are the recording's words, to time captions and keys at words by: a list (`captions.words_of`), a
    words file, or False for none. By default they are read from the words file beside the recording
    (`words_file`), when there is one; with `transcribe`, the recording is heard once to make it (with
    `transcriber`, or the configured one). Without them, a line's time is spread over its letters."""
    from . import _finder

    notes: list[str] = []
    def hear(recording: Path) -> list[dict[str, Any]] | None:
        if words is False or not recording.is_file():
            return None
        return _heard(recording, words, transcribe, transcriber, settings, progress, notes)

    # One reading of the script: the words are those of the recording it names.
    made = plan(script, video=video, words=hear, font=font)
    if not captions:
        made["captions"] = {"style": "off"}
    if font is not None:
        made["captions"]["font"] = str(font)
    if made["size"] and max(made["size"]) > LARGEST:
        raise EditError(f"[output size:{made['size'][0]}x{made['size'][1]}]: at most {LARGEST} pixels a side")
    source, target = Path(made["video"]), Path(target).expanduser()
    if not source.is_file():
        raise EditError(f"{source}: no such video (the script's `[source]`, from {Path(made['script']).parent})")
    if target.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        raise EditError(f"{target.name}: the name says what kind of file is written: .mp4, .mov or .m4v")
    shown = ffmpeg.probe(source)
    if shown is None or shown.medium != "video" or not shown.width:
        raise EditError(f"{source} holds no picture")
    from . import _shown_size

    width, height = (side // 2 * 2 for side in _shown_size(source, shown))
    aspect = made["aspect"]
    size = made["size"] or (SIZES.get(aspect) or (width, height))
    if aspect == "original" and not made["size"]:
        size = (width, height)
    fps = Fraction(shown.fps or 30).limit_denominator(1001)
    window = _window(width, height, size)
    share = window[0] / width
    keys, clips = made["keys"], made["clips"]
    whom = {w for clip in clips for _, _, w in follows(keys, clip)}
    needs_faces = any(w not in ("centre", "wide", "fit") for w in whom)
    finder = finder if finder is not None or not needs_faces else _finder(settings)
    graph, inputs = [], []
    known: dict[str, Any] = {}

    def who_is_who() -> dict[str, Any]:
        if "people" not in known:
            known["people"] = people(source, made, share, progress, finder, settings)
        return known["people"]

    for k, clip in enumerate(clips):
        clip["index"] = k
        if progress:
            progress(f"line {clip['line']} ({clip['who']}): {clip['a']:.2f}-{clip['b']:.2f} s")
        sound = clip["sound"]
        first = max(min(clip["a"], sound["from"]), 0.0)
        last = max(clip["b"], sound["from"] + sound["seconds"])
        inputs += ["-ss", f"{first:.3f}", "-t", f"{last - first:.3f}", "-i", source]
        spans = follows(keys, clip)
        wanted = {w for _, _, w in spans if w not in ("centre", "wide", "fit")}
        paths = _paths(source, clip, wanted, share, clip["hold"], finder, who_is_who, notes) if wanted else {}
        graph.append(_picture(k, clip, keys, spans, paths, clip["a"] - first, (width, height), window, size, fps))
        if shown.has_audio:
            graph.append(_sound(k, sound, sound["from"] - first))
    joined = _joins(clips, graph)
    span = made["seconds"]
    with tempfile.TemporaryDirectory(prefix="shorts-edit-") as work:
        overlay = None
        if made["captions"].get("style", "pop") != "off" or made["names"] or made["overlays"]:
            overlay = _caption_track(made, size, Path(work), font)
            inputs += ["-f", "concat", "-safe", "0", "-i", overlay]
            graph.append(f"[{len(clips)}:v]format=rgba[cap];[{joined}][cap]overlay=0:0:shortest=1[out]")
        else:
            graph.append(f"[{joined}]null[out]")
        audio = []
        if shown.has_audio:
            mixed = "".join(f"[a{k}]" for k in range(len(clips)))
            graph.append(f"{mixed}amix=inputs={len(clips)}:normalize=0:duration=longest,"
                         f"loudnorm=I={made['loud']:g}:TP=-1.0:LRA=11,apad[aout]")
            audio = ["-map", "[aout]", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
        target.parent.mkdir(parents=True, exist_ok=True)
        # The graph goes in a file: a long one (a person followed look by look) is past a command line's limit.
        script = Path(work) / "graph.txt"
        script.write_text(";".join(graph), encoding="utf-8")
        # Made beside the target and moved into place when whole: a failed render leaves the last one be.
        part = target.with_name(f".{target.stem}.part{target.suffix}")
        try:
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs,
                       *_graph_file(script), "-map", "[out]", *audio,
                       "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                       "-t", f"{span:.3f}", "-movflags", "+faststart", part)
            written = ffmpeg.probe(part)
            if written is None or written.medium != "video":
                raise EditError(f"{target} was not written as a video")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
    return {"script": made["script"], "video": str(source), "output": str(target), "size": list(size),
            "seconds": span, "lines": len(clips), "captions": made["captions"].get("style", "pop"),
            "timed_by": made["timed_by"], "names": len(made["names"]), "overlays": len(made["overlays"]),
            "looks": made["looks"],
            "joins": [c["join"] for c in clips[1:]], "keys": len(keys), "notes": notes}


def _picture(k: int, clip: dict[str, Any], keys: Sequence[dict[str, Any]], spans: Sequence[tuple[float, float, str]],
             paths: dict[str, Any], skip: float, picture: tuple[int, int], window: tuple[int, int],
             size: tuple[int, int], fps: Fraction) -> str:
    """One clip's picture: trimmed, its window moved over it frame by frame, the whole picture where it is
    fitted, at the output's size."""
    width, height = picture
    t = f"(in*{fps.denominator}/{fps.numerator})"
    zoom = expression(keys, "zoom", clip["at"], clip["seconds"], t)
    x = expression(keys, "x", clip["at"], clip["seconds"], t)
    y = expression(keys, "y", clip["at"], clip["seconds"], t)
    middles, heights, following, fitted = [], [], [], []
    for a, b, who in spans:
        if who in ("wide", "fit"):
            fitted.append((a, b))
            middles.append((a, 0.5))
            heights.append((a, 0.5))
            following.append((a, 0.0))
            continue
        if who == "centre":
            middles.append((a, 0.5))
            heights.append((a, 0.5))
            following.append((a, 0.0))
            continue
        every, xs, ys, gone = paths[who]
        following.append((a, 1.0))
        for n, (mx, my, empty) in enumerate(zip(xs, ys, gone)):
            at = n * every
            if at + every <= a or at >= b:
                continue
            middles.append((max(at, a), mx))
            heights.append((max(at, a), my))
            if empty:
                fitted.append((max(at, a), min(at + every, b)))
    mx, my, f = steps(middles, t, 0.5), steps(heights, t, 0.5), steps(following, t, 0.0)
    cw, ch = window
    wr, hr = f"({cw}/({zoom}))", f"({ch}/({zoom}))"
    cx = (f"clip(({mx})*{width}+({x})*(({f})*{wr}/2+(1-({f}))*({width}-{wr})/2)\\,{wr}/2\\,{width}-{wr}/2)")
    cy = (f"clip(({f})*(({my})*{height}+{HEADROOM}*{hr})+(1-({f}))*{height}/2"
          f"+({y})*(({f})*{hr}/2+(1-({f}))*({height}-{hr})/2)"
          f"\\,{hr}/2\\,{height}-{hr}/2)")
    left, right = f"{cx}-{wr}/2", f"{cx}+{wr}/2"
    top, bottom = f"{cy}-{hr}/2", f"{cy}+{hr}/2"
    warp = (f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':x2='{left}':y2='{bottom}':"
            f"x3='{right}':y3='{bottom}':interpolation=linear:eval=frame")
    head = (f"[{k}:v]trim=start={skip:.3f}:duration={clip['seconds']:.3f},setpts=PTS-STARTPTS,"
            f"fps={fps.numerator}/{fps.denominator},scale={width}:{height},format=yuv420p")
    w, h = size
    if not fitted:
        return f"{head},{warp},scale={w}:{h},setsar=1,settb=AVTB[v{k}]"
    when = "+".join(f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in fitted)
    return (f"{head},split=3[p{k}][q{k}][r{k}];[p{k}]{warp},scale={w}:{h},setsar=1[f{k}];"
            f"[q{k}]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=24:2[b{k}];"
            f"[r{k}]scale={w}:{h}:force_original_aspect_ratio=decrease[w{k}];"
            f"[b{k}][w{k}]overlay=(W-w)/2:(H-h)/2,setsar=1[fit{k}];"
            f"[f{k}][fit{k}]overlay=0:0:enable='{when}',setsar=1,settb=AVTB[v{k}]")


def _graph_file(script: Path) -> list[str | Path]:
    """How this ffmpeg reads a filter graph from a file, as its own help says: `-/filter_complex` where it
    names it (version 7 on) or no longer has `-filter_complex_script`; `-filter_complex_script` before."""
    import subprocess

    try:
        said = subprocess.run([ffmpeg.FFMPEG, "-hide_banner", "-h", "long"], capture_output=True, text=True).stdout
    except Exception:
        said = ""
    if "-filter_complex_script" in said and "-/filter_complex" not in said:
        return ["-filter_complex_script", script]
    return ["-/filter_complex", script]


def _sound(k: int, sound: dict[str, Any], skip: float) -> str:
    """One clip's sound: its stretch, faded at each end as its joins say, placed where it is heard."""
    chain = [f"[{k}:a:0]atrim=start={max(skip, 0.0):.3f}:duration={sound['seconds']:.3f}", "asetpts=PTS-STARTPTS",
             "aresample=48000", "aformat=channel_layouts=stereo"]
    if sound["fade_in"] > 0:
        chain.append(f"afade=t=in:st=0:d={sound['fade_in']:.3f}:curve=qsin")
    if sound["fade_out"] > 0:
        chain.append(f"afade=t=out:st={max(sound['seconds'] - sound['fade_out'], 0):.3f}:d={sound['fade_out']:.3f}"
                     ":curve=qsin")
    chain.append(f"adelay=delays={round(sound['at'] * 1000)}:all=1")
    return ",".join(chain) + f"[a{k}]"


def _joins(clips: Sequence[dict[str, Any]], graph: list[str]) -> str:
    """The clips' pictures one after another: a cut where they are cut, xfade where they are joined."""
    last = "v0"
    for k in range(1, len(clips)):
        join = clips[k]["join"]
        name = f"j{k}"
        if join["kind"] == "cut" or clips[k]["overlap"] <= 0:
            graph.append(f"[{last}][v{k}]concat=n=2:v=1:a=0,settb=AVTB[{name}]")
        else:
            transition = XFADE[(join["kind"], join.get("way"))]
            graph.append(f"[{last}][v{k}]xfade=transition={transition}:duration={clips[k]['overlap']:.3f}:"
                         f"offset={clips[k]['at']:.3f}[{name}]")
        last = name
    return last


def caption_pieces(made: dict[str, Any]) -> list[tuple[float, float, str]]:
    """Each line's words in pieces, timed in the short by when their words were said (or by their letters); what
    a trim takes off is gone."""
    most = CAPTION_WORDS.get(made["captions"].get("style", "pop"), 3)
    out = []
    for clip in made["clips"]:
        words = clip["words"]
        if not words:
            continue
        said = clip.get("timed") or timed(words, clip["start"], clip["end"])
        for i in range(0, len(words), most):
            last = min(i + most, len(words)) - 1
            first, until = said[i][0], said[last][1]
            if last + 1 < len(words):
                if said[last + 1][0] - until < PAUSE:      # a short pause is covered; a long one is left empty
                    until = max(until, said[last + 1][0])
            else:
                until = max(until, min(until + HOLD, clip["end"]))
            a = max(clip["at"] + first - clip["a"], clip["at"])
            b = min(clip["at"] + until - clip["a"], clip["at"] + clip["seconds"])
            if b - a > 0.15:
                out.append((round(a, 3), round(b, 3), " ".join(words[i:i + most])))
    return out


def caption_words(made: dict[str, Any]) -> list[Any]:
    """Each line's words a few at a time, one caption a word as it is said (constructive_media.captions), timed
    in the short; what a trim takes off is gone."""
    from .. import captions as drawn

    style = made["captions"]
    kind = style.get("style", "pop")
    out = []
    for clip in made["clips"]:
        said = clip.get("timed") or timed(clip["words"], clip["start"], clip["end"])
        placed = [{"start": clip["at"] + a - clip["a"], "end": clip["at"] + b - clip["a"], "text": w}
                  for w, (a, b) in zip(clip["words"], said)]
        for caption in drawn.captions(placed, style=kind, start=clip["at"], end=clip["at"] + clip["seconds"],
                                      max_words=CAPTION_WORDS.get(kind, 3), max_chars=CAPTION_LETTERS,
                                      uppercase=bool(style.get("upper", kind == "card"))):
            out.append(drawn.Caption(round(caption.start + clip["at"], 3), round(caption.end + clip["at"], 3),
                                     caption.lines, caption.said))
    return out


def _colour(hex_: str | None, default: tuple[int, int, int]) -> tuple[int, int, int]:
    if not hex_:
        return default
    return tuple(int(hex_.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _caption_track(made: dict[str, Any], size: tuple[int, int], work: Path, font: str | Path | None) -> Path:
    """The captions, the shade under them, and the overlays and the name cards over them, as one track of
    pictures."""
    from .. import captions as drawn
    from . import caption_track, overlay_track

    style = made["captions"]
    kind = style.get("style", "pop")
    width, height = size
    named = style.get("font") or (str(font) if font else None)
    try:
        dark = style.get("shade", kind == "chip")
        under = drawn.shading(width, height, drawn.SHADE if dark is True else float(dark)) if dark else None
        accent = style.get("highlight") or drawn.YELLOW
        over = []
        for laid in made["overlays"]:
            try:
                picture = drawn.still(width, height, laid["file"], at=laid.get("at", OVERLAY_AT),
                                      size=float(laid.get("size", OVERLAY_SIZE)), opacity=float(laid.get("opacity", 1)))
            except drawn.CaptionError as error:
                raise EditError(f"{laid['where']}: {error}" if laid.get("where") else str(error)) from None
            over.append((laid["from"], laid["until"], picture))
        for name in made["names"]:
            card = drawn.name_card(width, height, name["title"], name.get("subtitle"),
                                   accent=name.get("accent") or accent, colour=name.get("colour"),
                                   box=name.get("box") or drawn.WHITE,
                                   font=name.get("font") or named, at=name.get("at", "upper"),
                                   upper=name.get("upper", True))
            over.append((name["from"], name["from"] + float(name.get("for", NAME_FOR)), card))
        if kind in ("card", "chip"):
            looks = drawn.look(width, height, style=kind, font=named, size=style.get("size"),
                               colour=style.get("colour"), highlight=accent, box=style.get("box") or drawn.WHITE,
                               at=style.get("at"), shade=0)
            shown = [(c.start, c.end, (lambda c=c: drawn.draw(c, width, height, looks)))
                     for c in caption_words(made)]
            return overlay_track(shown, made["seconds"], size, work, under=under, over=over)
    except drawn.CaptionError as error:
        raise EditError(str(error)) from None
    pieces = caption_pieces(made) if kind != "off" else []
    return caption_track(pieces, made["seconds"], size, work,
                         style.get("font") if style.get("font") and Path(str(style["font"])).is_file() else font,
                         px=style.get("size"), colour=_colour(style.get("colour"), (255, 255, 255)),
                         highlight=_colour(style.get("highlight"), None) if style.get("highlight") else None,
                         at=drawn.place(style["at"]) if "at" in style else None, upper=bool(style.get("upper")),
                         under=under, over=over)


# ------------------------------------------------------------------------------------------- writing


def write(target: str | Path, *, video: str | Path, chosen: dict[str, Any], characters: dict[str, Any],
          aspect: str, size: tuple[int, int], loud: float, captions: bool, framing: str, note: str = "",
          font: str | Path | None = None) -> Path:
    """The script of a short `media shorts` made: its lines, framing, captions and output, to edit and make
    again with `media shorts render`."""
    from ..conv.plugins import name_in_source
    from ..conv.written import _MARKUP, _clock

    target = Path(target)
    # Relative to the script, as the recording was named (a link is kept as a link).
    where = os.path.relpath(os.path.abspath(Path(video).expanduser()), os.path.abspath(target.parent))
    # Following whoever is talking is written as each line following its own speaker, by name.
    speaking = framing == "speaker"
    follow = {"face": "faces", "group": "group", "middle": "centre", "fit": "fit"}.get(framing, "faces")
    said = {line["who"] for line in chosen["lines"]}
    out = [f"# {chosen['title']}: a short cut from {Path(video).name} by `media shorts`."]
    if note:
        out.append(f"# {note}")
    out += [f"# Edit it and make it again: media shorts render {target.name} {target.with_suffix('.mp4').name}",
            "@characters"]
    for who in sorted(said):
        persona = (characters.get(who) or {}).get("persona") or who.lower()
        out.append(f"{who}: {{ persona: {persona} }}")
    shape = aspect if aspect in SIZES or aspect == "original" else "9:16"
    out += ["---", f"[source {name_in_source(where)}]",
            f"[output {shape} size:{size[0]}x{size[1]} loud:{loud:g}]",
            ("[captions pop" + (f' font:"{Path(font).expanduser().resolve()}"' if font else "") + "]") if captions
            else "[captions off]", f"[frame follow:{follow}]"]
    reached = -math.inf
    for line in sorted(chosen["lines"], key=lambda l: l["start"]):
        words = re.sub(r"\s+", " ", line["text"].translate(_MARKUP)).strip()
        if line["end"] <= reached:
            out.append(f"# {line['who']}, said over the line before ({_clock(line['start'])}-{_clock(line['end'])}): {words}")
            continue
        trim = f", in:{_clock(reached)}" if line["start"] < reached else ""
        who = f", follow:{line['who']}" if speaking else ""
        out.append(f"{line['who']}[start:{_clock(line['start'])}, end:{_clock(line['end'])}{trim}{who}]: {words}")
        reached = max(reached, line["end"])
    text = "\n".join(out) + "\n"
    # A script edited by hand is not written over: it is kept beside the new one.
    if target.is_file() and target.read_text(encoding="utf-8") != text:
        target.replace(target.with_name(target.stem + ".before.conv"))
    target.write_text(text, encoding="utf-8")
    return target


# ------------------------------------------------------------------------------------------- a small copy

#: How wide the small copy of a short is, to send to a phone.
PREVIEW_WIDTH = 540


def preview_of(video: str | Path) -> Path:
    """Where a short's small copy goes: X.small.mp4 beside X.mp4."""
    video = Path(video).expanduser()
    return video.with_name(f"{video.stem}.small.mp4")


def preview(video: str | Path, *, width: int = PREVIEW_WIDTH) -> Path:
    """A small copy of a short beside it, `width` wide (`preview_of`): quick to send and to look at."""
    video = Path(video).expanduser()
    target = preview_of(video)
    part = target.with_name(f".{target.stem}.part.mp4")
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", video,
                   "-vf", f"scale={width}:-2", "-c:v", "libx264", "-preset", "fast", "-crf", "26",
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", part)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target
