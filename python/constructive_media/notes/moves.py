"""Files moved to another folder, each with its notes.

What `media view` does when files are chosen on it and sent somewhere else: every file goes to the folder named,
under its own name, and its notes file goes with it (the notes know a file by its content, so they are found again
wherever it is). Nothing is ever written over: a file whose name is taken there stays where it is, and is said. A
file and its notes move together or not at all (`floor.move_with_notes`). What was moved can be put back (`undo`).

The cutting room floor is not a place to move a file to or from here: `media sweep` does that, and keeps the
floor's record of what came and why.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ..settings import Settings
from . import floor as floors


class MoveError(ValueError):
    """A move that cannot be made, in words."""


@dataclass
class Moved:
    """What a move did, or would do."""

    to: Path
    moved: list[floors.Move] = field(default_factory=list)
    left: list[tuple[Path, str]] = field(default_factory=list)
    dry: bool = False
    #: The folders made for it, outermost first: `undo` takes away those it leaves empty.
    made: list[Path] = field(default_factory=list)


def destination(folder: str | Path, to: str | Path, *, settings: Settings | None = None) -> Path:
    """The folder files of `folder` would be moved to, or a `MoveError` saying why it cannot be that one: never a
    file, and never the cutting room floor."""
    folder = Path(folder).expanduser().resolve()
    to = Path(to).expanduser().resolve()
    if to.exists() and not to.is_dir():
        raise MoveError(f"{to} is a file, not a folder")
    try:
        floor = floors.floor_for(folder, settings=settings)
    except floors.FloorError:
        floor = None
    if floor is not None and floors.on_floor(to, floor):
        raise MoveError(f"{to} is on the cutting room floor: what goes there is what was rejected, moved by a sweep")
    return to


def move(folder: str | Path, files: Iterable[str | Path], to: str | Path, *, dry: bool = False,
         settings: Settings | None = None) -> Moved:
    """Move files of a folder into another folder, each with its notes; with `dry`, say what would move."""
    settings = settings or Settings.from_env()
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise MoveError(f"{folder}: not a folder")
    to = destination(folder, to, settings=settings)
    try:
        floor = floors.floor_for(folder, settings=settings)
    except floors.FloorError:
        floor = None
    told = Moved(to=to, dry=dry)
    going: dict[str, str] = {}
    planned: list[floors.Move] = []
    for named in files:
        media = Path(named).expanduser()
        target = to / media.name
        if not media.is_file() or media.is_symlink():
            told.left.append((media, "not a file that can be moved"))
        elif floor is not None and floors.on_floor(media.resolve(), floor):
            told.left.append((media, "on the cutting room floor: bring it back first"))
        elif folder not in media.resolve().parents:
            told.left.append((media, "not a file of this folder"))
        elif media.parent.resolve() == to:
            told.left.append((media, "already in that folder"))
        elif floors.taken(media, target):
            told.left.append((media, f"a file of that name is there already ({target})"))
        elif target.name.lower() in going:
            # every file goes into the one folder, so of two with a name only the first chosen can go
            told.left.append((media, f"{going[target.name.lower()]} was chosen too and has the same name: that one "
                                     f"goes and this one stays"))
        else:
            try:
                going[target.name.lower()] = media.relative_to(folder).as_posix()
            except ValueError:
                going[target.name.lower()] = media.name
            planned.append(floors.Move(media, target, "moved"))
    if dry:
        told.moved = planned
        return told
    if not planned:
        return told
    missing = [one for one in (to, *to.parents) if not one.exists()]
    try:
        to.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise MoveError(f"{to} could not be made: {error.strerror or error}") from None
    told.made = missing[::-1]
    for one in planned:
        try:
            floors.move_with_notes(one.media, one.to)
        except OSError as error:
            told.left.append((one.media, f"could not be moved: {error.strerror or error}"))
            continue
        told.moved.append(one)
    if not told.moved:
        _emptied(told.made)
    return told


def undo(told: Moved) -> Moved:
    """Put every file a move took back where it was, with its notes. Nothing is written over: a file whose old
    place is taken since stays where it is now, and is said."""
    back = Moved(to=told.to)
    if told.dry:
        return back
    for one in told.moved:
        if not one.to.is_file():
            back.left.append((one.to, "is no longer where it was moved to"))
        elif floors.taken(one.to, one.media):
            back.left.append((one.to, f"a file of that name is where it was ({one.media})"))
        else:
            try:
                one.media.parent.mkdir(parents=True, exist_ok=True)
                floors.move_with_notes(one.to, one.media)
            except OSError as error:
                back.left.append((one.to, f"could not be moved: {error.strerror or error}"))
                continue
            back.moved.append(floors.Move(one.to, one.media, "undone"))
    _emptied(told.made)
    return back


def _emptied(made: list[Path]) -> None:
    """Take away the folders a move made, when nothing is left in them."""
    for folder in reversed(made):
        try:
            os.rmdir(folder)
        except OSError:
            return


def tell_database(told: Moved) -> int:
    """Say where each moved file is now in the engine's database, when there is one (`floor.tell_moved`)."""
    if told.dry:
        return 0
    return floors.tell_moved([(one.media, one.to) for one in told.moved])
