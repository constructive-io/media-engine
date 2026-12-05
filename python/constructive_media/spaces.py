"""Spaces: one folder for each piece of work, made and kept track of by the engine, instead of folders anywhere.

    cd "$(media space harbour-shorts --note "the three shorts from the harbour talk")"
    export CONSTRUCTIVE_MEDIA_SPACE=harbour-shorts      # default outputs now go in it
    media spaces                                        # what is being worked on, latest first

The format is appstash's storage spec, version 1 (section 4, "Spaces"): what a tool in another language reads and
writes is what this reads and writes. A space is `WORK/spaces/YYYY-MM-DD_NAME/`, in the work folder, which is the
engine's cache: what the engine made can be made again, and `media tidy` lets the spaces used least lately go when
they outgrow their cap (`CONSTRUCTIVE_MEDIA_WORK_CAP_SPACES_GB`, `CONSTRUCTIVE_MEDIA_WORK_CAP_GB` unless set).

Its `space.json` says what it is: its version, name and note, when it was made and last used, what made it (the
command, and the agent and its session when an agent ran it), what commands wrote into it and from what (`remake`,
`sources`), whether it is kept, and each file the engine wrote into it with its modification time then (`made`).

A space is never let go when it is kept (`kept_why`): a record that cannot be read or is of a newer version, an
adopted folder, kept by hand (`media space NAME --keep`), review verdicts (`verdicts.jsonl`, the engine's own rule),
or any file in it, but those whose names start with `.`, that the engine did not write as it is now: not in `made`,
or changed since. That is a person's work, and doubt keeps too. A folder adopted where it is
(`media space --adopt PATH`) is listed and written into, and never removed or moved.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shlex
import shutil
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .settings import Settings, SettingsError

#: The format of `space.json` this writes, and the newest it reads (appstash's storage spec).
VERSION = 1
#: Where spaces are, in the work folder.
FOLDER = "spaces"
#: What a space says of itself.
RECORD = "space.json"
#: Held, as a folder, while a space's record is read and written again.
LOCK = ".space.lock"
#: A lock older than this was left by a writer that died, and is taken away.
STALE_S = 30.0
#: How long a writer waits for a lock before it gives up.
WAIT_S = 10.0
#: A space's folder: `YYYY-MM-DD_NAME`.
NAMED = re.compile(r"(?P<day>\d{4}-\d{2}-\d{2})_(?P<name>[a-z0-9][a-z0-9-]*)")
#: What a space is renamed to while it is removed, so a writer that comes for it finds it gone.
REMOVING = re.compile(r"\.removing-.+-(?P<pid>\d+)")
#: Review verdicts, a person's: a space holding them is kept (the engine's own rule, beyond the spec's).
VERDICTS = "verdicts.jsonl"
#: A file is the engine's while it has changed no later than this after it was noted.
TOLERANCE_S = 0.001
#: How many of the commands that wrote into a space are kept in its record.
REMAKE = 50
#: A space used this lately never goes.
RECENT_S = 24 * 60 * 60


class SpaceError(SettingsError):
    """A space that cannot be made, found or used."""


class Gone(SpaceError):
    """The space was removed while it was being come for."""


def root(settings: Settings | None = None) -> Path:
    """Where spaces are made: `spaces` in the work folder."""
    return (settings or Settings.from_env()).work_dir / FOLDER


def slug(name: str) -> str:
    """A space's name as its folder has it: `Harbour shorts!` is `harbour-shorts`."""
    named = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60].strip("-")
    if not named:
        raise SpaceError(f"{name!r} is not a name for a space: give it letters or digits")
    return named


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _when(stamp: Any) -> float:
    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


@dataclass
class Space:
    """One space: the folder its record is in (`home`), the folder that is written into (`where`: the same, unless
    it was adopted where it is), and its record."""

    home: Path
    record: dict[str, Any] = field(default_factory=dict)
    #: The record is there but cannot be read, or is of a newer version: it is kept, and never written again.
    unread: str | None = None

    @property
    def name(self) -> str:
        return str(self.record.get("name") or self.home.name.partition("_")[2] or self.home.name)

    @property
    def where(self) -> Path:
        adopted = self.record.get("adopted")
        return Path(adopted) if adopted else self.home

    @property
    def adopted(self) -> bool:
        return bool(self.record.get("adopted"))

    @property
    def used(self) -> float:
        """When it was last used, in seconds: from its record, or when its folder last changed."""
        stamp = _when(self.record.get("last_used"))
        if stamp:
            return stamp
        try:
            return self.home.stat().st_mtime
        except OSError:
            return 0.0

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "path": str(self.where), "record": str(self.home / RECORD),
                "created": self.record.get("created"), "last_used": self.record.get("last_used"),
                "made_by": self.record.get("made_by"), "note": self.record.get("note"),
                "kept": bool(self.record.get("kept")), "kept_why": kept_why(self), "adopted": self.record.get("adopted")}


