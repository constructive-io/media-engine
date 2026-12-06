"""Reading and writing notes files safely (§11 of docs/MEDIA-NOTES.md).

- **Append only.** `add` puts notes at the end of the log and never changes one already there. Unknown keys, and
  notes of kinds this engine does not know, are written back as they were read.
- **Atomic, one writer at a time.** A writer takes `<file>.lock` (a folder: making one is atomic everywhere), reads
  the file, writes the whole of it to a temporary file beside it and renames that over it.
- **Conflicted copies.** `merge` folds a sync service's conflicted copy into its file: every note of both, by id,
  in order of `at`; then the copy is removed.
- **Small.** A file that would grow past `LIMIT` is not written: bulky machine output belongs in a file of its own
  that a note points to.
- **Nothing downloaded.** A file kept only in the cloud is never read to write its notes: its notes file is made
  from its name and size, and the hash is filled in once the file has been read for something else.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import cloud
from ..ingest import quick_hash
from ..settings import Settings
from . import clocks, paths, ulid
from .flow import flow_back
from .model import SPEC, Note, Notes, NotesError, check_note, parse, parse_datetime
from .view import View, view

#: The most a notes file may hold, in bytes.
LIMIT = 1 << 20
#: How long a writer waits for another to finish, and how old a lock is before it is taken as left behind.
WAIT, STALE = 10.0, 60.0
#: How many files deep a note is carried back through what was made from what.
DEPTH = 8


class LockedError(NotesError):
    """Another writer held the file for longer than a writer waits."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def person(settings: Settings | None = None) -> str:
    """Who a note said by hand is from: `person:` and the id in `CONSTRUCTIVE_MEDIA_PERSON`, or `person:me`."""
    said = (settings or Settings.from_env()).person
    if not said:
        return "person:me"
    return said if said.startswith("person:") else f"person:{said}"


def identify(media: str | Path) -> str | None:
    """`qh1:` and the engine's quick hash of a file (size, first and last MiB); None for a file kept only in the
    cloud, which is not read for this, or one that is not there."""
    media = Path(media)
    if not media.is_file() or cloud.in_cloud(media):
        return None
    return "qh1:" + quick_hash(media)


def subject_for(media: str | Path, hash_: str | None = "find") -> dict[str, Any]:
    """What a new notes file says of its subject: kind, name, size, hash (when it can be had without a download)."""
    media = Path(media)
    subject: dict[str, Any] = {"kind": paths.kind_of(media), "name": media.name}
    try:
        subject["bytes"] = media.stat().st_size
    except OSError:
        pass
    found = identify(media) if hash_ == "find" else hash_
    if found:
        subject["hash"] = found
    subject["first_seen"] = now()
    return subject


def new_file(subject: dict[str, Any], origin: dict[str, Any] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"spec": SPEC, "subject": subject}
    if origin is not None:
        data["origin"] = origin
    data["notes"] = []
    return data


# Reading

