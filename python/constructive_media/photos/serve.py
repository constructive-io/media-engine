"""The page to go through a collection of photographs on, served to this machine.

    media photos serve

It is served on 127.0.0.1 only, and answers only to a browser that asks for
it by that name, so a web page elsewhere cannot reach it by renaming itself.
Everything that changes something (naming a face, setting a date, moving
files) must carry a token the page was given when it was served, so a page
elsewhere cannot make those changes from the person's own browser either.

The page is built by `apps/pages` (`pnpm build:page photos` there) into the
folder beside this file: `index.html`, and the files it names in `assets/`,
each served by the exact name it has there.

The database is one connection, used by one request at a time. What takes
long (adding a folder, looking for faces, looking for look-alikes) is a job:
one at a time, on a connection of its own, and the page asks how far it is.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .. import db
from ..notes import desktop
from ..settings import Settings

#: The page, as `apps/pages` builds it: `index.html`, and the files it names in `assets/`.
PAGE = Path(__file__).with_name("page")
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".png": "image/png", ".map": "application/json"}
#: What the folder dialog says over the folders, for each thing a folder is chosen for.
PROMPTS = {"sorted": "Sort photographs into this folder", "aside": "Put the other copies in this folder",
           "into": "Copy the photographs into this folder", "add": "Add the photographs in this folder",
           "empty": "The folder of duplicate copies to empty"}
#: How many lines of what a job said are kept for the page.
LINES = 200


class Job:
    """Something that takes long, done away from the page's requests: what it is, what it has said, how it ended."""

    def __init__(self, number: int, what: str, title: str) -> None:
        self.number, self.what, self.title = number, what, title
        self.lines: list[str] = []
        self.running = True
        self.error: str | None = None
        self.result: dict[str, Any] | None = None

    def say(self, line: str) -> None:
        self.lines.append(line.strip())
        del self.lines[:-LINES]

    def said(self) -> dict[str, Any]:
        return {"id": self.number, "what": self.what, "title": self.title, "running": self.running,
                "lines": self.lines[-12:], "error": self.error, "result": self.result}


