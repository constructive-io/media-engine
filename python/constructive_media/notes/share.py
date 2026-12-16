"""A folder to hand to somebody: copies of what was chosen, and nothing said about any of it.

    media share footage/ --to handover/            # what is picked, or has four stars or more
    media share footage/ --to handover/ --stars 3  # three or more
    media share footage/ --to handover/ --prune    # and take out what was put there and is no longer chosen

The folder a person works in holds everything: what is not rated yet, what is poor, and a notes file beside each
file with what was said of it and of the people in it. None of that is for somebody else. `media share` copies the
files that were chosen into another folder, under the same names and folders, and leaves every notes file behind.
That folder is the one to share.

A file is chosen when it was picked (P in `media view`) or has at least `--stars` stars (four, unless said), and
never when it was turned down. Run again, it copies what is new or changed and leaves the rest. What it put there
before and would not choose now is said, and taken out with `--prune`; a file it did not put there is never
touched. What it put where is kept in the engine's home (`shares/`), not in the folder shared.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..settings import Settings
from . import floor as floors
from . import paths
from .notice import media_files

#: The fewest stars a file that was not picked is shared with.
STARS = 4


class ShareError(ValueError):
    """A share that cannot be made, in words."""


@dataclass
class Shared:
    """What a share did, or would do."""

    to: Path
    chosen: int = 0
    copied: list[Path] = field(default_factory=list)
    same: int = 0
    stale: list[Path] = field(default_factory=list)
    pruned: list[Path] = field(default_factory=list)
    left: list[tuple[Path, str]] = field(default_factory=list)
    unrated: int = 0
    dry: bool = False


def chosen(folder: Path, *, stars: int = STARS, picks_only: bool = False, tag: str | None = None,
           files: Iterable[Path] | None = None, settings: Settings | None = None) -> tuple[list[Path], int]:
    """The files of a folder to share, and how many of its files nobody has rated yet.

    With `files`, the ones to share are named (a selection made on the page) and their stars are not asked: every
    one of them that is a file of the folder and was not turned down, and that has the tag when one is asked for."""
    try:
        floor = floors.floor_for(folder, settings=settings)
    except floors.FloorError:
        floor = None
    named = None if files is None else {Path(one) for one in files}
    out, unrated = [], 0
    for media in media_files(folder):
        if floor is not None and floors.on_floor(media, floor):
            continue
        said = floors.said_of(media)
        if not said.rated:
            unrated += 1
        if said.flag == "reject":
            continue
        if named is not None:
            if media not in named:
                continue
        elif not (said.flag == "pick" or (not picks_only and said.stars >= stars)):
            continue
        if tag and tag.lower() not in _tags(media):
            continue
        out.append(media)
    return out, unrated


def _tags(media: Path) -> set[str]:
    from . import store
    from .model import NotesError
    from .view import view

    here = paths.beside(media)
    if not here.exists():
        return set()
    try:
        standing = view(store.read(here).notes).standing
    except NotesError:
        return set()
    return {str(one.note.value.get("label")).lower() for one in standing
            if one.note.kind == "tag" and one.note.sign != -1}


def _record(to: Path, folder: Path, settings: Settings) -> Path:
    """Where what one folder put in another is kept: a record for each pair, so a file another folder's share put
    there is, to this one, a file it did not put there."""
    return settings.home / "shares" / (hashlib.sha256(f"{to}\n{folder}".encode()).hexdigest()[:24] + ".json")


def _known(record: Path) -> dict[str, Any]:
    try:
        found = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    files = found.get("files") if isinstance(found, dict) else None
    return files if isinstance(files, dict) else {}


def _stamp(path: Path) -> list[int]:
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def destination(folder: str | Path, to: str | Path) -> Path:
    """The folder a share of `folder` would be put in, or a `ShareError` saying why it cannot be that one: never
    the folder itself or a place in it, never a folder that holds it, and never a file."""
    folder = Path(folder).expanduser().resolve()
    to = Path(to).expanduser().resolve()
    if to == folder or folder in to.parents:
        raise ShareError(f"{to} is inside the folder it would be a share of: what is shared goes somewhere else")
    if to in folder.parents:
        raise ShareError(f"{to} holds the folder itself: sharing it would share everything")
    if to.exists() and not to.is_dir():
        raise ShareError(f"{to} is a file, not a folder")
    return to


def share(folder: str | Path, to: str | Path, *, stars: int = STARS, picks_only: bool = False,
          tag: str | None = None, files: Iterable[str | Path] | None = None, prune: bool = False,
          dry: bool = False, settings: Settings | None = None) -> Shared:
    """Copy what was chosen in a folder into another, without its notes. `files` names the ones to copy, in place
    of asking for picks and stars: those of them that were turned down, or are not files of the folder, are left
    and said."""
    settings = settings or Settings.from_env()
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise ShareError(f"{folder}: not a folder")
    if not 1 <= stars <= 5:
        raise ShareError("--stars is 1 to 5")
    to = destination(folder, to)
    named = None if files is None else [Path(one).expanduser() for one in files]
    files, unrated = chosen(folder, stars=stars, picks_only=picks_only, tag=tag, files=named, settings=settings)
    told = Shared(to=to, chosen=len(files), unrated=unrated, dry=dry)
    if named is not None and not tag:
        found = set(files)
        for one in named:
            if one not in found:
                told.left.append((one, "turned down, so not shared" if floors.said_of(one).flag == "reject"
                                  and one.is_file() and folder in one.parents else "not a file of this folder"))
    record = _record(to, folder, settings)
    known = _known(record)
    wanted: dict[str, Path] = {media.relative_to(folder).as_posix(): media for media in files}
    try:
        _copy(told, wanted, known, dry)
        _stale(told, wanted, known, prune, dry)
    finally:
        if not dry:   # what was done is kept even when something later failed
            record.parent.mkdir(parents=True, exist_ok=True)
            part = record.with_name(f".{record.name}.{os.getpid()}.part")
            part.write_text(json.dumps({"version": 1, "to": str(to), "from": str(folder),
                                        "files": dict(sorted(known.items()))}, indent=1) + "\n", encoding="utf-8")
            part.replace(record)
    return told


def _inside(target: Path, to: Path) -> bool:
    """Whether a place in the shared folder is really in it: not through a link that leads somewhere else."""
    if target.is_symlink():
        return False
    real = target.parent.resolve()
    return real == to or to in real.parents


def _copy(told: Shared, wanted: dict[str, Path], known: dict[str, Any], dry: bool) -> None:
    to = told.to
    for name, media in wanted.items():
        target = to / name
        entry = known.get(name)
        if not _inside(target, to):
            told.left.append((target, "a link there leads out of the folder shared, so nothing was written"))
            continue
        try:
            source = _stamp(media)   # as it was before the copy: one changed during it is copied again next time
            if target.exists():
                if not isinstance(entry, dict):
                    told.left.append((target, "a file of that name is there already, and was not put there by a "
                                      "share of this folder"))
                    continue
                if entry.get("from") == source and entry.get("copy") == _stamp(target):
                    told.same += 1
                    continue
            if dry:
                told.copied.append(target)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f".{target.name}.{os.getpid()}.part")
            try:
                shutil.copy2(media, part)
                part.replace(target)
            finally:
                part.unlink(missing_ok=True)
            known[name] = {"from": source, "copy": _stamp(target)}
            told.copied.append(target)
        except OSError as error:
            told.left.append((media, f"could not be copied: {error.strerror or error}"))


def _stale(told: Shared, wanted: dict[str, Path], known: dict[str, Any], prune: bool, dry: bool) -> None:
    to = told.to
    for name in sorted(set(known) - set(wanted)):
        target, entry = to / name, known[name]
        if not target.exists():
            if not dry:
                known.pop(name)
            continue
        if not prune:
            told.stale.append(target)
            continue
        if not _inside(target, to) or not isinstance(entry, dict) or entry.get("copy") != _stamp(target):
            told.left.append((target, "changed since it was put there, so left"))
            continue
        told.pruned.append(target)
        if dry:
            continue
        target.unlink()
        known.pop(name)
        folder_left = target.parent
        while folder_left != to and to in folder_left.parents:
            try:
                folder_left.rmdir()
            except OSError:
                break
            folder_left = folder_left.parent
