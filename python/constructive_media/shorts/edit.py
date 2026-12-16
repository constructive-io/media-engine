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
  them cuts the pause out. `[source FILE]` again mid-script cuts the lines after it from another recording, in
  the same short: one pass, the captions across it all, each recording's sound evened with the others (`_even`).
  `source:FILE` on a line cuts that one line from another recording, heard as itself.
- **Framing.** `zoom`, `x` and `y` are keys on one timeline across the short (a value holds until the
  next key), each reached from the last with its ease. A key at a word is timed by when the word was said
  (see Words), or else by spreading the line's time over its letters. The frame is a window of the output's shape moved over the picture each frame (a
  `perspective` warp evaluated per frame, so moves are smooth to the sub-pixel). `follow` says where the
  window's middle is: `faces`, `group`, `centre`, `wide` and `fit` (the whole picture over a blur of
  itself), or a character: their face, when the engine can tell whose face is whose
  (`constructive_media.reframe`); otherwise the faces. `faces` and a character are framed shot by shot
  (`shots`): cut where the recording cuts, each shot held on a face, zoomed in when it is small, or shown
  whole when there is none. `x` and `y` move the window from there: by half its own size per unit when it
  follows someone, across the room it has when it doesn't. Where the whole picture is shown, `fit:` (`[frame
  fit:top]`, or on a line) places it (`fit`): `middle`, `top`, `bottom`, or `content`, cut down to what is on it
  and made as big as fits (`content-top`, `content-bottom`: then set high or low).
- **Joins.** Cuts, and xfade's transitions for the rest: dissolve (`fade`), fade (`fadegrays`), dip
  (`fadeblack`, `fadewhite`), whip (`smoothleft`, `smoothright`), slide, wipe, zoom (`zoomin`), circle,
  radial, blur (`hblur`) and pixelize. A transition overlaps the two lines' pictures by its length.
- **Sound.** Laid out on its own: each line's sound runs to the middle of its join, moved by `lead:`
  (the next line is heard first, a J-cut) or `trail:` (this one runs on, an L-cut), with a crossfade the
  length of the join (or a few hundredths of a second at a cut). Then made as loud as `[output loud:]`.
  `[sound FILE]` hears the lines after it through another file laid on the recording's timeline (cleaned voices, a
  stem), with `under:DB` the recording's own sound that far below it; `[sound best]` (or a new `[source]`) is the
  recording's own again.
- **Captions.** Each line's words, drawn by Pillow, in the script's words (so a word mended in the script is
  mended on screen), as they are written: `{CVSS|C V S S}` is shown "CVSS", timed by the words said
  (`shown_words`, `captioned`); what is shown and not said (`1.5{M|}`) is told (`unsaid`). `pop` and `lines`: pieces of three and of eight words, the longest word of each in
  `highlight:`. `card` and `chip` (constructive_media.captions): up to three words at a time, the word being
  said in `accent:`, with `box:`, `upper`, `at:` and `shade:`. Then `size:`, `colour:` and `font:` for all.
  With no `at:` written, captions over the whole picture go in the larger band it leaves (`fit.band`). A line's
  `caption:` is its own style (`off` for none), the script's options kept.
- **Name cards.** `[name TITLE | SUBTITLE]` shows a name card from where it is written (`<name …>` in a line:
  from that word) for `for:` seconds (3), at `at:` (`upper`), in `accent:` (the captions' accent).
- **Overlays.** `[overlay logo.png at:top-right size:0.12]` lays a picture (a PNG keeps its clear parts clear)
  over the short from where it is written (`<overlay …>` in a line: from that word), for `for:` seconds or to
  the end; `[overlay off]` ends those showing. Drawn by Pillow over the captions, under the name cards.
- **Grades.** `[grade log saturation:1.1]` sets the colour of the lines after it: `log` the engine's own curve
  for footage shot flat in a log profile (`LOG`), `lut:FILE.cube` a LUT (ffmpeg's `lut3d`), then `contrast:`,
  `brightness:` and `saturation:` (`eq`) and `warmth:` (`colorbalance`), on each line's picture at the output's
  size. A later `[grade]` changes what it names; `[grade off]` ends it. `camera:LABEL` makes it one camera's of a
  take, over the rest; a line's `grade:` (`off`, `log`, a LUT) is its own.
- **Looks.** `[look ../looks/show.look]` reads a file of `[captions]`, `[names]`, `[overlay]` and `[grade]` marks as if
  they were written there (`looks`), so the marks after it win. `[names …]` is how the name cards after it
  look. A file a mark names is found from the folder of the file it is written in.
- **Words.** A line's words are timed by when each was said when the recording's words are known: a words
  file (`captions.save_words`), by default RECORDING.words.json beside it, or heard once with `transcribe=True`
  and kept there. The words heard are matched to the script's; those that don't match are spread over the
  time between their neighbours. With no words, each line's time is spread over its letters.
"""

from __future__ import annotations

import bisect
import math
import os
import re
import statistics
from collections.abc import Callable, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings
from .. import scratch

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
         font: str | Path | None = None, shoot: Any = None,
         fillers: Callable[[Path, float, float], Sequence[dict[str, Any]]] | Sequence[dict[str, Any]] | None = None,
         progress: Callable[[str], None] | None = None, text: str | None = None) -> dict[str, Any]:
    """What a script asks for: the recording, the lines (clips) in order, how each joins the last, the keys
    on the short's timeline, the captions, the name cards and what is made. Times are worked out; nothing is
    made. `words` are the recording's words, with when each was said (`captions.words_of`): a line's words are
    timed by them, else by its letters. `words` may be a function of the recording that gives them, so they are
    the words of the recording this script names, read with it.

    A script cut from a take (`[source take:NAME]`, see `shoot`) has each line's camera and the recording it is
    heard through chosen here, and is timed by the words of that recording, unless `words` are given (in take
    time). `shoot` is the take (`shoot.Shoot`), or a function of its name that gives it; by default it is read from
    the engine's database.

    `fillers(file, start, end)` gives what to take out of the lines heard through `file`, `start` to `end` in its own
    seconds (`fillers.pipeline.holes`): each line is then cut into the pieces left (`shorts.fillers`), and what was
    taken out is told in `fillers`. Given what a render took out (its `fillers`), the short is laid out as it was
    made. The script is not changed.

    `text` is the script as it was read already: it is planned in place of what the file says now, and the path
    then only says where the recordings and looks it names are looked for."""
    from ..conv import ConvError, parse

    path = Path(script).expanduser()
    try:
        scene = parse(path.read_text(encoding="utf-8") if text is None else text, source=str(path))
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
    take, camera, heard_as = None, None, "best"            # a take's name, and what its lines are seen and heard through
    dubbed: dict[str, Any] | None = None                   # a file of sound the lines are heard through, not a take
    graded: dict[str, Any] = {}                             # the grade from here, and each camera's own
    by_camera: dict[str, dict[str, Any]] = {}
    clips: list[dict[str, Any]] = []
    frames: list[tuple[int, dict[str, Any]]] = []          # each [frame], with the clip it comes before
    names: list[tuple[int, dict[str, Any]]] = []           # each [name], with the clip it comes before
    named: dict[str, Any] = {}                              # how name cards look, from [names]
    overlays: list[tuple[int, int, dict[str, Any]]] = []    # each [overlay], with the clip it comes before
    written = 0                                             # overlays so far, in the order written
    join: dict[str, Any] | None = None
    hold = 1.0
    fitting = "middle"                                      # where the whole picture sits, from [frame fit:]
    for item in items:
        if item["type"] == "mark":
            kind, data = item["kind"], item["data"]
            if kind == "source":
                source, take = data.get("file"), data.get("take")
                dubbed, heard_as = None, "best"             # a new recording is heard as itself until said
            elif kind == "camera":
                camera = data["camera"]
            elif kind == "sound":
                heard_as = data["sound"]
                if take is None:
                    dubbed = None if data["sound"] == "best" else _dub(data, path, item["line"])
                elif _filed(data, path):
                    # A file of sound on the take's timeline; what plays under it is each line as `best` hears it.
                    dubbed, heard_as = _dub(data, path, item["line"]), "best"
                else:
                    dubbed = None
            elif kind == "grade":
                mine = {k: v for k, v in data.items() if k != "camera"}
                if "camera" in data:
                    before = by_camera.get(data["camera"], {})
                    by_camera = {**by_camera, data["camera"]: mine if mine.get("off") else
                                 {**{k: v for k, v in before.items() if k != "off"}, **mine}}
                else:
                    graded = {} if mine.get("off") else {**graded, **mine}
            elif kind == "output":
                output.update(data)
            elif kind == "captions":
                captions = {**captions, **data}
            elif kind == "frame":
                frames.append((len(clips), data))
                hold = float(data.get("hold", hold))
                fitting = data.get("fit", fitting)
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
        # A line's own `source:` is one line from another recording; the lines after it are the mark's again.
        own = o.get("source")
        clips.append({"line": item["line"], "who": item["speaker"], "source": own if own is not None else source,
                      "take": None if own is not None else take,
                      "start": float(o["start"]),
                      "end": float(o["end"]), "a": float(o.get("in", o["start"])),
                      "b": float(o.get("out", o["end"])), "words": said, "shown": shown_words(item["segments"]),
                      "keys": item.get("keys", []),
                      "inline": _inline_frames(item),
                      "overlays": [(word, written + k, data)
                                   for k, (word, data) in enumerate(_inline_frames(item, "overlay"))],
                      "names": [(word, {**named, **data}) for word, data in _inline_frames(item, "name")],
                      "join": join or {"kind": "cut", "written": False},
                      "settle": _settle_of(o.get("settle"), join),
                      "hold": float(o.get("hold", hold)), "fit": o.get("fit", fitting), "caption": o.get("caption"),
                      "camera": o.get("camera", camera), "heard_as": o.get("sound", heard_as),
                      "dubbed": None if own is not None else dubbed,
                      "graded": (graded, by_camera, _line_grade(o.get("grade"), path, item["line"]))})
        if "sound" in o:
            clips[-1]["dubbed"] = None                      # a line's own `sound:` wins over a file of sound in force
        join = None
        written += len(clips[-1]["overlays"])
    if not clips:
        raise EditError(f"{path.name}: no line to cut; a short is lines placed in a recording (`start:`, `end:`)")
    notes: list[str] = []
    takes = {clip["take"] for clip in clips if clip["take"] is not None}
    named = list(dict.fromkeys(clip["source"] for clip in clips if clip["take"] is None and clip["source"] is not None))
    take = next(iter(takes), None)
    if takes and (len(takes) > 1 or named or any(clip["take"] is None for clip in clips)):
        raise EditError(f"{path.name}: a short is cut from one take, or from recordings, not both: "
                        + ", ".join([*(f"take {t}" for t in sorted(takes)), *named] or ["a line before any [source]"]))
    if take is not None:
        if video is not None:
            raise EditError(f"{path.name}: it is cut from take {take}, so it takes no other recording; "
                            "name the cameras with `[camera LABEL]`")
        recording = None
    elif video is not None:
        if len(named) > 1:
            raise EditError(f"{path.name}: it is cut from {len(named)} recordings ({', '.join(named)}); "
                            "a video given in place of its `[source]` would stand for all of them")
        recording = Path(video).expanduser()
    elif source is None or any(clip["source"] is None for clip in clips):
        raise EditError(f"{path.name}: say which recording with `[source FILE]`, or give the video")
    # Each line's recording: absolute, but not through links, since the words kept beside it are looked for where it
    # is named. Several `[source]` marks cut one short from several recordings.
    where: dict[str | None, Path] = {}
    for clip in clips:
        if take is not None:
            clip["recording"] = None
            continue
        if clip["source"] not in where:
            # A video given in place of the `[source]` is named from where the command runs; a `[source]`, from the
            # script's folder.
            held = Path(video if video is not None else clip["source"]).expanduser()
            where[clip["source"]] = held if held.is_absolute() else Path(
                os.path.abspath(held if video is not None else path.parent / held))
        clip["recording"] = where[clip["source"]]
    if take is None:
        recording = clips[0]["recording"]
    aspect = output.get("aspect") or next((d["aspect"] for _, d in frames if "aspect" in d), None)
    if aspect is None and "width" in output:
        aspect = next((a for a, s in SIZES.items() if s[0] * output["height"] == s[1] * output["width"]), "custom")
    aspect = aspect or "9:16"
    if take is not None:
        shot = _shoot(take, shoot)
        if callable(words):
            words = None                    # the words of each line's recording, from the take
        _heard_through(shot, clips, scene["characters"], words, notes)
        words = words or None
    else:
        shot = None
        heard: dict[Path, Any] = {}
        for clip in clips:
            # The words of the recording each line is from, read once for each.
            if clip["recording"] not in heard:
                heard[clip["recording"]] = words(clip["recording"]) if callable(words) else words
            clip["timed"] = timed(clip["words"], clip["start"], clip["end"], heard[clip["recording"]])
        words = next((w for w in heard.values() if w), None)
    for clip in clips:
        clip["said_b"] = clip["b"]
    _bridge(clips)
    if shot is not None:
        _seen_through(shot, clips, notes)
    taken: list[dict[str, Any]] = []
    if fillers is not None and (callable(fillers) or len(fillers)):
        from . import fillers as unfilled

        clips, moved, taken = unfilled.take_out(clips, fillers, aspect=aspect, say=progress)
        if not clips:
            raise EditError(f"{path.name}: nothing is left once the fillers are taken out")
        frames = [(moved(index), data) for index, data in frames]
        names = [(moved(index), data) for index, data in names]
        overlays = [(moved(index), order, data) for index, order, data in overlays]
        if taken:
            notes.append(f"fillers: {len(taken)} taken out, {sum(h['end'] - h['start'] for h in taken):.1f} s, "
                         f"in {len({h['line'] for h in taken})} lines")
    _place(clips, take=shot is not None)
    keys = _keys(clips, frames)
    end = clips[-1]["at"] + clips[-1]["seconds"]
    shown = [{**data, "from": clips[index]["at"] if index < len(clips) else end} for index, data in names]
    shown += [{**data, "from": round(word_time(clip, word), 4)} for clip in clips for word, data in clip["names"]]
    laid = _overlaid(clips, overlays, end)
    if font is not None:
        captions["font"] = str(font)                        # in place of the script's or its look's
    timed_by = "words" if words or any(clip.get("words_from") for clip in clips) else "letters"
    videos = list(dict.fromkeys(str(clip["recording"]) for clip in clips if clip.get("recording") is not None))
    faces = {name: c["face"] for name, c in scene["characters"].items() if isinstance(c.get("face"), dict)}
    cast = {name: {k: c[k] for k in ("persona", "mic") if isinstance(c.get(k), str)}
            for name, c in scene["characters"].items()}
    return {"script": str(path), "video": str(recording) if recording is not None else None, "videos": videos,
            "take": take,
            "shoot": shot, "notes": notes, "characters": list(scene["characters"]), "faces": faces, "cast": cast,
            "aspect": aspect, "size": (output["width"], output["height"]) if "width" in output else None,
            "loud": float(output.get("loud", -14.0)), "captions": captions, "clips": clips, "keys": keys,
            "names": sorted(shown, key=lambda n: n["from"]), "overlays": laid, "looks": looked,
            "timed_by": timed_by, "seconds": round(clips[-1]["at"] + clips[-1]["seconds"], 3), "fillers": taken}


def _dub(data: dict[str, Any], script: Path, line: int) -> dict[str, Any]:
    """`[sound FILE under:DB at:T]`: the file of sound, found from the script's folder; how far under it the
    recording's own sound plays (None for not at all); and where the file starts on the recording's timeline (the
    take's, in a take), `at`, 0 unless said."""
    from .looks import _beside

    heard = _beside(script, data["sound"])
    if not heard.is_file():
        raise EditError(f"{script.name}, line {line}: [sound {data['sound']}]: no such file of sound (looked for {heard})")
    return {"file": heard, "under": data.get("under"), "at": float(data.get("at", 0.0)),
            "where": f"{script.name}, line {line}"}


def _filed(data: dict[str, Any], script: Path) -> bool:
    """Whether a take's `[sound …]` names a file of sound rather than one of the take's recordings: one with `under:`
    or `at:` (the parser holds those to a sound file's ending or a path), or one named so that is beside the script."""
    from ..conv.edit import SOUND_FILE, SOUNDS
    from .looks import _beside

    if data["sound"] in SOUNDS:
        return False
    if "under" in data or "at" in data:
        return True
    return bool(SOUND_FILE.search(data["sound"])) and _beside(script, data["sound"]).is_file()


def _settle_of(line: Any, join: dict[str, Any] | None) -> str | float | None:
    """How long a line's picture holds its first settled frame: its own `settle:` (`auto`, `no` or seconds), else
    the join's before it; None for not at all."""
    said = line if line is not None else (join or {}).get("settle")
    return None if said in (None, "no") else said


def _line_grade(said: str | None, script: Path, line: int) -> str | None:
    """A line's `grade:`: `off`, `log`, or a LUT file found from the script's folder."""
    if said is None or said in ("off", "log"):
        return said
    from .looks import _beside

    lut = _beside(script, said)
    if not lut.is_file():
        raise EditError(f"{script.name}, line {line}: grade:{said}: no such LUT file (looked for {lut})")
    return str(lut)


def grade_of(clip: dict[str, Any], camera: Any = None, shot: Any = None) -> dict[str, Any]:
    """The grade a line's picture is made with: the grade written before it, its camera's own over that (`camera` a
    recording of the take, `shot` the take, to read the labels the grades name), and its own `grade:` over both."""
    general, cameras, own = clip.get("graded", ({}, {}, None))
    out = dict(general)
    for label, theirs in cameras.items():
        try:
            if camera is None or shot is None or shot.find(label) is not camera:
                continue
        except Exception:   # noqa: BLE001 - a label the take lacks is said by the render's notes, not here
            continue
        out = {} if theirs.get("off") else {**out, **theirs}
    if own == "off":
        return {}
    if own == "log":
        return {**out, "log": True}
    if own is not None:
        return {**out, "lut": own}
    return out


#: The built-in log curve: the black and white of footage shot flat taken in to where a log profile puts them, an
#: S-curve for contrast, and its colour brought back. The engine's own numbers, the same for every camera.
LOG = ("colorlevels=rimin=0.05:gimin=0.05:bimin=0.05:rimax=0.9:gimax=0.9:bimax=0.9,"
       "curves=all='0/0 0.25/0.2 0.5/0.52 0.75/0.82 1/1',eq=saturation=1.4")
#: How far `warmth:1` moves the reds up and the blues down, in colorbalance's units.
WARMTH = 0.25


def grading(grade: dict[str, Any]) -> str:
    """A grade as ffmpeg filters: the log curve, then the LUT, then contrast, brightness and saturation, then
    warmth. Empty for none."""
    out = []
    if grade.get("log"):
        out.append(LOG)
    if grade.get("lut"):
        # A path as a filter takes it: its backslashes, colons and quotes escaped.
        escaped = str(grade["lut"]).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        out.append(f"lut3d=file='{escaped}'")
    knobs = {k: grade[k] for k in ("contrast", "brightness", "saturation") if k in grade}
    if knobs:
        out.append("eq=" + ":".join(f"{k}={v:g}" for k, v in knobs.items()))
    if grade.get("warmth"):
        w = round(float(grade["warmth"]) * WARMTH, 3)
        out.append(f"colorbalance=rs={w:g}:rm={w:g}:rh={w:g}:bs={-w:g}:bm={-w:g}:bh={-w:g}")
    return ",".join(out)


def _shoot(take: str, shoot: Any) -> Any:
    """The take a script is cut from: given, made by a function of its name, or read from the engine's database."""
    from .shoot import Shoot, ShootError

    try:
        if isinstance(shoot, Shoot):
            if shoot.name != take:
                raise EditError(f"the script is cut from take {take}, not {shoot.name}")
            return shoot
        return shoot(take) if callable(shoot) else Shoot.load(take)
    except ShootError as error:
        raise EditError(str(error)) from None


def _heard_through(shot: Any, clips: list[dict[str, Any]], characters: dict[str, Any],
                   given: Sequence[dict[str, Any]] | bool | None, notes: list[str]) -> None:
    """Each line of a take given the recording it is heard through (`shoot.sound`), and its words timed by the
    words heard there, or by `given` (in take time); by their letters when `given` is False."""
    from . import shoot as shooting

    for clip in clips:
        try:
            pictured, _, _ = shooting.camera(shot, clip["camera"], clip["a"], clip["b"], clip["line"])
            heard, why, told = shooting.sound(shot, clip["heard_as"], clip["a"], clip["b"], clip["line"],
                                              clip["who"], characters, pictured)
        except shooting.ShootError as error:
            raise EditError(f"{error}") from None
        notes += told
        clip["heard"] = {"recording": heard, "why": why, "mix": clip["heard_as"] == "mix"}
        said = None if given is False else given if given else shooting.words(shot, heard, clip["start"], clip["end"])
        clip["words_from"] = bool(said)
        clip["timed"] = timed(clip["words"], clip["start"], clip["end"], said)


def _seen_through(shot: Any, clips: list[dict[str, Any]], notes: list[str]) -> None:
    """Each line of a take given the camera it is seen through (`shoot.camera`). A pause played through after a
    line that its camera did not see is cut instead."""
    from . import shoot as shooting

    for clip in clips:
        try:
            # The camera for the line itself; the pause played through after it is cut where that camera stopped.
            recording, why, told = shooting.camera(shot, clip["camera"], clip["a"], clip["said_b"], clip["line"])
        except shooting.ShootError as error:
            raise EditError(f"{error}") from None
        if not recording.covers(clip["a"], clip["b"]):
            clip["b"] = clip["said_b"]
        if told:
            notes.append(told)
        clip["seen"] = {"recording": recording, "why": why}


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
    between them, is played, so a conversation is not chopped. Lines from two recordings are never bridged."""
    clips[0]["join"].pop("written", None)
    for before, after in zip(clips, clips[1:]):
        unwritten = after["join"].pop("written", True) is False
        same = before.get("recording") == after.get("recording")
        if unwritten and same and before["b"] == before["end"] and after["a"] == after["start"] \
                and 0 <= after["a"] - before["b"] <= BRIDGE:
            before["b"] = after["a"]


def _place(clips: list[dict[str, Any]], *, take: bool = False) -> None:
    """Where each clip's picture starts in the short (a transition overlaps two), and its sound's stretch.

    A single recording has nothing before its own zero, so a lead that reaches there starts later. In a `take` a
    line's time is take time, and what rolled before the primary did is before zero there: the stretch is kept as it
    is, and where its recording starts is seen to when the sound is read (`_from`)."""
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
        fades.append(clip["overlap"] or (OVERLAP_FADE if moved else float(join.get("crossfade") or CUT_FADE)))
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
        if source < 0 and not take:         # a lead asks for sound before the recording starts: start later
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


def shown_words(segments: Sequence[dict[str, Any]]) -> list[tuple[str, tuple[int, int] | None, str]]:
    """A line's words as they are shown on the screen (a text piece's `shown`, `{CVSS|C V S S}` written in the
    script), each with the said words it stands for, (first, last + 1) in the line's said words, or None for a word
    shown and not said; and what of it is shown and not said (`1.5{M|}` shows "1.5M" for "1.5": "M"). A said word
    that is not shown (`{|um}`) has no caption."""
    from difflib import SequenceMatcher

    out: list[tuple[str, tuple[int, int] | None, str]] = []
    at = 0
    for segment in segments:
        if segment["type"] != "text":
            continue
        said = segment["text"].split()
        shown = (segment.get("shown") or segment["text"]).split()
        matched = SequenceMatcher(None, [_bare(w) for w in said], [_bare(w) for w in shown], autojunk=False)
        for tag, a0, a1, b0, b1 in matched.get_opcodes():
            if tag == "equal":
                out += [(shown[b0 + k], (at + a0 + k, at + a0 + k + 1), "") for k in range(b1 - b0)]
            elif tag == "insert":
                out += [(word, None, word) for word in shown[b0:b1]]
            elif tag == "replace":
                # The words shown stand for the words said together, each for its share of them in order.
                heard, many = _bare("".join(said[a0:a1])), b1 - b0
                for k in range(many):
                    first = a0 + k * (a1 - a0) // many
                    last = max(a0 + (k + 1) * (a1 - a0) // many, first + 1)
                    written = shown[b0 + k]
                    plain = re.sub(r"[^\w]", "", written)            # as written, its case kept
                    extra = plain[len(heard):] if many == 1 and _bare(written).startswith(heard) else ""
                    out.append((written, (at + first, at + min(last, a1)), extra))
        at += len(said)
    return out


def captioned(clip: dict[str, Any]) -> list[tuple[str, float, float]]:
    """A line's words as they are shown, each with when it is said in the recording (start, end): the said words it
    stands for, or, shown and not said, the moment the word before it ends (the next one starts, at the line's
    start). Timed by `timed` (or the line's letters)."""
    said = clip.get("timed") or timed(clip["words"], clip["start"], clip["end"])
    shown = clip.get("shown")
    if shown is None:
        return [(w, a, b) for w, (a, b) in zip(clip["words"], said)]
    out: list[tuple[str, float, float]] = []
    for n, (word, stands, _) in enumerate(shown):
        if stands is not None and stands[0] < len(said):
            out.append((word, said[stands[0]][0], said[min(stands[1], len(said)) - 1][1]))
            continue
        if out:
            out.append((word, out[-1][2], out[-1][2]))
            continue
        after = next((said[t[0]][0] for _, t, _ in shown[n + 1:] if t is not None and t[0] < len(said)), clip["start"])
        out.append((word, after, after))
    return out


def unsaid(clip: dict[str, Any]) -> list[str]:
    """What a line shows that is not said: whole words (`{million|}`), and the shown part of a word (`1.5{M|}`)."""
    return [extra if extra != word else word for word, _, extra in clip.get("shown") or () if extra]


def word_time(clip: dict[str, Any], word: int) -> float:
    """When, in the short, word `word` of a line starts: when it was said (`timed`), and at the line's end
    after its last word."""
    said = clip.get("timed") or timed(clip["words"], clip["start"], clip["end"])
    when = said[word][0] if word < len(said) else (clip["end"] if said else clip["start"])
    return clip["at"] + min(max(when - clip["a"], 0.0), clip["seconds"])


def _keys(clips: list[dict[str, Any]], frames: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Every key on the short's timeline: from `[frame]` marks, from lines and from words, in time order."""
    keys: list[dict[str, Any]] = []

    def add(prop: str, value: Any, at: float, ease: str, line: int | None = None) -> None:
        # `line`: the line the key is written on, or None for a `[frame]` mark (`carried` reads it).
        keys.append({"property": prop, "value": value, "at": round(at, 4), "ease": ease, "line": line})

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
            add(key["property"], key["value"], at, key["ease"], clip["line"])
        for word, data in clip["inline"]:            # <frame zoom:1.6> inside a line: a punch-in, a cut
            at = word_time(clip, word)
            for prop in ("zoom", "x", "y"):
                value = data.get(prop)
                if value is not None:
                    add(prop, value["to"] if isinstance(value, dict) else value, at, "hold", clip["line"])
            if "follow" in data:
                add("follow", data["follow"], at, "hold", clip["line"])
    return sorted(keys, key=lambda k: k["at"])        # a stable sort: keys at one moment keep their order


#: A zoom held into a line from an earlier one is worth a warning from this far in; an offset, from this far
#: off the middle (`carried`).
CARRIED_ZOOM, CARRIED_OFFSET = 1.3, 0.3


def carried(made: dict[str, Any]) -> list[str]:
    """A warning for each line whose framing is a zoom or an offset written on an earlier line, held into it when
    the framing has changed under it: it follows someone or something else than when the key was written (a close-up
    after a wide shot, faces after the middle), or it is another moment of the recording, cut to. A zoom from
    CARRIED_ZOOM and an offset from CARRIED_OFFSET count; a line shown whole (`fit`, `wide`) does not, since a zoom
    does nothing there. Keys hold across lines by design, so this is said, not changed."""
    keys, clips = made["keys"], made["clips"]
    out: list[str] = []
    told: set[int] = set()                   # each key is warned of once, at the first line it changes
    for k in range(1, len(clips)):
        clip, before = clips[k], clips[k - 1]
        start = clip["at"]
        follow = value_at(keys, "follow", start + 1e-3) or "faces"
        if follow in ("fit", "wide"):
            continue
        held = []
        for prop in ("zoom", "x", "y"):
            written = [key for key in keys if key["property"] == prop and key["at"] <= start + 1e-3]
            if not written:
                continue
            last = written[-1]
            if last.get("line") == clip["line"] or (last.get("line") is None and abs(last["at"] - start) < 1e-3):
                continue                     # written on this line, or by a [frame] mark just before it
            value = value_at(keys, prop, start + 1e-3)
            strong = value >= CARRIED_ZOOM if prop == "zoom" else abs(value) >= CARRIED_OFFSET
            if strong:
                held.append((prop, value, last))
        if not held:
            continue
        setter = held[0][2]
        if id(setter) in told:
            continue
        then = value_at(keys, "follow", setter["at"] + 1e-3) or "faces"
        why = []
        if then != follow:
            why.append(f"it follows {follow}, where the key was written it followed {then}")
        if clip["a"] != before["b"]:
            why.append("it is another moment of the recording, cut to")
        if not why:
            continue
        told.add(id(setter))
        where = f"line {setter['line']}" if setter.get("line") is not None else "a [frame] mark"
        what = " and ".join([*(f"zoom {_n(v)}" for p, v, _ in held if p == "zoom"),
                             *([f"offset {_n(value_at(keys, 'x', start + 1e-3))}/{_n(value_at(keys, 'y', start + 1e-3))}"]
                               if any(p != "zoom" for p, _, _ in held) else [])])
        fix = " and ".join(f for f, wanted in (("zoom:1", any(p == "zoom" for p, _, _ in held)),
                                                ("offset:0/0", any(p != "zoom" for p, _, _ in held))) if wanted)
        out.append(f"warning: line {clip['line']} ({clip['who']}) keeps {what} from {where}, and its framing has "
                   f"changed ({'; '.join(why)}): write {fix} on it, or its own framing, if that is not meant")
    return out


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


#: How long the frame takes to ease to where it is set next inside a shot, in seconds (`shots.EASE`).
EASE = 1.0


def glide(points: Sequence[tuple[float, float, Any]], t: str, default: float, over: float = EASE) -> str:
    """Values (from, value, eased) as an ffmpeg expression: each held from its time, jumped to (at a cut) or,
    when eased, reached from the one before over `over` seconds (sooner when the next comes first). Eased
    `"linear"`, a value is reached in a straight line over the time since the one before: a frame following
    someone look by look moves steadily, not in starts and stops."""
    pieces: list[tuple[float, str]] = []
    before, since = None, None
    for n, (at, value, eased) in enumerate(points):
        following = points[n + 1][0] if n + 1 < len(points) else math.inf
        if eased == "linear" and before is not None and since is not None and abs(value - before) > 1e-9 and at > since:
            # From the last place, at its time, to this one at this time.
            p = f"clip(({t}-({since:.4f}))/{at - since:.4f}\\,0\\,1)"
            if pieces and pieces[-1][0] >= since:
                pieces.pop()
            pieces.append((since, f"({before:.6g}+({value - before:.6g})*{p})"))
            pieces.append((at, f"{value:.6g}"))
            before, since = value, at
            continue
        if eased and before is not None and abs(value - before) > 1e-9 and following > at:
            span = min(over, following - at)
            p = f"clip(({t}-({at:.4f}))/{span:.4f}\\,0\\,1)"
            pieces.append((at, f"({before:.6g}+({value - before:.6g})*(pow({p}\\,2)*(3-2*{p})))"))
            if at + span < following:
                pieces.append((at + span, f"{value:.6g}"))
        elif not pieces or pieces[-1][1] != f"{value:.6g}":
            pieces.append((at, f"{value:.6g}"))
        before, since = value, at
    if not pieces:
        return f"{default:.6g}"
    return _choose([at for at, _ in pieces[1:]], [body for _, body in pieces], t)


def _within(points: Sequence[tuple[float, float, bool]], a: float, b: float) -> list[tuple[float, float, bool]]:
    """The points from `a` to `b`: the one in effect at `a` moved to `a` (and not eased to), then those after."""
    current = None
    for point in points:
        if point[0] <= a:
            current = point
    out = [(a, current[1], False)] if current is not None else []
    out += [p for p in points if a < p[0] < b]
    if out and current is None:
        out[0] = (out[0][0], out[0][1], False)
    return out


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
        if b - a > 1e-3:          # not the next line's key, a rounding's width inside this one
            out.append((a, b, v0 or "faces"))
    return out or [(0.0, clip["seconds"], "faces")]


def _paths(source: Path, clip: dict[str, Any], wanted: set[str], picture: tuple[int, int],
           window: tuple[int, int], hold: float, finder: Any, people: Callable[[], dict[str, Any]],
           notes: list[str], settings: Settings | None = None,
           liked: Callable[[str], list[Any] | None] | None = None) -> dict[str, dict[str, Any]]:
    """For each way a clip is followed, where the frame is set through it (`track`). `faces`, and a person by
    name, are framed shot by shot (constructive_media.shorts.shots): the clip is cut where the recording cuts,
    and each shot is set on a face and held, zoomed in when the face is small, or shown whole when there is
    none. `group` keeps everyone in frame when they fit. A character whose face the script gives (`face:`) is
    told by likeness to it (`liked`, the looks with their faces marked; `likeness`), and nobody else is framed
    on for them."""
    from . import LOOK_EVERY, _looked, framings
    from . import likeness
    from . import shots as shooting

    out: dict[str, dict[str, Any]] = {}
    seconds = clip["seconds"]
    found_edges: list[list[tuple[float, float]]] = []

    def edges() -> list[tuple[float, float]]:
        if not found_edges:
            try:
                at = shooting.cuts(source, clip["a"], seconds)
            except ffmpeg.FfmpegError:
                at = []
            found_edges.append(shooting.edges(at, seconds))
        return found_edges[0]

    for who in sorted(w for w in wanted if w not in ("faces", "group")):
        looks = liked(who) if liked is not None else None
        if looks is not None:
            out[who] = track(shooting.plan(looks, likeness.RATE, edges(), picture, window, subject=[likeness.SUBJECT],
                                           hold=hold, only=who), clip.get("told_at", clip["a"]))
            continue
        found = people().get(who, {}).get(clip["index"])
        if found:
            looks, tracks = found
            out[who] = track(shooting.plan(looks, WHO_RATE, edges(), picture, window, subject=sorted(tracks),
                                           hold=hold, glimpses=shooting.glimpse(source, clip["a"], edges(), looks,
                                                                                WHO_RATE, finder, settings)),
                             clip.get("told_at", clip["a"]))
        else:
            notes.append(f"line {clip['line']}: {who} followed by the faces in the picture: "
                         + ("who is who needs the engine's reframing (constructive_media.reframe)"
                            if not people() else f"{who}'s face was not told from the others here"))
    rest = {w for w in wanted if w not in out}
    if rest - {"group"}:
        # A line of a word or two is looked at for a second, so there is a frame to find a face in.
        try:
            looks = shooting.look(source, clip["a"], max(seconds, 1.0), finder, settings=settings)
            framed = track(shooting.plan(looks, shooting.RATE, edges(), picture, window, hold=hold,
                                         glimpses=shooting.glimpse(source, clip["a"], edges(), looks, shooting.RATE,
                                                                   finder, settings)),
                           clip.get("told_at", clip["a"]))
        except Exception as error:   # noqa: BLE001 - without numpy or Pillow, or a finder that fails: as before
            notes.append(f"line {clip['line']}: framed on the faces as a whole, not shot by shot ({error})")
            framed = None
        for how in rest - {"group"}:
            if framed is not None:
                out[how] = framed
    if "group" in rest or any(w not in out for w in wanted):
        share = window[0] / picture[0]
        with scratch.folder("shorts-edit", settings=settings) as work:
            try:
                looked = _looked(source, {"start": clip["a"], "end": max(clip["b"], clip["a"] + 1.0)}, finder,
                                 Path(work))
            except ffmpeg.FfmpegError:
                looked = []
            settle = max(1, round(hold / LOOK_EVERY))
            graded = {g["framing"]: g for g in framings(looked, share, settle=settle)} if looked else {}
        for how in [w for w in wanted if w not in out]:
            g = graded.get("group" if how == "group" else "face")
            out[how] = _graded(g, looked)
    return out


def _graded(g: dict[str, Any] | None, looked: Sequence[Any]) -> dict[str, Any]:
    """A framing graded on the looks (`shorts.framings`) as what a clip's picture is made from."""
    from . import LOOK_EVERY

    if not g:
        return {"x": [(0.0, 0.5, False)], "y": [(0.0, 0.5, False)], "zoom": [(0.0, 1.0)], "fit": [],
                "raise": HEADROOM}
    ys = []
    for (_, faces, _), middle in zip(looked, g["middles"]):
        near = min(faces, key=lambda f: abs(f.x + f.w / 2 - middle), default=None)
        if near:
            ys.append(near.y + near.h / 2)
    steady = statistics.median(ys) if ys else 0.5
    fit, start = [], None
    for n, empty in enumerate([*g["fitted"], False]):
        if empty and start is None:
            start = n * LOOK_EVERY
        elif not empty and start is not None:
            fit.append((start, n * LOOK_EVERY))
            start = None
    return {"x": [(n * LOOK_EVERY, m, False) for n, m in enumerate(g["middles"])],
            "y": [(0.0, steady, False)], "zoom": [(0.0, 1.0)], "fit": fit, "raise": HEADROOM}


def track(planned: Sequence[Any], origin: float = 0.0) -> dict[str, Any]:
    """Shots, framed (`shots.Shot`), as what a clip's picture is made from: where the frame is set, `x` and `y`
    as (from, share of the picture, eased to or not); its zoom at each shot, (from, zoom); and where the whole
    picture is shown, (from, to); in the clip's own seconds."""
    x, y, zoom, fit = [], [], [], []
    for shot in planned:
        zoom.append((shot.start, shot.zoom))
        if shot.how == "fit":
            fit.append((shot.start, shot.end))
            x.append((shot.start, 0.5, False))
            y.append((shot.start, 0.5, False))
            continue
        # Followed look by look, each place is reached in a straight line by the next; held, it is eased to.
        moved = "linear" if getattr(shot, "flow", False) else True
        for n, (at, px, py) in enumerate(shot.path):
            x.append((max(at, shot.start), px, moved if n > 0 else False))
            y.append((max(at, shot.start), py, moved if n > 0 else False))
    from .shots import RAISE, told

    return {"x": x, "y": y, "zoom": zoom, "fit": fit, "raise": RAISE, "shots": [s.told() for s in planned],
            "told": told(planned, origin)}


#: Looks a second when telling who is who: mouths are seen to move.
WHO_RATE = 4.0


def people(source: Path, made: dict[str, Any], progress: Callable[[str], None] | None = None,
           finder: Any = None, settings: Settings | None = None) -> dict[str, dict[int, tuple[list[Any], set[int]]]]:
    """Who is who, clip by clip, when the engine can tell whose face is whose: faces are followed across every
    line of the short, and each voice is matched to the face whose mouth moves while it speaks
    (constructive_media.reframe), so someone can be followed while they listen. For each character, each clip
    they are seen in: its looks (WHO_RATE a second) and which faces in them are theirs. Empty when the engine
    can't tell."""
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
        for n, clip in enumerate(made["clips"]):
            k = clip.get("index", n)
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
    out: dict[str, dict[int, tuple[list[Any], set[int]]]] = {}
    for who, tracks in voices.items():
        mine = set(tracks or ())
        for k, first, count in where:
            theirs = looks[first:first + count]
            if any(getattr(s, "track", -1) in mine for look in theirs for s in look):
                out.setdefault(who, {})[k] = (theirs, mine)
    return out


# -------------------------------------------------------------------------------------------- making


#: The largest side a short is made at.
LARGEST = 4096


#: How far into a line its picture is looked at for when it settles, in seconds, and how often.
SETTLE_LOOK, SETTLE_RATE = 1.0, 30.0
#: The least change between two frames (out of 255, on a small grey copy) that is the picture moving; more where the
#: picture is never still (a talking head beside the slide), three times its steady change.
SETTLE_FLOOR = 0.05


def settles(source: str | Path, first: float, *, look: float = SETTLE_LOOK, rate: float = SETTLE_RATE) -> float:
    """When the picture of a recording settles after `first`, in seconds from it: the first frame after the last
    change in the first `look` seconds, as a slide's fade-in ends. The picture is looked at small and grey, `rate`
    times a second, for twice `look`; its steady change (the median of the second half) sets how much is a change.
    0 when it does not change at all, or cannot be read."""
    import numpy as np

    width, height = 64, 36
    try:
        seen = [np.frombuffer(raw, np.uint8).reshape(height, width, 3).mean(axis=2)
                for raw in ffmpeg.frames(source, fps=rate, size=(width, height), start_s=first, seconds=2 * look)]
    except ffmpeg.FfmpegError:
        return 0.0
    if len(seen) < 3:
        return 0.0
    change = [float(abs(b - a).mean()) for a, b in zip(seen, seen[1:])]
    steady = float(np.median(change[len(change) // 2:]))
    moving = [k for k, c in enumerate(change) if k / rate < look and c > max(SETTLE_FLOOR, 3 * steady)]
    return round((moving[-1] + 2) / rate, 3) if moving else 0.0


def _held(clip: dict[str, Any], file: Path, first: float) -> tuple[float, str]:
    """How long a line's first settled frame is held, and how that was known: as written, or found (`settles`) in
    its picture from `first` (its start in that recording). Never more than half the line."""
    said = clip.get("settle")
    if said is None:
        return 0.0, ""
    if said == "auto":
        held, how = settles(file, first), "found"
    else:
        held, how = float(said), "as written"
    return round(min(held, clip["seconds"] / 2), 3), how


def words_file(recording: str | Path) -> Path:
    """Where a recording's words are kept, beside it: talk.mp4's in talk.words.json."""
    held = Path(recording).expanduser()
    return held.with_name(held.stem + ".words.json")


def _heard(source: Path, words: Any, transcribe: bool, transcriber: Any, settings: Settings | None,
           progress: Callable[[str], None] | None, notes: list[str], again: bool = False) -> list[dict[str, Any]] | None:
    """The recording's words, with when each was said: given, read from a words file, or heard once and kept. With
    `again`, heard again whatever was kept, and the words file beside it written anew."""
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
    if kept.is_file() and not again:
        try:
            return said.load_words(kept)
        except said.CaptionError as error:
            notes.append(f"captions timed by letters: {error}")
            return None
    if not transcribe and not again:
        return None
    if progress:
        progress(f"hearing {source.name} {'again' if again else 'once'} for its words (kept as {kept.name})")
    try:
        heard = said.words_of(source, settings=settings, transcriber=transcriber, again=again)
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
           transcriber: Any = None, shoot: Any = None, again: bool = False, encoder: str | None = None,
           hardware: bool = False, fillers: str | None = None, remove: Sequence[str] = (),
           notes_file: bool = True, recipe: dict[str, Any] | None = None) -> dict[str, Any]:
    """Make the short a script describes into `target`, and say what was made. `font` and `captions=False`
    win over the script's `[captions]`.

    With `notes_file`, the short's notes are written beside it (`shorts.noted`, docs/MEDIA-NOTES.md): what it was
    made from, each stretch of it from which stretch of which recording and the part of the picture shown, with
    `recipe` added to what its origin says it was made by (a run's seed and variation, say); told in `origin`.

    `encoder` is the video encoder (`ENCODERS`; `auto` for the first this machine's ffmpeg has, libx264 by default);
    with `hardware`, the recordings are also read through the machine's video decoder (ffmpeg's `-hwaccel auto`). A
    hardware encoder or decoder that fails is not a failed short: it is made again in software, and a note says so. With `hardware`,
    the frames looked at to frame the short are read through the decoder too (`ffmpeg.decode_in_hardware`).

    A script cut from a take (`[source take:NAME]`) is made from its cameras and microphones (`shoot`): each line
    cut from the camera it is seen through and the recording it is heard through, each at the line's take time
    less that recording's offset. What each was, and why, is told in `heard`. `shoot` is as `plan` takes it.

    `words` are the recording's words, to time captions and keys at words by: a list (`captions.words_of`), a
    words file, or False for none. By default they are read from the words file beside the recording
    (`words_file`), when there is one; with `transcribe`, the recording is heard once to make it (with
    `transcriber`, or the configured one); a recording heard before is not heard again
    (`transcription.hearings`) unless `again`. Without them, a line's time is spread over its letters.

    `fillers` is a level of `media fillers` (gentle, standard, tight; None or `off` for none): the ums, uhs and
    stutters it would cut are taken out of each line as the short is made (`shorts.fillers`), and so are the words
    in `remove` (`media fillers --remove`). The script is left as it is; what was taken out is told in `fillers`.
    When they cannot be listened for (no acoustic model, say), the short is made with them in, and a note says so."""
    from . import _finder

    if hardware:
        ffmpeg.decode_in_hardware()
    notes: list[str] = []
    asked: set[Path] = set()

    def hear(recording: Path) -> list[dict[str, Any]] | None:
        asked.add(recording)
        if words not in (None, False) and len(asked) > 1:
            raise EditError(f"{Path(script).name}: it is cut from more than one recording, and the words given are one "
                            "recording's: keep each recording's words beside it (RECORDING.words.json) instead")
        if words is False or not recording.is_file():
            return None
        return _heard(recording, words, transcribe, transcriber, settings, progress, notes, again)

    def given() -> Any:
        """Words given for a take, in take time: a list or a words file. None for each recording's own."""
        from .. import captions as said

        if words is None or words is False:
            return None
        if isinstance(words, (list, tuple)):
            return list(words)
        try:
            return said.load_words(words)
        except said.CaptionError as error:
            raise EditError(str(error)) from None

    holes = _filler_holes(fillers, remove, settings, notes, progress)
    # One reading of the script: the words are those of the recording it names, or for a take, of each line's.
    made = plan(script, video=video, words=hear if not _from_take(script) else (False if words is False else given()),
                font=font, shoot=shoot, fillers=holes, progress=progress)
    if not captions:
        made["captions"] = {"style": "off"}
        for clip in made["clips"]:
            clip["caption"] = None
    if font is not None:
        made["captions"]["font"] = str(font)
    if made["size"] and max(made["size"]) > LARGEST:
        raise EditError(f"[output size:{made['size'][0]}x{made['size'][1]}]: at most {LARGEST} pixels a side")
    target = Path(target).expanduser()
    shot, keys, clips = made["shoot"], made["keys"], made["clips"]
    if shot is None:
        for named in made["videos"]:
            if not Path(named).is_file():
                raise EditError(f"{named}: no such video (the script's `[source]`, from {Path(made['script']).parent})")
    if target.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        raise EditError(f"{target.name}: the name says what kind of file is written: .mp4, .mov or .m4v")
    from . import _shown_size

    probed: dict[Path, tuple[Any, tuple[int, int]]] = {}

    def picture_of(file: Path) -> tuple[Any, tuple[int, int]]:
        """A recording's picture, as probed, and its size as shown, each looked at once."""
        if file not in probed:
            if not file.is_file():
                raise EditError(f"{file}: no such video" + (f" (a camera of take {made['take']})" if shot else ""))
            found = ffmpeg.probe(file)
            if found is None or found.medium != "video" or not found.width:
                raise EditError(f"{file} holds no picture")
            probed[file] = (found, tuple(side // 2 * 2 for side in _shown_size(file, found)))  # type: ignore[misc]
        return probed[file]

    # What each line is seen through, and heard through: one recording and where its own time is in the short's
    # source (its offset in the take; nothing for a single recording).
    for k, clip in enumerate(clips):
        clip["index"] = k
        if shot is None:
            clip["seen"] = {"recording": None, "file": Path(clip["recording"]), "offset": 0.0, "why": ""}
        else:
            seen = clip["seen"]["recording"]
            clip["seen"].update(file=seen.file, offset=seen.offset)
    first_shown, (width, height) = picture_of(clips[0]["seen"]["file"])
    aspect = made["aspect"]
    size = made["size"] or (SIZES.get(aspect) or (width, height))
    if aspect == "original" and not made["size"]:
        size = (width, height)
    fps = Fraction(first_shown.fps or 30).limit_denominator(1001)
    whom = {w for clip in clips for _, _, w in follows(keys, clip)}
    needs_faces = any(w not in ("centre", "wide", "fit") for w in whom)
    finder = finder if finder is not None or not needs_faces else _finder(settings)
    notes += made["notes"] + carried(made)
    graph, inputs, count = [], [], 0
    framed: list[dict[str, Any]] = []
    heard_told: list[dict[str, Any]] = []
    graded_told: list[dict[str, Any]] = []
    dubbed_told: list[dict[str, Any]] = []
    under_lines: list[int] = []
    settled_told: list[dict[str, Any]] = []
    known: dict[Path, Any] = {}
    span = made["seconds"]

    def own(clip: dict[str, Any], offset: float) -> dict[str, Any]:
        """A clip in its camera's own time (its shots still told in the short's source's: `told_at`)."""
        return {**clip, **{key: clip[key] - offset for key in ("a", "b", "start", "end")}, "told_at": clip["a"]}

    def who_is_who(file: Path, offset: float) -> Callable[[], dict[str, Any]]:
        def told() -> dict[str, Any]:
            if file not in known:
                seen = [own(c, offset) for c in clips if c["seen"]["file"] == file and c["seen"]["offset"] == offset]
                known[file] = people(file, {"clips": seen}, progress, finder, settings)
            return known[file]
        return told

    faces_of = made.get("faces") or {}
    liked_looks: dict[int, list[Any]] = {}
    references: dict[str, Any] = {}

    def looks_of(c: dict[str, Any]) -> list[Any]:
        """The faces in a clip, looked at at the recording's own size, once."""
        from . import likeness
        from . import shots as shooting

        if c["index"] not in liked_looks:
            if progress:
                progress(f"line {c['line']}: looking for faces at the recording's own size")
            mine = own(c, c["seen"]["offset"])
            liked_looks[c["index"]] = shooting.look(c["seen"]["file"], mine["a"], max(c["seconds"], 1.0), finder,
                                                    rate=likeness.RATE, settings=settings,
                                                    look_width=likeness.FULL_WIDTH)
        return liked_looks[c["index"]]

    def liked(clip: dict[str, Any]) -> Callable[[str], list[Any] | None]:
        """The looks at a clip with the followed character's faces marked, for a character with `face:`, or in a take,
        one whose face is found by their voice."""
        from . import likeness

        def told(who: str) -> list[Any] | None:
            if finder is None:
                return None
            if who not in faces_of:
                if not voiced_in_take(who):
                    return None
            elif who not in references:
                face = faces_of[who]
                followed = [c for c in clips if any(w == who for _, _, w in follows(keys, c))] or [clip]
                first = followed[0]["seen"]
                try:
                    found = likeness.reference(
                        {**face, "at": face["at"] - first["offset"]} if "at" in face else face, finder=finder,
                        recording=first["file"], script=Path(made["script"]),
                        # A seat alone is told from the shots that show them all: in any line of the recording.
                        looks=[look for c in clips if c["seen"]["file"] == first["file"] for look in looks_of(c)]
                        if set(face) == {"seat"} else ())
                    # Their face as it is in these lines (its distance, its light), learned from where it is sure.
                    references[who] = likeness.learn(found, [look for c in followed for look in looks_of(c)])
                except (likeness.LikenessError, ffmpeg.FfmpegError) as error:
                    notes.append(f"{who}: their face was not found ({error}); followed by the faces in the picture")
                    references[who] = None
            if references[who] is None:
                return None
            looks = looks_of(clip)
            seen = likeness.mark(looks, references[who], likeness.RATE)
            notes.append(f"line {clip['line']}: {who} told by likeness to their face, seen in {seen} of {len(looks)} looks")
            return looks
        return told

    def voiced_in_take(who: str) -> bool:
        """In a take, a character followed with no `face:` is told by likeness to the face their voice is seen to come
        from (`likeness.voiced`): in their own lines (those heard through the microphone they wore, when there are any)
        against everyone else's. Whether a reference was found; it is kept in `references`."""
        from . import likeness

        if who in references:
            return references[who] is not None
        references[who] = None
        if shot is None or who not in made["characters"]:
            return False
        theirs = [c for c in clips if c["who"] == who]
        worn = [c for c in theirs if _worn_by(c, who, made)]
        theirs = worn or theirs
        if not theirs:
            notes.append(f"{who}: no line of theirs in the short to tell their face by; followed by the faces in the "
                         "picture")
            return False
        if progress:
            progress(f"{who}: finding their face by their voice, in {len(theirs)} of their lines")
        mine = [look for c in theirs for look in looks_of(c)]
        rest = [look for c in clips if c["who"] != who for look in looks_of(c)]
        found = likeness.voiced(mine, rest)
        if found is None:
            notes.append(f"{who}: no face was clearly theirs by their voice; followed by the faces in the picture "
                         "(give them a `face:`)")
            return False
        ref, why = found
        followed = [c for c in clips if any(w == who for _, _, w in follows(keys, c))]
        references[who] = likeness.learn(ref, [look for c in followed for look in looks_of(c)])
        heard_through = f", heard through {worn[0]['heard']['recording'].shown}, the microphone they wore" if worn else ""
        notes.append(f"{who}: their face found by their voice ({why}, in {len(theirs)} of their lines{heard_through})")
        return True

    from . import noted

    trace = noted.Trace()
    with scratch.folder("shorts-edit", settings=settings) as work:
        sounds = _sounds(made, Path(work), notes, progress)
        for k, clip in enumerate(clips):
            file, offset = clip["seen"]["file"], clip["seen"]["offset"]
            shown, (width, height) = picture_of(file)
            window = _window(width, height, size)
            if progress:
                progress(f"line {clip['line']} ({clip['who']}): {clip['a']:.2f}-{clip['b']:.2f} s"
                         + (f", seen through {clip['seen']['recording'].shown}" if shot else ""))
            mine = own(clip, offset)
            sound, heard = clip["sound"], sounds[k]
            together = heard is not None and heard["file"] == file and heard["offset"] == offset
            # The recording's own sound under a file of sound is read from the picture's input, so it covers both; in a
            # take, the line's microphone is an input of its own.
            beneath = heard is not None and heard.get("under") is not None and heard.get("own") == file \
                and heard.get("own_offset", 0.0) == offset
            first = max(min(mine["a"], sound["from"] - offset) if together or beneath else mine["a"], 0.0)
            last = max(mine["b"], sound["from"] - offset + sound["seconds"]) if together or beneath else mine["b"]
            inputs += ["-ss", f"{first:.3f}", "-t", f"{last - first:.3f}", "-i", file]
            picture, count = count, count + 1
            spans = follows(keys, clip)
            wanted = {w for _, _, w in spans if w not in ("centre", "wide", "fit")}
            paths = (_paths(file, mine, wanted, (width, height), window, clip["hold"], finder,
                            who_is_who(file, offset), notes, settings, liked(clip)) if wanted else {})
            framed += [{"line": clip["line"], "follow": who, "shots": held["shots"], "told": held["told"]}
                       for who, held in sorted(paths.items()) if "shots" in held]
            grade = grade_of(clip, clip["seen"]["recording"], shot)
            if grade:
                graded_told.append({"line": clip["line"], **{k: v for k, v in grade.items() if k != "lut"},
                                    **({"lut": Path(grade["lut"]).name} if "lut" in grade else {})})
            whole = _whole_spans(spans, paths)
            box = None
            if whole and str(clip.get("fit") or "").startswith("content"):
                from .fit import content_of

                box = content_of(file, mine["a"], clip["seconds"], picture=(width, height))
                if box is None:
                    notes.append(f"line {clip['line']}: fit:{clip['fit']} found nothing on the picture but its background, "
                                 "or content filling it; shown whole")
            clip["whole"] = {"spans": whole, "placed": _placed((width, height), size, clip.get("fit", "middle"),
                                                               *(box or ()))}
            held, how = _held(clip, file, mine["a"])
            if held > 0:
                settled_told.append({"line": clip["line"], "held": held, "how": how})
            # Where the short shows this recording, and which part of its picture: for the short's notes. A frame
            # held while a slide settles shows its first settled frame, so it maps to no stretch of it.
            boxes = frame_boxes(clip, keys, spans, paths, (width, height), window, clip["whole"]["placed"])
            trace.add(file, "picture", (clip["at"] + held, clip["at"] + clip["seconds"]),
                      (mine["a"] + held, mine["b"]), [(clip["at"] + t, box) for t, box in boxes if t >= held],
                      name=clip["seen"]["recording"].shown if shot is not None else None)
            graph.append(_picture(k, clip, keys, spans, paths, mine["a"] - first, (width, height), window, size, fps,
                                  source=picture, grade=grading(grade), placed=clip["whole"]["placed"], settled=held))
            if shot is not None:
                heard_told.append({"line": clip["line"], "who": clip["who"],
                                   "camera": clip["seen"]["recording"].shown, "camera_why": clip["seen"]["why"],
                                   "sound": heard["told"] if heard else "nothing", "sound_why": heard["why"] if heard
                                   else "nothing of the take was recording sound then"})
            if heard is None:
                continue
            placed = _from(sound, sound["from"] - heard["offset"])
            _traced(trace, heard, placed, sound, shot)
            if together:
                graph.append(_sound(k, placed, placed["from"] - first, source=picture, gain=heard.get("gain", 0.0)))
            elif placed["seconds"] > 0:
                inputs += ["-ss", f"{placed['from']:.3f}", "-t", f"{placed['seconds']:.3f}", "-i", heard["file"]]
                graph.append(_sound(k, placed, 0.0, source=count, gain=heard.get("gain", 0.0)))
                count += 1
            else:
                sounds[k] = None
            if sounds[k] is not None and heard.get("under") is not None:
                # `under:` is below the file of sound, so the room moves with it when it is evened with other recordings.
                low = _from(sound, sound["from"] - heard.get("own_offset", 0.0))
                trace.add(heard["own"], "sound", (low["at"], low["at"] + low["seconds"]),
                          (low["from"], low["from"] + low["seconds"]))
                gain = heard.get("gain", 0.0) + heard["under"]
                if beneath:
                    graph.append(_sound(k, low, low["from"] - first, source=picture, gain=gain, name=f"u{k}"))
                    under_lines.append(k)
                elif low["seconds"] > 0:
                    inputs += ["-ss", f"{low['from']:.3f}", "-t", f"{low['seconds']:.3f}", "-i", heard["own"]]
                    graph.append(_sound(k, low, 0.0, source=count, gain=gain, name=f"u{k}"))
                    count += 1
                    under_lines.append(k)
            if sounds[k] is not None and clip.get("dubbed"):
                dubbed_told.append({"line": clip["line"], "who": clip["who"], "sound": heard["told"],
                                    "under": heard.get("under") if k in under_lines else None,
                                    **({"at": clip["dubbed"]["at"]} if clip["dubbed"]["at"] else {}),
                                    **({"own": heard["own_told"]} if heard.get("own_told") else {})})
        joined = _joins(clips, graph)
        overlay = None
        if any(caption_style(made, clip) != "off" for clip in clips) or made["names"] or made["overlays"]:
            overlay = _caption_track(made, size, Path(work), font)
            inputs += ["-f", "concat", "-safe", "0", "-i", overlay]
            graph.append(f"[{count}:v]format=rgba[cap];[{joined}][cap]overlay=0:0:shortest=1[out]")
        else:
            graph.append(f"[{joined}]null[out]")
        audio = []
        heard_lines = [k for k in range(len(clips)) if sounds[k] is not None]
        if heard_lines:
            mixed = "".join(f"[a{k}]" for k in heard_lines) + "".join(f"[u{k}]" for k in under_lines)
            graph.append(f"{mixed}amix=inputs={len(heard_lines) + len(under_lines)}:normalize=0:duration=longest,"
                         f"loudnorm=I={made['loud']:g}:TP=-1.0:LRA=11,apad[aout]")
            audio = ["-map", "[aout]", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
        target.parent.mkdir(parents=True, exist_ok=True)
        # The graph goes in a file: a long one (a person followed look by look) is past a command line's limit.
        script = Path(work) / "graph.txt"
        script.write_text(";".join(graph), encoding="utf-8")
        # Made beside the target and moved into place when whole: a failed render leaves the last one be.
        part = target.with_name(f".{target.stem}.part{target.suffix}")
        encoding = encoder_of(encoder)
        try:
            def encode(how: str, read_by: bool) -> None:
                ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                           *(_decoded(inputs) if read_by else inputs),
                           *_graph_file(script), "-map", "[out]", *audio, *ENCODERS[how][0], "-pix_fmt", "yuv420p",
                           "-t", f"{span:.3f}", "-movflags", "+faststart", part)
            try:
                encode(encoding, hardware)
            except ffmpeg.FfmpegError as error:
                if encoding == ENCODER and not hardware:
                    raise
                notes.append(f"made in software (libx264, read without the video decoder): {encoding}"
                             f"{' read by the video decoder' if hardware else ''} failed "
                             f"({str(error).strip().splitlines()[-1][:160] if str(error).strip() else 'no reason given'})")
                encoding = ENCODER
                encode(ENCODER, False)
            written = ffmpeg.probe(part)
            if written is None or written.medium != "video":
                raise EditError(f"{target} was not written as a video")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
    told = {"script": made["script"], "video": made["video"], "videos": made["videos"], "output": str(target),
            "size": list(size),
            "seconds": span, "lines": len(clips), "captions": made["captions"].get("style", "pop"),
            "timed_by": made["timed_by"], "names": len(made["names"]), "overlays": len(made["overlays"]),
            "looks": made["looks"],
            "joins": [c["join"] for c in clips[1:]], "keys": len(keys), "framed": framed, "notes": notes,
            "graded": graded_told, "settled": settled_told, "encoder": encoding,
            "captioned": [{"line": c["line"], "style": c["caption"]} for c in clips if c.get("caption")],
            "unsaid": [{"line": c["line"], "words": unsaid(c)} for c in clips if unsaid(c)]}
    if dubbed_told:
        told["dubbed"] = dubbed_told
    if holes is not None:
        told["fillers"] = {"level": fillers, "remove": list(remove), "taken": made["fillers"],
                           "seconds": round(sum(h["end"] - h["start"] for h in made["fillers"]), 3),
                           "punched": sum(1 for c in clips if c.get("punch"))}
    if shot is not None:
        told.update(take=made["take"], heard=heard_told)
    if notes_file:
        _noted(told, trace, made, clips, sounds, shot, keys, first_shown, recipe, settings)
    return told


def _traced(trace: Any, heard: dict[str, Any], placed: dict[str, Any], sound: dict[str, Any], shot: Any) -> None:
    """A line's sound, as the short's notes say where it came from: the recording it was heard through, or for the
    microphones mixed, each of them that led the mix."""
    out = (placed["at"], placed["at"] + placed["seconds"])
    if not heard.get("mixed"):
        recording = heard.get("recording")
        trace.add(heard["file"], "sound", out, (placed["from"], placed["from"] + placed["seconds"]),
                  name=recording.shown if recording is not None else None)
        return
    led = set(heard.get("led") or ())
    for microphone in (shot.microphones if shot is not None else []):
        if led and microphone.shown not in led and microphone.label not in led:
            continue
        start = sound["from"] - microphone.offset
        trace.add(microphone.file, "sound", (sound["at"], sound["at"] + sound["seconds"]),
                  (start, start + sound["seconds"]), name=microphone.shown)


def _noted(told: dict[str, Any], trace: Any, made: dict[str, Any], clips: Sequence[dict[str, Any]],
           sounds: Sequence[dict[str, Any] | None], shot: Any, keys: Sequence[dict[str, Any]], shown: Any,
           recipe: dict[str, Any] | None, settings: Settings | None) -> None:
    """The short's notes file, beside it (`shorts.noted`): what it was made from, stretch by stretch, and what the
    engine found making it. One that cannot be written is said in the short's notes, and the short stands."""
    from . import noted

    said = {"aspect": made["aspect"], "lines": noted._lines(clips, sounds), "cast": noted._cast(made),
            "framing": noted.framing(clips, keys), **(recipe or {})}
    if made.get("take"):
        said["take"] = made["take"]
    if told.get("fillers"):
        said["fillers"] = {k: told["fillers"][k] for k in ("level", "remove", "seconds") if k in told["fillers"]}
    engine = noted.filler_notes(made.get("fillers") or [], clips) + noted.camera_sound_notes(clips, sounds, shot)
    try:
        made_from = noted.origin(trace, script=made["script"], recipe=said)
        path = noted.write(told["output"], made_from, said=engine, seconds=told["seconds"], size=told["size"],
                           rate=getattr(shown, "fps", None), settings=settings)
    except Exception as error:  # noqa: BLE001 - a short is made whether or not its notes can be written
        told["notes"].append(f"its notes file was not written: {str(error).splitlines()[0][:200]}")
        return
    told["origin"] = made_from
    told["notes_file"] = str(path)


def _filler_holes(level: str | None, remove: Sequence[str], settings: Settings | None, notes: list[str],
                  progress: Callable[[str], None] | None) -> Callable[[Path, float, float], list[dict[str, Any]]] | None:
    """What `plan` asks for what to take out of a stretch of a recording, at `level` (`fillers.pipeline.holes`); None
    for none. One that cannot be listened for takes nothing out, and says why once."""
    if level is None or level == "off":
        if remove:
            raise EditError("words to remove are taken out with the fillers: give a level (gentle, standard, tight)")
        return None
    from ..fillers import LEVELS

    if level not in LEVELS:
        raise EditError(f"fillers: {level!r} is not a level; they are off, {', '.join(LEVELS)}")
    try:
        from ..fillers.decide import Request

        for asked in remove:
            Request.parse(asked)
    except ValueError as error:
        raise EditError(f"fillers: {error}") from None
    failed: list[str] = []

    def holes(file: Path, start: float, end: float) -> list[dict[str, Any]]:
        if failed:
            return []
        from ..fillers.pipeline import holes as heard

        try:
            with scratch.folder("shorts-fillers", settings=settings) as work:
                return heard(file, start, end, Path(work), level=level, remove=remove,
                             say=lambda line: progress(f"  fillers: {line}") if progress else None)
        # A model or program missing (`asr.model_path` exits when there is no model), or one that fails: the short
        # is made with them in.
        except (Exception, SystemExit) as error:  # noqa: BLE001
            failed.append(str(error))
            notes.append(f"fillers not taken out: they could not be listened for ({str(error).strip()[:160]})")
            return []

    return holes


def _worn_by(clip: dict[str, Any], who: str, made: dict[str, Any]) -> bool:
    """Whether a take's line is heard through the microphone its character wore: their `mic:`, or the one `media wear`
    says their persona wore."""
    recording = (clip.get("heard") or {}).get("recording")
    if recording is None or clip["heard"].get("mix"):
        return False
    character = (made.get("cast") or {}).get(who, {})
    if character.get("mic"):
        return character["mic"] in (recording.label, recording.shown)
    return bool(character.get("persona")) and character["persona"] in recording.wearer


def _from_take(script: str | Path) -> bool:
    """Whether a script is cut from a take: a quick look for `[source take:…]`, to know which words it wants."""
    try:
        text = Path(script).expanduser().read_text(encoding="utf-8")
    except OSError:
        return False
    return re.search(r"^\s*\[source\s+take:", text, re.MULTILINE | re.IGNORECASE) is not None


def _from(sound: dict[str, Any], start: float) -> dict[str, Any]:
    """A line's sound read from `start` in its recording's own time: a stretch from before the recording started
    begins where it starts, later in the short."""
    if start >= 0:
        return {**sound, "from": start}
    return {**sound, "from": 0.0, "at": round(sound["at"] - start, 3), "seconds": round(max(sound["seconds"] + start, 0.0), 3),
            "fade_in": 0.0}


def _sounds(made: dict[str, Any], work: Path, notes: list[str],
            progress: Callable[[str], None] | None) -> list[dict[str, Any] | None]:
    """What each line is heard through: a file, where its own time is in the short's source (`offset`), and what
    to call it. A single recording's own sound, when it has one, or the file of sound `[sound FILE]` names (with
    `under`, how far below it the recording's own plays, and `own`, that recording); for a take, the recording chosen for the line, or
    its microphones mixed to follow whoever speaks (made into `work`), each turned up or down to even them out."""
    shot, clips = made["shoot"], made["clips"]
    if shot is None:
        each: list[dict[str, Any] | None] = []
        has: dict[Path, bool] = {}

        def sounds(file: Path) -> bool:
            if file not in has:
                found = ffmpeg.probe(file)
                has[file] = bool(found and found.has_audio)
            return has[file]

        for clip in clips:
            if clip.get("dubbed") is not None and not _covered(clip, clip["dubbed"], notes):
                each.append(None)
                continue
            own, dub = clip["seen"]["file"], clip.get("dubbed")
            if dub is None:
                each.append({"file": own, "offset": 0.0, "told": own.name, "why": ""} if sounds(own) else None)
                continue
            if not sounds(dub["file"]):
                raise EditError(f"{dub['where']}: [sound {dub['file'].name}]: no sound in it to hear")
            under = dub["under"]
            if under is not None and not sounds(own):
                notes.append(f"line {clip['line']}: {own.name} has no sound of its own to play under {dub['file'].name}")
                under = None
            each.append({"file": dub["file"], "offset": dub["at"], "told": dub["file"].name, "under": under, "own": own,
                         "own_offset": 0.0, "why": _dub_why(dub, under)})
        _even(each, clips, notes, progress)
        return each
    from . import shoot as shooting

    out: list[dict[str, Any] | None] = []
    mixing: Any = None
    unable = False
    for k, clip in enumerate(clips):
        recording, why = clip["heard"]["recording"], clip["heard"]["why"]
        if clip["heard"]["mix"]:
            if mixing is None:
                try:
                    mixing = shooting.mixer(shot)
                except Exception as error:   # noqa: BLE001 - without numpy, or a microphone gone: heard as `best`
                    notes.append(f"the microphones were not mixed ({error}); each line is heard as [sound best]")
                    mixing = False
            sound = clip["sound"]
            made_mix = None
            if mixing and mixing.able:
                if progress:
                    progress(f"line {clip['line']}: mixing the microphones to follow whoever speaks")
                made_mix = mixing.mix(sound["from"], sound["from"] + sound["seconds"], work / f"mix-{k:03d}.wav")
            elif mixing is not False and not unable:
                unable = True
                notes.append(f"take {shot.name} has fewer than two microphones that recorded anything to mix; "
                             "each line is heard as [sound best]")
            if made_mix is not None:
                led = ", ".join(f"{name} {share:.0%}" for name, share in sorted(made_mix.led.items(), key=lambda x: -x[1]))
                out.append({"file": made_mix.file, "offset": sound["from"], "told": "the microphones mixed",
                            "why": f"led: {led}", "mixed": True, "led": sorted(made_mix.led)})
                continue
            if mixing and mixing.able:
                notes.append(f"line {clip['line']}: not every microphone was recording through it to mix; heard "
                             f"through {recording.shown if recording else 'nothing'} ({why})")
        if recording is None:
            out.append(None)
            continue
        dub = clip.get("dubbed")
        if dub is not None:
            # A file of sound on the take's timeline; the line's own microphone (as `best` hears it) under it.
            if not _covered(clip, dub, notes):
                out.append(None)
                continue
            under = dub["under"] if recording.sound else None
            out.append({"file": dub["file"], "offset": dub["at"], "told": dub["file"].name, "under": under,
                        "own": recording.file, "own_offset": recording.offset, "own_told": recording.shown,
                        "why": _dub_why(dub, under, recording.shown)})
            continue
        out.append({"file": recording.file, "offset": recording.offset, "told": recording.shown, "why": why,
                    "recording": recording})
    gains = shooting.evened(shot, [h["recording"] for h in out if h is not None and "recording" in h])
    for heard in out:
        if heard is not None and "recording" in heard:
            heard["gain"] = gains.get(heard["recording"].label, 0.0)
            if heard["gain"]:
                heard["why"] += f"; {heard['gain']:+.0f} dB to even it with the others"
    return out


def _dub_why(dub: dict[str, Any], under: float | None, own: str | None = None) -> str:
    """Why a line is heard through a file of sound, in a few words."""
    told = "[sound]" + (f", starting at {_when(dub['at'])} on the timeline" if dub["at"] else "")
    if under is not None:
        told += f", {own + ' ' if own else 'its own sound '}{-under:g} dB under"
    return told


def _covered(clip: dict[str, Any], dub: dict[str, Any], notes: list[str]) -> bool:
    """Whether a file of sound has any sound for a line, laid where its `at:` puts it; said in the notes when not."""
    if "seconds" not in dub:
        found = ffmpeg.probe(dub["file"])
        dub["seconds"] = found.duration_s if found is not None and found.duration_s else math.inf
    if clip["b"] > dub["at"] and clip["a"] < dub["at"] + dub["seconds"]:
        return True
    notes.append(f"line {clip['line']}: {dub['file'].name} has no sound at {_when(clip['a'])}-{_when(clip['b'])} "
                 f"(it runs {_when(dub['at'])}-{_when(dub['at'] + dub['seconds'])}): nothing heard")
    return False


def _when(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    seconds = abs(seconds)
    return f"{sign}{int(seconds // 60)}:{seconds % 60:05.2f}"


#: The most a recording's sound is turned up or down to even it with the others of a short, in dB; and the least
#: worth doing, since a decibel is not heard.
EVEN_MOST, EVEN_LEAST = 12.0, 1.0


def loudness(file: Path, first: float, seconds: float) -> float | None:
    """How loud a stretch of a recording's sound is, in LUFS (ebur128's integrated loudness); None when it is silent
    or can't be read."""
    try:
        said = ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-nostats", "-ss", f"{max(first, 0.0):.3f}", "-t",
                          f"{seconds:.3f}", "-i", file, "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-").stderr
    except ffmpeg.FfmpegError:
        return None
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", said or "")
    level = float(found[-1]) if found else None
    return level if level is not None and level > -70 else None


def together(levels: Sequence[tuple[float, float]]) -> float:
    """How loud several stretches are together, in LUFS, from each one's loudness and length (seconds): the power of
    them all, each by how long it is, so a long quiet line counts for more than a short loud one, and a stretch read
    as one line or as nine gives the same."""
    seconds = sum(length for _, length in levels)
    return 10 * math.log10(sum(length * 10 ** (level / 10) for level, length in levels) / seconds)


def _even(heard: list[dict[str, Any] | None], clips: Sequence[dict[str, Any]], notes: list[str],
          progress: Callable[[str], None] | None) -> None:
    """A short cut from several recordings: each recording's sound turned up or down toward the middle of their
    loudness (measured over the lines heard from it), by at most EVEN_MOST dB, so one recorded quietly is not
    quieter than the rest once the whole short is made loud. Nothing with one recording."""
    files = list(dict.fromkeys(h["file"] for h in heard if h is not None))
    if len(files) < 2:
        return
    if progress:
        progress(f"evening out the sound of {len(files)} recordings")
    levels: dict[Path, float] = {}
    for file in files:
        mine = [(loudness(file, c["a"] - h.get("offset", 0.0), c["b"] - c["a"]), c["b"] - c["a"])
                for c, h in zip(clips, heard) if h is not None and h["file"] == file]
        known = [(level, seconds) for level, seconds in mine if level is not None and seconds > 0]
        if known:
            levels[file] = together(known)
    if len(levels) < 2:
        return
    middle = statistics.median(levels.values())
    for file, level in levels.items():
        gain = round(min(max(middle - level, -EVEN_MOST), EVEN_MOST), 1)
        if abs(gain) < EVEN_LEAST:
            continue
        for h in heard:
            if h is not None and h["file"] == file:
                h["gain"], h["why"] = gain, f"{gain:+.0f} dB to even it with the other recordings"
        notes.append(f"{file.name}: turned {'up' if gain > 0 else 'down'} {abs(gain):g} dB to even it with the other "
                     f"recordings ({level:.1f} LUFS, the middle {middle:.1f})")


def _picture(k: int, clip: dict[str, Any], keys: Sequence[dict[str, Any]], spans: Sequence[tuple[float, float, str]],
             paths: dict[str, Any], skip: float, picture: tuple[int, int], window: tuple[int, int],
             size: tuple[int, int], fps: Fraction, source: int | None = None, grade: str = "",
             placed: Any = None, settled: float = 0.0) -> str:
    """One clip's picture, from input `source` (`k` unless given): trimmed, its window moved over it frame by
    frame, the whole picture where it is fitted (placed as `placed` says, `fit.placed`; in the middle unless
    given), at the output's size, then graded (`grade`, ffmpeg filters). With `settled`, its first `settled` seconds
    are the frame there, held (a slide settled after its fade-in), and the picture runs on from it: the line's sound
    and captions are laid on apart, so they play as they are."""
    width, height = picture
    t = f"(in*{fps.denominator}/{fps.numerator})"
    zoom = expression(keys, "zoom", clip["at"], clip["seconds"], t)
    x = expression(keys, "x", clip["at"], clip["seconds"], t)
    y = expression(keys, "y", clip["at"], clip["seconds"], t)
    middles, heights, following, zooms, lifts = _moves(spans, paths)
    fitted = _whole_spans(spans, paths)
    mx, my, f = glide(middles, t, 0.5), glide(heights, t, 0.5), steps(following, t, 0.0)
    closer, lift = steps(zooms, t, 1.0), steps(lifts, t, HEADROOM)
    if closer != "1":
        # A shot zoomed in on a small face: the script's own zoom is on top of it.
        zoom = f"({zoom})*({closer})"
    if clip.get("punch"):
        # A piece shown closer where a filler was taken out (`shorts.fillers`), so the jump reads as a new framing.
        zoom = f"({zoom})*{float(clip['punch']):g}"
    cw, ch = window
    wr, hr = f"({cw}/({zoom}))", f"({ch}/({zoom}))"
    cx = (f"clip(({mx})*{width}+({x})*(({f})*{wr}/2+(1-({f}))*({width}-{wr})/2)\\,{wr}/2\\,{width}-{wr}/2)")
    cy = (f"clip(({f})*(({my})*{height}+({lift})*{hr})+(1-({f}))*{height}/2"
          f"+({y})*(({f})*{hr}/2+(1-({f}))*({height}-{hr})/2)"
          f"\\,{hr}/2\\,{height}-{hr}/2)")
    left, right = f"{cx}-{wr}/2", f"{cx}+{wr}/2"
    top, bottom = f"{cy}-{hr}/2", f"{cy}+{hr}/2"
    warp = (f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':x2='{left}':y2='{bottom}':"
            f"x3='{right}':y3='{bottom}':interpolation=linear:eval=frame")
    hold = f"tpad=start_duration={settled:.3f}:start_mode=clone," if settled > 0 else ""
    head = (f"[{k if source is None else source}:v]trim=start={skip + settled:.3f}:duration={clip['seconds'] - settled:.3f},"
            f"setpts=PTS-STARTPTS,fps={fps.numerator}/{fps.denominator},{hold}scale={width}:{height},format=yuv420p")
    w, h = size
    tail = f"{grade},settb=AVTB[v{k}]" if grade else f"settb=AVTB[v{k}]"
    if not fitted:
        return f"{head},{warp},scale={w}:{h},setsar=1,{tail}"
    when = "+".join(f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in fitted)
    if placed is None:
        placed = _placed(picture, size)
    cut = f"crop={placed.crop[2]}:{placed.crop[3]}:{placed.crop[0]}:{placed.crop[1]}," if placed.crop else ""
    # Around the whole picture, a blur of it; around content cut out of a slide, the slide's own background.
    under = (f"crop=2:2:{placed.fill[0]}:{placed.fill[1]},scale={w}:{h}" if placed.fill
             else f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=24:2")
    return (f"{head},split=3[p{k}][q{k}][r{k}];[p{k}]{warp},scale={w}:{h},setsar=1[f{k}];"
            f"[q{k}]{under}[b{k}];"
            f"[r{k}]{cut}scale={placed.width}:{placed.height}[w{k}];"
            f"[b{k}][w{k}]overlay={placed.x}:{placed.y},setsar=1[fit{k}];"
            f"[f{k}][fit{k}]overlay=0:0:enable='{when}',setsar=1,{tail}")


def _moves(spans: Sequence[tuple[float, float, str]], paths: dict[str, Any]) -> tuple[list, list, list, list, list]:
    """How a clip's frame moves, in its own seconds: where its middle is across and down the picture (from, value,
    eased), whether it follows someone (1) or sits in the middle (0), how far it is zoomed in on a small face, and
    the headroom above a face (from, value)."""
    middles, heights, following, zooms, lifts = [], [], [], [], []
    for a, b, who in spans:
        if who in ("wide", "fit", "centre"):
            middles.append((a, 0.5, False))
            heights.append((a, 0.5, False))
            following.append((a, 0.0))
            zooms.append((a, 1.0))
            continue
        held = paths[who]
        following.append((a, 1.0))
        lifts.append((a, held.get("raise", HEADROOM)))
        middles += _within(held["x"], a, b)
        heights += _within(held["y"], a, b)
        zooms += [(at, z) for at, z, _ in _within([(at, z, False) for at, z in held["zoom"]], a, b)]
    return middles, heights, following, zooms, lifts


def _steps_at(points: Sequence[tuple[float, float]], t: float, default: float) -> float:
    """`steps` read at `t`, in Python."""
    kept = [p for n, p in enumerate(points) if n == 0 or abs(p[1] - points[n - 1][1]) > 1e-9]
    if not kept:
        return default
    return float(kept[bisect.bisect_right([at for at, _ in kept[1:]], t)][1])


def _glide_at(points: Sequence[tuple[float, float, Any]], t: float, default: float, over: float = EASE) -> float:
    """`glide` read at `t`, in Python: the same pieces, each a value or a move between two."""
    pieces: list[tuple[float, Any, str | None]] = []
    before, since = None, None

    def towards(start: float, value: float, at: float, length: float, smooth: bool) -> Callable[[float], float]:
        def at_t(when: float) -> float:
            p = min(max((when - at) / length, 0.0), 1.0)
            return start + (value - start) * (p * p * (3 - 2 * p) if smooth else p)
        return at_t

    for n, (at, value, eased) in enumerate(points):
        following = points[n + 1][0] if n + 1 < len(points) else math.inf
        if eased == "linear" and before is not None and since is not None and abs(value - before) > 1e-9 and at > since:
            if pieces and pieces[-1][0] >= since:
                pieces.pop()
            pieces.append((since, towards(before, value, since, at - since, False), None))
            pieces.append((at, float(value), f"{value:.6g}"))
            before, since = value, at
            continue
        if eased and before is not None and abs(value - before) > 1e-9 and following > at:
            span = min(over, following - at)
            pieces.append((at, towards(before, value, at, span, True), None))
            if at + span < following:
                pieces.append((at + span, float(value), f"{value:.6g}"))
        elif not pieces or pieces[-1][2] != f"{value:.6g}":
            pieces.append((at, float(value), f"{value:.6g}"))
        before, since = value, at
    if not pieces:
        return default
    chosen = pieces[bisect.bisect_right([at for at, _, _ in pieces[1:]], t)][1]
    return chosen(t) if callable(chosen) else chosen


#: How often the frame of a short is read to say where it is on its source, in seconds of the short.
FRAME_EVERY = 0.5


def frame_boxes(clip: dict[str, Any], keys: Sequence[dict[str, Any]], spans: Sequence[tuple[float, float, str]],
                paths: dict[str, Any], picture: tuple[int, int], window: tuple[int, int],
                placed: Any = None) -> list[tuple[float, list[float]]]:
    """The part of its source a clip's picture shows, as (seconds into the clip, [x, y, w, h] in fractions of the
    source), read every FRAME_EVERY seconds and where it changes, from the same moves its picture is made with
    (`_picture`): what a short's notes say is its `frame` (docs/MEDIA-NOTES.md). Keys a straight line between their
    neighbours would give are left out."""
    width, height = picture
    middles, heights, following, zooms, lifts = _moves(spans, paths)
    fitted = _whole_spans(spans, paths)
    whole = [0.0, 0.0, 1.0, 1.0]
    if placed is not None and getattr(placed, "crop", None):
        cx, cy, cw, ch = placed.crop
        whole = [cx / width, cy / height, cw / width, ch / height]
    seconds = clip["seconds"]
    times = {round(k * FRAME_EVERY, 3) for k in range(int(seconds / FRAME_EVERY) + 1)}
    times |= {round(a, 3) for a, _, _ in spans} | {round(at, 3) for at, *_ in middles if 0 <= at <= seconds}
    times |= {round(b - 1e-3, 3) for _, b, _ in spans if b > 1e-3}
    times |= {round(seconds, 3)}
    punch = float(clip.get("punch") or 1.0)
    out = []
    for t in sorted(x for x in times if 0 <= x <= seconds):
        if any(a <= t <= b for a, b in fitted):
            box = list(whole)
        else:
            zoom = float(value_at(keys, "zoom", clip["at"] + t)) * _steps_at(zooms, t, 1.0) * punch
            x, y = float(value_at(keys, "x", clip["at"] + t)), float(value_at(keys, "y", clip["at"] + t))
            f = _steps_at(following, t, 0.0)
            mx, my = _glide_at(middles, t, 0.5), _glide_at(heights, t, 0.5)
            lift = _steps_at(lifts, t, HEADROOM)
            wr, hr = window[0] / zoom, window[1] / zoom
            cx = mx * width + x * (f * wr / 2 + (1 - f) * (width - wr) / 2)
            cx = min(max(cx, wr / 2), width - wr / 2)
            cy = f * (my * height + lift * hr) + (1 - f) * height / 2 + y * (f * hr / 2 + (1 - f) * (height - hr) / 2)
            cy = min(max(cy, hr / 2), height - hr / 2)
            box = [(cx - wr / 2) / width, (cy - hr / 2) / height, wr / width, hr / height]
        box = [min(max(v, 0.0), 1.0) for v in box]
        box[2], box[3] = min(box[2], 1.0 - box[0]), min(box[3], 1.0 - box[1])
        out.append((t, [round(v, 6) for v in box]))
    kept: list[tuple[float, list[float]]] = []
    for n, (t, box) in enumerate(out):
        if 0 < n < len(out) - 1 and kept:
            t0, b0 = kept[-1]
            t1, b1 = out[n + 1]
            share = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            if all(abs(b0[i] + (b1[i] - b0[i]) * share - box[i]) < 1e-3 for i in range(4)):
                continue
        kept.append((t, box))
    return kept


def _whole_spans(spans: Sequence[tuple[float, float, str]], paths: dict[str, Any]) -> list[tuple[float, float]]:
    """Where a clip shows the whole picture, (from, to) in its own seconds: where it follows `wide` or `fit`, and the
    shots framed whole (no face) where it follows someone."""
    out: list[tuple[float, float]] = []
    for a, b, who in spans:
        if who in ("wide", "fit"):
            out.append((a, b))
        elif who != "centre" and who in paths:
            out += [(max(fa, a), min(fb, b)) for fa, fb in paths[who]["fit"] if min(fb, b) > max(fa, a)]
    return out


def _placed(picture: tuple[int, int], size: tuple[int, int], how: str = "middle", box: Any = None,
            fill: Any = None) -> Any:
    from .fit import placed

    return placed(picture, size, how or "middle", box, fill)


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


def _sound(k: int, sound: dict[str, Any], skip: float, source: int | None = None, gain: float = 0.0,
           name: str | None = None) -> str:
    """One clip's sound, from input `source` (`k` unless given): its stretch, turned up or down by `gain` dB, faded
    at each end as its joins say, placed where it is heard, as `[a{k}]` (or `[{name}]`)."""
    chain = [f"[{k if source is None else source}:a:0]atrim=start={max(skip, 0.0):.3f}:duration={sound['seconds']:.3f}",
             "asetpts=PTS-STARTPTS", "aresample=48000", "aformat=channel_layouts=stereo"]
    if gain:
        chain.append(f"volume={gain:g}dB")
    if sound["fade_in"] > 0:
        chain.append(f"afade=t=in:st=0:d={sound['fade_in']:.3f}:curve=qsin")
    if sound["fade_out"] > 0:
        chain.append(f"afade=t=out:st={max(sound['seconds'] - sound['fade_out'], 0):.3f}:d={sound['fade_out']:.3f}"
                     ":curve=qsin")
    chain.append(f"adelay=delays={round(sound['at'] * 1000)}:all=1")
    return ",".join(chain) + f"[{name or f'a{k}'}]"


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


def caption_style(made: dict[str, Any], clip: dict[str, Any]) -> str:
    """The caption style a line is shown in: its own `caption:`, else the script's `[captions]`."""
    return clip.get("caption") or made["captions"].get("style", "pop")


def caption_pieces(made: dict[str, Any], clips: Sequence[dict[str, Any]] | None = None,
                   kind: str | None = None) -> list[tuple[float, float, str]]:
    """Each line's words in pieces, timed in the short by when their words were said (or by their letters); what
    a trim takes off is gone. `clips` (all, unless given) in style `kind` (the script's, unless given)."""
    most = CAPTION_WORDS.get(kind or made["captions"].get("style", "pop"), 3)
    out = []
    for clip in made["clips"] if clips is None else clips:
        shown = captioned(clip)
        words, said = [w for w, _, _ in shown], [(a, b) for _, a, b in shown]
        if not words:
            continue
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


def caption_words(made: dict[str, Any], clips: Sequence[dict[str, Any]] | None = None,
                  kind: str | None = None) -> list[Any]:
    """Each line's words a few at a time, one caption a word as it is said (constructive_media.captions), timed
    in the short; what a trim takes off is gone. `clips` (all, unless given) in style `kind` (the script's, unless
    given)."""
    from .. import captions as drawn

    style = made["captions"]
    kind = kind or style.get("style", "pop")
    out = []
    for clip in made["clips"] if clips is None else clips:
        placed = [{"start": clip["at"] + a - clip["a"], "end": clip["at"] + b - clip["a"], "text": w}
                  for w, a, b in captioned(clip)]
        for caption in drawn.captions(placed, style=kind, start=clip["at"], end=clip["at"] + clip["seconds"],
                                      max_words=CAPTION_WORDS.get(kind, 3), max_chars=CAPTION_LETTERS,
                                      uppercase=bool(style.get("upper", kind == "card"))):
            out.append(drawn.Caption(round(caption.start + clip["at"], 3), round(caption.end + clip["at"], 3),
                                     caption.lines, caption.said))
    return out


def band_at(made: dict[str, Any], at: float, size: tuple[int, int], tall: float) -> float | None:
    """Where captions `tall` pixels high go at `at` seconds into the short, as a share of its height: in the larger
    band beside the whole picture (`fit.band`) when the line playing then shows it whole; else None (as written)."""
    from .fit import band, spans_at

    playing = [c for c in made["clips"] if c["at"] <= at + 1e-6]
    if not playing:
        return None
    clip = playing[-1]
    whole = clip.get("whole")
    if not whole or not spans_at(whole["spans"], at - clip["at"] + 1e-3):
        return None
    return band(whole["placed"], size, tall)


def _colour(hex_: str | None, default: tuple[int, int, int]) -> tuple[int, int, int]:
    if not hex_:
        return default
    return tuple(int(hex_.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _caption_track(made: dict[str, Any], size: tuple[int, int], work: Path, font: str | Path | None) -> Path:
    """The captions, the shade under them, and the overlays and the name cards over them, as one track of
    pictures."""
    from .. import captions as drawn
    from . import overlay_track

    style = made["captions"]
    width, height = size
    named = style.get("font") or (str(font) if font else None)
    try:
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
        # Each line in its own style (`caption:`), else the script's; a style's lines drawn as that style draws them.
        own = any(clip.get("caption") for clip in made["clips"])
        styles = list(dict.fromkeys(caption_style(made, clip) for clip in made["clips"]))
        shown: list[tuple[float, float, Any]] = []
        shaded: list[tuple[float, float]] = []
        strength = None
        for each in styles:
            if each == "off":
                continue
            mine = [clip for clip in made["clips"] if caption_style(made, clip) == each]
            dark = style.get("shade", each == "chip")
            if dark:
                strength = drawn.SHADE if dark is True else float(dark)
                shaded += [(clip["at"], clip["at"] + clip["seconds"]) for clip in mine]
            shown += _drawn(made, mine, each, size, font, named, accent)
        under = drawn.shading(width, height, strength) if strength else None
        return overlay_track(shown, made["seconds"], size, work, under=under, over=over,
                             shaded=shaded if own else None)
    except drawn.CaptionError as error:
        raise EditError(str(error)) from None


def _drawn(made: dict[str, Any], clips: Sequence[dict[str, Any]], kind: str, size: tuple[int, int],
           font: str | Path | None, named: str | None, accent: str) -> list[tuple[float, float, Any]]:
    """The captions of `clips` in style `kind`, each with how it is drawn: a word at a time on a card or a chip
    (constructive_media.captions), or a few words at a time (`pop`, `lines`), in the larger band beside a picture
    shown whole when no `at:` was written."""
    from .. import captions as drawn
    from . import caption_drawers

    style = made["captions"]
    width, height = size
    if kind in ("card", "chip"):
        looks = drawn.look(width, height, style=kind, font=named, size=style.get("size"),
                           colour=style.get("colour"), highlight=accent, box=style.get("box") or drawn.WHITE,
                           at=style.get("at"), shade=0)
        banded: dict[float, Any] = {}

        def looked(start: float) -> Any:
            """The captions' look at a moment: in the band beside the whole picture, when it is shown whole there
            and no `at:` was written."""
            where = None if "at" in style else band_at(made, start, size, looks.size)
            if where is None:
                return looks
            if where not in banded:
                banded[where] = drawn.Look(**{**looks.__dict__, "at": where})
            return banded[where]

        return [(c.start, c.end, (lambda c=c, chosen=looked(c.start): drawn.draw(c, width, height, chosen)))
                for c in caption_words(made, clips, kind)]
    pieces = caption_pieces(made, clips, kind)
    if "at" not in style:
        tall = float(style.get("size") or max(28, int(width * 0.078)))
        pieces = [(a, b, words, *([where] if (where := band_at(made, a, size, tall)) is not None else []))
                  for a, b, words in pieces]
    return caption_drawers(pieces, size,
                           style.get("font") if style.get("font") and Path(str(style["font"])).is_file() else font,
                           px=style.get("size"), colour=_colour(style.get("colour"), (255, 255, 255)),
                           highlight=_colour(style.get("highlight"), None) if style.get("highlight") else None,
                           at=drawn.place(style["at"]) if "at" in style else None, upper=bool(style.get("upper")))


# ------------------------------------------------------------------------------------------- writing


def write(target: str | Path, *, video: str | Path, chosen: dict[str, Any], characters: dict[str, Any],
          aspect: str, size: tuple[int, int], loud: float, captions: bool, framing: str, note: str = "",
          font: str | Path | None = None, shots: Sequence[Any] | None = None, picture: tuple[int, int] | None = None,
          window: tuple[float, float] | None = None, heard: Sequence[dict[str, Any]] | None = None,
          marks: Sequence[str] = (), look: str | Path | None = None, notes: Sequence[str] = (),
          absolute: bool = False) -> Path:
    """The script of a short `media shorts` made: its lines, framing, captions and output, to edit and make
    again with `media shorts render`. `marks` are written after its `[output]` (a `[grade log]`), then `[look
    LOOK]` (named from the script's folder), whose captions are used in place of the plain ones; `notes` go in its
    head.

    With `shots` (`shots.Shot`, in seconds from the short's start in the recording), the short was framed shot
    by shot, and that is written out so it can be edited: a line is split where the recording cuts, and each
    line says its own framing in plain numbers (`follow:fit`, or `follow:centre` with `zoom:` and `offset:`),
    with a note above the first line of each shot saying why. `picture` and `window` are the recording's size
    and the frame's, before any zoom; `heard` the recording's words, to split a line between them.

    A short stitched from spans (`chosen["spans"]`, as `editor` chooses them) is written span by span, in the
    order chosen, `[cut]` between them, each span's lines in time order; its framing is the script's `[frame]`.
    `chosen["told"]` are notes for its head, such as what an editor changed of what it chose. The recording is named
    relative to the script, or by its whole path with `absolute`, for a script that may be moved."""
    from ..conv.plugins import name_in_source
    from ..conv.written import _MARKUP, _clock

    target = Path(target)
    # Relative to the script, as the recording was named (a link is kept as a link).
    where = os.path.abspath(Path(video).expanduser()) if absolute else \
        os.path.relpath(os.path.abspath(Path(video).expanduser()), os.path.abspath(target.parent))
    # Following whoever is talking is written as each line following its own speaker, by name.
    speaking = framing == "speaker"
    follow = {"face": "faces", "group": "group", "middle": "centre", "fit": "fit"}.get(framing, "faces")
    said = {line["who"] for line in chosen["lines"]}
    out = [f"# {chosen['title']}: a short cut from {Path(video).name} by `media shorts`."]
    if note:
        out.append(f"# {note}")
    out += [f"# {told}" for told in chosen.get("told") or ()]
    out += [f"# {told}" for told in notes]
    out += [f"# Edit it and make it again: media shorts render {target.name} {target.with_suffix('.mp4').name}",
            "@characters"]
    for who in sorted(said):
        persona = (characters.get(who) or {}).get("persona") or who.lower()
        out.append(f"{who}: {{ persona: {persona} }}")
    shape = aspect if aspect in SIZES or aspect == "original" else "9:16"
    out += ["---", f"[source {name_in_source(where)}]",
            f"[output {shape} size:{size[0]}x{size[1]} loud:{loud:g}]", *marks, *head_captions(target, captions, font, look)]
    if not shots or len(chosen.get("spans") or ()) > 1:
        out.append(f"[frame follow:{follow}]")
    # A short stitched from spans (`editor`): each span's lines in time order, the spans in the order chosen,
    # `[cut]` between them.
    spans = chosen.get("spans") or [{"lines": chosen["lines"]}]
    for number, span in enumerate(spans, start=1):
        if len(spans) > 1:
            if number > 1:
                out.append("[cut]")
            out.append(f"# span {number} of {len(spans)}: {_clock(span['start'])}-{_clock(span['end'])}"
                       + (f", sentences {span['first']}-{span['last']}" if "first" in span else ""))
        entries: list[dict[str, Any]] = []
        reached = -math.inf
        for line in sorted(span["lines"], key=lambda l: l["start"]):
            words = re.sub(r"\s+", " ", line["text"].translate(_MARKUP)).strip()
            if line["end"] <= reached:
                entries.append({"note": f"{line['who']}, said over the line before "
                                        f"({_clock(line['start'])}-{_clock(line['end'])}): {words}"})
                continue
            entries.append({"who": line["who"], "start": line["start"], "end": line["end"],
                            "in": reached if line["start"] < reached else None, "words": words.split()})
            reached = max(reached, line["end"])
        if shots and len(spans) == 1:
            origin = chosen["start"]
            placed = [(origin + s.start, origin + s.end, s) for s in shots]
            for _, at, _ in placed[:-1]:
                _split(entries, at, heard)
            entries = _framed(entries, placed, picture or (1920, 1080), window or (608, 1080))
        for entry in entries:
            if "note" in entry:
                out.append(f"# {entry['note']}")
                continue
            trim = f", in:{_clock(entry['in'])}" if entry["in"] is not None else ""
            how = f", follow:{entry['who']}" if speaking else entry.get("framing", "")
            out.append(f"{entry['who']}[start:{_clock(entry['start'])}, end:{_clock(entry['end'])}{trim}{how}]: "
                       + " ".join(entry["words"]))
    text = "\n".join(out) + "\n"
    # A script edited by hand is not written over: it is kept beside the new one.
    if target.is_file() and target.read_text(encoding="utf-8") != text:
        target.replace(target.with_name(target.stem + ".before.conv"))
    target.write_text(text, encoding="utf-8")
    return target


def head_captions(target: Path, captions: bool, font: str | Path | None, look: str | Path | None) -> list[str]:
    """A written short's `[look]` and `[captions]`: the look, named from the script's folder, and its captions, or
    the plain ones; `[captions off]` without captions, whatever the look says."""
    from ..conv.plugins import name_in_source

    out = []
    if look is not None:
        where = os.path.relpath(os.path.abspath(Path(look).expanduser()), os.path.abspath(Path(target).parent))
        out.append(f"[look {name_in_source(where)}]")
    fonted = f' font:"{Path(font).expanduser().resolve()}"' if font else ""
    if not captions:
        out.append("[captions off]")
    elif look is None:
        out.append(f"[captions pop{fonted}]")
    elif fonted:
        out.append(f"[captions{fonted}]")
    return out


def _played(entry: dict[str, Any]) -> float:
    return entry["in"] if entry["in"] is not None else entry["start"]


def _split(entries: list[dict[str, Any]], at: float, heard: Sequence[dict[str, Any]] | None) -> None:
    """A cut in the recording at `at` (seconds in it), made a boundary between lines: a line it falls in is
    split between the words either side of it. When it falls before a line's first word is half said, or after
    its last, the line next to it is lengthened to meet it instead (or, at the short's start or end, the
    silence before or after the line is trimmed), so no word is cut in two. Where none of that can be done,
    the line is left whole."""
    rows = [n for n, e in enumerate(entries) if "note" not in e]
    for place, n in enumerate(rows):
        row = entries[n]
        before = entries[rows[place - 1]] if place else None
        after = entries[rows[place + 1]] if place + 1 < len(rows) else None
        start = _played(row)
        if after is not None and after["in"] is None and row["end"] <= at <= after["start"] \
                and after["start"] - row["end"] <= BRIDGE:
            after["start"] = at          # a cut in a pause played through: the next line starts at it
            return
        if not start < at < row["end"]:
            continue
        said = timed(row["words"], row["start"], row["end"], heard)
        first = sum(1 for a, b in said if (a + b) / 2 < at)
        if 0 < first < len(row["words"]):
            entries[n:n + 1] = [{**row, "end": at, "words": row["words"][:first]},
                                {**row, "start": at, "in": None, "words": row["words"][first:]}]
        elif first == 0 and row["in"] is None:
            if before is not None and before["in"] is None and 0 <= start - before["end"] <= BRIDGE:
                before["end"], row["start"] = at, at
            elif before is None and said and at <= said[0][0]:
                row["start"] = at
        elif first == len(row["words"]) and row["in"] is None:
            if after is not None and after["in"] is None and 0 <= after["start"] - row["end"] <= BRIDGE:
                row["end"], after["start"] = at, at
            elif after is None and said and at >= said[-1][1]:
                row["end"] = at
        return


def _framed(entries: list[dict[str, Any]], placed: Sequence[tuple[float, float, Any]], picture: tuple[int, int],
            window: tuple[float, float]) -> list[dict[str, Any]]:
    """Each line given the framing of the shot it plays in, in plain numbers, with a note before the first
    line of each shot."""
    from . import shots as shooting
    from ..conv.written import _clock

    out, last = [], None
    rows = [e for e in entries if "note" not in e]
    for place, entry in enumerate(rows):
        start = _played(entry)
        following = rows[place + 1] if place + 1 < len(rows) else None
        end = entry["end"]
        if following is not None and following["in"] is None and 0 <= following["start"] - end <= BRIDGE:
            end = following["start"]          # the pause played through is this line's picture too
        number = max(range(len(placed)), key=lambda k: min(end, placed[k][1]) - max(start, placed[k][0]))
        a, b, shot = placed[number]
        if number != last:
            entry["shot"] = (f"shot {number + 1} of {len(placed)} ({_clock(a)}-{_clock(b)}): "
                             + (f"the whole picture ({shot.why or 'no face'})" if shot.how == "fit" else shot.why))
            last = number
        # A move in the pause played through after the line: the line is made to run to the next one, so the
        # move can be written on it (a key falls within its line).
        if any(entry["end"] < a - shot.start + at < end for at, _, _ in shot.path[1:]):
            entry["end"] = end
        entry["framing"] = _framing(shot, a, start, entry["end"] - start, picture, window, shooting)
    # Notes about lines said over others stay where they were; each shot's note goes before its first line.
    for entry in entries:
        if "note" not in entry and "shot" in entry:
            out.append({"note": entry.pop("shot")})
        out.append(entry)
    return out


def _framing(shot: Any, origin: float, start: float, seconds: float, picture: tuple[int, int],
             window: tuple[float, float], shooting: Any) -> str:
    """A line's framing as written on it: `, follow:fit`, or `, follow:centre, zoom:Z, offset:X/Y`, with the
    offset as keys at seconds into the line when the frame eases to someone who walked out of it."""
    first = shooting.literal(shot, picture, window)
    if first["follow"] == "fit":
        return ", follow:fit"
    keys = []
    for at, x, y in shot.path:
        place = shooting.literal(shot, picture, window, (at, x, y))
        when = round(origin - shot.start + at - start, 2) if keys or at > shot.start else 0.0
        when = 0.0 if when <= 0 else when
        if keys and when <= 0:
            keys = []
        if keys and when + 0.05 > seconds:
            break
        if keys:
            keys.append((when, keys[-1][1], keys[-1][2]))          # held until it moves ...
            keys.append((round(min(when + EASE, seconds), 2), place["x"], place["y"]))   # ... then eased there
        else:
            keys.append((0.0, place["x"], place["y"]))
    kept: list[tuple[float, float, float]] = []
    for key in keys:
        if not kept or key[0] > kept[-1][0]:
            kept.append(key)
    keys = kept
    if len(keys) == 1:
        offset = f"{_n(keys[0][1])}/{_n(keys[0][2])}"
    else:
        offset = " ".join(f"{_n(x)}/{_n(y)}@{_n(at)}" for at, x, y in keys)
    return f", follow:centre, zoom:{_n(first['zoom'])}, offset:{offset}"


def _n(value: float) -> str:
    return f"{round(value, 2):g}"


# ------------------------------------------------------------------------------------------- encoding

#: The encoder a short is made with unless another is named: software, the same on every machine.
ENCODER = "libx264"
#: The video encoders a short may be made with, and ffmpeg's arguments for each: for a short, and for its small copy.
#: The hardware ones leave the processor to the filters that frame and caption a short.
ENCODERS = {
    "libx264": (["-c:v", "libx264", "-preset", "fast", "-crf", "20"],
                ["-c:v", "libx264", "-preset", "fast", "-crf", "26"]),
    "h264_videotoolbox": (["-c:v", "h264_videotoolbox", "-q:v", "65", "-allow_sw", "1"],
                          ["-c:v", "h264_videotoolbox", "-q:v", "50", "-allow_sw", "1"]),
}


def encoder_of(named: str | None) -> str:
    """The encoder `named` (`ENCODERS`): `auto` is the first of them this machine's ffmpeg has, hardware first;
    none is libx264."""
    if not named:
        return ENCODER
    if named == "auto":
        return next((n for n in ffmpeg.h264_candidates() if n in ENCODERS), ENCODER)
    if named not in ENCODERS:
        raise EditError(f"a short is encoded with {' or '.join(ENCODERS)} (or auto), not {named}")
    if named != ENCODER and named not in ffmpeg.encoders():
        raise EditError(f"this machine's ffmpeg has no {named}; auto picks one it has")
    return named


def _decoded(inputs: Sequence[Any]) -> list[Any]:
    """ffmpeg's inputs, each recording read through the machine's video decoder (`-hwaccel auto`): a picture it
    cannot decode is read in software, as before."""
    out: list[Any] = []
    for k, item in enumerate(inputs):
        if item == "-i" and k + 1 < len(inputs) and str(inputs[k + 1]).lower().endswith(VIDEO_FILES):
            out += ["-hwaccel", "auto"]
        out.append(item)
    return out


#: The recordings read through the video decoder with `hardware`: pictures, not sound or captions.
VIDEO_FILES = (".mp4", ".mov", ".m4v", ".mkv", ".mts", ".mxf", ".avi", ".webm")


# ------------------------------------------------------------------------------------------- a small copy

#: How wide the small copy of a short is, to send to a phone.
PREVIEW_WIDTH = 540


def preview_of(video: str | Path) -> Path:
    """Where a short's small copy goes: X.small.mp4 beside X.mp4."""
    video = Path(video).expanduser()
    return video.with_name(f"{video.stem}.small.mp4")


def preview(video: str | Path, *, width: int = PREVIEW_WIDTH, encoder: str | None = None) -> Path:
    """A small copy of a short beside it, `width` wide (`preview_of`): quick to send and to look at. `encoder` is as
    `render` takes it; one that fails gives way to libx264."""
    video = Path(video).expanduser()
    target = preview_of(video)
    part = target.with_name(f".{target.stem}.part.mp4")
    encoding = encoder_of(encoder)
    try:
        for how in dict.fromkeys((encoding, ENCODER)):
            try:
                ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", video,
                           "-vf", f"scale={width}:-2", *ENCODERS[how][1],
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", part)
                break
            except ffmpeg.FfmpegError:
                if how == ENCODER:
                    raise
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    try:
        from . import noted

        noted.copy(target, video)          # the same origin as the short's: its picture, smaller
    except Exception:  # noqa: BLE001 - a small copy is made whether or not its notes can be written
        pass
    return target