class Photos:
    """The server: the page, what it asks for and the token it must show."""

    #: Whether faces named here are said in notes beside their photographs (None: as the settings say).
    beside: bool | None = None
    #: Whether a job is done away from the request that asked for it (the tests do it there and then).
    background: bool = True
    #: The face finder a job uses (None: the configured one).
    finder: Any = None

    def __init__(self, port: int = 8790, *, settings: Settings | None = None) -> None:
        from . import PhotoError

        self.settings = settings or Settings.from_env()
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.choosing = threading.Lock()
        self.job: Job | None = None
        #: The folders this page put files in, or was told to: each can be shown in the file manager.
        self.places: set[Path] = set()
        handler = type("Handler", (_Handler,), {"photos": self})
        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        except OSError as error:
            raise PhotoError(f"port {port} cannot be listened on: {error.strerror or error}; "
                             "another `media photos serve` may be running, or try --port") from None
        self._server.daemon_threads = True

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def start(self) -> Photos:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    # What the page asks for --------------------------------------------------------------------

    def get(self, path: str, query: dict[str, str]) -> Any:
        from .. import photos
        from ..faces import store

        asked = {"who": query.get("who") or None, "folder": query.get("folder") or None,
                 "undated": query.get("undated") == "1", "unnamed": query.get("unnamed") == "1",
                 "year": int(query["year"]) if query.get("year") else None, "unsorted": query.get("unsorted") == "1"}
        if path == "/api/summary":
            from . import alike, sorting

            return {**summary(), "sorting": sorting.state(), "manager": desktop.manager(),
                    "chooser": desktop.can_choose(), "trash": _has_trash(alike), "job": self.job.said() if self.job else None}
        if path == "/api/job":
            return {"job": self.job.said() if self.job else None}
        if path == "/api/photos":
            return photos.browse(offset=int(query.get("offset", 0)), limit=min(int(query.get("limit", 200)), 1000),
                                 **asked)
        if path == "/api/photo-ids":
            return {"ids": photos.ids(**asked)}
        if path.startswith("/api/photo/"):
            return photos.photo(path.rsplit("/", 1)[1])
        if path == "/api/people":
            cur = db.cursor()
            cur.execute("SELECT persona_id::text, short_name FROM media_image.people")
            shorts = dict(cur.fetchall())
            return [_person(person, shorts.get(str(person.id))) for person in store.people()]
        if path == "/api/names":
            return names()
        if path == "/api/groups":
            return [{"number": group.number, "faces": group.faces, "like": group.like,
                     "faceIds": [str(face_id) for face_id in group.face_ids[:60]]}
                    for group in store.groups(int(query.get("limit", 200)))]
        if path == "/api/faces":
            return faces_of(query.get("person", ""), query.get("kind", "suggested"), int(query.get("limit", 300)))
        if path == "/api/sort":
            from . import sorting

            return {**sorting.state(), "list": sorting.waiting(query.get("kind", "ready"), int(query.get("limit", 2000)))}
        if path == "/api/alike":
            from . import alike

            return [_set(each) for each in alike.sets(sure_only=query.get("sure") == "1")]
        if path == "/api/batches":
            return batches()
        return None

    def post(self, path: str, body: dict[str, Any]) -> Any:
        answer = self._post(path, body)
        if answer is not None and path in _RENAMES:
            # A sorted photograph is renamed as soon as what its name says changes.
            from . import sorting

            steps = sorting.stale()
            if steps:
                answer["renamed"] = sorting.apply(steps).renamed
        return answer

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        from ..faces import store
        from . import organize, sorting

        if path == "/api/where":
            return where(body)
        if path == "/api/reveal":
            return self.reveal(body)
        if path == "/api/job/start":
            return self.begin(body)
        if path == "/api/export":
            file = _folder(body["file"], "file")
            if file.is_dir():
                raise ValueError(f"{file} is a folder: say the file to write, as {file / 'photographs.jsonl'}")
            written = sorting.export(file)
            self.places.add(file.parent.resolve())
            return {"written": written, "file": str(file), "folder": str(file.parent.resolve())}
        if path == "/api/import":
            file = _folder(body["file"], "file")
            if not file.is_file():
                raise ValueError(f"there is no file {file}")
            done = sorting.import_(file)
            return {"photos": done.photos, "unknown": done.unknown, "named": done.named, "drawn": done.drawn}
        if path == "/api/dates/read":
            from .dates import date_all

            found = date_all()
            return {"read": len(found), "undated": sum(when is None or when.source == "file" for _, when in found)}
        if path == "/api/name":
            named = store.name_faces(body["faces"], body.get("who") or None, new=bool(body.get("new")),
                                     beside=self.beside)
            return {"named": named, "suggested": store.suggest()}
        if path == "/api/name-group":
            named = store.name_group(int(body["group"]), body["who"], new=bool(body.get("new")),
                                     leave_out=body.get("leaveOut", []), beside=self.beside)
            return {"named": named, "suggested": store.suggest()}
        if path == "/api/refuse":
            return {"refused": store.refuse(body["faces"], beside=self.beside), "suggested": store.suggest()}
        if path == "/api/ignore":
            return {"ignored": store.ignore(body["faces"], bool(body.get("ignored", True)))}
        if path == "/api/draw":
            face_id = store.draw(body["photo"], *(float(body[k]) for k in "xywh"), body["who"],
                                 new=bool(body.get("new")), beside=self.beside)
            return {"face": str(face_id)}
        if path == "/api/regroup":
            sizes = store.group() if store.models() else []
            return {"groups": len(sizes), "suggested": store.suggest() if store.models() else 0}
        if path == "/api/date":
            from .dates import parse, set_by_person

            when = parse(body["when"]) if body.get("when") else None
            return {"changed": set_by_person(body["photos"], when), "date": when.label() if when else None}
        if path in ("/api/organize/plan", "/api/organize/apply"):
            rename = bool(body.get("rename"))
            into = Path(body["into"]).expanduser() if body.get("into") else None
            moves = organize.plan(into=into, pattern=body.get("pattern") or None, rename=rename,
                                  who=body.get("who") or None, match=body.get("match") or None)
            if path.endswith("/plan"):
                return {"count": len(moves), "moves": [
                    {"from": str(m.source), "to": str(m.target), "name": m.source.name,
                     "target": m.target.name if rename else str(m.target.relative_to(into.resolve()))}
                    for m in moves[:500]]}
            done = organize.apply(moves, rename=rename)
            if into is not None and not rename:
                self.places.add(into.resolve())
            return {"batch": str(done.batch), "moved": done.moved, "to": str(into.resolve()) if into and not rename else None,
                    "failed": [[str(source), why] for source, why in done.failed]}
        if path == "/api/done":
            done = sorting.mark_done(body["photos"], bool(body.get("done", True)))
            answer: dict[str, Any] = {"done": done}
            if body.get("done", True) and body.get("into"):
                answer.update(_sorted(sorting.apply(sorting.plan(_folder(body["into"]), body["photos"]),
                                                    _folder(body["into"]))))
                self.places.add(_folder(body["into"]).resolve())
            return answer
        if path == "/api/done/ready":
            ids = sorting.ready(named_only=not body.get("all"))
            return {"done": sorting.mark_done(ids)}
        if path in ("/api/sort/plan", "/api/sort/apply"):
            into = _folder(body["into"])
            steps = sorting.plan(into, body.get("photos"))
            if path.endswith("/plan"):
                return {"sort": sum(s.mode == "sort" for s in steps), "aside": sum(s.mode == "aside" for s in steps),
                        "into": str(into.resolve()),
                        "steps": [{"from": str(s.source), "to": str(s.target), "mode": s.mode} for s in steps[:500]]}
            self.places.add(into.resolve())
            return _sorted(sorting.apply(steps, into))
        if path == "/api/person":
            if body.get("name"):
                sorting.rename_person(body["person"], body["name"])
            short = sorting.set_short_name(body["person"], body.get("short"))
            steps = sorting.stale()
            return {"short": short, "renamed": sorting.apply(steps).renamed if steps else 0}
        if path.startswith("/api/alike/"):
            for key in ("aside", "folder"):
                if body.get(key):
                    self.places.add(_folder(body[key]).resolve())
            return _alike(path.rsplit("/", 1)[1], body)
        if path == "/api/organize/undo":
            batch, undone, failed = organize.undo(body.get("batch") or None)
            return {"batch": str(batch), "undone": undone, "failed": failed}
        return None

    # The desktop -------------------------------------------------------------------------------

    def reveal(self, body: dict[str, Any]) -> dict[str, Any]:
        """Show a photograph on record in the system's file manager, or a folder that holds photographs on record
        or that this page put files in. No other place is ever shown."""
        from .. import photos

        if body.get("photo"):
            path = photos.asset_path(str(body["photo"]))
        else:
            path = _folder(str(body.get("path") or "")).resolve()
            if path not in self.places and not _holds_photographs(path):
                raise ValueError("only a photograph on record, the folder one is in, or a folder this page put "
                                 "files in can be shown")
        if not path.exists():
            raise ValueError(f"{path} is no longer there")
        try:
            desktop.reveal(path)
        except desktop.DesktopError as error:
            raise ValueError(str(error)) from None
        return {"shown": str(path)}

    def choose_folder(self, body: dict[str, Any]) -> dict[str, Any]:
        """Open the system's folder dialog on this machine and say which folder was chosen. One at a time; it is
        waited on outside the lock the rest of the page's requests take, so the page goes on working."""
        if not desktop.can_choose():
            return {"path": None, "unavailable": True}
        if not self.choosing.acquire(blocking=False):
            raise ValueError("a folder dialog is already open: it may be behind this window")
        try:
            chosen = desktop.choose_folder(PROMPTS.get(str(body.get("for")), "Choose a folder"))
        except desktop.DesktopError as error:
            raise ValueError(str(error)) from None
        finally:
            self.choosing.release()
        return {"path": str(chosen) if chosen is not None else None, "unavailable": False}

    # Jobs --------------------------------------------------------------------------------------

    def begin(self, body: dict[str, Any]) -> dict[str, Any]:
        """Start something that takes long: `add` a folder of photographs, look for `faces` in what has not been
        looked at, or look for look-`alike`s. One at a time; `/api/job` says how far it is."""
        what = str(body.get("what"))
        if self.job and self.job.running:
            raise ValueError(f"{self.job.title} is still going: wait for it to end")
        if what == "add":
            folder = _folder(str(body.get("folder") or ""))
            if not folder.is_dir():
                raise ValueError(f"there is no folder {folder}")
            title, work = f"Adding {folder}", lambda say: self._add(folder, say)
        elif what == "faces":
            title, work = "Looking for faces", self._faces
        elif what == "alike":
            title, work = "Looking for look-alikes", self._alike
        else:
            raise ValueError(f"there is no job called {what}")
        job = self.job = Job((self.job.number if self.job else 0) + 1, what, title)

        def run(own: bool) -> None:
            try:
                if own:
                    with db.apart(self.settings):    # this thread's own connection: one is not shared between threads
                        job.result = work(job.say)
                else:
                    job.result = work(job.say)
            except Exception as error:  # noqa: BLE001 - said to the page, which shows it
                job.error = str(error).strip().splitlines()[-1] if str(error).strip() else type(error).__name__
            finally:
                job.running = False

        if self.background:
            threading.Thread(target=run, args=(True,), daemon=True).start()
        else:
            run(False)
        return {"job": job.said()}

    def _add(self, folder: Path, say: Callable[[str], None]) -> dict[str, Any]:
        from .. import photos

        added = photos.add(folder, settings=self.settings, using=self.finder, say=say)
        for line in added.failed[:20]:
            say(f"failed: {line}")
        return {"files": added.files, "new": added.new, "faces": added.faces, "groups": added.groups,
                "suggested": added.suggested, "failed": len(added.failed)}

    def _faces(self, say: Callable[[str], None]) -> dict[str, Any]:
        from ..faces import store

        failed = 0

        def progress(looked: Any, number: int, total: int) -> None:
            nonlocal failed
            if looked.error:
                failed += 1
                say(f"failed: {looked.name}: {looked.error}")
            elif number % 25 == 0 or number == total:
                say(f"looked at {number} of {total}")

        looked = store.look(using=self.finder, settings=self.settings, progress=progress)
        sizes = store.group() if store.models() else []
        return {"photos": len(looked), "faces": sum(item.faces for item in looked), "failed": failed,
                "groups": len(sizes), "suggested": store.suggest() if store.models() else 0}

    def _alike(self, say: Callable[[str], None]) -> dict[str, Any]:
        from . import alike

        found = alike.find(say=say)
        return {"fingerprinted": found.fingerprinted, "pairs": found.pairs, "sure": found.sure}

    def picture(self, path: str, query: dict[str, str]) -> Path | None:
        from .. import photos
        from . import thumbs

        if path.startswith("/thumb/face/"):     # a face by the same start as a photograph's small copy
            path = path[len("/thumb"):]
        if path.startswith("/thumb/"):
            with self.lock:
                source = photos.asset_path(path.rsplit("/", 1)[1])
            return thumbs.thumb(source, int(query.get("s", 256)), self.settings.work_dir / "photos")
        if path.startswith("/face/"):
            with self.lock:
                source, box = photos.face_box(path.rsplit("/", 1)[1])
            return thumbs.face(source, box, self.settings.work_dir / "photos")
        return None