def load(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise NotesError([f"$: not JSON ({error.msg} at line {error.lineno}, column {error.colno})"], str(path)) from None


def read(path: str | Path) -> Notes:
    """A notes file, checked."""
    return parse(load(path), source=str(path))


def dumps(data: dict[str, Any]) -> str:
    """A notes file as written: one top-level key to a line, one note to a line, so a change reads as a line."""
    def one(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))

    lines = ["{"]
    keys = list(data)
    for n, key in enumerate(keys):
        comma = "," if n < len(keys) - 1 else ""
        if key == "notes" and isinstance(data[key], list) and data[key]:
            lines.append(f'  "notes": [')
            for m, note in enumerate(data[key]):
                lines.append("    " + one(note) + ("," if m < len(data[key]) - 1 else ""))
            lines.append(f"  ]{comma}")
        else:
            lines.append(f"  {one(key)}: {one(data[key])}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


# Writing

@contextmanager
def locked(path: str | Path, *, wait: float = WAIT, stale: float = STALE) -> Iterator[None]:
    """Hold `<path>.lock` while the block runs. A lock older than `stale` seconds was left by a writer that died."""
    lock = Path(str(path) + ".lock")
    began = time.monotonic()
    pause = 0.005
    while True:
        try:
            os.mkdir(lock)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > stale:
                    shutil.rmtree(lock, ignore_errors=True)
                    continue
            except OSError:
                continue
            if time.monotonic() - began > wait:
                raise LockedError([f"another writer has held {lock.name} for over {wait:g} s"], str(path)) from None
            time.sleep(pause)
            pause = min(pause * 2, 0.1)
    try:
        yield
    finally:
        shutil.rmtree(lock, ignore_errors=True)


def write(path: str | Path, data: dict[str, Any]) -> None:
    """Write a whole notes file at once: to a temporary file beside it, then renamed over it. The caller holds the
    lock. Checked first, and refused past `LIMIT`."""
    path = Path(path)
    parse(data, source=str(path))
    text = dumps(data)
    size = len(text.encode("utf-8"))
    if size > LIMIT:
        raise NotesError([f"$: would be {size:,} bytes, over the {LIMIT:,} a notes file may hold; put bulky output "
                          "in a file of its own and a note that points to it (value.file)"], str(path))
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{ulid.new()[-6:]}.tmp")
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def append(notes_file: str | Path, notes: Sequence[dict[str, Any]], *,
           create: Callable[[], dict[str, Any]] | None = None, again: bool = True) -> list[dict[str, Any]]:
    """Add notes to the end of a notes file, under its lock; made with `create()` when it is not there yet. A note
    whose id the file holds already is left out; without `again`, so is one that says what a note there says
    (`said_the_same`). What was added is returned."""
    notes_file = Path(notes_file)
    for note in notes:
        check_note(note)
    if create is not None:
        notes_file.parent.mkdir(parents=True, exist_ok=True)
    with locked(notes_file):
        if notes_file.exists():
            data = load(notes_file)
            parse(data, source=str(notes_file))
        elif create is not None:
            data = create()
        else:
            raise NotesError(["there is no notes file here"], str(notes_file))
        have = {one.get("id") for one in data.get("notes", [])}
        added = [dict(note) for note in notes if note["id"] not in have]
        if not again:
            said = {said_the_same(one) for one in data.get("notes", [])}
            fresh = []
            for one in added:
                if said_the_same(one) not in said:
                    said.add(said_the_same(one))
                    fresh.append(one)
            added = fresh
        if not added and notes_file.exists():
            return []
        data.setdefault("notes", []).extend(added)
        write(notes_file, data)
    return added


def said_the_same(one: dict[str, Any]) -> str:
    """What a note says, without its id or when it was written: two notes alike here say the same thing."""
    from .view import canonical

    return canonical({key: value for key, value in one.items() if key not in ("id", "at")})


def append_new(notes_file: str | Path, notes: Sequence[dict[str, Any]], *,
               create: Callable[[], dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """`append`, leaving out each note the file already says (`said_the_same`): what a command that may run again
    over the same files writes (a tagger, a render made again), so it never says a thing twice."""
    return append(notes_file, notes, create=create, again=False)


def note(by: str, kind: str, *, at: str | None = None, **fields: Any) -> dict[str, Any]:
    """A new note, given an id and a time, in the spec's order; fields left None are left out."""
    out: dict[str, Any] = {"id": ulid.new(), "at": at or now(), "by": by}
    if fields.get("for_"):
        out["for"] = fields.pop("for_")
    fields.pop("for_", None)
    out["kind"] = kind
    for name in ("when", "where", "who", "value", "sign", "sure", "why", "context", "via", "replaces", "withdraws"):
        value = fields.pop(name, None)
        if name == "value" and value is None:
            value = {}
        if value is not None and value != [] and value != ():
            out[name] = list(value) if isinstance(value, tuple) else value
    if fields:
        raise TypeError(f"not a field of a note: {', '.join(sorted(fields))}")
    return out


@dataclass
class Placed:
    """Where notes went: the file, and how many."""

    path: Path
    added: int
    via: str | None = None


@dataclass
class Added:
    """What `add` did: the file the note went in, and every file a copy of it went in."""

    path: Path
    note: dict[str, Any]
    copies: list[Placed] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)


def notes_file_for(media: str | Path, *, settings: Settings | None = None,
                   hash_: str | None = "find") -> tuple[Path, Callable[[], dict[str, Any]]]:
    """Where a media file's notes go, and how to start that file: beside it when its folder can be written to,
    else in the store by its hash. A notes file beside it about another file (the media changed in place) is moved
    to the store, and a new one is started with the old as its origin."""
    media = Path(media)
    found = identify(media) if hash_ == "find" else hash_
    here = paths.beside(media)

    def create() -> dict[str, Any]:
        return new_file(subject_for(media, found))

    if paths.writable(media.parent):
        if here.exists():
            try:
                old = read(here)
            except NotesError:
                return here, create   # append() says what is wrong with it
            if found and old.hash and old.hash != found:
                _changed_in_place(media, here, old, found, settings)
                return here, create
            if found and not old.hash:
                _fill_hash(here, found)
        return here, create
    if not found:
        raise NotesError([f"{media.parent} cannot be written to, and {media.name} has no hash yet to keep its notes "
                          "by in the engine's store"])
    return paths.in_store(found, settings), create


def _fill_hash(path: Path, found: str) -> None:
    """The hash of a file first noted while it was only in the cloud, once it is known."""
    with locked(path):
        data = load(path)
        if not data.get("subject", {}).get("hash"):
            data["subject"]["hash"] = found
            write(path, data)


def _changed_in_place(media: Path, here: Path, old: Notes, found: str, settings: Settings | None) -> None:
    """The file beside these notes is not the file they are about any more: the old notes go to the store under
    the old hash, and a new file names the old one as its origin."""
    kept = paths.in_store(old.hash, settings)
    kept.parent.mkdir(parents=True, exist_ok=True)
    with locked(here):
        data = load(here)
        if not kept.exists():
            with locked(kept):
                write(kept, data)
        origin = {"made_by": "changed in place", "at": now(),
                  "from": [{"hash": old.hash, "name": old.name or media.name, "role": "previous"}]}
        write(here, new_file(subject_for(media, found), origin))


def add(media: str | Path, new: dict[str, Any], *, settings: Settings | None = None, flow: bool = True,
        near: Sequence[str | Path] = ()) -> Added:
    """Add one note to a media file's notes, and carry it back to everything the file was made from, as far back as
    the files' origins go. Sources are looked for where their origin says, then beside the file and in `near`;
    one not found gets its copy in the store, by hash."""
    media = Path(media)
    path, create = notes_file_for(media, settings=settings)
    append(path, [new], create=create)
    result = Added(path=path, note=new)
    if flow:
        _carry(read(path), check_note(new), media.parent, settings, result, list(near), set(), 0)
    return result


def _carry(output: Notes, said: Note, folder: Path, settings: Settings | None, result: Added,
           near: list[str | Path], visited: set[str], depth: int) -> None:
    if output.origin is None or not output.hash or depth >= DEPTH or output.hash in visited:
        return
    visited.add(output.hash)
    held: dict[str, list[Note]] = {}
    located: dict[str, tuple[Path, Callable[[], dict[str, Any]]]] = {}
    for source in output.origin.get("from") or []:
        hash_ = source.get("hash")
        if not hash_ or hash_ in located:
            continue
        where, create, unsure = locate(source, [folder, *map(Path, near)], settings)
        if unsure:
            result.unsure.append(unsure)
        located[hash_] = (where, create)
        held[hash_] = list(read(where).notes) if where.exists() else []
    for flowed in flow_back(said, output, held=held):
        if not flowed.hash or flowed.hash not in located:
            continue
        where, create = located[flowed.hash]
        where.parent.mkdir(parents=True, exist_ok=True)
        added = append(where, flowed.notes, create=create)
        if not added:
            continue
        result.copies.append(Placed(where, len(added), via=output.hash))
        source_notes = read(where)
        for one in added:
            _carry(source_notes, check_note(one), where.parent, settings, result, near, visited, depth + 1)


def locate(source: dict[str, Any], folders: Sequence[Path], settings: Settings | None = None
           ) -> tuple[Path, Callable[[], dict[str, Any]], str | None]:
    """The notes file of one of an output's sources: beside the file where its `path` or `name` finds it (with the
    same hash, or kept only in the cloud with the same name: unsure until it is read), else in the store."""
    hash_ = source["hash"]
    name = source.get("name")
    candidates: list[Path] = []
    if source.get("path"):
        candidates.append(Path(source["path"]).expanduser())
    if name:
        for folder in folders:
            candidates.extend([folder / name, folder.parent / name])
    for candidate in candidates:
        if not candidate.is_file():
            continue
        if not paths.writable(candidate.parent):
            continue
        sidecar = paths.beside(candidate)
        if sidecar.exists():
            try:
                if read(sidecar).hash not in (None, hash_):
                    continue
            except NotesError:
                continue
        found = identify(candidate)
        if found == hash_:
            return sidecar, lambda c=candidate: new_file(subject_for(c, hash_)), None
        if found is None and cloud.in_cloud(candidate):
            return (sidecar, lambda c=candidate: new_file(subject_for(c, hash_)),
                    f"{candidate.name} is kept only in the cloud: taken to be {hash_} by its name")
    stored = paths.in_store(hash_, settings)
    subject = {"kind": paths.kind_of(name or ""), "hash": hash_, "first_seen": now()}
    if name:
        subject["name"] = name
    return stored, lambda: new_file(dict(subject)), None


# Conflicted copies

@dataclass
class Merged:
    original: Path
    copy: Path
    added: int
    clashes: list[str]


def merge(copy: str | Path, *, remove: bool = True) -> Merged:
    """Fold a conflicted copy into its notes file: every note of both, once each by id, in order of `at`; what the
    copy's subject or top level has that the file's lacks is taken. Then the copy is removed."""
    copy = Path(copy)
    original = paths.conflicted_original(copy)
    if original is None:
        raise NotesError(["is not a conflicted copy of a notes file"], str(copy))
    theirs = load(copy)
    parse(theirs, source=str(copy))
    with locked(original):
        if original.exists():
            ours = load(original)
            parse(ours, source=str(original))
        else:
            ours = {key: value for key, value in theirs.items() if key != "notes"}
            ours["notes"] = []
        by_id = {note["id"]: note for note in ours.get("notes", [])}
        clashes, added = [], 0
        for note in theirs.get("notes", []):
            if note["id"] in by_id:
                if json.dumps(by_id[note["id"]], sort_keys=True) != json.dumps(note, sort_keys=True):
                    clashes.append(note["id"])
                continue
            by_id[note["id"]] = note
            added += 1
        for key, value in theirs.items():
            if key not in ours:
                ours[key] = value
        for key, value in (theirs.get("subject") or {}).items():
            ours["subject"].setdefault(key, value)
        ours["notes"] = sorted(by_id.values(), key=lambda note: (parse_datetime(note["at"]), note["id"]))
        write(original, ours)
    if remove:
        copy.unlink()
    return Merged(original, copy, added, clashes)


# Reading what applies to one file

@dataclass
class Gathered:
    """Every note that applies to one file, in its own clock, and where each came from."""

    media: Path
    hash: str | None
    files: list[tuple[Path, Notes]]
    notes: list[Note]
    came_from: dict[str, Path]

    @property
    def main(self) -> Notes | None:
        return self.files[0][1] if self.files else None

    def view(self, **narrow: Any) -> View:
        return view(self.notes, **narrow)


def groups_with(media: Path, hash_: str | None, settings: Settings | None = None) -> list[tuple[Path, Notes, dict]]:
    """The group files (takes, albums) beside or above a media file, and in the store, that name it as a member."""
    found: list[tuple[Path, Notes, dict]] = []
    seen: set[Path] = set()
    places = [media.parent, media.parent.parent]
    candidates: list[Path] = []
    for place in places:
        if place.is_dir():
            for kind in paths.GROUP_KINDS:
                candidates.extend(sorted(place.glob(f"*.{kind}{paths.SUFFIX}")))
    root = paths.store_root(settings)
    if root.is_dir():
        candidates.extend(sorted(root.glob(f"*/set-*{paths.SUFFIX}")))
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            group = read(candidate)
        except NotesError:
            continue
        for member in group.members:
            if hash_ and member.get("hash") == hash_ or not hash_ and member.get("name") == media.name:
                found.append((candidate, group, member))
                break
    return found


def member_notes(group: Notes, member: dict[str, Any]) -> list[Note]:
    """A group's notes as one member sees them: in its clock (take time minus its offset), and only those about
    its camera when they name one."""
    offset = float(member.get("offset") or 0.0)
    out = []
    for note in group.notes:
        where = note.where
        if where and where.get("camera"):
            if where["camera"] != member.get("hash"):
                continue
            where = {key: value for key, value in where.items() if key != "camera"}
        when = clocks.to_member(note.when, offset)
        if when is not None and when[1] < 0:
            continue
        if when is not None and when[0] < 0:
            when = (0.0, when[1])
        out.append(Note(**{**_fields(note), "when": when, "where": where, "raw": {}}))
    return out


def _fields(note: Note) -> dict[str, Any]:
    return {name: getattr(note, name) for name in Note.__dataclass_fields__}


def gather(media: str | Path, *, settings: Settings | None = None, groups: bool = True) -> Gathered:
    """Every note about a file: beside it, in the store by its hash, and in each group it is a member of."""
    media = Path(media)
    files: list[tuple[Path, Notes]] = []
    here = paths.beside(media)
    hash_ = identify(media)
    if here.exists():
        mine = read(here)
        files.append((here, mine))
        hash_ = hash_ or mine.hash
    if hash_:
        stored = paths.in_store(hash_, settings)
        if stored.exists() and stored.resolve() != here.resolve():
            files.append((stored, read(stored)))
    notes: list[Note] = []
    came_from: dict[str, Path] = {}
    for path, one in files:
        for note in one.notes:
            if note.id not in came_from:
                notes.append(note)
                came_from[note.id] = path
    if groups:
        for path, group, member in groups_with(media, hash_, settings):
            files.append((path, group))
            for note in member_notes(group, member):
                if note.id not in came_from:
                    notes.append(note)
                    came_from[note.id] = path
    return Gathered(media, hash_, files, notes, came_from)


def find_files(folder: str | Path) -> Iterable[Path]:
    return paths.walk(folder)
