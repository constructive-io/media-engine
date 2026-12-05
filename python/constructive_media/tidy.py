"""Tidying: what the engine's temporary folders and work caches hold, and the space given back.

    found = tidy.tidy()                 # what is where, and what would go; nothing is removed
    done = tidy.tidy(yes=True)          # what ended runs left removed, each cache trimmed to its cap
    freed = tidy.trim("proxies", settings, cursor=cur)

Temporary folders are the `scratch` folder's: one whose process has ended is removed (`scratch.sweep`), and with
`yes` one kept to look into (`CONSTRUCTIVE_MEDIA_SCRATCH_KEEP`) once its process has ended too.

The work folder (`CONSTRUCTIVE_MEDIA_WORK_DIR`) holds one folder for each kind of thing the engine keeps. Two are
caches, made again or done without when they are gone, and each may grow to its cap
(`CONSTRUCTIVE_MEDIA_WORK_CAP_GB`, 20 GB unless told; `CONSTRUCTIVE_MEDIA_WORK_CAP_<KIND>_GB` for one), past which
whole entries (each direct child of the folder, as appstash's storage spec says) go, the least lately used first:

- `proxies`: the small copy of each video ingested, which analysis reads in its place. The asset's `proxy_path`
  is cleared before its file goes, so the video itself is read from then on.
- `frames`: the sample frames of each shot. The frame's `path` is cleared before its file goes; what was measured
  of it is kept.

Both are named by the database, so they are trimmed only when it can be reached, and its rows are cleared first:
no row ever names a file that is not there. A file used or changed in the last day never goes (`RECENT_S`): a run
may have read its row and be about to read it, or have made it and be about to record it. Nor does a frame of a
shot nobody has been looked for in yet (`NEEDED`), which detection still reads. Everything else in the work folder is kept, and said why: a sound copy
(`sound`) is what is heard of a recording once the recording itself is let go to the cloud; a render and what a
model made (`renders`, `generated`) are recorded as assets; the rest is small, or named by something else.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import time
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import scratch, spaces
from .settings import Settings

#: The caches trimmed to their caps: the table and column that name each file, and what goes.
TRIMMED = {
    "proxies": ("media.assets", "proxy_path",
                "small copies of videos for analysis; past the cap the least lately used go, and their videos are "
                "read instead"),
    "frames": ("media_video.frames", "path",
               "sample frames of shots; past the cap the least lately used go, and what was measured of them stays"),
}
#: What work still to be done needs of a cache, which never goes: a frame of a shot nobody has been looked for in.
NEEDED = {
    "frames": """SELECT f.path FROM media_video.frames f JOIN media_video.shots s ON s.id = f.shot_id
                  WHERE s.shot_size IS NULL AND f.path IS NOT NULL""",
}
#: A file used or changed this lately never goes: a run may be about to read it, or about to record it.
RECENT_S = 24 * 60 * 60
#: Why each of the rest is kept.
KEPT = {
    "sound": "kept: a recording's sound copy is what is heard once the recording is let go to the cloud",
    "renders": "kept: renders are recorded as assets (`media outputs`); remove one there",
    "generated": "kept: what a model made is recorded as an asset",
    "speakers": "kept: the voices found in recordings are named by the speakers they were found for",
    "reading": "kept: pages read, so none is read twice",
}
OTHER = "kept: not a cache the engine trims"

Say = Callable[[str], None]


@dataclass
class Cache:
    """One folder of the work folder: how much it holds, and what would go to bring it under its cap."""

    kind: str
    path: Path
    bytes: int = 0
    files: int = 0
    cap: int | None = None
    trimmed: bool = False
    note: str = OTHER
    #: What would go (or went), least lately used first.
    going: list[Path] = field(default_factory=list)
    #: When each entry going was last used, as it was chosen: one used since stays.
    chosen: dict[Path, float] = field(default_factory=dict)
    going_bytes: int = 0
    #: Why nothing goes though it is over its cap.
    held: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "path": str(self.path), "bytes": self.bytes, "files": self.files, "cap": self.cap,
                "trimmed": self.trimmed, "note": self.note, "going": len(self.going),
                "going_bytes": self.going_bytes, "held": self.held}


@dataclass
class Entry:
    """One entry of a cache: a direct child of its folder, file or folder, which goes whole."""

    path: Path
    bytes: int
    #: When it was last used: the newest of its own times, and for a folder, every subfolder's change and every
    #: file's use or change under it (a folder's own use is left out: listing it is not using it).
    used: float
    #: Its files, links left out: the paths a database row may name.
    files: list[Path]
    #: Marked kept: `.NAME.kept` beside it, or `.kept` in it.
    kept: bool


def _entry(path: Path) -> Entry | None:
    """One entry as it is now, links never followed; None when it is gone."""
    try:
        seen = path.lstat()
    except OSError:
        return None
    marked = (path.parent / f".{path.name}.kept").exists()
    if not stat.S_ISDIR(seen.st_mode):
        files = [] if stat.S_ISLNK(seen.st_mode) else [path]
        return Entry(path, seen.st_size, max(seen.st_atime, seen.st_mtime), files, marked)
    total, used, files = 0, seen.st_mtime, []
    for top, folders, names in os.walk(path, onerror=lambda error: None):
        for named in folders:
            with contextlib.suppress(OSError):
                used = max(used, (Path(top) / named).lstat().st_mtime)
        for named in names:
            file = Path(top) / named
            try:
                one = file.lstat()
            except OSError:
                continue
            total += one.st_size
            used = max(used, one.st_atime, one.st_mtime)
            if not stat.S_ISLNK(one.st_mode):
                files.append(file)
    return Entry(path, total, used, files, marked or (path / ".kept").exists())


def _entries(folder: Path) -> list[Entry]:
    """A cache's entries: the direct children of its folder not named with a leading `.`. A folder that is a link
    has none."""
    try:
        if folder.is_symlink():
            return []
        names = sorted(entry.name for entry in folder.iterdir() if not entry.name.startswith("."))
    except OSError:
        return []
    return [one for one in (_entry(folder / name) for name in names) if one is not None]


def measure(kind: str, settings: Settings, *, since: float | None = None, recent: float = RECENT_S,
            needed: Collection[str] = ()) -> Cache:
    """One folder of the work folder, and what would go from it to bring it under its cap: whole entries (its
    direct children), the least lately used first (ties by name). Kept entries count towards its size and never
    go (`.NAME.kept` beside one, `.kept` in a folder), and nothing goes from a folder holding `.kept`. An entry used
    or changed in the last `recent` seconds, or after `since` (one made by the run that is trimming), never goes,
    nor one holding a file named in `needed`."""
    folder = settings.work_dir / kind
    trimmed = kind in TRIMMED
    cache = Cache(kind, folder, trimmed=trimmed, note=TRIMMED[kind][2] if trimmed else KEPT.get(kind, OTHER),
                  cap=settings.cap(kind) if trimmed else None)
    entries = _entries(folder)
    cache.files = sum(len(one.files) for one in entries)
    cache.bytes = sum(one.bytes for one in entries)
    if cache.cap is None or cache.bytes <= cache.cap:
        return cache
    if (folder / ".kept").exists():
        cache.held = "the whole folder is kept (.kept)"
        return cache
    lately = time.time() - recent
    if since is not None:
        lately = min(lately, since)
    for one in sorted(entries, key=lambda one: (one.used, one.path.name)):
        if cache.bytes - cache.going_bytes <= cache.cap:
            break
        if one.kept or one.used >= lately or any(str(file) in needed or _tail(file, settings) in needed
                                                    for file in one.files):
            continue
        cache.going.append(one.path)
        cache.chosen[one.path] = one.used
        cache.going_bytes += one.bytes
    if cache.bytes - cache.going_bytes > cache.cap and not cache.held:
        cache.held = "what is left is kept, needed or used lately"
    return cache


def _tail(path: Path, settings: Settings) -> str:
    """A file's path from the work folder on, with the `/` before it: `/proxies/abc.mp4`. A row is matched by it
    whichever spelling of the work folder it was written with."""
    try:
        return "/" + path.relative_to(settings.work_dir).as_posix()
    except ValueError:
        return str(path)


def _named(paths: Iterable[Path]) -> list[str]:
    names = set()
    for path in paths:
        names.add(str(path))
        try:
            names.add(str(path.resolve()))
        except OSError:
            pass
    return sorted(names)


def _needed(kind: str, cursor: Any, settings: Settings) -> set[str]:
    """The files of `kind` work still to be done needs, by path and by tail (`NEEDED`)."""
    if kind not in NEEDED:
        return set()
    cursor.execute(NEEDED[kind])
    paths = [row[0] for row in cursor.fetchall() if row[0]]
    tails = {_tail(Path(path), settings) for path in paths}
    tails |= {"/" + "/".join(Path(path).parts[-3:]) for path in paths if len(Path(path).parts) >= 3}
    return set(paths) | tails


def _cursor(settings: Settings) -> tuple[Any, str | None]:
    from . import db

    try:
        cur = db.cursor()
        cur.execute("SELECT 1")
        cur.fetchall()
    except Exception as error:  # noqa: BLE001 - no database: the caches it names are not trimmed
        return None, f"the database could not be reached ({type(error).__name__}), and it names these files"
    return cur, None


def _chosen(kind: str, settings: Settings, cursor: Any, *, since: float | None, recent: float) -> Cache:
    """What would go from one cache, with the database at hand: never a file work still to be done needs."""
    cache = measure(kind, settings, since=since, recent=recent)
    if not cache.going or kind not in NEEDED:
        return cache
    try:
        needed = _needed(kind, cursor, settings)
    except Exception as error:  # noqa: BLE001 - what is needed cannot be known: nothing goes
        cache.held = f"what is still needed of it could not be read: {error}"
        cache.going, cache.going_bytes = [], 0
        return cache
    return measure(kind, settings, since=since, recent=recent, needed=needed)


def trim(kind: str, settings: Settings | None = None, *, cursor: Any = None, since: float | None = None,
         recent: float = RECENT_S, cache: Cache | None = None) -> Cache:
    """Bring one cache under its cap: the rows that name the files going are cleared, then the files go. Says what
    went (`going`, `going_bytes`), or why nothing did (`held`). Never raises."""
    settings = settings or Settings.from_env()
    if cache is not None and not cache.going:
        return cache
    if cursor is None:
        cursor, why = _cursor(settings)
        if cursor is None:
            cache = cache or measure(kind, settings, since=since, recent=recent)
            if cache.going:
                cache.held, cache.going, cache.going_bytes = why, [], 0
            return cache
    cache = cache or _chosen(kind, settings, cursor, since=since, recent=recent)
    if not cache.going:
        return cache
    table, column, _ = TRIMMED[kind]
    lately = time.time() - recent
    if since is not None:
        lately = min(lately, since)

    def still(path: Path) -> Entry | None:
        """The entry as it is now, if it may still go: not kept, not used since it was chosen nor lately."""
        now = _entry(path)
        if now is None or now.kept or (cache.path / ".kept").exists():
            return None
        if now.used > cache.chosen.get(path, now.used) or now.used >= lately:
            return None
        return now

    # Looked at again before any row is cleared: only the rows of what still goes are.
    chosen = [one for one in (still(path) for path in cache.going) if one is not None]
    files = [file for one in chosen for file in one.files]
    if not chosen:
        cache.going, cache.going_bytes = [], 0
        return cache
    try:
        # By whole path, either spelling, and by the path from the work folder on, so a row written while the work
        # folder was named another way is cleared too: no row is left naming a file that is gone.
        cursor.execute(  # noqa: S608 - the names are TRIMMED's
            f"""UPDATE {table} SET {column} = NULL
                 WHERE {column} = ANY(%s::text[])
                    OR EXISTS (SELECT 1 FROM unnest(%s::text[]) AS t(tail)
                                WHERE right({column}, length(t.tail)) = t.tail)""",
            (_named(files), [_tail(path, settings) for path in files]))
    except Exception as error:  # noqa: BLE001 - rows that cannot be cleared keep their files
        cache.held = f"the rows that name these files could not be cleared: {error}"
        cache.going, cache.going_bytes = [], 0
        return cache
    went, freed = [], 0
    for was in chosen:
        now = still(was.path)   # and once more before it goes: used, or marked kept, since, it stays
        if now is None or now.used > was.used:
            continue
        try:
            if stat.S_ISDIR(now.path.lstat().st_mode):
                shutil.rmtree(now.path, ignore_errors=True)
            else:
                now.path.unlink()
        except OSError:   # another tidy may be removing it too
            pass
        if not os.path.lexists(now.path):
            went.append(now.path)
            freed += now.bytes
            cache.files -= len(now.files)
    cache.going, cache.going_bytes = went, freed
    cache.bytes -= freed
    return cache


def tidy(settings: Settings | None = None, *, yes: bool = False, cursor: Any = None, temp: str | Path | None = None,
         grace: float = scratch.GRACE_S, recent: float = RECENT_S) -> dict[str, Any]:
    """What the temporary folders and the work folder hold, and what can be given back; with `yes`, given back:
    what ended runs left is removed, and each cache trimmed to its cap. `freed` is the bytes given back (with `yes`)
    or that would be."""
    settings = settings or Settings.from_env()
    left = scratch.survey(settings, grace=grace, temp=temp)
    going = [one for one in left if one.state in ("ended", "kept")]
    gone = scratch.sweep(settings, grace=grace, temp=temp, kept_too=True) if yes else 0
    work = settings.work_dir
    kinds = sorted(entry.name for entry in work.iterdir()
                   if entry.is_dir() and not entry.is_symlink() and not entry.name.startswith(".")
                   and entry.name.lower() != spaces.FOLDER) if work.is_dir() else []
    caches = [measure(kind, settings, recent=recent) for kind in kinds]
    if any(cache.going for cache in caches):
        why = None
        if cursor is None:
            cursor, why = _cursor(settings)
        for number, cache in enumerate(caches):
            if cache.going and cursor is None:
                cache.held, cache.going, cache.going_bytes = why, [], 0
            elif cache.going:
                caches[number] = _chosen(cache.kind, settings, cursor, since=None, recent=recent)
    if yes:
        caches = [trim(cache.kind, settings, cursor=cursor, cache=cache, recent=recent) if cache.going else cache
                  for cache in caches]
    found = spaces.survey(settings, recent=recent)
    let_go = spaces.trim(found, settings) if yes else found.going_bytes
    trimmed = sum(cache.going_bytes for cache in caches) + let_go
    return {
        "dry_run": not yes,
        "scratch": {
            "root": str(scratch.root(settings)),
            "folders": [one.as_dict() for one in left],
            "ended_bytes": sum(one.bytes for one in left if one.state == "ended"),
            "bytes": sum(one.bytes for one in left),
        },
        "work": {"root": str(work), "caches": [cache.as_dict() for cache in caches],
                 "bytes": sum(cache.bytes for cache in caches)},
        "spaces": {
            "root": str(spaces.root(settings)), "cap": found.cap, "bytes": found.bytes,
            "list": [{**space.as_dict(), "bytes": bytes_, "going": space in found.going}
                     for space, bytes_, _ in found.spaces],
            "going": len(found.going), "going_bytes": let_go,
        },
        "freed": (gone if yes else sum(one.bytes for one in going)) + trimmed,
    }
