"""A page to settle what the readers disagreed on, served on this machine.

`media read FILE OUT.md --settle` serves it once the document is read: one
disagreement at a time, with its crop of the page, what the main and the
second reader read there, and a box to type what the page says when neither
is right. A choice is kept (`store`), with who made it and when, and put into
OUT.md at once; reading the document again puts it in again, for as long as
the readers read the page the same way. A choice can be changed, or taken
back: the main reader's words are put back and the choice is forgotten.

It is served on 127.0.0.1 only, and answers only to a browser that asks for
it by that name: the document is the person's own. Everything that changes
something must carry a token the page was given when it was served. The only
files sent are the crops of the document's own report, each asked for by the
number of its disagreement. The page itself is built from `apps/pages`
(`src/settle`) and kept in `settlepage/`; its files are sent by their exact
names and nothing else of the package is.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import ReadingError, check

PORT = 8792
#: The page, as `apps/pages` builds it (`pnpm build` there): `index.html`, and the files it names in `assets/`.
PAGE = Path(__file__).with_name("settlepage")
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".png": "image/png", ".map": "application/json"}
SAME = ("main", "second", "before", "after")


class SettleError(ReadingError):
    """Something the page asked for that cannot be done, in words."""


def items(report: dict[str, Any], kept: Any) -> list[dict[str, Any]]:
    """Every disagreement of a report that is a person's to settle: those still to look at, each with its crop
    and what a person chose, if anyone has since, and those a person had settled when the document was last read
    (`earlier`: no crop was drawn of them)."""
    out = []
    for page in report.get("pages_done", []):
        checks = page.get("checks") or {}
        chosen = kept.choices(page["key"])
        crops = page.get("crops") or []
        boxes = page.get("boxes") or []
        k = 0
        for d in checks.get("differences", []):
            if d.get("settled"):
                continue
            told = {key: d[key] for key in SAME}
            found = next((c for c in chosen if all(c[key] == told[key] for key in told)), None)
            item = {"page": page["page"], "key": page["key"], "told": told, "why": d.get("why", ""),
                    "for_main": list(d.get("for_main") or []), "for_second": list(d.get("for_second") or []),
                    "crop": None, "box": None, "earlier": d.get("chosen") is not None,
                    "chosen": found["chosen"] if found else None, "by": found["by"] if found else "",
                    "at": found.get("at", "") if found else ""}
            if item["earlier"]:
                if found is None:   # the report says it was settled, and what is kept no longer does
                    item["chosen"], item["by"] = d["chosen"], d.get("chosen_by", "")
            else:
                item["crop"] = crops[k] if k < len(crops) else None
                item["box"] = boxes[k] if k < len(boxes) else None
                k += 1
            out.append(item)
    return out


def _page_text(text: str, number: int) -> re.Match[str] | None:
    return re.search(rf"(<!-- page {number} -->\n)(.*?)(?=\n<!-- page |\Z)", text, flags=re.S)


def put(out: Path, number: int, difference: dict[str, str], chosen: str, was: str | None = None) -> bool:
    """Put what a person chose into the text of page `number` of `out`; whether it could be placed. `was` is
    what stood there before, when a choice is changed or taken back: the place is found by it, and by the main
    reader's words when it is not there."""
    text = out.read_text(encoding="utf-8")
    found = _page_text(text, number)
    if not found:
        return False
    settled = None
    if was is not None and was != difference["main"]:
        settled = check.settle(found.group(2), check.Difference(**{**difference, "main": was}), chosen)
    if settled is None:
        settled = check.settle(found.group(2), check.Difference(**difference), chosen)
    if settled is None:
        return False
    out.write_text(text[:found.start(2)] + settled + text[found.end(2):], encoding="utf-8")
    return True


