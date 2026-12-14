"""A page to go through a folder of pictures, recordings and videos on, and say what you think of each.

    media view FOLDER

One file is shown at a time, with the others in a strip under it. A key gives it stars (1 to 5), picks it or turns
it down, and a word or a sentence can be put on it, on a stretch of it or on a place in its picture. Everything said
is a note in the file's notes (`FILE.media-notes.json`, docs/MEDIA-NOTES.md): nothing else is kept, and no database
is needed.

It is served on 127.0.0.1 only, and answers only to a browser that asks for it by that name. Everything that changes
something must carry a token the page was given when it was served. Only the files of the folder it was started on
are ever sent, each asked for by its number in the list: those in the folder, and those of it that `media sweep`
moved to the cutting room floor (`floor`), which the page shows when asked and can sweep to and from.
"""

from __future__ import annotations

import hashlib
import json
import math
import mimetypes
import secrets
import threading
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ..settings import Settings
from . import floor as floors
from . import metadata, paths, store
from .model import Note, NotesError
from .notice import media_files
from .view import WHOLE, Standing, view

PAGE = Path(__file__).with_name("view.html")
#: What a browser shows as it is; any other photograph is sent as a JPEG made from it.
SHOWN = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
#: The label of the `moment` a pick or a turning down is: `sign` 1 picked, -1 turned down.
PICK = "pick"
THUMB, LARGE = 256, 1600
#: How much of a file is sent at once when a browser asks for a part of it.
CHUNK = 1 << 20


class ViewError(ValueError):
    """Something the page asked for that cannot be done, in words."""