#: What can change a sorted photograph's name: who is in it, or when it was taken.
_RENAMES = {"/api/name", "/api/name-group", "/api/draw", "/api/date"}


def _alike(action: str, body: dict[str, Any]) -> Any:
    """What the Look-alikes tab asks: find them, keep one copy of a set, say a set is different, empty a folder."""
    from . import alike

    where = {"trash": True} if body.get("trash") else {"aside": _folder(body["aside"]) if body.get("aside") else None}
    if action == "find":
        found = alike.find()
        return {"fingerprinted": found.fingerprinted, "pairs": found.pairs, "sure": found.sure}
    if action == "keep":
        return _kept([alike.keep(body["keeper"], body["others"], **where)])
    if action == "keep-sure":
        done = [alike.keep(each.best, [copy.id for copy in each.copies], **where)
                for each in alike.sets(sure_only=True) if not each.differ]
        return _kept(done)
    if action == "different":
        return {"different": alike.different(body["photos"])}
    if action == "empty":
        emptied = alike.empty(_folder(body["folder"]), apply=bool(body.get("apply")))
        return {"batch": str(emptied.batch), "trashed": emptied.trashed, "kept": [list(item) for item in emptied.kept[:50]],
                "keptCount": len(emptied.kept)}
    return None


def _kept(done: list[Any]) -> dict[str, Any]:
    return {"sets": len(done), "dropped": sum(d.dropped for d in done), "files": sum(d.files for d in done),
            "names": sum(d.names for d in done), "failed": [list(f) for d in done for f in d.failed],
            "batch": str(done[-1].batch) if done else None}


