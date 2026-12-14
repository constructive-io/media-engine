"""A page to watch a short on while its script is edited, and to say what is wrong with a piece of it.

    media shorts edit SHORT.conv

The page shows the pieces the script stitches together, in order and to scale: each placed line with its recording,
where it starts and ends, who says it and its words, and the `[cut]` or `[join]` written before it. Play plays the
cut straight from the recordings, in the browser, with nothing made first: each piece from where it starts to where
it ends, then the next. It is a rough look at what is said and when. Framing that follows a face, captions, grades,
dissolves, J-cuts and fillers taken out are the render's (`media shorts render`), and are not shown.

A piece is changed on the page and the change is written into the script, the rest of the file left as it is:

- **trimmed**: where it starts and ends. Inside the line's `start:` and `end:` that is its `in:` and `out:`, as the
  format trims a line; past them, `start:` or `end:` moves;
- **dropped**: its line becomes a comment, `# dropped: LINE`, which the page lists and can bring back;
- **moved**: it changes places with the piece before or after it. The marks between them stay where they are; a
  `[source]` between them is kept true by writing `source:FILE` on each line, and a `[camera]`, `[sound]`, `[grade]`
  or `[look]` between them is a reason to move it by hand instead.

What is written is read back with the format's own reader before the file is replaced (through a file beside it,
renamed over it), so a change that would leave a script that cannot be made is refused, and the file is as it was.
The last changes can be undone while the file is as the page left it.

What is said of a piece is a note (docs/MEDIA-NOTES.md), a thumb up or down, a comment, or both, in one of two
places:

- **this cut only**: in the notes file beside the script, `SHORT.conv.media-notes.json`. It is about this cut and
  goes no further.
- **the footage in general**: in the notes of the recording the piece is cut from, over the stretch of it the piece
  uses, where the next cut from that footage reads it; and, when asked, the whole recording turned down (the same
  note `media view` writes for a file turned down).

Every note says which script, which line and which choice (`context`), so it is clear what it was about.

Served on 127.0.0.1 only, to a browser that asks for it by that name. Everything that changes something must carry
the token the page was given. Only the recordings the script names are sent, each asked for by its number.
"""

from __future__ import annotations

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

PAGE = Path(__file__).with_name("cutpage.html")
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
        return {"pieces": [], "aspect": None, "seconds": 0.0, "problems": problems, "items": []}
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
            "problems": unplaced, "items": scene["items"]}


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
        self._takes: dict[tuple[str, str], Any] = {}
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
        return {"rev": _rev(self.text()), "render": self._render_said()}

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

    def _taken(self, take: str, text: str) -> dict[int, dict[str, Any]] | str:
        """Each line of a script cut from a take: the camera it is seen through and the recording it is heard
        through, as the render would choose them. A take is found through the engine's database; when that cannot
        be done, why."""
        key = (take, _rev(text))
        if key not in self._takes:
            from . import edit

            self._takes.clear()
            try:
                made = edit.plan(self.script, shoot=self.shoot, words=False)
                self._takes[key] = {clip["line"]: {"seen": (clip.get("seen") or {}).get("recording"),
                                                   "heard": (clip.get("heard") or {}).get("recording")}
                                    for clip in made["clips"]}
            except Exception as error:  # noqa: BLE001 - no database, or a take it does not know: said on the page
                said = " ".join(str(error).split())[:240] or type(error).__name__
                self._takes[key] = (f"take {take} is found through the engine's database, and could not be read "
                                    f"here: {said}")
        return self._takes[key]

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
        for piece in told["pieces"]:
            where = self._where(piece, text)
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
                             "why_not": where["why_not"], "notes": notes})
        loose = [_told(one.note, "cut") for one in mine if one.note.id not in used]
        return {"script": self.script.name, "path": str(self.script), "rev": _rev(text), "aspect": told["aspect"],
                "window": told.get("window"), "seconds": told["seconds"], "pieces": pieces,
                "problems": told["problems"] + broken, "loose": loose, "by": store.person(self.settings),
                "notes_file": paths.beside(self.script).name, "decisions": list(DECISIONS),
                "undo": self.undo[-1][2] if self.undo else None, "render": self._render_said(),
                "command": f"media shorts render {_quoted(self.script)} --preview"}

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
        self._write(text, _joined(lines), f"line {piece['line']} dropped")

    def restore(self, body: dict[str, Any]) -> None:
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"), dropped=True)
        lines = rows(text)
        lines[piece["line"] - 1][0] = _dropped(lines[piece["line"] - 1][0]) or lines[piece["line"] - 1][0]
        self._write(text, _joined(lines), f"line {piece['line']} brought back")

    def move(self, body: dict[str, Any]) -> None:
        """A piece changes places with the one before it (`by` -1) or after it (1): the two lines are written in
        each other's place, and every mark stays where it is."""
        text, told = self._based(body)
        piece = self._piece(told, body.get("line"))
        live = [one for one in told["pieces"] if not one["dropped"]]
        at = live.index(piece)
        to = at + (1 if body.get("by") == 1 else -1 if body.get("by") == -1 else 0)
        if to == at:
            raise CutError("a piece moves one place earlier (-1) or later (1)")
        if not 0 <= to < len(live):
            raise CutError("it is the first piece already" if to < 0 else "it is the last piece already")
        first, second = sorted((piece, live[to]), key=lambda one: one["line"])
        between = [item for item in told["items"] if item["type"] == "mark" and first["line"] < item["line"] < second["line"]]
        held = next((item for item in between if item["kind"] in HOLDING), None)
        if held is not None:
            raise CutError(f"a `[{held['kind']}]` is written between them (line {held['line']}): moved past it, a line "
                           "would be seen, heard or coloured another way. Move it in the file by hand")
        lines = rows(text)
        one, two = lines[first["line"] - 1][0], lines[second["line"] - 1][0]
        if any(item["kind"] == "source" for item in between) and first["source"] != second["source"]:
            # Each line keeps its recording by saying it itself, where the format lets a line say one.
            for said in (first, second):
                name = str(said["source"])
                if said["take"] is not None or said["sound"] not in (None, "best") or re.search(r"[,\]\[]", name):
                    raise CutError(f"a `[source]` is written between them, and line {said['line']} cannot say its own "
                                   "recording (it is cut from a take, heard through a file of sound, or its file's "
                                   "name has a comma or a bracket in it). Move it in the file by hand")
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
        self._write(text, after, f"line {piece['line']} moved {'later' if to > at else 'earlier'}")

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
                page = PAGE.read_text(encoding="utf-8").replace("{{token}}", editor.token)
                return self._send(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")
            if parts.path == "/api/cut":
                with editor.lock:
                    return self._json(editor.state())
            if parts.path == "/api/rev":
                return self._json(editor.rev())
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
