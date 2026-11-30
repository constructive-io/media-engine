"""The recorder, served to a browser on this machine.

    with serve.Recorder("my-voices") as served:
        print(served.address)

The page is built from `apps/recorder` into `page/`. It asks for these, all
answered as JSON unless a sound is asked for:

    GET    /api/library                      the library's voices, and the takes kept
    POST   /api/takes?persona=P&emotion=M     a WAV take, kept as originals/takes/P/M/WHEN.wav
    DELETE /api/takes?file=F                 a take thrown away
    GET    /api/file?file=F                  a take or a clip, to listen to
    POST   /api/clip                         {persona, emotion, take, by, kind, on?, name?, note?}
    POST   /api/hear                         {persona, emotion, text}: a WAV of the clip's voice saying it

Whose voice it is and by what right it is here are never filled in by the
server: the person keeping the library says them, every time.

It listens on this machine only and answers only its own page: a page
anywhere could otherwise ask a browser to write into the library.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import RecordError

PAGE = Path(__file__).resolve().parent / "page"
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
KINDS = ("own", "permission", "licensed", "synthetic")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: A take is a few minutes at most: past this it is not a take.
MOST_TAKE = 64 * 1024 * 1024
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".wav": "audio/wav", ".flac": "audio/flac", ".woff2": "font/woff2", ".json": "application/json"}
#: What /api/file hands out: sound, and nothing a browser would run. A library is written by
#: whoever keeps it; a page in it must never be served as this server's own.
SOUNDS = {".wav": "audio/wav", ".flac": "audio/flac", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
          ".opus": "audio/ogg"}


class Problem(Exception):
    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


def named(value: Any, what: str) -> str:
    """A persona's or a mood's name, as a library writes it: lower case, joined by hyphens."""
    if not isinstance(value, str) or not NAME.match(value):
        raise Problem(HTTPStatus.BAD_REQUEST, f"{what} is lower case letters and numbers, joined by hyphens")
    return value


class Recorder:
    """A server for recording into the library in `folder`.

    `synthesizer` says a few words in a clip's voice, for hearing it; without
    one, the configured speech adapter is made the first time it is asked.
    `transcriber` writes down a clip's words; without one, the configured one
    is made when a clip is cut, unless `listen` is false.
    """

    def __init__(self, folder: str | Path, *, port: int = 0, synthesizer: Any = None, transcriber: Any = None,
                 listen: bool = True) -> None:
        self.library = Path(folder).expanduser().resolve()
        if not (self.library / "media-library.json").is_file():
            raise RecordError(f"{self.library} is no library: it has no media-library.json. "
                              "Start one with `media init library NAME`")
        self.takes = self.library / "originals" / "takes"
        self._synthesizer = synthesizer
        self._transcriber = transcriber
        self._listen = listen
        self._speaking = threading.Lock()
        # Cutting a clip reads the library's manifest and writes it back: two at once would lose one.
        self._clipping = threading.Lock()
        handler = type("Handler", (_Handler,), {"recorder": self})
        try:
            self._server = _Server(("127.0.0.1", port), handler)
        except OSError as error:
            raise RecordError(f"port {port} cannot be listened on: {error.strerror or error}") from None
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> Recorder:
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._thread.is_alive():
            self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> Recorder:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def ours(self, host: str | None, origin: str | None) -> bool:
        """Whether a request came from this server's own page, or from no page at all."""
        here = {f"{name}:{self.port}" for name in ("127.0.0.1", "localhost")}
        return host in here and (origin is None or origin in {f"http://{one}" for one in here})

    # What the page asks for.

    def inside(self, given: Any) -> Path:
        """A file the page named, held to the library's takes and clips."""
        if not isinstance(given, str) or not given:
            raise Problem(HTTPStatus.BAD_REQUEST, "no file was named")
        path = (self.library / given).resolve()
        if not any(path.is_relative_to(root) and path != root for root in (self.takes, self.library / "voices")):
            raise Problem(HTTPStatus.BAD_REQUEST, "that is not one of the library's takes or clips")
        return path

    def catalogue(self) -> dict[str, Any]:
        manifest = json.loads((self.library / "media-library.json").read_text(encoding="utf-8"))
        voices = manifest.get("voices") if isinstance(manifest.get("voices"), list) else []
        takes = []
        if self.takes.is_dir():
            for take in self.takes.glob("*/*/*.wav"):
                persona, emotion = take.parent.parent.name, take.parent.name
                if NAME.match(persona) and NAME.match(emotion):
                    stat = take.stat()
                    takes.append({"persona": persona, "emotion": emotion,
                                  "file": take.relative_to(self.library).as_posix(), "bytes": stat.st_size,
                                  "at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()})
        takes.sort(key=lambda one: one["at"], reverse=True)
        return {"library": str(self.library), "name": manifest.get("name"), "voices": voices, "takes": takes}

    def keep(self, persona: str, emotion: str, sound: bytes) -> dict[str, Any]:
        if sound[:4] != b"RIFF" or sound[8:12] != b"WAVE":
            raise Problem(HTTPStatus.BAD_REQUEST, "a take is sent as a WAV recording")
        folder = self.takes / persona / emotion
        folder.mkdir(parents=True, exist_ok=True)
        when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S-%fZ")
        take = folder / f"{when}.wav"
        take.write_bytes(sound)
        return {"file": take.relative_to(self.library).as_posix()}

    def throw_away(self, given: Any) -> None:
        take = self.inside(given)
        if not take.is_relative_to(self.takes):
            raise Problem(HTTPStatus.BAD_REQUEST, "only a take is thrown away here; a clip is the library's")
        take.unlink(missing_ok=True)

    def clip(self, asked: dict[str, Any]) -> dict[str, Any]:
        from .. import libraries

        persona = named(asked.get("persona"), "the voice's name")
        emotion = named(asked.get("emotion"), "the mood")
        take = self.inside(asked.get("take"))
        if not take.is_relative_to(self.takes) or not take.is_file():
            raise Problem(HTTPStatus.BAD_REQUEST, "a clip is cut from one of the takes")
        by = asked["by"].strip() if isinstance(asked.get("by"), str) else ""
        kind = asked.get("kind")
        # Neither is ever filled in here: only the person keeping the library can say them.
        if not by:
            raise Problem(HTTPStatus.BAD_REQUEST, "say whose voice this is")
        if kind not in KINDS:
            raise Problem(HTTPStatus.BAD_REQUEST, f"say by what right the voice is here: {', '.join(KINDS)}")
        on = asked["on"] if isinstance(asked.get("on"), str) and DAY.match(asked["on"]) else None
        text = {key: asked[key].strip() for key in ("name", "note")
                if isinstance(asked.get(key), str) and asked[key].strip()}
        listens = self._transcriber
        if listens is None and self._listen:
            from ..transcription import transcriber

            try:
                listens = self._transcriber = transcriber()
            except Exception:  # noqa: BLE001 - nothing can listen here: the clip is cut, its words left to a person
                listens = None
        try:
            with self._clipping:
                return libraries.clip(self.library, persona, take, by=by, kind=kind, on=on, emotion=emotion,
                                      transcriber=listens, **text)
        except libraries.LibraryError as error:
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY, str(error)) from None

    def hear(self, asked: dict[str, Any]) -> bytes:
        """A few words said in the voice of a clip in this library, before the voice is given to anybody."""
        from .. import speech

        persona = named(asked.get("persona"), "the voice's name")
        emotion = named(asked.get("emotion") or "neutral", "the mood")
        words = asked["text"].strip()[:400] if isinstance(asked.get("text"), str) else ""
        if not words:
            raise Problem(HTTPStatus.BAD_REQUEST, "give a few words to say")
        clip = self.library / "voices" / persona / f"{emotion}.flac"
        said = clip.with_suffix(".txt")
        if not clip.is_file():
            raise Problem(HTTPStatus.NOT_FOUND, f"there is no clip of {persona}, {emotion}, to hear yet")
        voice = speech.Voice(persona, emotion=emotion, reference_audio=str(clip),
                             reference_text=said.read_text(encoding="utf-8").strip() if said.is_file() else None)
        seed = asked.get("seed") if isinstance(asked.get("seed"), int) else None
        with self._speaking:  # one model, one line at a time
            if self._synthesizer is None:
                from ..settings import Settings

                self._synthesizer = speech.synthesizer(settings=Settings.from_env())
            with tempfile.TemporaryDirectory(prefix="record-") as folder:
                try:
                    out = self._synthesizer.say(words, Path(folder) / "said.wav", voice=voice, seed=seed)
                except speech.SpeechError as error:
                    raise Problem(HTTPStatus.BAD_GATEWAY, str(error)) from None
                return Path(out).read_bytes()


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    recorder: Recorder
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - the names the standard library calls
        self._answer("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._answer("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._answer("DELETE")

    def _answer(self, method: str) -> None:
        recorder = self.recorder
        if not recorder.ours(self.headers.get("Host"), self.headers.get("Origin")):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "this serves the machine it runs on, and only its own page"})
            return
        parts = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        try:
            if not parts.path.startswith("/api/"):
                if method != "GET":
                    raise Problem(HTTPStatus.METHOD_NOT_ALLOWED, "the page is only read")
                self._send_page(parts.path)
                return
            route = f"{method} {parts.path}"
            if route == "GET /api/library":
                self._send_json(HTTPStatus.OK, recorder.catalogue())
            elif route == "POST /api/takes":
                persona = named(query.get("persona"), "the voice's name")
                emotion = named(query.get("emotion"), "the mood")
                self._send_json(HTTPStatus.CREATED, recorder.keep(persona, emotion, self._body()))
            elif route == "DELETE /api/takes":
                recorder.throw_away(query.get("file"))
                self._send_json(HTTPStatus.OK, {"ok": True})
            elif route == "GET /api/file":
                path = recorder.inside(query.get("file"))
                if path.suffix.lower() not in SOUNDS:
                    raise Problem(HTTPStatus.FORBIDDEN, "only takes and clips are handed out, as sound")
                if not path.is_file():
                    raise Problem(HTTPStatus.NOT_FOUND, "there is no such file")
                self._send_bytes(HTTPStatus.OK, path.read_bytes(), SOUNDS[path.suffix.lower()])
            elif route == "POST /api/clip":
                self._send_json(HTTPStatus.OK, recorder.clip(self._json()))
            elif route == "POST /api/hear":
                self._send_bytes(HTTPStatus.OK, recorder.hear(self._json()), "audio/wav")
            else:
                raise Problem(HTTPStatus.NOT_FOUND, f"nothing answers {route}")
        except Problem as problem:
            self._send_json(problem.status, {"error": str(problem)})
        except Exception as error:  # noqa: BLE001 - whatever went wrong, the page is told and the server goes on
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"})

    def _body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            raise Problem(HTTPStatus.LENGTH_REQUIRED, "nothing was sent")
        if length > MOST_TAKE:
            raise Problem(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "that is too long to be a take")
        return self.rfile.read(length)

    def _json(self) -> dict[str, Any]:
        try:
            asked = json.loads(self._body())
        except ValueError:
            raise Problem(HTTPStatus.BAD_REQUEST, "that was not JSON") from None
        if not isinstance(asked, dict):
            raise Problem(HTTPStatus.BAD_REQUEST, "send an object")
        return asked

    def _send_page(self, path: str) -> None:
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        file = (PAGE / name).resolve()
        if not file.is_relative_to(PAGE) or not file.is_file():
            raise Problem(HTTPStatus.NOT_FOUND, "there is no such page")
        self._send_bytes(HTTPStatus.OK, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))

    def _send_json(self, status: HTTPStatus, value: Any) -> None:
        self._send_bytes(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json")

    def _send_bytes(self, status: HTTPStatus, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass
