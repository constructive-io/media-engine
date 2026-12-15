"""A page to watch a short on while its script is edited, and to say what is wrong with a piece of it.

    media shorts edit SHORT.conv

The page shows the pieces the script stitches together, in order and to scale: each placed line with its recording,
where it starts and ends, who says it and its words, and the `[cut]` or `[join]` written before it. Play plays the
cut straight from the recordings, in the browser, with nothing made first: each piece from where it starts to where
it ends, then the next. Captions, grades, dissolves, J-cuts and fillers taken out are the render's
(`media shorts render`), and are not shown.

Over the picture is the short's window: the part of the recording the short shows. Where it is drawn is read from
the function the render's own notes are made with (`edit.frame_boxes`, through `shown`), never worked out again on
the page, so it is the window the render cuts out. A line the render frames when it is made (on the faces, a group,
a person) has no window until then, and the page says so; `work_out` runs what `media shorts frame` does, which
writes those windows into the script.

A piece is changed on the page, by hand, and the change is written into the script, the rest of the file left as
it is:

- **framed**: its window dragged or zoomed is `follow:centre` with the `zoom:` and `offset:` that put it there
  (`framing_of`, the other way round from `shown`); where a move ends is set apart from where it starts
  (`zoom:1->1.3`); or it follows the faces, a group, the whole picture or a character. The keys among a line's words
  are never touched, and every other piece is framed as it was (`pinned`: a key holds until the next);
- **trimmed**: where it starts and ends. Inside the line's `start:` and `end:` that is its `in:` and `out:`, as the
  format trims a line; past them, `start:` or `end:` moves;
- **dropped**: its line becomes a comment, `# dropped: LINE`, which the page lists and can bring back;
- **moved**: to another place, changing places with each piece on the way. The marks between them stay where they
  are; a `[source]` between them is kept true by writing `source:FILE` on each line, and a `[camera]`, `[sound]`,
  `[grade]` or `[look]` between them is a reason to move it by hand instead.

What is written is read back with the format's own reader before the file is replaced (through a file beside it,
renamed over it), so a change that would leave a script that cannot be made is refused, and the file is as it was.
The last changes can be undone while the file is as the page left it.

What is said of a piece is a note (docs/MEDIA-NOTES.md), a thumb up or down, a comment, or both, in one of two
places:

- **this cut only**: in the notes file beside the script, `SHORT.conv.media-notes.json`. It is about this cut and
  goes no further.
- **this footage, always**: in the notes of the recording the piece is cut from, over the stretch of it the piece
  uses, where the next cut from that footage reads it; and, when asked, the whole recording turned down (the same
  note `media view` writes for a file turned down).

Every note says which script, which line and which choice (`context`), so it is clear what it was about.

The page itself is built from `apps/pages` and kept, built, beside this file (`cutpage/`): nothing but the standard
library is needed to serve it. Served on 127.0.0.1 only, to a browser that asks for it by that name. Everything that
changes something must carry the token the page was given. Only the recordings the script names are sent, each
asked for by its number, and the page's own files by their exact names.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import webbrowser
from collections import Counter
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ..notes import paths, store
from ..notes.model import Note, NotesError
from ..notes.view import view
from ..settings import Settings
from . import ShortsError
from .edit import BRIDGE, SIZES

#: The page, as it is built from apps/pages (`pnpm --filter pages build`): `index.html`, and beside it the files it
#: names, in `assets/`.
PAGE = Path(__file__).with_name("cutpage")
#: What each kind of file in it is sent as.
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".png": "image/png", ".map": "application/json"}
#: The page's port: `media view` has 8791 and `media shorts review` 8793.
PORT = 8794
#: How a dropped line is kept in the script: a comment the page knows, and anyone can undo by hand.
DROPPED = "# dropped: "
#: The shortest a piece may be trimmed to, in seconds.
SHORTEST = 0.05
#: The choices of an edit a note may be about (`context.decision`, docs/MEDIA-NOTES.md).
DECISIONS = ("span", "opening", "ending", "camera", "frame", "aspect", "look", "sound", "caption", "music", "order",
             "length")
#: The label of the `moment` a thumb is: `sign` 1 up, -1 down. With no stretch it is the whole file picked or turned
#: down, as `media view` writes it.
PICK = "pick"
#: The marks that hold for the lines after them: a line moved past one would be cut, seen, heard or coloured otherwise.
HOLDING = ("camera", "sound", "grade", "look")
#: How much of a file is sent at once when a browser asks for a part of it.
CHUNK = 1 << 20
#: What a line's framing is made of, as the format's keys name it.
FRAMING = ("follow", "zoom", "x", "y")
#: How close a line may be zoomed, as the format allows.
ZOOMS = (1.0, 8.0)
#: The decimal places a zoom or an offset is written with: a window dragged on a recording 1920 wide is then written
#: to within half a pixel of where it was left.
PLACES = 3
#: How often a window that moves through a piece is read for the page, in seconds.
WINDOW_EVERY = 0.1

_PLACED = re.compile(r"(\s*[A-Z][A-Z0-9_]*)\[([^\]]*)\]")


class CutError(ShortsError):
    """Something the page asked for that cannot be done, in words."""


# ------------------------------------------------------------------------------------------------ the script, read


def clock(seconds: float) -> str:
    """A time as a script writes it: seconds, or m:ss, to the millisecond and no longer than it needs to be."""
    minutes, thousandths = divmod(int(round(float(seconds) * 1000)), 60000)
    rest = thousandths / 1000
    said = f"{minutes}:{rest:06.3f}" if minutes else f"{rest:.3f}"
    return said.rstrip("0").rstrip(".") if "." in said else said


def rows(text: str) -> list[list[str]]:
    """The script's lines as written, each with its own line end, numbered as the reader numbers them (from 1)."""
    out = []
    for raw in re.split(r"(?<=\n)", text):
        body = raw.rstrip("\n")
        end = raw[len(body):]
        if body.endswith("\r"):
            body, end = body[:-1], "\r" + end
        out.append([body, end])
    return out


def _joined(lines: list[list[str]]) -> str:
    return "".join(body + end for body, end in lines)