def _set(each: Any) -> dict[str, Any]:
    return {"number": each.number, "best": each.best, "sure": each.sure, "differ": each.differ,
            "copies": [{"id": c.id, "path": c.path, "name": Path(c.path).name, "width": c.width, "height": c.height,
                        "bytes": c.bytes, "date": c.date, "named": c.named, "sorted": c.sorted,
                        "reasons": c.reasons} for c in each.copies]}


def _folder(text: str, what: str = "folder") -> Path:
    folder = Path(text.strip()).expanduser() if text.strip() else Path()
    if not folder.is_absolute():
        raise ValueError(f"say the {what} from the top: a path that starts with / or ~/")
    return folder


def where(body: dict[str, Any]) -> dict[str, Any]:
    """What is at a path the page was given, before anything is done with it: the path in full, whether it is there,
    how much it holds, and in words why it cannot be used. `for` is `file` when a file is meant, not a folder."""
    file = body.get("for") == "file"
    try:
        path = _folder(str(body.get("to") or ""), "file" if file else "folder").resolve()
    except (ValueError, OSError, RuntimeError) as error:
        return {"path": None, "exists": False, "refused": str(error)}
    told: dict[str, Any] = {"path": str(path), "exists": path.exists(), "refused": None}
    if file:
        if path.is_dir():
            told["refused"] = f"{path} is a folder: add the file's name"
        elif not path.exists() and body.get("must"):
            told["refused"] = f"there is no file {path}"
    elif path.exists() and not path.is_dir():
        told["refused"] = f"{path} is a file, not a folder"
    elif not path.exists() and body.get("must"):
        told["refused"] = f"there is no folder {path}"
    elif path.is_dir():
        try:
            told["holds"] = sum(1 for _, _ in zip(os.scandir(path), range(10000)))
        except OSError as error:
            told["refused"] = f"{path} cannot be read: {error.strerror or error}"
    return told