def placed(text: str, number: int, difference: dict[str, str], chosen: str) -> bool:
    """Whether `chosen` stands at a disagreement's place in the text of page `number`. The main reader's own
    words need no placing: they stand even where the place is found more than once."""
    found = _page_text(text, number)
    if not found:
        return False
    there = check.Difference(**{**difference, "main": chosen})
    if check.settle(found.group(2), there, chosen) is not None:
        return True
    if chosen != difference["main"]:
        return False
    words = [check.key(word) for word in found.group(2).split()]
    place = [check.key(word) for word in (*there.before.split()[-3:], *chosen.split(), *there.after.split()[:2])]
    return any(words[at:at + len(place)] == place for at in range(len(words) - len(place) + 1))


class Settler:
    """The server: the document's disagreements, what the page asks of them and the token it must show."""

    def __init__(self, out: str | Path, kept: Any, port: int = PORT, *, by: str = "") -> None:
        self.out = Path(out).expanduser()
        self.folder = self.out.with_name(self.out.stem + ".checks")
        self.kept = kept
        #: Whose name the page starts with: it is asked for there when there is none.
        self.by = by
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.report: dict[str, Any] = {}
        self.items: list[dict[str, Any]] = []
        self.made = ""
        self._read_at: int | None = None
        try:
            self.load()
        except OSError:
            raise SettleError(f"{self.out.name} has no report to settle: read it first, with `media read FILE "
                              f"{self.out.name}`") from None
        handler = type("Handler", (_Handler,), {"settler": self})
        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        except OSError as error:
            raise SettleError(f"port {port} cannot be listened on: {error.strerror or error}; another "
                              "`media read --settle` may be running, or try --port") from None
        self._server.daemon_threads = True

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def serve_forever(self) -> None:
        self._server.serve_forever(poll_interval=0.2)

    def start(self) -> Settler:
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def stop_listening(self) -> None:
        """Let go of the port, once `serve_forever` has returned."""
        self._server.server_close()

    # What there is to settle ---------------------------------------------------------------

    def load(self) -> None:
        """Read the report, when it is not the one that was read: the document may be read again while this runs."""
        path = self.folder / "report.json"
        at = path.stat().st_mtime_ns
        if at == self._read_at:
            return
        self.report = json.loads(path.read_text(encoding="utf-8"))
        self.items = items(self.report, self.kept)
        self._read_at = at
        self.made = secrets.token_hex(4)

    def listed(self) -> dict[str, Any]:
        """Everything the page shows: the document, its readers and every disagreement with where it stands."""
        try:
            self.load()
        except (OSError, ValueError):
            pass   # being written again: what was read stands until it is whole
        try:
            text = self.out.read_text(encoding="utf-8")
        except OSError:
            text = ""
        report = self.report
        return {"name": self.out.name, "source": Path(str(report.get("source") or "")).name,
                "readers": list(report.get("readers") or []), "pages": report.get("pages", 0),
                "read": report.get("read", 0), "by": self.by, "made": self.made, "label": check.LABEL,
                "items": [self._told(n, item, text) for n, item in enumerate(self.items)]}

    def _told(self, n: int, item: dict[str, Any], text: str | None = None) -> dict[str, Any]:
        if text is None:
            try:
                text = self.out.read_text(encoding="utf-8")
            except OSError:
                text = ""
        chosen = item["chosen"]
        return {"n": n, "page": item["page"], **item["told"], "why": item["why"], "for_main": item["for_main"],
                "for_second": item["for_second"], "crop": self._crop(item) is not None, "box": item["box"],
                "earlier": item["earlier"], "chosen": chosen, "by": item["by"], "at": item["at"],
                "placed": None if chosen is None else placed(text, item["page"], item["told"], chosen)}

    def _crop(self, item: dict[str, Any]) -> Path | None:
        """An item's crop: a picture of the report's own `crops` folder, found by its exact name there."""
        if not item["crop"]:
            return None
        name = str(item["crop"]).rsplit("/", 1)[-1]
        try:
            held = {file.name: file for file in (self.folder / "crops").iterdir() if file.is_file()}
        except OSError:
            return None
        found = held.get(name)
        return found if found is not None and found.suffix == ".png" else None

    def crop(self, number: Any) -> Path | None:
        try:
            return self._crop(self.items[int(number)])
        except (ValueError, TypeError, IndexError):
            return None

    # What the page asks --------------------------------------------------------------------

    def _item(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if body.get("made") != self.made:
            raise SettleError("the document was read again since this page was loaded: load the page again")
        try:
            n = int(body["n"])
            if n < 0:
                raise IndexError
            return n, self.items[n]
        except (ValueError, KeyError, IndexError, TypeError):
            raise SettleError("not a disagreement of this document") from None

    def choose(self, body: dict[str, Any]) -> dict[str, Any]:
        """Keep a choice, and put it into the text."""
        n, item = self._item(body)
        if not isinstance(body.get("chosen"), str):
            raise SettleError("not a choice")
        chosen, by = " ".join(body["chosen"].split()), str(body.get("by") or "").strip()
        if not by:
            raise SettleError("say who you are: your name is kept with the choice")
        was = item["chosen"]
        self.kept.choose(item["key"], item["told"], chosen, by)
        item["chosen"], item["by"] = chosen, by
        item["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        put(self.out, item["page"], item["told"], chosen, was)
        told = self._told(n, item)
        return {"ok": True, "placed": told["placed"], "item": told}

    def take_back(self, body: dict[str, Any]) -> dict[str, Any]:
        """Take a choice back: the main reader's words stand in the text again, and it is to settle again."""
        n, item = self._item(body)
        was = item["chosen"]
        if was is None:
            raise SettleError("nothing was settled there")
        main = item["told"]["main"]
        put(self.out, item["page"], item["told"], main, was)
        self.kept.forget(item["key"], item["told"])
        item["chosen"], item["by"], item["at"] = None, "", ""
        try:
            fits = placed(self.out.read_text(encoding="utf-8"), item["page"], item["told"], main)
        except OSError:
            fits = False
        return {"ok": True, "placed": fits, "item": self._told(n, item)}

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any] | None:
        if path == "/api/choose":
            return self.choose(body)
        if path == "/api/take-back":
            return self.take_back(body)
        return None


class _Handler(BaseHTTPRequestHandler):
    settler: Settler
    protocol_version = "HTTP/1.1"

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        if not self._local():
            return self._send(HTTPStatus.FORBIDDEN, b"served to this machine only", "text/plain")
        parts = urlsplit(self.path)
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        settler = self.settler
        try:
            if parts.path in ("/", "/index.html"):
                page = (PAGE / "index.html").read_text(encoding="utf-8").replace("{{token}}", settler.token)
                return self._send(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")
            if parts.path.startswith("/assets/"):
                # One of the page's own files, by the exact name it has in the folder: nothing is found by a path.
                name = parts.path[len("/assets/"):]
                held = {file.name: file for file in (PAGE / "assets").iterdir() if file.is_file()}
                if name not in held:
                    return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return self._send(HTTPStatus.OK, held[name].read_bytes(),
                                  TYPES.get(held[name].suffix, "application/octet-stream"))
            if parts.path == "/api/items":
                with settler.lock:
                    return self._json(settler.listed())
            if parts.path == "/api/crop":
                with settler.lock:
                    crop = settler.crop(query.get("n")) if query.get("v") == settler.made else None
                if crop is None:
                    return self._send(HTTPStatus.NOT_FOUND, b"no crop of it", "text/plain")
                return self._send(HTTPStatus.OK, crop.read_bytes(), "image/png", cache=True)
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        except Exception as error:  # noqa: BLE001 - one bad request is answered, not the end of the server
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:  # noqa: N802
        if not self._local() or self.headers.get("X-Token") != self.settler.token:
            return self._send(HTTPStatus.FORBIDDEN, b'{"error": "not this page"}', "application/json")
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise SettleError("not a request of this page")
            with self.settler.lock:
                answer = self.settler.post(urlsplit(self.path).path, body)
            if answer is None:
                return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
            return self._json(answer)
        except Exception as error:  # noqa: BLE001
            return self._json({"error": (str(error).splitlines() or ["it could not be done"])[-1].strip()},
                              HTTPStatus.BAD_REQUEST)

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