class Viewer:
    """The server: the folder's files, what the page asks of them and the token it must show."""

    def __init__(self, folder: str | Path, port: int = 8791, *, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.folder = Path(folder).expanduser().resolve()
        try:
            self.floor: Path | None = floors.floor_for(self.folder, settings=self.settings)
        except floors.FloorError:
            self.floor = None
        self.files: list[Path] = []
        self.list_files()
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        handler = type("Handler", (_Handler,), {"viewer": self})
        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        except OSError as error:
            raise ViewError(f"port {port} cannot be listened on: {error.strerror or error}; another `media view` "
                            "may be running, or try --port") from None
        self._server.daemon_threads = True

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def start(self) -> Viewer:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    # The files ---------------------------------------------------------------------------------

    def list_files(self) -> None:
        """The folder's files, then those of it on the floor. Each listing has a name of its own (`made`), so a
        picture kept by a browser for one listing's number is never shown for another's."""
        here = list(media_files(self.folder))
        swept = floors.swept_files(self.folder, self.floor) if self.floor is not None else []
        seen = set(here)
        self.files = here + [media for media in swept if media not in seen]
        self.made = secrets.token_hex(4)

    def swept(self, media: Path) -> bool:
        return self.floor is not None and floors.on_floor(media, self.floor)

    def file(self, number: Any) -> Path:
        try:
            return self.files[int(number)]
        except (TypeError, ValueError, IndexError):
            raise ViewError(f"no file {number!r} in this folder") from None

    def name(self, media: Path) -> str:
        """A file's name in the folder; one on the floor is named as it was before it went."""
        if self.swept(media) and self.floor is not None and not floors.on_floor(self.folder, self.floor):
            try:
                return str(floors.home(media, self.floor).relative_to(self.folder))
            except ValueError:
                pass
        try:
            return str(media.relative_to(self.folder))
        except ValueError:
            return media.name

    def listed(self) -> dict[str, Any]:
        """Every file, with what its notes beside it say of the whole of it: enough for the strip and to filter."""
        out = []
        for number, media in enumerate(self.files):
            one: dict[str, Any] = {"i": number, "name": self.name(media), "kind": paths.kind_of(media),
                                   "floor": self.swept(media)}
            here = paths.beside(media)
            try:
                if here.exists():
                    one.update(_whole(view(store.read(here).notes).standing))
                elif not self._writable(media.parent):
                    # its notes are in the engine's store, by its hash: where `detail` finds them
                    found = store.gather(media, settings=self.settings, groups=False)
                    one.update(_whole(view(found.notes).standing))
            except NotesError as error:
                one["broken"] = error.problems[0]
            out.append(one)
        return {"folder": str(self.folder), "by": store.person(self.settings), "files": out, "made": self.made,
                "floor": str(self.floor) if self.floor is not None else None}

    def sweep(self, body: dict[str, Any]) -> dict[str, Any]:
        """Move what was turned down to the floor and bring back what no longer belongs there (`floor.sweep`), or
        with `dry` say how many would move. The files are listed again after, so their numbers change."""
        below = body.get("below")
        try:
            told = floors.sweep(self.folder, below=int(below) if below else None, dry=bool(body.get("dry")),
                                floor=self.floor, settings=self.settings)
        except floors.FloorError as error:
            raise ViewError(str(error)) from None
        if not told.dry:
            floors.tell_database(told)
            self.list_files()
        return {"dry": told.dry, "floor": str(told.floor), "out": len(told.out), "back": len(told.back),
                "left": [f"{self.name(media)}: {why}" for media, why in told.left]}

    def _writable(self, folder: Path) -> bool:
        known = self.__dict__.setdefault("_folders", {})
        if folder not in known:
            known[folder] = paths.writable(folder)
        return known[folder]

    def detail(self, number: Any) -> dict[str, Any]:
        """Everything that stands about one file: beside it, in the store, and in each take it is part of."""
        media = self.file(number)
        found = store.gather(media, settings=self.settings)
        standing = view(found.notes).standing
        people = dict(found.main.people) if found.main else {}
        out: dict[str, Any] = {"i": int(number), "name": self.name(media), "kind": paths.kind_of(media),
                               "floor": self.swept(media), "shown": self.shown(media), "notes": [_told(one, people) for one in standing]}
        out.update(_whole(standing))
        facts = [one.note for one in standing if one.note.kind == "metadata"]
        out["metadata"] = {note.value.get("source"): note.value.get("fields") for note in facts}
        return out

    def shown(self, media: Path) -> str:
        """How the page shows a file: `image` as it is, `preview` a JPEG made from it, `video` or `audio`."""
        kind = paths.kind_of(media)
        if kind == "photo":
            return "image" if media.suffix.lower() in SHOWN else "preview"
        return "audio" if kind == "audio" else "video"

    # Small copies --------------------------------------------------------------------------------

    def picture(self, number: Any, size: int) -> Path | None:
        """A JPEG of a photograph, or of a video a moment in, no more than `size` on its long side; None when one
        cannot be made (a recording, or a photograph with nothing installed to read it)."""
        media = self.file(number)
        folder = self.settings.work_dir / "view"
        kind = paths.kind_of(media)
        if kind == "photo":
            try:
                from ..photos import thumbs

                return thumbs.thumb(media, size, folder)
            except Exception:  # noqa: BLE001 - nothing to read it with: the page shows the file as it is, or its name
                return None
        if kind != "video":
            return None
        stat = media.stat()
        key = hashlib.sha1(f"{media}|{stat.st_size}|{stat.st_mtime_ns}|{size}".encode()).hexdigest()[:20]
        target = folder / "stills" / f"{key}.jpg"
        if not target.exists():
            from .. import ffmpeg

            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f".{target.name}.{threading.get_ident()}.part.jpg")
            try:
                for moment in ("1", "0"):
                    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", moment, "-i", media,
                               "-frames:v", "1", "-vf", f"scale='min({size},iw)':-2", "-q:v", "4", "-update", "1",
                               part)
                    if part.exists() and part.stat().st_size:
                        break
                part.replace(target)
            except Exception:  # noqa: BLE001 - a video with no picture to show, or no ffmpeg
                part.unlink(missing_ok=True)
                return None
        return target

    # What the page says --------------------------------------------------------------------------

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any] | None:
        if path == "/api/sweep":
            return self.sweep(body)
        number = body.get("i")
        media = self.file(number)
        by = store.person(self.settings)
        when = _when(body.get("when"))
        where = _where(body.get("where"))
        if path == "/api/rate":
            stars = body.get("stars")
            mine = self._standing(media, "rating", when)
            if not stars:
                self._withdraw(media, by, mine)
            else:
                self._add(media, store.note(by, "rating", when=when, value={"stars": int(stars)},
                                            why=_words(body.get("why"))))
        elif path == "/api/flag":
            flag = body.get("flag")
            mine = [one for one in self._standing(media, "moment", when) if one.value.get("label") == PICK]
            if flag not in ("pick", "reject"):
                self._withdraw(media, by, mine)
            else:
                self._add(media, store.note(by, "moment", when=when, value={"label": PICK},
                                            sign=1 if flag == "pick" else -1))
        elif path == "/api/tag":
            label = _words(body.get("label"))
            if not label:
                raise ViewError("a tag is a word or a few")
            self._add(media, store.note(by, "tag", when=when, where=where, value={"label": label}))
        elif path == "/api/comment":
            text = _words(body.get("text"))
            if not text:
                raise ViewError("a comment says something")
            self._add(media, store.note(by, "comment", when=when, where=where, value={"text": text}))
        elif path == "/api/withdraw":
            wanted = str(body.get("id") or "")
            known = {note.id for note in store.gather(media, settings=self.settings).notes}
            if wanted not in known:
                raise ViewError("no such note on this file")
            self._add(media, store.note(by, "withdraw", withdraws=[wanted]))
        elif path == "/api/metadata":
            metadata.note_all(media, gps=bool(body.get("gps")), settings=self.settings)
        else:
            return None
        return self.detail(number)

    def _standing(self, media: Path, kind: str, when: list[float] | None) -> list[Note]:
        """The notes of a kind said of just this stretch (the whole file when `when` is None): those that stand, and
        those a later one overruled, so that taking the answer back does not bring an older answer back."""
        asked = WHOLE if when is None else (float(when[0]), float(when[1]))
        found = store.gather(media, settings=self.settings, groups=False)
        now = view(found.notes, kinds=[kind])
        said = [one.note for one in now.standing] + [note for note, _ in now.overruled]
        return [note for note in said if (WHOLE if note.when is None else tuple(note.when)) == asked]

    def _add(self, media: Path, made: dict[str, Any]) -> None:
        store.add(media, made, settings=self.settings)

    def _withdraw(self, media: Path, by: str, standing: list[Note]) -> None:
        if standing:
            self._add(media, store.note(by, "withdraw", withdraws=[note.id for note in standing]))