def _holds_photographs(folder: Path) -> bool:
    """Whether photographs on record are in this very folder, it is a folder photographs were sorted into (or the
    one their years are in), or a file was once moved or copied straight into it. A folder somewhere above them is none of these."""
    inside = "^" + re.escape(str(folder).rstrip("/")) + "/[^/]+$"
    cur = db.cursor()
    cur.execute("""SELECT EXISTS (SELECT 1 FROM media.assets WHERE medium = 'image' AND path ~ %s)
                       OR EXISTS (SELECT 1 FROM media_image.photos WHERE sorted_into = %s OR sorted_into ~ %s)
                       OR EXISTS (SELECT 1 FROM media_image.moves WHERE to_path ~ %s)""",
                (inside, str(folder), inside, inside))
    return bool(cur.fetchone()[0])


def _has_trash(alike: Any) -> bool:
    try:
        alike.trash_folder()
    except alike.AlikeError:
        return False
    return True


def batches(limit: int = 200) -> list[dict[str, Any]]:
    """Every batch of files moved, copied or renamed, the latest first, each with a place its files went."""
    cur = db.cursor()
    cur.execute("""SELECT batch, min(mode), count(*), min(done_at), bool_and(undone_at IS NOT NULL),
                          count(*) FILTER (WHERE undone_at IS NULL), min(from_path), min(to_path)
                     FROM media_image.moves GROUP BY batch ORDER BY min(done_at) DESC LIMIT %s""", (limit,))
    return [{"batch": str(batch), "mode": mode, "files": files, "doneAt": f"{done_at:%Y-%m-%d %H:%M}",
             "undone": undone, "left": left, "from": str(Path(source).parent), "to": str(Path(target).parent)}
            for batch, mode, files, done_at, undone, left, source, target in cur.fetchall()]