def _read(home: Path) -> Space:
    try:
        record = json.loads((home / RECORD).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Space(home, {})
    except (OSError, ValueError):
        return Space(home, {}, unread="its space.json cannot be read")
    if not isinstance(record, dict):
        return Space(home, {}, unread="its space.json cannot be read")
    version = record.get("version", 1)
    if not isinstance(version, int) or version > VERSION:
        return Space(home, record, unread=f"its space.json is of a newer version ({version!r})")
    return Space(home, record)


def _write(space: Space) -> None:
    if space.unread:
        raise SpaceError(f"{space.home / RECORD}: {space.unread}; it is not written over")
    space.record["version"] = VERSION
    held = space.home / f".{RECORD}.{os.getpid()}"
    held.write_text(json.dumps(space.record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(held, space.home / RECORD)


def _unlinked(path: Path) -> None:
    """Refuse a spaces folder, or a space, that is a link: nothing is written through one."""
    with contextlib.suppress(FileNotFoundError):
        if path.is_symlink():
            raise SpaceError(f"{path} is a link; spaces are never written through one")


@dataclass
class Held:
    """A lock this process made: known by the folder it made and the time, to the nanosecond, it gave that folder
    (a folder made again in its place can have the same number on the disk), so one another writer made in its
    place after taking it away as stale is never taken for it, nor removed."""

    lock: Path
    made: tuple[int, int, int]

    def mine(self) -> bool:
        try:
            seen = self.lock.lstat()
        except OSError:
            return False
        return (seen.st_dev, seen.st_ino, seen.st_mtime_ns) == self.made


def _mark(lock: Path) -> tuple[int, int, int]:
    """Give a lock just made a time of its own, now to the microsecond and a few nanoseconds past it no clock gives."""
    stamp = time.time_ns() // 1000 * 1000 + secrets.randbelow(999) + 1
    with contextlib.suppress(OSError):
        os.utime(lock, ns=(stamp, stamp), follow_symlinks=False)
    seen = lock.lstat()
    return (seen.st_dev, seen.st_ino, seen.st_mtime_ns)


@contextlib.contextmanager
def _locked(home: Path, *, make: bool = False) -> Iterator[Held]:
    """Hold a space's record (`.space.lock`, a folder only one writer can make) while it is read and written again.
    A lock older than `STALE_S` is taken away; one not had in `WAIT_S` is an error. Without `make`, a space that is
    not there (or was removed while waiting) is `Gone`, and nothing is made. Only the lock this made is removed."""
    _unlinked(home.parent)
    _unlinked(home)
    if make:
        home.mkdir(parents=True, exist_ok=True)
    lock = home / LOCK
    waited = time.monotonic() + WAIT_S
    while True:
        try:
            lock.mkdir()
            held = Held(lock, _mark(lock))
            break
        except FileExistsError:
            try:
                if time.time() - lock.lstat().st_mtime > STALE_S:
                    try:
                        lock.rmdir()
                        continue   # taken away: try again at once
                    except FileNotFoundError:
                        continue
                    except OSError:
                        pass       # cannot be taken away: wait, as for a lock that is held
            except FileNotFoundError:
                continue
            if time.monotonic() > waited:
                raise SpaceError(f"{home.name} is being written by another command; try again") from None
            time.sleep(0.05)
        except (FileNotFoundError, NotADirectoryError):
            raise Gone(f"the space {home.name} is not there any more") from None
    try:
        yield held
    finally:
        if held.mine():
            with contextlib.suppress(OSError):
                lock.rmdir()


def every(settings: Settings | None = None) -> list[Space]:
    """Every space, the most lately used first."""
    top = root(settings)
    try:
        if top.is_symlink():   # a spaces folder that is a link is not used
            return []
        found = [_read(entry) for entry in top.iterdir()
                 if NAMED.fullmatch(entry.name) and entry.is_dir() and not entry.is_symlink()]
    except OSError:
        return []
    return sorted(found, key=lambda space: (-space.used, space.home.name))


def find(name: str, settings: Settings | None = None) -> Space | None:
    """The newest space of that name (the greatest folder name), or None."""
    named = slug(name)
    found = [space for space in every(settings) if NAMED.fullmatch(space.home.name)["name"] == named]
    return max(found, key=lambda space: space.home.name) if found else None


def _made_by(settings: Settings, argv: Sequence[str] | None) -> dict[str, Any]:
    told: dict[str, Any] = {"command": shlex.join(["media", *argv]) if argv is not None else None,
                            "cwd": str(Path.cwd())}
    if settings.agent:
        told["agent"] = settings.agent
    if settings.session:
        told["session"] = settings.session
    return told


def _fresh(named: str, settings: Settings, argv: Sequence[str] | None, **more: Any) -> dict[str, Any]:
    return {"version": VERSION, "name": named, "note": None, "created": _now(), "last_used": None,
            "made_by": _made_by(settings, argv), "sources": [], "remake": [], "kept": False, "adopted": None,
            "made": {}, **more}


def _use(home: Path, *, note: str | None = None, keep: bool | None = None, settings: Settings,
         argv: Sequence[str] | None = None, make: bool = True) -> Space:
    """Mark the space at `home` used now, with its note and kept flag set when given; made when `make`."""
    with _locked(home, make=make):
        space = _read(home)
        if space.unread:
            raise SpaceError(f"{home / RECORD}: {space.unread}; mend it or move it away")
        if not space.record:
            space.record.update(_fresh(NAMED.fullmatch(home.name)["name"], settings, argv))
        if note is not None:
            space.record["note"] = note
        if keep is not None:
            space.record["kept"] = keep
        space.record["last_used"] = _now()
        _write(space)
    if space.adopted and not space.where.is_dir():
        raise SpaceError(f"{space.name} was adopted at {space.where}, which is not there any more")
    space.where.mkdir(parents=True, exist_ok=True)
    return space


def make(name: str, *, note: str | None = None, keep: bool | None = None, settings: Settings | None = None,
         argv: Sequence[str] | None = None) -> Space:
    """The newest space of that name, or a new one made today: its note and kept flag set when given, and its last
    use now."""
    settings = settings or Settings.from_env()
    named = slug(name)
    for _ in range(3):
        found = find(named, settings)
        home = found.home if found else root(settings) / f"{date.today().isoformat()}_{named}"
        try:
            return _use(home, note=note, keep=keep, settings=settings, argv=argv)
        except Gone:   # removed by a tidy as it was come for: a new one is made
            continue
    raise SpaceError(f"the space {named} could not be made")


def _owned(folder: Path, settings: Settings) -> str | None:
    """What cleans the folder up, when something does: such a folder cannot be adopted."""
    from . import scratch

    for top, what in ((root(settings), "the spaces folder"), (settings.work_dir, "the work folder"),
                      (scratch.root(settings), "the scratch folder")):
        with contextlib.suppress(OSError):
            top = top.resolve()
            if folder == top or top in folder.parents:
                return what
    return None


def adopt(path: str | Path, name: str | None = None, *, note: str | None = None, settings: Settings | None = None,
          argv: Sequence[str] | None = None) -> Space:
    """Take a folder that is already somewhere as a space, where it is: its record goes in the spaces folder, and
    names it. Nothing in it is moved, and it is never removed. Adopting it again finds the same space."""
    settings = settings or Settings.from_env()
    real = Path(path).expanduser().resolve()
    if not real.is_dir():
        raise SpaceError(f"{path} is not a folder")
    owner = _owned(real, settings)
    if owner:
        raise SpaceError(f"{real} is in {owner}, which the engine cleans up; it cannot be adopted")
    for space in every(settings):
        if space.adopted and Path(space.record["adopted"]) == real:
            return _use(space.home, note=note, settings=settings, make=False)
    named = slug(name or real.name)
    home = root(settings) / f"{date.today().isoformat()}_{named}"
    if home.exists():
        raise SpaceError(f"a space called {named} was made today; adopt {real} under another name")
    with _locked(home, make=True):
        if (home / RECORD).exists():
            raise SpaceError(f"a space called {named} was made today; adopt {real} under another name")
        stamp = _now()
        space = Space(home, _fresh(named, settings, argv, note=note, created=stamp, last_used=stamp, kept=True,
                                   adopted=str(real)))
        _write(space)
    return space


def kept(name: str, keep: bool, settings: Settings | None = None) -> Space:
    """Mark a space kept, or not."""
    settings = settings or Settings.from_env()
    found = find(name, settings)
    if found is None:
        raise SpaceError(f"there is no space called {slug(name)}: `media spaces` lists them")
    return _use(found.home, keep=keep, settings=settings, make=False)


def _mine(file: Path, relative: str, made: dict[str, Any]) -> bool:
    """Whether a file is as the engine wrote it: noted in `made`, and not changed since."""
    try:
        return relative in made and file.lstat().st_mtime <= float(made[relative]) + TOLERANCE_S
    except (OSError, TypeError, ValueError):
        return False


def kept_why(space: Space) -> str | None:
    """Why a space is never let go, or None when it is cache, checked in the spec's order: a record that cannot be
    read or is newer; adopted; kept by hand; then the engine's own rule, review verdicts; then any file in it, but
    those named with a leading `.`, that the engine did not write as it is now; and anything that cannot be looked
    at, or a folder in it that is a link."""
    if space.unread:
        return space.unread
    if space.adopted:
        return "adopted where it is"
    if space.record.get("kept"):
        return "kept"
    made = space.record.get("made") or {}
    where = space.where
    doubt: list[str] = []
    person = None
    for top, folders, names in os.walk(where, onerror=lambda error: doubt.append(str(error.filename))):
        here = Path(top)
        for named in sorted(folders):
            if named.startswith("."):
                folders.remove(named)
            elif (here / named).is_symlink():
                return f"holds {(here / named).relative_to(where).as_posix()}, a link"
        for named in sorted(names):
            if named.startswith(".") or (here == where and named == RECORD and where == space.home):
                continue
            relative = (here / named).relative_to(where).as_posix()
            if named == VERDICTS:
                return f"holds review verdicts ({relative})"
            if person is None and not _mine(here / named, relative, made):
                person = relative
    if doubt:
        return f"something in it cannot be looked at ({doubt[0]})"
    if person is not None:
        return f"holds {person}, which the engine did not write as it is"
    return None


# What commands write


#: The paths handed out by `out` in this process: what the engine writes when it is not told where.
_handed: list[Path] = []
#: What was in each space being worked in when the command began, by path: when each last changed, and whether it
#: was a person's then. A file noted as written must have changed since; a person's is never noted as the engine's.
_before: dict[Path, dict[str, tuple[float, bool]]] = {}


def _asked(settings: Settings) -> Space | None:
    """The space `CONSTRUCTIVE_MEDIA_SPACE` names, as it is, nothing written; None when it is unset or names a
    space not made yet. A folder named is that space, whichever of its name it is."""
    asked = settings.space
    if not asked:
        return None
    if "/" not in asked and not asked.startswith(("~", ".")):
        return find(asked, settings)
    folder = Path(asked).expanduser().resolve()
    top = root(settings).resolve()
    if folder.parent == top and NAMED.fullmatch(folder.name):
        return _read(folder)
    for space in every(settings):
        if space.adopted and space.where.resolve() == folder:
            return space
    raise SpaceError(f"CONSTRUCTIVE_MEDIA_SPACE names {folder}, which is not a space: make one with "
                     "`media space NAME`, or `media space --adopt FOLDER`")


def active(settings: Settings | None = None) -> Space | None:
    """The space `CONSTRUCTIVE_MEDIA_SPACE` names, used now: made when it is a name not yet used. None when it is
    not set."""
    settings = settings or Settings.from_env()
    if not settings.space:
        return None
    found = _asked(settings)
    if found is None:
        return make(settings.space, settings=settings)
    return _use(found.home, settings=settings, make=False)


def _relative(default: Path, settings: Settings) -> Path:
    """`default` from the work folder or the engine's home when it was written from one of them, as it is when it is
    from here (`.`, `audition/ada`), or by its name."""
    for base in (settings.work_dir.expanduser(), settings.home.expanduser()):
        if default.is_absolute() and base.is_absolute():
            with contextlib.suppress(ValueError):
                return default.relative_to(base)
        elif default.is_absolute():
            with contextlib.suppress(ValueError):
                return default.relative_to(os.path.abspath(base))
        elif not base.is_absolute() and default.parts[:len(base.parts)] == base.parts and base.parts:
            return Path(*default.parts[len(base.parts):])
    return default if not default.is_absolute() else Path(default.name)


def out(default: str | Path, settings: Settings | None = None) -> Path:
    """Where a command writes what it writes when it is not told where: `default`, as it always was, unless a space
    is being worked in (`CONSTRUCTIVE_MEDIA_SPACE`); then in that space, as `default` is from the work folder or the
    engine's home (`renders/NAME.mp4`), or from here, or by its name. What is written there is noted as the
    engine's when the command is done (`settle`)."""
    settings = settings or Settings.from_env()
    space = active(settings)
    if space is None:
        return Path(default)
    placed = space.where / _relative(Path(default).expanduser(), settings)
    _handed.append(placed)
    return placed


def _space_of(folder: Path, settings: Settings) -> Space | None:
    """The space a folder is in, if it is in one, as it is."""
    try:
        folder = folder.resolve()
        top = root(settings).resolve()
    except OSError:
        return None
    if top in folder.parents:
        home = top / folder.relative_to(top).parts[0]
        if NAMED.fullmatch(home.name) and home.is_dir():
            space = _read(home)
            return None if space.unread or not space.record else space
    for space in every(settings):
        if space.adopted and (space.where == folder or space.where in folder.parents):
            return space
    return None


def _working(settings: Settings) -> dict[Path, Space]:
    spaces: dict[Path, Space] = {}
    with contextlib.suppress(SpaceError):
        asked = _asked(settings)
        if asked is not None and not asked.unread:
            spaces[asked.home] = asked
    here = _space_of(Path.cwd(), settings)
    if here is not None:
        spaces.setdefault(here.home, here)
    return spaces


def _seen(space: Space) -> dict[str, tuple[float, bool]]:
    """Every file in a space, but those named with a leading `.`: when it last changed, and whether it is a
    person's (not the engine's as it is now)."""
    made = space.record.get("made") or {}
    found = {}
    for top, folders, names in os.walk(space.where):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for named in names:
            if named.startswith("."):
                continue
            file = Path(top) / named
            relative = file.relative_to(space.where).as_posix()
            with contextlib.suppress(OSError):
                found[relative] = (file.lstat().st_mtime, not _mine(file, relative, made))
    return found


def begin(settings: Settings | None = None) -> None:
    """Before a command: what in the spaces it works in is not the engine's, so it is never noted as the engine's
    whatever the command does meanwhile. Never raises."""
    _before.clear()
    _handed.clear()
    try:
        for home, space in _working(settings or Settings.from_env()).items():
            _before[home] = _seen(space)
    except Exception:  # noqa: BLE001 - keeping track of a space never stops a command
        pass


def settle(argv: Sequence[str], started: float, settings: Settings | None = None) -> list[Space]:
    """After a command: each space it was working in (`CONSTRUCTIVE_MEDIA_SPACE`, and the one it was run from) that
    it wrote into has its last use now, the command among those that wrote into it, what it was made from among its
    sources, and what it wrote noted in `made`. What it wrote is what changed while it ran at a path it was handed
    (`out`) or named, or beside one with the same name before its ending (`talk.mp4`, `talk.reel`,
    `talk.small.mp4`, `talk.lines/`, `talk-scout/`): never what was a person's before it began. A space it did not write into is
    left as it was. Never raises."""
    try:
        settings = settings or Settings.from_env()
        return [space for space in _working(settings).values() if _settled(space, argv, started, settings)]
    except Exception:  # noqa: BLE001 - keeping track of a space never stops a command
        return []
    finally:
        _handed.clear()
        _before.clear()


def _claimed(space: Space, argv: Sequence[str]) -> list[Path]:
    """The paths in a space a command was handed or named. The space itself counts only when it was handed out
    (`media ab` writes into it): named on the command line, it is where a command was run, not what it wrote."""
    inside = space.where.resolve()
    claimed = []
    asked = [(path, True) for path in _handed]
    asked += [(Path(word), False) for word in argv if word and not word.startswith("-")]
    for path, handed in asked:
        with contextlib.suppress(OSError, ValueError):
            whole = Path(os.path.abspath(path.expanduser()))
            whole = whole.parent.resolve() / whole.name if whole.name not in ("", ".") else whole.resolve()
            if (whole == inside and handed) or inside in whole.parents:
                claimed.append(whole)
    return claimed


def _covered(file: Path, claimed: list[Path], inside: Path) -> bool:
    for path in claimed:
        if file == path or path in file.parents:
            return True
        stem = path.name.split(".")[0] if not path.is_dir() else None
        if stem and path.parent in file.parents:
            first = file.relative_to(path.parent).parts[0]
            if first.startswith((stem + ".", stem + "-")):
                return True
    return False


def _settled(space: Space, argv: Sequence[str], started: float, settings: Settings) -> bool:
    inside = space.where.resolve()
    claimed = _claimed(space, argv)
    before = _before.get(space.home)
    wrote: dict[str, float] = {}
    for top, folders, names in os.walk(inside, onerror=lambda error: None):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for named in names:
            file = Path(top) / named
            if named.startswith(".") or (file.parent == space.home.resolve() and named == RECORD):
                continue
            relative = file.relative_to(inside).as_posix()
            try:
                changed = file.lstat().st_mtime
            except OSError:
                continue
            if before is not None:   # looked at when the command began: what changed since, and was not a person's
                was = before.get(relative)
                if was is not None and (was[1] or was[0] == changed):
                    continue
            elif changed < started - 1.0:
                continue
            if not _covered(file, claimed, inside):
                continue
            wrote[relative] = changed
    if not wrote:
        return False
    command = shlex.join(["media", *argv])
    sources = []
    for word in argv:
        with contextlib.suppress(OSError, ValueError):
            given = Path(word).expanduser()
            if word and not word.startswith("-") and given.exists() and given.resolve() != inside \
                    and inside not in given.resolve().parents:
                sources.append(str(given.resolve()))
    try:
        with _locked(space.home):
            fresh = _read(space.home)
            if fresh.unread or not fresh.record:
                return False
            record = fresh.record
            record["last_used"] = _now()
            record.setdefault("made", {}).update(wrote)
            remake = [one for one in record.get("remake") or [] if one != command]
            record["remake"] = (remake + [command])[-REMAKE:]
            record["sources"] = sorted(set(record.get("sources") or []) | set(sources))
            _write(fresh)
    except SpaceError:
        return False
    return True


# Tidying


@dataclass
class Survey:
    """The spaces, how big each is, and which would go to bring them under their cap."""

    spaces: list[tuple[Space, int, str | None]]
    cap: int | None
    bytes: int
    going: list[Space]
    going_bytes: int


def survey(settings: Settings | None = None, *, recent: float = RECENT_S) -> Survey:
    """Every space with its size and why it is kept, if it is; and what would go to bring the spaces that are not
    adopted under their cap, the least lately used first (ties by folder name): never one kept, nor one used in the
    last `recent` seconds."""
    settings = settings or Settings.from_env()
    from .scratch import size

    listed = [(space, size(space.where), kept_why(space)) for space in every(settings)]
    cap = settings.cap(FOLDER)
    total = sum(bytes_ for space, bytes_, _ in listed if not space.adopted)
    going, going_bytes = [], 0
    if cap is not None and total > cap:
        lately = time.time() - recent
        for space, bytes_, why in sorted(listed, key=lambda one: (one[0].used, one[0].home.name)):
            if total - going_bytes <= cap:
                break
            if why is None and space.used < lately:
                going.append(space)
                going_bytes += bytes_
    return Survey(listed, cap, total, going, going_bytes)


def _leftovers(settings: Settings) -> None:
    """Remove what removals that were stopped left (`.removing-…-PID` of a process that has ended)."""
    from .scratch import alive

    with contextlib.suppress(OSError):
        for entry in root(settings).iterdir():
            named = REMOVING.fullmatch(entry.name)
            if named and int(named["pid"]) != os.getpid() and not alive(int(named["pid"])):
                shutil.rmtree(entry, ignore_errors=True)


def trim(found: Survey, settings: Settings | None = None) -> int:
    """Let go of the spaces `survey` chose. Each is held (its lock), read and checked again, and goes only when it is
    still cache and was not used since: renamed to `.removing-NAME-PID` while still held, then removed. `found.going`
    is left with only those that went. The bytes given back."""
    from .scratch import size

    settings = settings or Settings.from_env()
    _leftovers(settings)
    freed, went = 0, []
    for space in found.going:
        gone_to = space.home.parent / f".removing-{space.home.name}-{os.getpid()}"
        # Its files are looked at before it is held, so it is held only for as long as its record takes.
        if kept_why(_read(space.home)) is not None:
            continue
        bytes_ = size(space.home)
        try:
            with _locked(space.home) as held:
                again = _read(space.home)
                if again.unread or again.adopted or again.record.get("kept") or again.used > space.used:
                    continue
                if not held.mine():   # taken away as stale while this looked: it is somebody else's now
                    continue
                os.rename(space.home, gone_to)
        except (SpaceError, OSError):
            continue
        with contextlib.suppress(OSError):
            (gone_to / LOCK).rmdir()
        shutil.rmtree(gone_to, ignore_errors=True)
        if not gone_to.exists():
            freed += bytes_
            went.append(space)
    found.going, found.going_bytes = went, freed
    return freed