def _words(said: Any) -> str | None:
    text = " ".join(str(said).split()) if isinstance(said, str) else ""
    return text[:2000] or None


def _when(said: Any) -> list[float] | None:
    if said is None:
        return None
    try:
        start, end = (float(one) for one in said)
    except (TypeError, ValueError):
        raise ViewError("a stretch is a start and an end, in seconds") from None
    if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end < start:
        raise ViewError("a stretch starts at or after 0 and ends at or after its start")
    return [round(start, 3), round(end, 3)]


def _where(said: Any) -> dict[str, Any] | None:
    if said is None:
        return None
    try:
        x, y, w, h = (min(1.0, max(0.0, float(one))) for one in said["box"])
    except (TypeError, ValueError, KeyError):
        raise ViewError("a place is a box: x, y, width and height as shares of the picture") from None
    w, h = min(w, 1.0 - x), min(h, 1.0 - y)
    if w <= 0 or h <= 0:
        raise ViewError("a box has some width and some height")
    return {"box": [round(one, 4) for one in (x, y, w, h)]}


def _ends(span: tuple[float, float]) -> list[float | None] | None:
    if span == WHOLE:
        return None
    return [None if math.isinf(one) else round(one, 3) for one in span]


def _whole(standing: list[Standing]) -> dict[str, Any]:
    """What is said of the whole of a file: its stars, whether it is picked or turned down, and its tags."""
    out: dict[str, Any] = {"stars": 0, "flag": None, "tags": [], "comments": 0, "stretches": 0}
    for one in standing:
        note, whole = one.note, one.note.when is None
        if note.kind == "rating":
            if whole and not note.where:
                out["stars"] = int(note.value.get("stars") or 0)
            else:
                out["stretches"] += 1
        elif note.kind == "moment" and note.value.get("label") == PICK and whole:
            out["flag"] = "reject" if note.sign == -1 else "pick"
        elif note.kind == "tag" and note.sign != -1:
            label = str(note.value.get("label"))
            if label not in out["tags"]:
                out["tags"].append(label)
        elif note.kind == "comment":
            out["comments"] += 1
    return out