def _sorted(done: Any) -> dict[str, Any]:
    return {"batch": str(done.batch), "sorted": done.sorted, "aside": done.aside, "renamed": done.renamed,
            "failed": [list(item) for item in done.failed]}


def summary() -> dict[str, Any]:
    from .. import photos

    cur = db.cursor()
    cur.execute(
        """SELECT (SELECT count(*) FROM media.assets WHERE medium = 'image'),
                  (SELECT count(*) FROM media_image.photos WHERE taken_at IS NULL OR taken_source = 'file'),
                  (SELECT count(*) FROM media_image.faces WHERE NOT ignored),
                  (SELECT count(*) FROM media_image.faces WHERE persona_id IS NOT NULL),
                  (SELECT count(*) FROM media_image.faces WHERE suggested_id IS NOT NULL AND persona_id IS NULL),
                  (SELECT count(DISTINCT group_no) FROM media_image.faces WHERE group_no IS NOT NULL
                      AND persona_id IS NULL AND NOT ignored),
                  (SELECT count(*) FROM media.assets a LEFT JOIN media_image.photos p ON p.asset_id = a.id
                    WHERE a.medium = 'image' AND p.looked_at IS NULL),
                  (SELECT count(*) FROM media_image.photos WHERE sorted_into IS NULL),
                  (SELECT count(*) FROM (SELECT a FROM media_image.alike WHERE verdict IS NULL
                                         UNION SELECT b FROM media_image.alike WHERE verdict IS NULL) x)""")
    total, undated, faces, named, suggested, groups, unlooked, unsorted, alike = cur.fetchone()
    return {"photos": total, "undated": undated, "faces": faces, "named": named, "suggested": suggested,
            "groups": groups, "unlooked": unlooked, "unsorted": unsorted, "alike": alike,
            "alikeSets": _alike_sets(), "years": [[year, count] for year, count in photos.years()]}