def _dropped(body: str) -> str | None:
    """The line a dropped line was, or None for any other line."""
    said, mark = body.strip(), DROPPED.strip()
    return (said[len(mark):].strip() or None) if said.startswith(mark) else None


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _pieces(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    """The placed lines of a script that was read, in order, each with what is in force where it is written: its
    recording, camera and sound, the join before it, and the framing its keys leave. Then what `[output]` says, and
    the lines that are not placed."""
    source = take = camera = sound = None
    join: dict[str, Any] | None = None
    framing: dict[str, Any] = {"follow": None, "zoom": 1.0, "x": 0.0, "y": 0.0}
    output: dict[str, Any] = {}
    out: list[dict[str, Any]] = []
    unplaced: list[str] = []
    for item in items:
        if item["type"] == "mark":
            kind, data = item["kind"], item["data"]
            if kind == "source":
                source, take, sound = data.get("file"), data.get("take"), None
            elif kind == "camera":
                camera = data.get("camera")
            elif kind == "sound":
                sound = data.get("sound")
            elif kind in ("cut", "join"):
                join = {"kind": data.get("kind", "cut"), "line": item["line"],
                        **{key: data[key] for key in ("way", "for", "lead", "trail") if key in data}}
            elif kind == "frame":
                for key in framing:
                    if isinstance(data.get(key), (int, float, str)):
                        framing[key] = data[key]
            elif kind == "output":
                output.update(data)
            continue
        if item["type"] != "line":
            continue
        o = item["overrides"]
        if "start" not in o or "end" not in o:
            unplaced.append(f"line {item['line']}: a line in a short says where it was said (`start:` and `end:`)")
            continue
        for key in item.get("keys", []):
            # What the line's framing begins as: enough to draw the window roughly.
            if key["at"] == {"seconds": 0} and isinstance(key["value"], (int, float, str)):
                framing[key["property"]] = key["value"]
        own = o.get("source")
        words = " ".join(str(s.get("shown") or s["text"]) for s in item["segments"] if s["type"] == "text")
        a, b = float(o.get("in", o["start"])), float(o.get("out", o["end"]))
        out.append({"line": item["line"], "who": item["speaker"], "words": " ".join(words.split()),
                    "start": float(o["start"]), "end": float(o["end"]), "a": a, "b": b,
                    "source": own if own is not None else (f"take:{take}" if take is not None else source),
                    "own": own is not None, "take": None if own is not None else take,
                    "camera": o.get("camera", camera), "sound": None if own is not None else o.get("sound", sound),
                    "join": join, "framing": dict(framing), "dropped": False})
        join = None
    return out, output, unplaced


def read(text: str, source: str | None = None) -> dict[str, Any]:
    """A script as the page shows it: its pieces in the order written, the dropped ones among them, how long the
    cut is and its shape. A script the reader refuses has no pieces, and `problems` says why."""
    from ..conv import parse

    scene = parse(text, source=source, strict=False)
    problems = [f"line {p['line']}: {p['message'].splitlines()[0]}" if p["line"] else p["message"].splitlines()[0]
                for p in scene["problems"]]
    if problems:
        return {"pieces": [], "aspect": None, "seconds": 0.0, "problems": problems, "items": [], "cast": []}
    pieces, output, unplaced = _pieces(scene["items"])
    # The dropped lines, read as if they were still there: what each was, and what was in force where it is.
    lines = rows(text)
    gone = {n: was for n, (body, _) in enumerate(lines, start=1) if (was := _dropped(body)) is not None}
    if gone:
        again = parse(_joined([[gone.get(n, body), end] for n, (body, end) in enumerate(lines, start=1)]),
                      source=source, strict=False)
        for piece in _pieces(again["items"])[0]:
            if piece["line"] in gone:
                pieces.append({**piece, "dropped": True})
        pieces.sort(key=lambda piece: piece["line"])
    at, before = 0.0, None
    for piece in pieces:
        piece["plays_to"] = piece["b"]
        if piece["dropped"]:
            piece["at"] = None
            continue
        # The pause between two lines that follow each other in one recording is played (`edit._bridge`).
        if before is not None and piece["join"] is None and before["source"] == piece["source"] \
                and before["b"] == before["end"] and piece["a"] == piece["start"] \
                and 0 < piece["a"] - before["b"] <= BRIDGE:
            at += piece["a"] - before["b"]
            before["plays_to"] = piece["a"]
        piece["at"] = round(at, 3)
        at += piece["b"] - piece["a"]
        before = piece
    aspect = output.get("aspect")
    if aspect is None and "width" in output and "height" in output:
        aspect = next((a for a, s in SIZES.items() if s[0] * output["height"] == s[1] * output["width"]), None)
        window = [output["width"], output["height"]]
    else:
        aspect = aspect or "9:16"
        window = list(SIZES[aspect]) if aspect in SIZES else None
    return {"pieces": pieces, "aspect": aspect or "custom", "window": window, "seconds": round(at, 3),
            "problems": unplaced, "items": scene["items"], "cast": list(scene["characters"])}


# --------------------------------------------------------------------------------------------- the script, changed


def set_keys(body: str, changes: dict[str, str | None]) -> str:
    """A placed line with some of its keys set (or, given None, taken out), the rest of it as it was written. A new
    key goes after the last of `start:`, `end:`, `in:` and `out:`."""
    found = _PLACED.match(body)
    if not found:
        raise CutError("not a placed line: it has no `[start:, end:]`")
    parts = found[2].split(",")

    def where(key: str) -> int | None:
        return next((k for k, part in enumerate(parts) if part.partition(":")[0].strip().lower() == key), None)

    for key, value in changes.items():
        at = where(key)
        if value is None:
            if at is not None:
                del parts[at]
        elif at is not None:
            lead = parts[at][: len(parts[at]) - len(parts[at].lstrip())]
            parts[at] = f"{lead}{key}:{value}"
        else:
            after = max((k for k in map(where, ("start", "end", "in", "out")) if k is not None), default=len(parts) - 1)
            parts.insert(after + 1, f" {key}:{value}")
    return f"{found[1]}[{','.join(parts).lstrip()}]{body[found.end():]}"


def trimmed(body: str, piece: dict[str, Any], a: float | None, b: float | None) -> str:
    """A piece's line, starting at `a` and ending at `b` (None leaves an end where it is). Inside the line's
    `start:` and `end:` that is `in:` and `out:`; past them, `start:` or `end:` moves and the trim goes."""
    new_a = piece["a"] if a is None else round(float(a), 3)
    new_b = piece["b"] if b is None else round(float(b), 3)
    if not (math.isfinite(new_a) and math.isfinite(new_b)) or new_a < 0:
        raise CutError("a piece starts at or after 0, at a time in its recording")
    if new_b - new_a < SHORTEST:
        raise CutError(f"a piece plays for some time: it would start at {clock(new_a)} and end at {clock(new_b)}")
    changes: dict[str, str | None] = {}
    if a is not None:
        if new_a < piece["start"]:
            changes.update({"start": clock(new_a), "in": None})
        else:
            changes["in"] = None if new_a == round(piece["start"], 3) else clock(new_a)
    if b is not None:
        if new_b > piece["end"]:
            changes.update({"end": clock(new_b), "out": None})
        else:
            changes["out"] = None if new_b == round(piece["end"], 3) else clock(new_b)
    return set_keys(body, changes)


def write_atomic(path: Path, text: str) -> None:
    """The script written whole: to a file beside it, flushed, and renamed over it, with the rights it had. A
    script reached through a link is written where it is, and the link is left a link."""
    path = Path(os.path.realpath(path))
    part = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    try:
        with part.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            shutil.copymode(path, part)
        except OSError:
            pass
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def _rev(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------------------------- the framing, changed


def _n(value: float) -> str:
    """A zoom or an offset as it is written: to PLACES decimal places, with no zero left hanging."""
    return f"{round(float(value), PLACES) + 0.0:g}"


def _exact(value: float) -> str:
    """A zoom or an offset written as the number it is (to a millionth), for a value that was not set by a drag:
    one a line already had, or took from the line before it. Rounded as a drag is, it would be another framing."""
    said = f"{round(float(value), 6):.6f}".rstrip("0").rstrip(".")
    return "0" if said in ("-0", "") else said


def pictured(file: Path) -> tuple[int, int] | None:
    """A recording's picture as the render sizes it (shown upright, even sides), or None where it has none that
    can be read."""
    from .. import ffmpeg
    from . import _shown_size

    try:
        found = ffmpeg.probe(file)
        if found is None or found.medium != "video" or not found.width:
            return None
        width, height = (side // 2 * 2 for side in _shown_size(file, found))
        return (width, height) if width > 0 and height > 0 else None
    except Exception:  # noqa: BLE001 - no ffprobe, or a file it cannot read: no window is drawn on it
        return None


def shown(picture: tuple[int, int], size: tuple[int, int] | None, zoom: float = 1.0, x: float = 0.0, y: float = 0.0,
          follow: str = "centre") -> list[float]:
    """The part of a picture the short shows, as [x, y, w, h] in fractions of it, for a line that begins with this
    framing: read from the function the render's own notes are made with (`edit.frame_boxes`, the Python reading of
    the moves `edit._picture` gives ffmpeg), so the window the page draws is the one the render cuts out."""
    from . import edit

    keys = [{"property": prop, "value": value, "at": 0.0, "ease": "hold"}
            for prop, value in (("follow", follow), ("zoom", zoom), ("x", x), ("y", y))]
    window = edit._window(picture[0], picture[1], size or picture)
    return edit.frame_boxes({"at": 0.0, "seconds": 0.0}, keys, [(0.0, 0.0, follow)], {}, picture, window)[0][1]


def framing_of(box: Any, picture: tuple[int, int], size: tuple[int, int] | None) -> dict[str, float]:
    """The other way: the `zoom:` and `offset:` (x, y) that put the window where `box` is ([x, y, w, h] in fractions
    of the picture), as numbers to the places they are written with, for a line that follows the middle
    (`follow:centre`). The window keeps the output's shape, so the box's width says the zoom and its middle the
    offset; a box the format cannot say (past the picture's side, closer than ZOOMS allows) gives the nearest it
    can. `shown` of what this gives is the box again, to within a pixel or so of the recording."""
    from . import edit

    try:
        left, top, wide, high = (float(v) for v in box)
    except (TypeError, ValueError):
        raise CutError("a window is four numbers: where it starts across and down the picture, and its size") from None
    if not all(math.isfinite(v) for v in (left, top, wide, high)) or wide <= 0 or high <= 0:
        raise CutError("a window is four numbers: where it starts across and down the picture, and its size")
    width, height = picture
    cw, ch = edit._window(width, height, size or picture)
    zoom = float(_n(min(max(cw / (wide * width), ZOOMS[0]), ZOOMS[1])))
    out = {"zoom": zoom}
    for name, middle, side, window in (("x", left + wide / 2, width, cw), ("y", top + high / 2, height, ch)):
        room = (side - window / zoom) / 2              # how far the window's middle can go from the picture's
        out[name] = float(_n(min(max((middle * side - side / 2) / room, -1.0), 1.0))) if room > 1e-6 else 0.0
    return out


def own_framing(item: dict[str, Any]) -> dict[str, Any]:
    """What a line says of its own framing: who it follows, the zoom and offset it begins with (`start`) and moves
    to by its end (`end`, a pan), whether it has keys at times of their own (`timed`, `zoom:1@0 1.3@2.5`) and
    whether it has keys or frames at its words (`inline`, `<key zoom:1.3>`)."""
    out: dict[str, Any] = {"follow": None, "start": {}, "end": {}, "timed": False, "inline": False}
    for key in item.get("keys", []):
        at, prop = key["at"], key["property"]
        if "word" in at:
            out["inline"] = True
        elif at.get("end"):
            out["end"][prop] = key["value"]
        elif at.get("seconds") == 0:
            if prop == "follow":
                out["follow"] = key["value"]
            else:
                out["start"][prop] = key["value"]
        else:
            out["timed"] = True
    if any(s.get("type") == "mark" and s.get("kind") == "frame" for s in item.get("segments", [])):
        out["inline"] = True
    return out


def held(items: list[dict[str, Any]]) -> dict[int, dict[str, dict[str, Any]]]:
    """For each placed line, the framing in force where it starts: `before` its own keys (what earlier lines and
    `[frame]` marks left, since a key holds until the next), as it `begins` (with its own), and what the script's
    `[frame]` marks alone say there (`marks`). A value still moving there (a `[frame zoom:1->1.3]` over several
    lines) is told as a tuple, which no line can be given."""
    state: dict[str, Any] = {"follow": "faces", "zoom": 1.0, "x": 0.0, "y": 0.0}
    marks = dict(state)
    out: dict[int, dict[str, dict[str, Any]]] = {}
    for item in items:
        if item["type"] == "mark" and item["kind"] == "frame":
            for prop in FRAMING:
                value = item["data"].get(prop)
                if isinstance(value, dict):
                    state[prop] = marks[prop] = ("moving", item["line"])
                elif value is not None:
                    state[prop] = marks[prop] = value
            continue
        if item["type"] != "line" or "start" not in item["overrides"] or "end" not in item["overrides"]:
            continue
        own = own_framing(item)
        begins = {**state, **own["start"], **({"follow": own["follow"]} if own["follow"] is not None else {})}
        out[item["line"]] = {"before": dict(state), "begins": begins, "marks": dict(marks)}
        state = dict(begins)
        for key in item.get("keys", []):                    # what it leaves: its last key of each kind
            state[key["property"]] = key["value"]
        for segment in item.get("segments", []):
            if segment.get("type") == "mark" and segment.get("kind") == "frame":
                for prop in FRAMING:
                    value = segment["data"].get(prop)
                    if value is not None:
                        state[prop] = value["to"] if isinstance(value, dict) else value
        state.update(own["end"])
    return out


def _said_keys(body: str) -> set[str]:
    found = _PLACED.match(body)
    return {part.partition(":")[0].strip().lower() for part in found[2].split(",")} if found else set()


def _plain(*values: Any) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values)


def framed(body: str, follow: str | None, start: dict[str, float] | None = None,
           end: dict[str, float] | None = None) -> str:
    """A placed line with its framing written again, the rest of it as it was: `follow:`, then `zoom:` and
    `offset:` from `start` (and to `end`, a pan: `zoom:1->1.3`, `offset:-0.2/0->0.2/0`), each number as it is
    given (a drag's are rounded where they are worked out, `framing_of`). What is None is taken off the line. The line's words, and so the keys written among them, are not touched."""
    body = set_keys(body, dict.fromkeys(("x", "y", "offset", "zoom", "follow")))
    # A new key goes after the line's times, so the last set here is the first read: follow, zoom, offset.
    changes: dict[str, str | None] = {}
    if start is not None:
        to = end or start
        first, last = f"{_exact(start['x'])}/{_exact(start['y'])}", f"{_exact(to['x'])}/{_exact(to['y'])}"
        changes["offset"] = first + (f"->{last}" if last != first else "")
        changes["zoom"] = _exact(start["zoom"]) + (f"->{_exact(to['zoom'])}"
                                                   if _exact(to["zoom"]) != _exact(start["zoom"]) else "")
    if follow is not None:
        changes["follow"] = follow
    return set_keys(body, changes) if changes else body


def pinned(before: str, after: str, source: str, *, skip: frozenset[int] | set[int] = frozenset(),
           came_from: dict[int, int] | None = None) -> str:
    """`after`, with every line but those in `skip` beginning with the framing it began with in `before`. A key
    holds until the next, so a zoom written on one line, or a line dropped or moved, would change how the lines
    after it are framed: the first line that would begin another way is given what it had, in its own keys, and so
    the ones after it are as they were too, to the number (`_exact`: what it had, not that rounded). `came_from`
    says which line of `before` a line of `after` was, where lines changed places.

    This keeps what a line begins with. A line that moves from what is before it (a key at a time of its own with
    none at its start, a `[frame]` that moves over several lines) is not kept by it: `Editor._kept` looks."""
    from ..conv import parse

    was_read = parse(before, source=source, strict=False)
    if was_read["problems"]:
        return after
    was = held(was_read["items"])
    for _ in range(len(was) + 1):
        read_now = parse(after, source=source, strict=False)
        if read_now["problems"]:
            return after
        lines = rows(after)
        for line, now in held(read_now["items"]).items():
            old = was.get((came_from or {}).get(line, line))
            if line in skip or old is None:
                continue
            b, n = old["begins"], now["begins"]
            said = _said_keys(lines[line - 1][0])
            changes: dict[str, str | None] = {}
            if (b["x"], b["y"]) != (n["x"], n["y"]) and _plain(b["x"], b["y"]):
                if said & {"x", "y"}:
                    changes.update({k: _exact(b[k]) for k in ("x", "y") if b[k] != n[k] and k not in said})
                elif "offset" not in said:
                    changes["offset"] = f"{_exact(b['x'])}/{_exact(b['y'])}"
            if b["zoom"] != n["zoom"] and _plain(b["zoom"]) and "zoom" not in said:
                changes["zoom"] = _exact(b["zoom"])
            if b["follow"] != n["follow"] and isinstance(b["follow"], str) and "follow" not in said:
                changes["follow"] = b["follow"]
            if changes:
                lines[line - 1][0] = set_keys(lines[line - 1][0], changes)
                after = _joined(lines)
                break
        else:
            return after
    return after


def through(made: dict[str, Any], clip: dict[str, Any]) -> list[Any]:
    """What one line's framing starts from, on the timeline the render planned (`edit.plan`): who it follows and
    from when, and the zoom and offset of the last key at or before its start, which is what it holds, and what any
    move in it or through it moves from. Two plans that say the same of a line start its framing from the same
    place; a line's own keys are then its own. When a move that runs over several lines begins, and how long it
    takes, is not told: a line dropped or moved before it changes that whatever is written (a `<key zoom:1.3>` at
    a word eases from the key before it, however far back that is)."""
    from . import edit

    keys, at = made["keys"], float(clip["at"])
    told: list[Any] = []
    for a, _, who in edit.follows(keys, clip):
        if not told or told[-1][1] != who:               # the next line's key, under a join, is this one again
            told.append((round(a, 3), who))
    for prop in ("zoom", "x", "y"):
        value = edit.DEFAULTS.get(prop)
        for key in keys:
            if key["property"] == prop and key["at"] <= at + 1e-3:
                value = key["value"]
        told.append((prop, round(float(value), 6)))
    return told


def ended_as(before: str, after: str) -> str:
    """`after` (a script written again from `before`, its lines ended plainly) with each line `before` had ended as
    it was there, and a new line ended as the line it stands in for, so a script written on another system is not
    changed from top to bottom when one line of it is."""
    old = rows(before)
    if old and old[-1] == ["", ""]:
        old.pop()                                         # what is left after the last line's end: no line
    new = after.splitlines()
    ends = Counter(end for _, end in old if end)
    usual = ends.most_common(1)[0][0] if ends else "\n"
    out: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [body for body, _ in old], new, autojunk=False).get_opcodes():
        if tag == "equal":
            out += [body + end for body, end in old[i1:i2]]
            continue
        put = [[line, next((end for _, end in old[i1:i2] if end), usual)] for line in new[j1:j2]]
        if put and i2 == len(old) and i2 > i1 and not old[-1][1]:
            put[-1][1] = ""                               # the last line had no end, and what replaces it has none
        out += [line + end for line, end in put]
    return "".join(out)


# ------------------------------------------------------------------------------------------------------ the server


class Editor:
    """The server: one script, the recordings it names, what the page asks of them and the token it must show."""

    def __init__(self, script: str | Path, port: int = PORT, *, settings: Settings | None = None,
                 shoot: Any = None) -> None:
        self.settings = settings or Settings.from_env()
        self.script = Path(os.path.abspath(Path(script).expanduser()))
        if self.script.suffix.lower() == ".reel":
            raise CutError(f"{self.script.name}: this page is for a short's script (.conv); a reel is edited in its "
                           "file and made again with `media reel`")
        if not self.script.is_file():
            raise CutError(f"{self.script}: no such script")
        self.shoot = shoot
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.RLock()
        #: Every recording the script has named, in the order first seen: a file is asked for by its place here.
        self.files: list[Path] = []
        #: The changes made here, newest last: what the script said before, what it said after, and what was done.
        self.undo: list[tuple[str, str, str]] = []
        self.rendering: dict[str, Any] = {"state": "idle"}
        #: How working out the framing is going (`work_out`).
        self.working: dict[str, Any] = {"state": "idle"}
        self._plans: dict[str, Any] = {}
        self._pictures: dict[tuple[Path, int, int], tuple[int, int] | None] = {}
        self._frames: dict[str, dict[int, dict[str, Any]]] = {}
        handler = type("Handler", (_Handler,), {"editor": self})
        try:
            self._server = _Server(("127.0.0.1", port), handler)
        except OSError as error:
            raise CutError(f"port {port} cannot be listened on: {error.strerror or error}; another `media shorts "
                           "edit` may be running, or try --port") from None

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def start(self) -> Editor:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    # The script ----------------------------------------------------------------------------------

    def text(self) -> str:
        try:
            with self.script.open(encoding="utf-8", newline="") as file:      # its line ends as they are written
                return file.read()
        except OSError as error:
            raise CutError(f"{self.script}: {error.strerror or error}") from None

    def rev(self) -> dict[str, Any]:
        """What the page asks every moment or two: whether the script changed, and how a render is going."""
        return {"rev": _rev(self.text()), "render": self._render_said(), "working": dict(self.working)}

    def file(self, number: Any) -> Path:
        try:
            if int(number) < 0:
                raise IndexError
            return self.files[int(number)]
        except (TypeError, ValueError, IndexError):
            raise CutError(f"no recording {number!r} in this script") from None

    def _numbered(self, file: Path) -> int:
        if file not in self.files:
            self.files.append(file)
        return self.files.index(file)

    def _planned(self, text: str) -> Any:
        """The script as the render plans it (`edit.plan`: its lines in time, the keys on its timeline, what each
        line of a take is seen and heard through), or why it could not be planned. It is `text` that is planned,
        not what the file says by now, so a plan and the revision it is kept under are of one script; the path says
        where its recordings are. A key at a word is put where the render puts it: by the recording's words, when
        they are kept beside it (nothing is heard here to find them), else by the line's letters."""
        key = _rev(text)
        if key not in self._plans:
            from . import edit

            def heard(recording: Path) -> Any:
                try:
                    return edit._heard(Path(recording), None, False, None, self.settings, None, []) \
                        if Path(recording).is_file() else None
                except Exception:  # noqa: BLE001 - words that cannot be read: timed by letters, as the render does
                    return None

            if len(self._plans) > 3:
                self._plans.clear()
            try:
                self._plans[key] = edit.plan(self.script, shoot=self.shoot, words=heard, text=text)
            except Exception as error:  # noqa: BLE001 - no database, a take it does not know, a look not found: said
                self._plans[key] = " ".join(str(error).split())[:240] or type(error).__name__
        return self._plans[key]

    def _taken(self, take: str, text: str) -> dict[int, dict[str, Any]] | str:
        """Each line of a script cut from a take: the camera it is seen through and the recording it is heard
        through, as the render would choose them. A take is found through the engine's database; when that cannot
        be done, why."""
        made = self._planned(text)
        if isinstance(made, str):
            return f"take {take} is found through the engine's database, and could not be read here: {made}"
        return {clip["line"]: {"seen": (clip.get("seen") or {}).get("recording"),
                               "heard": (clip.get("heard") or {}).get("recording")} for clip in made["clips"]}

    def _where(self, piece: dict[str, Any], text: str) -> dict[str, Any]:
        """Where a piece's recording is: the file the page plays (`file`, by number), the seconds added to the file's
        own time to reach the script's (`offset`, 0 unless it is a take's), every file a note on the footage goes
        to; or why it cannot be played (`why_not`)."""
        if piece["take"] is not None:
            found = self._taken(piece["take"], text)
            if isinstance(found, str):
                return {"file": None, "why_not": found, "to": []}
            line = found.get(piece["line"]) or {}
            seen, heard = line.get("seen"), line.get("heard")
            to = []
            for one in (seen, heard):
                if one is not None and Path(one.file).is_file() and all(Path(one.file) != file for file, _ in to):
                    to.append((Path(one.file), float(one.offset)))
            if seen is None or not Path(seen.file).is_file():
                return {"file": None, "to": to, "why_not": f"take {piece['take']}: " + (
                    "no camera of it shows this line" if seen is None else f"{Path(seen.file).name} is not here")}
            return {"file": self._numbered(Path(seen.file)), "offset": float(seen.offset), "to": to,
                    "shown": getattr(seen, "shown", None) or Path(seen.file).name, "why_not": None}
        if piece["source"] is None:
            return {"file": None, "to": [], "why_not": "no `[source FILE]` is written before this line"}
        named = Path(str(piece["source"])).expanduser()
        file = named if named.is_absolute() else Path(os.path.abspath(self.script.parent / named))
        if not file.is_file():
            return {"file": None, "to": [], "why_not": f"{piece['source']} is not here (looked for {file})"}
        return {"file": self._numbered(file), "offset": 0.0, "to": [(file, 0.0)], "shown": file.name, "why_not": None}

    def state(self) -> dict[str, Any]:
        """Everything the page shows: the pieces, where each one's recording is, and the notes standing on each."""
        text = self.text()
        told = read(text, str(self.script))
        mine, broken = self._cut_notes()
        footage: dict[Path, list[Any]] = {}
        used: set[str] = set()
        pieces = []
        wheres = {piece["line"]: self._where(piece, text) for piece in told["pieces"]}
        frames = self._framing(text, told, wheres)
        for piece in told["pieces"]:
            where = wheres[piece["line"]]
            offset = where.get("offset", 0.0)
            notes = []
            for one in mine:
                if _about(one.note, piece):
                    used.add(one.note.id)
                    notes.append(_told(one.note, "cut"))
            for file, shift in where["to"]:
                if file not in footage:
                    try:
                        footage[file] = view(store.gather(file, settings=self.settings).notes).standing
                    except (NotesError, OSError) as error:
                        footage[file] = []
                        broken.append(f"{file.name}: its notes cannot be read ({str(error).splitlines()[0]})")
                a, b = piece["a"] - shift, piece["b"] - shift
                for one in footage[file]:
                    note = one.note
                    if not note.by_person or note.kind in ("metadata", "words"):
                        continue
                    spans = [(s, e) for s, e in one.spans if s < b and e > a]
                    if spans:
                        notes.append(_told(note, "footage", file=file.name, number=self._numbered(file),
                                           spans=[[None if math.isinf(s) else round(s + shift, 3),
                                                   None if math.isinf(e) else round(e + shift, 3)] for s, e in spans]))
            pieces.append({key: piece[key] for key in ("line", "who", "words", "start", "end", "a", "b", "plays_to",
                                                       "source", "camera", "join", "framing", "dropped", "at")}
                          | {"file": where["file"], "offset": offset, "shown": where.get("shown"),
                             "why_not": where["why_not"], "notes": notes, "frame": frames.get(piece["line"])})
        loose = [_told(one.note, "cut") for one in mine if one.note.id not in used]
        return {"script": self.script.name, "path": str(self.script), "rev": _rev(text), "aspect": told["aspect"],
                "window": told.get("window"), "seconds": told["seconds"], "pieces": pieces,
                "problems": told["problems"] + broken, "loose": loose, "by": store.person(self.settings),
                "notes_file": paths.beside(self.script).name, "decisions": list(DECISIONS),
                "cast": told.get("cast", []), "follows": ["faces", "group", "centre", "fit"],
                "zooms": list(ZOOMS), "working": dict(self.working),
                "undo": self.undo[-1][2] if self.undo else None, "render": self._render_said(),
                "command": f"media shorts render {_quoted(self.script)} --preview"}

    # Where the window is -------------------------------------------------------------------------

    def _picture(self, file: Path) -> tuple[int, int] | None:
        try:
            stat = file.stat()
        except OSError:
            return None
        key = (file, stat.st_mtime_ns, stat.st_size)
        if key not in self._pictures:
            self._pictures[key] = pictured(file)
        return self._pictures[key]

    def _framing(self, text: str, told: dict[str, Any], wheres: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
        """For each piece that plays, where the short's window is on its recording, as the render puts it: the part
        of the picture shown through the piece (`boxes`: seconds into it, then [x, y, w, h] in fractions of the
        picture), read from the render's own function (`shown`); the numbers it begins and ends with; and what the
        line says of its framing. A line that follows faces, a group or a person is framed by the render when it is
        made, from what it finds in the picture: it has no `boxes`, and `chooses` says who it follows. A piece whose
        window cannot be told at all has `why_not`."""
        pictures = {line: self._picture(self.files[where["file"]]) if where.get("file") is not None else None
                    for line, where in wheres.items()}
        key = _rev(text) + repr(sorted(pictures.items()))
        if key in self._frames:
            return self._frames[key]
        from . import edit

        made = self._planned(text)
        clips = {} if isinstance(made, str) else {clip["line"]: clip for clip in made["clips"]}
        items = {item["line"]: item for item in told["items"] if item["type"] == "line"}
        states = held(told["items"])
        out: dict[int, dict[str, Any]] = {}
        for piece in told["pieces"]:
            line = piece["line"]
            if piece["dropped"]:
                continue
            picture, clip = pictures.get(line), clips.get(line)
            if isinstance(made, str) or clip is None:
                out[line] = {"why_not": f"the script could not be planned as the render plans it: {made}"
                             if isinstance(made, str) else "the render plans no line here"}
                continue
            if picture is None:
                out[line] = {"why_not": wheres[line].get("why_not") or "its recording's picture could not be read here"}
                continue
            size = made["size"] or edit.SIZES.get(made["aspect"]) or picture
            keys, seconds = made["keys"], float(clip["seconds"])
            spans = edit.follows(keys, clip)
            whom = list(dict.fromkeys(who for _, _, who in spans))
            sure = all(who in ("centre", "wide", "fit") for who in whom)
            own = own_framing(items[line])
            last = clip["at"] + max(seconds - 0.001, 0.0)
            info: dict[str, Any] = {
                "picture": list(picture), "size": list(size), "rest": shown(picture, size),
                "follow": whom[0], "follows": whom, "chooses": None if sure else next(
                    who for who in whom if who not in ("centre", "wide", "fit")),
                "whole": all(who in ("wide", "fit") for who in whom), "boxes": None,
                "said": bool(own["follow"] or own["start"] or own["end"] or own["timed"]),
                "pan": bool(own["end"]), "timed": own["timed"], "inline": own["inline"],
                **{prop: [float(edit.value_at(keys, prop, clip["at"])), float(edit.value_at(keys, prop, last))]
                   for prop in ("zoom", "x", "y")}}
            if sure:
                def at(t: float, clip: dict[str, Any] = clip, spans: Any = spans) -> list[float]:
                    who = next((w for a, b, w in spans if a <= t < b), spans[-1][2])
                    return edit.frame_boxes({"at": clip["at"] + t, "seconds": 0.0}, keys, [(0.0, 0.0, who)], {},
                                            picture, edit._window(picture[0], picture[1], size))[0][1]

                inside = sorted({round(k["at"] - clip["at"], 3) for k in keys
                                 if 0 < k["at"] - clip["at"] <= seconds + 1e-6}
                                | {round(a, 3) for a, _, _ in spans if a > 0})
                # A move that began before the piece or ends after it has no key in it, and moves through it still.
                moves = any(how != "hold" and v0 != v1 and a < clip["at"] + seconds - 1e-6 and b > clip["at"] + 1e-6
                            for prop in ("zoom", "x", "y") for a, b, v0, v1, how in edit.stretches(keys, prop))
                times = {0.0}
                if inside or moves:
                    # It moves, or cuts to another framing, in the piece: read through it, and either side of
                    # each key, so a cut is drawn as a cut.
                    times |= {round(k * WINDOW_EVERY, 3) for k in range(int(seconds / WINDOW_EVERY) + 1)}
                    times |= {t for one in inside for t in (one, round(one - 0.001, 3))}
                    times.add(round(max(seconds - 0.001, 0.0), 3))
                read_at = [(t, at(t)) for t in sorted(t for t in times if 0 <= t < max(seconds, 0.001))]
                boxes: list[tuple[float, list[float]]] = []
                for n, (t, box) in enumerate(read_at):
                    if boxes and 0 < n < len(read_at) - 1:
                        (t0, b0), (t1, b1) = boxes[-1], read_at[n + 1]
                        share = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
                        if all(abs(b0[i] + (b1[i] - b0[i]) * share - box[i]) < 2e-4 for i in range(4)):
                            continue
                    boxes.append((t, box))
                while len(boxes) > 1 and boxes[-1][1] == boxes[-2][1]:
                    boxes.pop()                                   # it stays where it is to the end
                info["boxes"] = [[t, box] for t, box in boxes]
                if whom[0] == "centre" and len(whom) == 1 and own["end"]:
                    ends = {prop: float(own["end"].get(prop, info[prop][0])) for prop in ("zoom", "x", "y")}
                    info["ends"] = {**ends, "box": shown(picture, size, **ends)}
            out[line] = info
        self._frames.clear()
        self._frames[key] = out
        return out

    def _geometry(self, line: Any, text: str, told: dict[str, Any]) -> tuple[tuple[int, int], tuple[int, int]]:
        """A piece's picture and the short's size, to turn a window dragged on it into numbers; or why not."""
        piece = self._piece(told, line)
        frames = self._framing(text, told, {one["line"]: self._where(one, text) for one in told["pieces"]})
        info = frames.get(piece["line"]) or {}
        if "picture" not in info:
            raise CutError(f"line {piece['line']} has no window to move here: {info.get('why_not', 'it is not played')}")
        return tuple(info["picture"]), tuple(info["size"])        # type: ignore[return-value]

    def window(self, query: dict[str, str]) -> dict[str, Any]:
        """While a window is dragged: the `zoom:` and `offset:` it would be written as, and where the render puts
        a window written so (which is where the page draws it)."""
        text = self.text()
        told = read(text, str(self.script))
        try:
            line = int(query.get("line", ""))
            box = [float(v) for v in query.get("box", "").split(",")]
        except ValueError:
            raise CutError("a window is asked for by its line and four numbers") from None
        picture, size = self._geometry(line, text, told)
        numbers = framing_of(box, picture, size)
        return {**numbers, "box": shown(picture, size, **numbers), "rev": _rev(text)}

    def frame(self, body: dict[str, Any]) -> dict[str, Any]:
        """A piece's framing, written on its line in the format's own keys. One of:

        - `box`, a window dragged on the picture ([x, y, w, h] in fractions of it): the line follows the middle
          (`follow:centre`) with the `zoom:` and `offset:` that put the window there (`framing_of`);
        - `zoom`, `x`, `y` as numbers: the same, said in numbers;
        - with `end` true, either of those is where a pan ends, the line's start left as it is
          (`zoom:1->1.3`, `offset:-0.2/0->0.2/0`); `pan` false takes the pan away, the start kept;
        - `follow`: who or what it follows, one of the format's (`faces`, `group`, `centre`, `fit`, `wide`) or a
          character of the script. Following the middle keeps the line's numbers; anything else takes them off, since
          a zoom written for the middle means something else on a face;
        - `reset` true: the line's own framing taken off, so it is framed as the script's `[frame]` says, or on the
          faces: the render's choice.

        The lines after it are framed as they were (`pinned`). Keys at the line's words (`<key zoom:1.3>`) are in
        its words and are not touched; a line with keys at times of their own (`zoom:1@0 1.3@2.5`) is changed in
        the file, or reset first."""
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"))
        line = piece["line"]
        item = next(item for item in told["items"] if item["type"] == "line" and item["line"] == line)
        own, state = own_framing(item), held(told["items"])[line]
        lines = rows(text)
        raw = lines[line - 1][0]
        centred = state["begins"]["follow"] == "centre"
        # What it begins with now and pans to, as numbers a window in the middle is written with.
        start = {prop: float(state["begins"][prop]) if centred and _plain(state["begins"][prop]) else default
                 for prop, default in (("zoom", 1.0), ("x", 0.0), ("y", 0.0))}
        known = not centred or _plain(*(state["begins"][prop] for prop in start))
        if not known:
            # It begins inside a move written before it (`[frame zoom:2->4]` over several lines): where the render
            # has the window as the line starts is read from the render's plan, not guessed.
            info = self._framing(text, told, {one["line"]: self._where(one, text) for one in told["pieces"]}).get(line)
            if info and "zoom" in info:
                start, known = {prop: round(float(info[prop][0]), 6) for prop in start}, True
        unknown = CutError(f"line {line} begins inside a move written before it, and where that has the window as the "
                           "line starts cannot be told here, so its start would not be kept. Nothing was changed; "
                           "set where it starts first, or change it in the file")
        end = {prop: float(own["end"].get(prop, start[prop])) for prop in start} if centred and own["end"] else None
        timed = CutError(f"line {line}'s framing is written as keys at times of their own (`zoom:1@0 1.3@2.5`), which "
                         "this page leaves as they are: change them in the file, or reset the line's framing first")

        def numbers() -> dict[str, float]:
            if body.get("box") is not None:
                return framing_of(body["box"], *self._geometry(line, text, told))
            said = dict(end if body.get("end") and end else start)
            for prop, low, high in (("zoom", *ZOOMS), ("x", -1.0, 1.0), ("y", -1.0, 1.0)):
                if body.get(prop) is not None:
                    value = _number(body[prop])
                    if value is None or not math.isfinite(value) or not low <= value <= high:
                        raise CutError(f"`{prop}` is a number from {low:g} to {high:g}")
                    said[prop] = value
            return said

        if body.get("reset"):
            # What an earlier line left in force here is not the render's choice: the script's own framing is said.
            want, have = state["marks"], state["before"]
            numbers_differ = any(want[prop] != have[prop] for prop in ("zoom", "x", "y"))
            after = framed(raw, str(want["follow"]) if want["follow"] != have["follow"] else None,
                           {prop: want[prop] for prop in ("zoom", "x", "y")}
                           if numbers_differ and _plain(want["zoom"], want["x"], want["y"]) else None)
            what = f"line {line}'s framing given back to the render"
        elif "follow" in body:
            who = body["follow"]
            if not isinstance(who, str) or who not in ("faces", "group", "centre", "fit", "wide", *told["cast"]):
                raise CutError("a line follows `faces`, `group`, `centre`, `fit` (the whole picture), or a character "
                               f"of the script ({', '.join(told['cast']) or 'none is written'})")
            if own["timed"]:
                raise timed
            if who == "centre":
                if not known:
                    raise unknown
                after = framed(raw, "centre", start, end)
            else:
                # A zoom or an offset held from an earlier line would be on top of what the render finds: said off.
                have = state["before"]
                held_on = who not in ("fit", "wide") and (have["zoom"], have["x"], have["y"]) != (1.0, 0.0, 0.0)
                after = framed(raw, who, {"zoom": 1.0, "x": 0.0, "y": 0.0} if held_on else None)
            what = f"line {line} follows {who}"
        elif body.get("pan") is False:
            if end is None:
                raise CutError(f"line {line} has no move to take away")
            if own["timed"]:
                raise timed
            if not known:
                raise unknown
            after, what = framed(raw, "centre", start), f"line {line}'s move taken away"
        elif body.get("box") is not None or any(body.get(prop) is not None for prop in ("zoom", "x", "y")):
            if own["timed"]:
                raise timed
            new = numbers()
            if body.get("end"):
                if not known:
                    raise unknown
                after, what = framed(raw, "centre", start, new), f"line {line} framed: where its move ends"
            else:
                after, what = framed(raw, "centre", new, end), f"line {line} framed"
        else:
            raise CutError("a framing says a window (`box`), numbers (`zoom`, `x`, `y`), who to `follow`, or `reset`")
        lines[line - 1][0] = after
        after = pinned(text, _joined(lines), str(self.script), skip={line})
        self._kept(text, after, skip={line})
        self._write(text, after, what)
        return {"line": line}

    def _kept(self, before: str, after: str, *, skip: frozenset[int] | set[int] = frozenset(),
              came_from: dict[int, int] | None = None) -> None:
        """Refuses a change that would frame a line it is not about another way. `pinned` gives each line the
        framing it began with; a line that moves from what is before it (`zoom:2@2` with no key at its start, a
        `[frame]` that moves over several lines) could only be kept by changing keys this page leaves as they are.
        So each line but those in `skip` is read through both plans (`through`), and a difference is said. A script
        that cannot be planned here (a take the database does not know) is not looked at."""
        was, now = self._planned(before), self._planned(after)
        if isinstance(was, str) or isinstance(now, str):
            return
        old: dict[int, dict[str, Any]] = {}
        for clip in was["clips"]:
            old.setdefault(clip["line"], clip)
        seen: set[int] = set()
        for clip in now["clips"]:
            line = clip["line"]
            source = old.get((came_from or {}).get(line, line))
            if line in skip or line in seen or source is None:
                continue
            seen.add(line)
            if through(was, source) != through(now, clip):
                raise CutError(f"line {line} takes its framing from what is before it (a key at a time of its own with "
                               "none at its start, or a `[frame]` that moves over several lines), and this would "
                               "change how it is framed. Nothing was changed; make this change in the file, or give "
                               f"line {line} a framing of its own first")

    def work_out(self, body: dict[str, Any]) -> None:
        """What `media shorts frame` does, started here: each line the render would frame itself (on the faces, or
        on a person) framed shot by shot and written into the script in plain numbers, so its windows are known
        and can be moved. It looks through the recordings, so it runs beside the page; `working` says how it goes.
        What is framed is the script the page asked about, as it was read here, whatever the file says later."""
        text, _ = self._based(body)
        with self.lock:
            if self.working.get("state") == "running":
                raise CutError("the framing is being worked out already")
            told = self.working = {"state": "running", "rev": _rev(text), "said": "starting"}
        try:
            threading.Thread(target=self._work_out, args=(told, text), daemon=True).start()
        except Exception as error:  # noqa: BLE001 - no thread to be had: said, and the next asking is free to try
            why = (str(error).strip().splitlines() or [type(error).__name__])[-1][:300]
            told.update(state="failed", said=f"it could not be started: {why}")
            raise CutError(f"the framing could not be started ({why}); nothing was changed") from None

    def _work_out(self, told: dict[str, Any], text: str) -> None:
        # Written beside the script first, in a file of this asking's own, so the script itself is changed here,
        # whole, checked, and to be undone. How it ended is said only once that file is gone.
        beside = self.script.with_name(f".{self.script.stem}.framing-{secrets.token_hex(6)}.conv")
        try:
            try:
                from . import framing

                made = framing.frame(self.script, beside, settings=self.settings, shoot=self.shoot, text=text,
                                     progress=lambda line: told.update(said=" ".join(str(line).split())[:200]))
                with beside.open(encoding="utf-8", newline="") as file:
                    after = file.read()
                changed = [one for one in made["lines"] if one["what"].startswith("framed")]
                with self.lock:
                    if self.text() != text:
                        raise CutError("the script changed while its framing was worked out, so nothing was written; "
                                       "ask again")
                    if changed and after.splitlines() != text.splitlines():
                        self._write(text, ended_as(text, after), "framing worked out")
                said = (f"{len(changed)} line{'' if len(changed) == 1 else 's'} framed shot by shot" if changed
                        else "no line was left to frame: each is framed by hand, or could not be framed shot by shot")
                ended = {"state": "done", "said": said,
                         "notes": [" ".join(str(note).split())[:300] for note in made["notes"]][:20],
                         "lines": [f"line {one['line']}: {one['what']}" for one in made["lines"]][:200]}
            finally:
                for left in (beside, beside.with_name(beside.stem + ".before.conv")):
                    try:
                        left.unlink(missing_ok=True)
                    except OSError:
                        pass
        except (Exception, SystemExit) as error:  # noqa: BLE001 - whatever stops it is said on the page
            ended = {"state": "failed",
                     "said": (str(error).strip().splitlines() or [type(error).__name__])[-1][:400]}
        told.update(ended)

    # Changing it ---------------------------------------------------------------------------------

    def _based(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """The script as it is, which must be the script the page was looking at when it asked."""
        text = self.text()
        if body.get("rev") != _rev(text):
            raise CutError("the script changed since the page read it; it has been read again, so look and ask again")
        told = read(text, str(self.script))
        if told["problems"] and not told["pieces"]:
            raise CutError("the script has something wrong in it; mend it in the file first: " + told["problems"][0])
        return text, told

    def _piece(self, told: dict[str, Any], line: Any, *, dropped: bool | None = False) -> dict[str, Any]:
        for piece in told["pieces"]:
            if piece["line"] == line and (dropped is None or piece["dropped"] == dropped):
                return piece
        raise CutError(f"no piece at line {line!r} of the script" if dropped is not True else
                       f"line {line!r} of the script is not a dropped piece")

    def _write(self, before: str, after: str, what: str) -> None:
        """A change written, once the reader takes the script it leaves; the script is as it was when it does not."""
        from ..conv import ConvError, parse

        try:
            parse(after, source=str(self.script))
        except ConvError as error:
            first = error.problems[0]
            raise CutError(f"that would leave a script that cannot be made (line {first['line']}: "
                           f"{first['message'].splitlines()[0]}); nothing was changed") from None
        if not any(not piece["dropped"] for piece in read(after, str(self.script))["pieces"]):
            raise CutError("that would leave nothing to cut: a short has a line at least; nothing was changed")
        write_atomic(self.script, after)
        self.undo.append((before, after, what))
        del self.undo[:-200]

    def trim(self, body: dict[str, Any]) -> None:
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"))
        a, b = _number(body.get("a")), _number(body.get("b"))
        if a is None and b is None:
            raise CutError("a trim says where the piece starts, where it ends, or both, in seconds")
        lines = rows(text)
        lines[piece["line"] - 1][0] = trimmed(lines[piece["line"] - 1][0], piece, a, b)
        self._write(text, _joined(lines), f"line {piece['line']} trimmed")

    def drop(self, body: dict[str, Any]) -> None:
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"))
        lines = rows(text)
        lines[piece["line"] - 1][0] = DROPPED + lines[piece["line"] - 1][0].strip()
        after = pinned(text, _joined(lines), str(self.script))
        self._kept(text, after)
        self._write(text, after, f"line {piece['line']} dropped")

    def restore(self, body: dict[str, Any]) -> None:
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"), dropped=True)
        lines = rows(text)
        lines[piece["line"] - 1][0] = _dropped(lines[piece["line"] - 1][0]) or lines[piece["line"] - 1][0]
        after = pinned(text, _joined(lines), str(self.script), skip={piece["line"]})
        self._kept(text, after, skip={piece["line"]})
        self._write(text, after, f"line {piece['line']} brought back")

    def move(self, body: dict[str, Any]) -> dict[str, Any]:
        """A piece moves among the pieces that play: one place earlier (`by` -1) or later (1), or to a place counted
        from 0 (`to`). It changes places with each piece on the way, one after another: the two lines are written in
        each other's place, and every mark stays where it is. Each piece is framed as it was (`pinned`). Says the
        line the piece is on now."""
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"))
        live = [one for one in told["pieces"] if not one["dropped"]]
        at = live.index(piece)
        if body.get("to") is not None:
            to = body["to"]
            if not isinstance(to, int) or isinstance(to, bool) or not 0 <= to < len(live):
                raise CutError(f"a piece moves to a place among the {len(live)} that play, counted from 0")
            if to == at:
                raise CutError("it is there already")
        else:
            to = at + (1 if body.get("by") == 1 else -1 if body.get("by") == -1 else 0)
            if to == at:
                raise CutError("a piece moves one place earlier (-1) or later (1)")
            if not 0 <= to < len(live):
                raise CutError("it is the first piece already" if to < 0 else "it is the last piece already")
        after, line, came_from = text, piece["line"], {}
        for _ in range(abs(to - at)):
            after, other = self._swapped(after, line, 1 if to > at else -1)
            came_from[line], came_from[other] = came_from.get(other, other), came_from.get(line, line)
            line = other
        after = pinned(text, after, str(self.script), came_from=came_from)
        self._kept(text, after, came_from=came_from)
        places = abs(to - at)
        self._write(text, after, f"line {piece['line']} moved {'later' if to > at else 'earlier'}"
                    + (f", {places} places" if places > 1 else ""))
        return {"line": line}

    def _swapped(self, text: str, line: int, by: int) -> tuple[str, int]:
        """The script with the piece at `line` and the one before it (`by` -1) or after it (1) in each other's
        place, and the line the piece is on then; or why they cannot change places."""
        told = read(text, str(self.script))
        live = [one for one in told["pieces"] if not one["dropped"]]
        piece = next(one for one in live if one["line"] == line)
        at = live.index(piece)
        to = at + by
        first, second = sorted((piece, live[to]), key=lambda one: one["line"])
        between = [item for item in told["items"] if item["type"] == "mark" and first["line"] < item["line"] < second["line"]]
        held_by = next((item for item in between if item["kind"] in HOLDING), None)
        if held_by is not None:
            raise CutError(f"a `[{held_by['kind']}]` is written between them (line {held_by['line']}): moved past it, a "
                           "line would be seen, heard or coloured another way. Nothing was changed; move it in the "
                           "file by hand")
        lines = rows(text)
        one, two = lines[first["line"] - 1][0], lines[second["line"] - 1][0]
        if any(item["kind"] == "source" for item in between) and first["source"] != second["source"]:
            # Each line keeps its recording by saying it itself, where the format lets a line say one.
            for said in (first, second):
                name = str(said["source"])
                if said["take"] is not None or said["sound"] not in (None, "best") or re.search(r"[,\]\[]", name):
                    raise CutError(f"a `[source]` is written between them, and line {said['line']} cannot say its own "
                                   "recording (it is cut from a take, heard through a file of sound, or its file's "
                                   "name has a comma or a bracket in it). Nothing was changed; move it in the file by "
                                   "hand")
            one = one if first["own"] else set_keys(one, {"source": str(first["source"])})
            two = two if second["own"] else set_keys(two, {"source": str(second["source"])})
        lines[first["line"] - 1][0], lines[second["line"] - 1][0] = two, one
        after = _joined(lines)
        # What each piece is cut from, and where, is the same as before: only their order changed.
        was = [_what(one) for one in live]
        was[at], was[to] = was[to], was[at]
        now = [_what(one) for one in read(after, str(self.script))["pieces"] if not one["dropped"]]
        if was != now:
            raise CutError("moving it would change what a line is cut from or seen through; nothing was changed. "
                           "Move it in the file by hand")
        return after, live[to]["line"]

    def undo_last(self, body: dict[str, Any]) -> None:
        if not self.undo:
            raise CutError("nothing to undo: no change was made on this page")
        before, after, _ = self.undo[-1]
        if self.text() != after:
            raise CutError("the script was changed in the file since the last change made here, so that one is not "
                           "undone over it")
        write_atomic(self.script, before)
        self.undo.pop()

    # Saying why ----------------------------------------------------------------------------------

    def _cut_notes(self) -> tuple[list[Any], list[str]]:
        """The notes that stand on this cut alone (the file beside the script), and why they cannot be read."""
        here = paths.beside(self.script)
        if not here.exists():
            return [], []
        try:
            return view(store.read(here).notes).standing, []
        except (NotesError, OSError) as error:
            return [], [f"{here.name}: cannot be read ({str(error).splitlines()[-1].strip()})"]

    def _add_here(self, made: dict[str, Any]) -> None:
        """A note on the cut. The script is known by its name: every change to it changes its hash, and its notes
        are still its notes."""
        subject = {"kind": "other", "name": self.script.name, "first_seen": store.now()}
        store.append(paths.beside(self.script), [made], create=lambda: store.new_file(subject))

    def note(self, body: dict[str, Any]) -> dict[str, Any]:
        """What is said of a piece: a thumb, a comment, or both, on this cut only or on the footage it is from."""
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"), dropped=None)
        scope, thumb, words = body.get("scope"), body.get("thumb"), _words(body.get("text"))
        whole = bool(body.get("whole"))
        decision = body.get("decision") or "span"
        if scope not in ("cut", "footage"):
            raise CutError("a note is about this cut only (`cut`) or the footage in general (`footage`)")
        if thumb not in (1, -1, 0, None):
            raise CutError("a thumb is up (1) or down (-1)")
        if decision not in DECISIONS:
            raise CutError(f"a note is about one of: {', '.join(DECISIONS)}")
        if whole and scope != "footage":
            raise CutError("turning a whole recording down is said of the footage, not of this cut only")
        if not thumb and not words and not whole:
            raise CutError("a note says something: a thumb, a comment, or both")
        a, b = piece["a"], piece["b"]
        if body.get("when") is not None:
            try:
                start, end = (float(one) for one in body["when"])
            except (TypeError, ValueError):
                raise CutError("a stretch is a start and an end, in seconds") from None
            start, end = max(a, min(start, end)), min(b, max(start, end))
            if not (math.isfinite(start) and math.isfinite(end)) or end < start:
                raise CutError("the stretch marked is not inside this piece")
            a, b = start, end
        by = store.person(self.settings)
        context = {"conv": self.script.name, "line": piece["line"], "decision": decision}

        def said(when: list[float] | None, context: dict[str, Any]) -> dict[str, Any]:
            if thumb:
                return store.note(by, "moment", when=when, value={"label": PICK}, sign=int(thumb), why=words,
                                  context=context)
            return store.note(by, "comment", when=when, value={"text": words}, context=context)

        if scope == "cut":
            # In the cut's own clock, as it is laid now; `src` finds the piece again when lines move.
            when = None if piece["at"] is None else [round(piece["at"] + a - piece["a"], 3),
                                                     round(piece["at"] + b - piece["a"], 3)]
            self._add_here(said(when, {**context, "source": piece["source"], "src": [round(a, 3), round(b, 3)]}))
            return {"written": [paths.beside(self.script).name]}
        where = self._where(piece, text)
        if not where["to"]:
            raise CutError(f"its recording is not here to note: {where['why_not']}")
        written = []
        for file, offset in where["to"]:
            if thumb or words:
                when = [round(max(a - offset, 0.0), 3), round(max(b - offset, 0.0), 3)]
                written.append(store.add(file, said(when, context), settings=self.settings).path.name)
            if whole:
                made = store.note(by, "moment", value={"label": PICK}, sign=-1, why=words, context=context)
                written.append(store.add(file, made, settings=self.settings).path.name)
        return {"written": list(dict.fromkeys(written))}

    def withdraw(self, body: dict[str, Any]) -> dict[str, Any]:
        """A note taken back: one of the cut's own, or one on a recording the script names."""
        wanted = str(body.get("id") or "")
        by = store.person(self.settings)
        if body.get("scope") == "cut":
            mine, _ = self._cut_notes()
            if wanted not in {one.note.id for one in mine}:
                raise CutError("no such note on this cut")
            self._add_here(store.note(by, "withdraw", withdraws=[wanted]))
            return {"written": [paths.beside(self.script).name]}
        file = self.file(body.get("file"))
        if wanted not in {note.id for note in store.gather(file, settings=self.settings).notes}:
            raise CutError("no such note on that recording")
        made = store.note(by, "withdraw", withdraws=[wanted])
        return {"written": [store.add(file, made, settings=self.settings).path.name]}

    # A small copy, made as the render makes it ---------------------------------------------------

    def _made_in(self) -> Path:
        key = hashlib.sha1(str(self.script).encode()).hexdigest()[:12]
        return self.settings.work_dir / "cut-page" / key / f"{self.script.stem}.mp4"

    def rendered(self) -> Path | None:
        from .edit import preview_of

        small = preview_of(self._made_in())
        return small if self.rendering.get("state") == "done" and small.is_file() else None

    def _render_said(self) -> dict[str, Any]:
        return {key: value for key, value in self.rendering.items() if key != "thread"}

    def render(self, body: dict[str, Any]) -> None:
        """The script made as `media shorts render --preview` makes it, into the engine's work folder (the short
        beside the script, when there is one, is left alone), and its small copy played on the page."""
        text, _ = self._based(body)
        if self.rendering.get("state") == "running":
            raise CutError("a small copy is being made already")
        self.rendering = {"state": "running", "rev": _rev(text), "said": "starting"}
        worker = threading.Thread(target=self._render, args=(self.rendering,), daemon=True)
        self.rendering["thread"] = worker
        worker.start()

    def _render(self, told: dict[str, Any]) -> None:
        try:
            from . import edit

            target = self._made_in()
            target.parent.mkdir(parents=True, exist_ok=True)
            made = edit.render(self.script, target, settings=self.settings, shoot=self.shoot, notes_file=False,
                               progress=lambda line: told.update(said=" ".join(str(line).split())[:200]))
            edit.preview(made["output"])
            told.update(state="done", said=f"{made.get('seconds', 0):.1f} s", notes=list(made.get("notes") or [])[:20])
        except Exception as error:  # noqa: BLE001 - whatever stops a render is said on the page
            told.update(state="failed", said=(str(error).strip().splitlines() or [type(error).__name__])[-1][:400])

    # What the page says --------------------------------------------------------------------------

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any] | None:
        doing = {"/api/trim": self.trim, "/api/drop": self.drop, "/api/restore": self.restore, "/api/move": self.move,
                 "/api/frame": self.frame, "/api/work-out": self.work_out,
                 "/api/undo": self.undo_last, "/api/note": self.note, "/api/withdraw": self.withdraw,
                 "/api/render": self.render}.get(path)
        if doing is None:
            return None
        told = doing(body)
        return {**self.state(), **(told or {})}


def _what(piece: dict[str, Any]) -> tuple[Any, ...]:
    """What a piece is cut from and where: what must not change when it only moves."""
    return (piece["who"], piece["words"], piece["source"], piece["take"], piece["camera"], piece["sound"],
            piece["start"], piece["end"], piece["a"], piece["b"])


def _about(note: Note, piece: dict[str, Any]) -> bool:
    """Whether a note on the cut is about this piece: by the stretch of the recording it was said of, which holds
    when lines move; by its line when it names no stretch."""
    context = note.context or {}
    src = context.get("src")
    if isinstance(src, list) and len(src) == 2 and all(_number(one) is not None for one in src):
        if context.get("source") != piece["source"]:
            return False
        if src[0] == src[1]:
            return piece["a"] <= src[0] <= piece["b"]
        return src[0] < piece["b"] and src[1] > piece["a"]
    return "line" in context and context["line"] == piece["line"]


def _told(note: Note, scope: str, **more: Any) -> dict[str, Any]:
    """A standing note as the page shows it."""
    context = note.context or {}
    out: dict[str, Any] = {"id": note.id, "scope": scope, "kind": note.kind, "by": note.by, "at": note.at,
                           "sign": note.sign, "value": note.value, "why": note.why, "whole": note.when is None,
                           "decision": context.get("decision"), "conv": context.get("conv")}
    if scope == "cut" and isinstance(context.get("src"), list):
        out["spans"] = [context["src"]]
    out.update(more)
    return out


def _words(said: Any) -> str | None:
    text = " ".join(str(said).split()) if isinstance(said, str) else ""
    return text[:2000] or None


def _quoted(path: Path) -> str:
    said = str(path)
    return said if re.fullmatch(r"[\w./+-]+", said) else "'" + said.replace("'", "'\\''") + "'"


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        if isinstance(sys.exc_info()[1], ConnectionError):
            return                                      # a browser that closed its end: nothing to say
        super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    editor: Editor
    protocol_version = "HTTP/1.1"

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        if not self._local():
            return self._send(HTTPStatus.FORBIDDEN, b"served to this machine only", "text/plain")
        parts = urlsplit(self.path)
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        editor = self.editor
        try:
            if parts.path in ("/", "/index.html"):
                page = (PAGE / "index.html").read_text(encoding="utf-8").replace("{{token}}", editor.token)
                return self._send(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")
            if parts.path.startswith("/assets/"):
                # One of the page's own files, by the exact name it has in the folder: nothing is found by a path.
                name = parts.path[len("/assets/"):]
                held = {file.name: file for file in (PAGE / "assets").iterdir() if file.is_file()}
                if name not in held:
                    return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return self._send(HTTPStatus.OK, held[name].read_bytes(),
                                  TYPES.get(held[name].suffix, "application/octet-stream"))
            if parts.path == "/api/cut":
                with editor.lock:
                    return self._json(editor.state())
            if parts.path == "/api/rev":
                return self._json(editor.rev())
            if parts.path == "/api/window":
                with editor.lock:
                    return self._json(editor.window(query))
            if parts.path == "/media":
                return self._file(editor.file(query.get("i")))
            if parts.path == "/rendered":
                small = editor.rendered()
                if small is None:
                    return self._send(HTTPStatus.NOT_FOUND, b"no small copy made yet", "text/plain")
                return self._file(small)
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        except Exception as error:  # noqa: BLE001 - one bad request is answered, not the end of the server
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:  # noqa: N802
        if not self._local() or self.headers.get("X-Token") != self.editor.token:
            return self._send(HTTPStatus.FORBIDDEN, b'{"error": "not this page"}', "application/json")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise CutError("not a request of this page")
            with self.editor.lock:
                answer = self.editor.post(urlsplit(self.path).path, body)
            if answer is None:
                return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
            return self._json(answer)
        except Exception as error:  # noqa: BLE001
            return self._json({"error": (str(error).splitlines() or ["it could not be done"])[-1].strip()},
                              HTTPStatus.BAD_REQUEST)

    def _file(self, media: Path) -> None:
        """A recording the script names, or the part of it a player asks for."""
        size = media.stat().st_size
        kind = mimetypes.guess_type(media.name)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, HTTPStatus.OK
        asked = self.headers.get("Range") or ""
        if asked.startswith("bytes=") and "," not in asked:
            first, _, last = asked[6:].partition("-")
            try:
                if first:
                    start, end = int(first), min(int(last), size - 1) if last else size - 1
                else:
                    start = max(0, size - int(last))
            except ValueError:
                start, end = 0, size - 1
            if start > end or start >= size:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = HTTPStatus.PARTIAL_CONTENT
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        left = end - start + 1
        try:
            with media.open("rb") as file:
                file.seek(start)
                while left > 0:
                    piece = file.read(min(CHUNK, left))
                    if not piece:
                        break
                    self.wfile.write(piece)
                    left -= len(piece)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, answer: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(answer, default=str).encode(), "application/json")

    def _send(self, status: HTTPStatus, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def run(script: str | Path, port: int = PORT, *, open_page: bool = True, say: Callable[[str], None] = print) -> None:
    """Serve the page for a script until stopped."""
    server = Editor(script, port)
    told = server.state()
    live = [piece for piece in told["pieces"] if not piece["dropped"]]
    say(f"{server.script}: {len(live)} piece{'' if len(live) == 1 else 's'}, {told['seconds']:.1f} s"
        + (f", {len(told['pieces']) - len(live)} dropped" if len(live) != len(told["pieces"]) else ""))
    for problem in told["problems"]:
        say(f"  {problem}")
    for why in dict.fromkeys(piece["why_not"] for piece in live if piece["why_not"]):
        say(f"  not played: {why}")
    say(f"changes are written into the script; notes as {told['by']}, on this cut in {told['notes_file']} or on the "
        "footage")
    say(f"serving {server.address} (Ctrl-C to stop)")
    if open_page:
        webbrowser.open(server.address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server._server.server_close()
