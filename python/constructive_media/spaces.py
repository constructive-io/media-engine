"""Spaces: one folder for each piece of work, made and kept track of by the engine, instead of folders anywhere.

    cd "$(media space harbour-shorts --note "the three shorts from the harbour talk")"
    export CONSTRUCTIVE_MEDIA_SPACE=harbour-shorts      # default outputs now go in it
    media spaces                                        # what is being worked on, latest first

A space is `WORK/spaces/YYYY-MM-DD_NAME/`, in the work folder, so what is in it is cache: what the engine made can
be made again, and `media tidy` lets the spaces used least lately go when they outgrow their cap
(`CONSTRUCTIVE_MEDIA_WORK_CAP_SPACES_GB`, `CONSTRUCTIVE_MEDIA_WORK_CAP_GB` unless set). Its `space.json` says what
it is: its name and note, when it was made and last used, what made it (the command, and the agent and its session
when an agent ran it), what commands wrote into it and from what (`remake`, `sources`), and whether it is kept.

A space is never let go when it is kept: by hand (`media space NAME --keep`), or because something in it is a
person's and cannot be made again (`kept_why`): review verdicts (`verdicts.jsonl`), or a script (`.conv`, `.reel`)
the engine did not write as it is now. Each file the engine writes into a space is noted in `space.json` (`made`,
with when it was written); a script not noted there, or changed since, is somebody's. Anything doubtful keeps the
space: a `space.json` that cannot be read keeps it. A folder adopted where it is (`media space --adopt PATH`) is
listed and written into, and never removed or moved.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .settings import Settings, SettingsError

#: Where spaces are, in the work folder.
FOLDER = "spaces"
#: What a space says of itself.
RECORD = "space.json"
#: A space's folder: `YYYY-MM-DD_NAME`.
NAMED = re.compile(r"(?P<day>\d{4}-\d{2}-\d{2})_(?P<name>[a-z0-9][a-z0-9-]*)")
#: Files that are a person's when the engine did not write them as they are: their spaces are kept.
SCRIPTS = (".conv", ".reel")
VERDICTS = "verdicts.jsonl"
#: How many of the commands that wrote into a space are kept in its record.
REMAKE = 50


class SpaceError(SettingsError):
    """A space that cannot be made, found or used."""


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
        return datetime.fromisoformat(str(stamp)).timestamp()
    except ValueError:
        return 0.0


@dataclass
class Space:
    """One space: the folder its record is in (`home`), the folder that is written into (`where`: the same, unless
    it was adopted where it is), and its record."""

    home: Path
    record: dict[str, Any] = field(default_factory=dict)
    #: The record could not be read: what is in it is not known, and the space is kept.
    unread: bool = False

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
        if not isinstance(record, dict):
            raise ValueError("not an object")
    except FileNotFoundError:
        return Space(home, {})
    except (OSError, ValueError):
        return Space(home, {}, unread=True)
    return Space(home, record)


def _write(space: Space) -> None:
    space.home.mkdir(parents=True, exist_ok=True)
    held = space.home / f".{RECORD}.{os.getpid()}"
    held.write_text(json.dumps(space.record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(held, space.home / RECORD)


@contextlib.contextmanager
def _locked(home: Path) -> Iterator[None]:
    """Hold a space's record while it is read and written again, so two commands writing into it lose nothing."""
    home.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:   # pragma: no cover - no locks here: the last to write wins
        yield
        return
    with open(home / f".{RECORD}.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def every(settings: Settings | None = None) -> list[Space]:
    """Every space, the most lately used first."""
    top = root(settings)
    try:
        found = [_read(entry) for entry in top.iterdir() if entry.is_dir() and NAMED.fullmatch(entry.name)]
    except OSError:
        return []
    return sorted(found, key=lambda space: (-space.used, space.home.name))


def find(name: str, settings: Settings | None = None) -> Space | None:
    """The newest space of that name, or None."""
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


def make(name: str, *, note: str | None = None, keep: bool | None = None, settings: Settings | None = None,
         argv: Sequence[str] | None = None) -> Space:
    """The newest space of that name, or a new one made today: its note and kept flag set when given, and its last
    use now."""
    settings = settings or Settings.from_env()
    named = slug(name)
    space = find(named, settings) or Space(root(settings) / f"{date.today().isoformat()}_{named}")
    with _locked(space.home):
        space = _read(space.home)
        if space.unread:
            raise SpaceError(f"{space.home / RECORD} cannot be read; mend it or move it away")
        record = space.record
        if not record:
            record.update({"name": named, "note": None, "created": _now(), "last_used": None,
                           "made_by": _made_by(settings, argv), "sources": [], "remake": [], "kept": False,
                           "adopted": None, "made": {}})
        if note is not None:
            record["note"] = note
        if keep is not None:
            record["kept"] = keep
        record["last_used"] = _now()
        _write(space)
    if space.adopted and not space.where.is_dir():
        raise SpaceError(f"{name} was adopted at {space.where}, which is not there any more")
    space.where.mkdir(parents=True, exist_ok=True)
    return space


def adopt(path: str | Path, name: str | None = None, *, note: str | None = None, settings: Settings | None = None,
          argv: Sequence[str] | None = None) -> Space:
    """Take a folder that is already somewhere as a space, where it is: its record goes in the spaces folder, and
    names it. Nothing in it is moved, and it is never removed."""
    settings = settings or Settings.from_env()
    real = Path(path).expanduser().resolve()
    if not real.is_dir():
        raise SpaceError(f"{path} is not a folder")
    if real == root(settings).resolve() or root(settings).resolve() in real.parents:
        raise SpaceError(f"{real} is in the spaces folder already")
    for space in every(settings):
        if space.adopted and Path(space.record["adopted"]) == real:
            return make(space.name, note=note, settings=settings, argv=argv)
    named = slug(name or real.name)
    home = root(settings) / f"{date.today().isoformat()}_{named}"
    if home.exists():
        raise SpaceError(f"a space called {named} was made today; adopt {real} under another name")
    with _locked(home):
        space = Space(home, {"name": named, "note": note, "created": _now(), "last_used": _now(),
                             "made_by": _made_by(settings, argv), "sources": [], "remake": [], "kept": True,
                             "adopted": str(real), "made": {}})
        _write(space)
    return space


def kept(name: str, keep: bool, settings: Settings | None = None) -> Space:
    """Mark a space kept, or not."""
    settings = settings or Settings.from_env()
    if find(name, settings) is None:
        raise SpaceError(f"there is no space called {slug(name)}: `media spaces` lists them")
    return make(name, keep=keep, settings=settings)


def kept_why(space: Space) -> str | None:
    """Why a space is never let go, or None when it is cache: kept by hand, adopted, a record that cannot be read,
    or something in it that is a person's (`VERDICTS`, or a script the engine did not write as it is)."""
    if space.unread:
        return "its space.json cannot be read"
    if space.adopted:
        return "adopted where it is"
    if space.record.get("kept"):
        return "kept"
    made = space.record.get("made") or {}
    for top, folders, names in os.walk(space.where, onerror=lambda error: None):
        folders.sort()
        for named in sorted(names):
            file = Path(top) / named
            if named == VERDICTS:
                return f"holds review verdicts ({file.relative_to(space.where)})"
            if file.suffix.lower() in SCRIPTS:
                relative = file.relative_to(space.where).as_posix()
                try:
                    changed = file.stat().st_mtime
                except OSError:
                    return f"holds {relative}, which cannot be looked at"
                if relative not in made or changed > float(made[relative]) + 1e-3:
                    return f"holds {relative}, written or changed by hand"
    return None


# What commands write


#: The paths handed out by `out` in this process: what the engine writes, which a script may be among.
_handed: list[Path] = []


def active(settings: Settings | None = None) -> Space | None:
    """The space `CONSTRUCTIVE_MEDIA_SPACE` names, made when it is a name not yet used; None when it is not set."""
    settings = settings or Settings.from_env()
    asked = settings.space
    if not asked:
        return None
    if "/" not in asked and not asked.startswith(("~", ".")):
        return make(asked, settings=settings)
    folder = Path(asked).expanduser().resolve()
    for space in every(settings):
        if space.where.resolve() == folder or space.home.resolve() == folder:
            return make(space.name, settings=settings)
    if folder.parent == root(settings).resolve() and NAMED.fullmatch(folder.name):
        return make(NAMED.fullmatch(folder.name)["name"], settings=settings)
    raise SpaceError(f"CONSTRUCTIVE_MEDIA_SPACE names {folder}, which is not a space: make one with "
                     "`media space NAME`, or `media space --adopt FOLDER`")


def out(default: str | Path, settings: Settings | None = None) -> Path:
    """Where a command writes what it writes when it is not told where: `default`, as it always was, unless a space
    is being worked in (`CONSTRUCTIVE_MEDIA_SPACE`); then in that space, as `default` is from here or from the work
    folder or the engine's home (`renders/NAME.mp4`), or by its name."""
    settings = settings or Settings.from_env()
    space = active(settings)
    if space is None:
        return Path(default)
    asked = Path(default).expanduser()
    if not asked.is_absolute():
        relative = asked
    else:
        relative = Path(asked.name)
        for base in (settings.work_dir, settings.home):
            with contextlib.suppress(ValueError):
                relative = asked.relative_to(base)
                break
    placed = (space.where / relative)
    _handed.append(placed)
    return placed


def _space_of(folder: Path, settings: Settings) -> Space | None:
    """The space a folder is in, if it is in one."""
    try:
        folder = folder.resolve()
    except OSError:
        return None
    top = root(settings).resolve()
    if top in folder.parents:
        home = top / folder.relative_to(top).parts[0]
        if NAMED.fullmatch(home.name) and home.is_dir():
            space = _read(home)
            return None if space.unread or not space.record else space
    for space in every(settings):
        if space.adopted and (space.where == folder or space.where in folder.parents):
            return space
    return None


def settle(argv: Sequence[str], started: float, settings: Settings | None = None) -> list[Space]:
    """After a command: each space it was working in (`CONSTRUCTIVE_MEDIA_SPACE`, and the one it was run from) that
    it wrote into has its last use now, the command among those that wrote into it, what it was made from among its
    sources, and each file the engine wrote noted (`made`). A script is noted only when it was handed out by `out`:
    one that appeared any other way is a person's. Never raises."""
    try:
        settings = settings or Settings.from_env()
        spaces = {}
        if settings.space:
            with contextlib.suppress(SpaceError):
                space = active(settings)
                if space is not None:
                    spaces[space.home] = space
        here = _space_of(Path.cwd(), settings)
        if here is not None:
            spaces.setdefault(here.home, here)
        return [space for space in spaces.values() if _settled(space, argv, started, settings)]
    except Exception:  # noqa: BLE001 - keeping track of a space never stops a command
        return []
    finally:
        _handed.clear()


def _settled(space: Space, argv: Sequence[str], started: float, settings: Settings) -> bool:
    handed = {path.resolve() for path in _handed}
    wrote: dict[str, float] = {}
    for top, folders, names in os.walk(space.where, onerror=lambda error: None):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for named in names:
            file = Path(top) / named
            if named.startswith(".") or (top == str(space.home) and named == RECORD):
                continue
            try:
                changed = file.stat().st_mtime
            except OSError:
                continue
            if changed < started - 1.0:
                continue
            if (file.suffix.lower() in SCRIPTS or named == VERDICTS) and not (
                    file.resolve() in handed or any(path in file.resolve().parents for path in handed)):
                continue
            wrote[file.relative_to(space.where).as_posix()] = changed
    if not wrote:
        return False
    command = shlex.join(["media", *argv])
    inside = space.where.resolve()
    sources = []
    for word in argv:
        try:
            given = Path(word).expanduser()
            if given.exists() and inside not in given.resolve().parents and given.resolve() != inside:
                sources.append(str(given.resolve()))
        except (OSError, ValueError):
            continue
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


def survey(settings: Settings | None = None, *, recent: float = 24 * 60 * 60) -> Survey:
    """Every space with its size and why it is kept, if it is; and what would go to bring the spaces that are not
    adopted under their cap, the least lately used first: never one kept, nor one used in the last `recent`
    seconds."""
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


def trim(found: Survey) -> int:
    """Let go of the spaces `survey` chose, each looked at again first; the bytes given back."""
    from .scratch import size

    freed = 0
    for space in found.going:
        again = _read(space.home)
        if again.adopted or kept_why(again) is not None or again.used > space.used:
            continue
        gone = size(space.home)
        shutil.rmtree(space.home, ignore_errors=True)
        if not space.home.exists():
            freed += gone
    return freed