def _alike_sets() -> int:
    """How many sets of look-alikes are waiting: the photographs joined by a pair nobody has decided."""
    cur = db.cursor()
    cur.execute("SELECT a::text, b::text FROM media_image.alike WHERE verdict IS NULL")
    parent: dict[str, str] = {}

    def root(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in cur.fetchall():
        parent[root(a)] = root(b)
    return len({root(member) for member in list(parent)})


def names() -> list[dict[str, Any]]:
    """Every real person on record, for naming a face: the people with faces first."""
    cur = db.cursor()
    cur.execute("""SELECT p.id, p.name, (SELECT count(*) FROM media_image.faces f WHERE f.persona_id = p.id)
                     FROM media.personas p WHERE p.kind = 'person' ORDER BY 3 DESC, p.name""")
    return [{"id": str(pid), "name": name, "faces": count} for pid, name, count in cur.fetchall()]


def faces_of(person: str, kind: str, limit: int) -> list[dict[str, Any]]:
    """A person's named faces, newest first, or the faces suggested to be theirs (or anyone's), likeliest first."""
    cur = db.cursor()
    if kind == "named":
        cur.execute("""SELECT f.id, f.asset_id, NULL, NULL, NULL FROM media_image.faces f
                         LEFT JOIN media_image.photos p ON p.asset_id = f.asset_id
                        WHERE f.persona_id::text = %s ORDER BY p.taken_at DESC NULLS LAST LIMIT %s""", (person, limit))
    else:
        cur.execute("""SELECT f.id, f.asset_id, f.likeness, f.suggested_id, su.name FROM media_image.faces f
                         JOIN media.personas su ON su.id = f.suggested_id
                        WHERE f.persona_id IS NULL AND NOT f.ignored AND (%s = '' OR f.suggested_id::text = %s)
                        ORDER BY f.likeness DESC LIMIT %s""", (person, person, limit))
    return [{"id": str(face_id), "photo": str(asset_id), "likeness": round(likeness, 3) if likeness else None,
             "suggested": str(suggested) if suggested else None, "suggestedName": suggested_name}
            for face_id, asset_id, likeness, suggested, suggested_name in cur.fetchall()]


def _person(person: Any, short: str | None = None) -> dict[str, Any]:
    from .sorting import short_name

    return {"id": str(person.id), "slug": person.slug, "name": person.name, "faces": person.faces,
            "suggested": person.suggested, "faceId": str(person.face_id) if person.face_id else None,
            "short": short, "defaultShort": short_name(person.name)}


class _Handler(BaseHTTPRequestHandler):
    photos: Photos
    protocol_version = "HTTP/1.1"

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        if not self._local():
            return self._send(HTTPStatus.FORBIDDEN, b"served to this machine only", "text/plain")
        parts = urlsplit(self.path)
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        try:
            if parts.path in ("/", "/index.html"):
                page = (PAGE / "index.html").read_text(encoding="utf-8").replace("{{token}}", self.photos.token)
                return self._send(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")
            if parts.path.startswith("/assets/"):
                # One of the page's own files, by the exact name it has in the folder: nothing is found by a path.
                name = parts.path[len("/assets/"):]
                held = {file.name: file for file in (PAGE / "assets").iterdir() if file.is_file()}
                if name not in held:
                    return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return self._send(HTTPStatus.OK, held[name].read_bytes(),
                                  TYPES.get(held[name].suffix, "application/octet-stream"))
            if parts.path.startswith("/api/"):
                with self.photos.lock:
                    answer = self.photos.get(parts.path, query)
                if answer is None:
                    return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
                return self._json(answer)
            picture = self.photos.picture(parts.path, query)
            if picture is None:
                return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            return self._send(HTTPStatus.OK, picture.read_bytes(), "image/jpeg", cache=True)
        except Exception as error:  # noqa: BLE001 - one bad request is answered, not the end of the server
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:  # noqa: N802
        if not self._local() or self.headers.get("X-Token") != self.photos.token:
            return self._send(HTTPStatus.FORBIDDEN, b'{"error": "not this page"}', "application/json")
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("not a request of this page")
            path = urlsplit(self.path).path
            if path == "/api/choose-folder":   # waits on a person: never under the lock the other requests take
                return self._json(self.photos.choose_folder(body))
            with self.photos.lock:
                answer = self.photos.post(path, body)
            if answer is None:
                return self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
            return self._json(answer)
        except Exception as error:  # noqa: BLE001
            said = str(error).strip().splitlines()[-1].strip() if str(error).strip() else type(error).__name__
            return self._json({"error": said}, HTTPStatus.BAD_REQUEST)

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


def run(port: int = 8790, *, open_page: bool = True, say: Callable[[str], None] = print,
        beside: bool | None = None) -> None:
    """Serve the page until stopped. Faces named on it are said in their photographs' notes: in the engine's store,
    or with `beside` beside each photograph (`faces.noted`)."""
    server = Photos(port)
    server.beside = beside
    with server.lock:
        state = summary()
    say(f"{state['photos']} photographs, {state['faces']} faces, {state['named']} named, "
        f"{state['groups']} groups to name, {state['suggested']} suggested")
    if state["unlooked"]:
        say(f"{state['unlooked']} photographs have not been looked at for faces: media faces find")
    say(f"serving {server.address} (Ctrl-C to stop)")
    if open_page:
        webbrowser.open(server.address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server._server.server_close()