def _told(one: Standing, people: dict[str, str]) -> dict[str, Any]:
    """A standing note as the page shows it."""
    note = one.note
    where = note.where or {}
    out: dict[str, Any] = {"id": note.id, "kind": note.kind, "by": note.by, "at": note.at, "value": note.value,
                           "sign": note.sign, "why": note.why, "spans": [_ends(span) for span in one.spans],
                           "who": [people.get(who, who) for who in note.who]}
    if isinstance(where.get("box"), list):
        out["box"] = where["box"]
    elif isinstance(where.get("point"), list):
        out["point"] = where["point"]
    return out


class _Handler(BaseHTTPRequestHandler):
    viewer: Viewer
    protocol_version = "HTTP/1.1"

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        if not self._local():
            return self._send(HTTPStatus.FORBIDDEN, b"served to this machine only", "text/plain")
        parts = urlsplit(self.path)
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        viewer = self.viewer
        try:
            if parts.path in ("/", "/index.html"):
                page = PAGE.read_text(encoding="utf-8").replace("{{token}}", viewer.token)
                return self._send(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")
            if parts.path == "/api/files":
                with viewer.lock:
                    return self._json(viewer.listed())
            if parts.path == "/api/file":
                with viewer.lock:
                    return self._json(viewer.detail(query.get("i")))
            if parts.path in ("/thumb", "/preview"):
                picture = viewer.picture(query.get("i"), THUMB if parts.path == "/thumb" else LARGE)
                if picture is None:
                    return self._send(HTTPStatus.NOT_FOUND, b"no picture of it", "text/plain")
                return self._send(HTTPStatus.OK, picture.read_bytes(), "image/jpeg", cache=True)
            if parts.path == "/media":
                return self._file(viewer.file(query.get("i")))
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        except Exception as error:  # noqa: BLE001 - one bad request is answered, not the end of the server
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:  # noqa: N802
        if not self._local() or self.headers.get("X-Token") != self.viewer.token:
            return self._send(HTTPStatus.FORBIDDEN, b'{"error": "not this page"}', "application/json")
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ViewError("not a request of this page")
            with self.viewer.lock:
                answer = self.viewer.post(urlsplit(self.path).path, body)
            if answer is None:
                return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
            return self._json(answer)
        except Exception as error:  # noqa: BLE001
            return self._json({"error": str(error).splitlines()[-1].strip()}, HTTPStatus.BAD_REQUEST)

    def _file(self, media: Path) -> None:
        """A file of the folder, or the part of it a player asks for."""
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

    def _send(self, status: HTTPStatus, body: bytes, kind: str, *, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def run(folder: str | Path, port: int = 8791, *, open_page: bool = True, say: Callable[[str], None] = print) -> None:
    """Serve the page for a folder until stopped."""
    server = Viewer(folder, port)
    kinds: dict[str, int] = {}
    for media in server.files:
        kinds[paths.kind_of(media)] = kinds.get(paths.kind_of(media), 0) + 1
    say(f"{len(server.files)} files in {server.folder}"
        + (": " + ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items())) if kinds else ""))
    say(f"notes are written as {store.person(server.settings)}, beside each file")
    say(f"serving {server.address} (Ctrl-C to stop)")
    if open_page:
        webbrowser.open(server.address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server._server.server_close()
