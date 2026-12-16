"""The cutting room floor: where what was turned down goes, out of the folder it was in.

    media sweep footage/                # what was turned down (X in `media view`) is moved to the floor
    media sweep footage/ --below 3      # and what has one or two stars
    media sweep footage/ --back         # everything of this folder on the floor is put back

A folder that is shared is shared with everything under it, so what is not wanted has to leave it. The floor is a
folder named `Cutting Room Floor`, beside the folder swept or beside one of the folders it is in: the nearest one
there is, or `CONSTRUCTIVE_MEDIA_FLOOR`, or a new one beside the folder. A file's place on the floor is its path
from the folder the floor is in, so `shoots/harbour/b-roll/gulls.mov` with the floor beside `shoots` goes to
`Cutting Room Floor/shoots/harbour/b-roll/gulls.mov`: every file keeps its name and its folders, and where it came
from can be read off where it is.

Only what was turned down moves, and with `--below`, what has fewer stars than that. A file with no stars and no
answer stays: it has not been looked at. Its notes file goes with it (the notes know a file by its content, so they
are found again wherever it is). Nothing is ever written over: a file whose place is taken is left and said.

A sweep also puts back what is on the floor and would no longer be sent there: a file that was turned down, then
picked or given back its stars on the page. `.floor.json` on the floor says when each file came and by which rule,
so a file swept for its two stars does not come back on a sweep that asks only for what was turned down.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..settings import Settings
from . import paths, store
from .model import NotesError
from .notice import media_files
from .view import view

#: What the folder is called.
NAME = "Cutting Room Floor"
#: The file on the floor that says when each file came, and why.
RECORD = ".floor.json"
#: The label of the `moment` a pick or a turning down is (`media view`): `sign` 1 picked, -1 turned down.
PICK = "pick"


class FloorError(ValueError):
    """A sweep that cannot be made, in words."""


@dataclass(frozen=True)
class Said:
    """What is said of the whole of a file: its stars (0 for none), and whether it was picked or turned down."""

    stars: int = 0
    flag: str | None = None

    @property
    def rated(self) -> bool:
        return bool(self.stars or self.flag)


@dataclass(frozen=True)
class Move:
    media: Path
    to: Path
    why: str


@dataclass
class Swept:
    """What a sweep did, or would do."""

    floor: Path
    out: list[Move] = field(default_factory=list)
    back: list[Move] = field(default_factory=list)
    left: list[tuple[Path, str]] = field(default_factory=list)
    dry: bool = False
    #: What the floor's record said of each file that came back, by its place there: `undo` says it again.
    was: dict[str, Any] = field(default_factory=dict)


def said_of(media: Path) -> Said:
    """What the notes beside a file say of the whole of it. A notes file that cannot be read says nothing."""
    here = paths.beside(media)
    if not here.exists():
        return Said()
    try:
        standing = view(store.read(here).notes).standing
    except NotesError:
        return Said()
    stars, flag = 0, None
    for one in standing:
        note = one.note
        if note.when is not None or note.where:
            continue
        if note.kind == "rating":
            stars = int(note.value.get("stars") or 0)
        elif note.kind == "moment" and note.value.get("label") == PICK:
            flag = "reject" if note.sign == -1 else "pick"
    return Said(stars, flag)


def why_swept(said: Said, below: int | None = None) -> str | None:
    """Why a file goes to the floor, or None when it stays. A pick stays whatever its stars."""
    if said.flag == "reject":
        return "turned down"
    if below and said.flag != "pick" and 0 < said.stars < below:
        return f"{said.stars} star{'s' if said.stars != 1 else ''}, fewer than {below}"
    return None


def floor_for(folder: str | Path, floor: str | Path | None = None, *, settings: Settings | None = None) -> Path:
    """The floor a folder's files go to: the one named, the one in the settings, the nearest `Cutting Room Floor`
    beside the folder or beside a folder it is in, or one beside the folder (it may not be there yet)."""
    folder = Path(folder).expanduser().resolve()
    chosen = floor or (settings or Settings.from_env()).floor
    if chosen:
        return Path(chosen).expanduser().resolve()
    for one in (folder, *folder.parents):
        if one.name == NAME:
            return one
        if one.parent != one and (one.parent / NAME).is_dir():
            return one.parent / NAME
    if folder.parent == folder:
        raise FloorError(f"{folder}: there is nowhere beside it for a floor; name one with --floor")
    return folder.parent / NAME


def on_floor(media: Path, floor: Path) -> bool:
    return floor == media or floor in media.parents


def place(media: Path, floor: Path) -> Path:
    """Where a file goes on the floor: its path from the folder the floor is in."""
    try:
        return floor / media.relative_to(floor.parent)
    except ValueError:
        raise FloorError(f"{media} is not under {floor.parent}, the folder the floor is in: a file's place on the "
                         "floor is its path from there") from None


def home(media: Path, floor: Path) -> Path:
    """Where a file on the floor came from."""
    return floor.parent / media.relative_to(floor)


def mirror(folder: Path, floor: Path) -> Path:
    """The folder on the floor that holds what was swept from `folder`."""
    folder = Path(folder).expanduser().resolve()
    return folder if on_floor(folder, floor) else place(folder, floor)


def swept_files(folder: str | Path, floor: Path) -> list[Path]:
    """The files of a folder that are on the floor now."""
    try:
        there = mirror(Path(folder), floor)
    except FloorError:
        return []
    return list(media_files(there)) if there.is_dir() else []


def record(floor: Path) -> dict[str, Any]:
    try:
        found = json.loads((floor / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    files = found.get("files") if isinstance(found, dict) else None
    return files if isinstance(files, dict) else {}


def _keep(floor: Path, files: dict[str, Any]) -> None:
    target = floor / RECORD
    part = target.with_name(f".{RECORD}.{os.getpid()}.part")
    part.write_text(json.dumps({"version": 1, "files": dict(sorted(files.items()))}, ensure_ascii=False, indent=1)
                    + "\n", encoding="utf-8")
    part.replace(target)


def plan(folder: str | Path, *, below: int | None = None, back: bool = False, floor: str | Path | None = None,
         only: Iterable[Path] | None = None, whatever: bool = False, settings: Settings | None = None) -> Swept:
    """What a sweep of a folder would move, each way, and what it would leave and why. Nothing is moved.

    With `only`, nothing but those files is looked at: the ones chosen on the page. `whatever` sends those of
    them still in the folder to the floor whatever is said of them, for a file that is about to be turned down."""
    folder = Path(folder).expanduser().resolve()
    chosen = None if only is None else {Path(one) for one in only}
    if not folder.is_dir():
        raise FloorError(f"{folder}: not a folder")
    if below is not None and not 2 <= below <= 5:
        raise FloorError("--below is 2 to 5: a file with fewer stars than that goes")
    where = floor_for(folder, floor, settings=settings)
    told = Swept(floor=where)
    if not back and not on_floor(folder, where):
        place(folder, where)   # said now, not a file at a time
        for media in media_files(folder):
            if on_floor(media, where) or (chosen is not None and media not in chosen):
                continue
            why = "turned down" if whatever and chosen is not None else why_swept(said_of(media), below)
            if why is None:
                continue
            to = place(media, where)
            if _taken(media, to):
                told.left.append((media, f"a file of that name is on the floor already ({to})"))
            else:
                told.out.append(Move(media, to, why))
    known = record(where)
    for media in swept_files(folder, where):
        key = media.relative_to(where).as_posix()
        entry = known.get(key)
        if chosen is not None and media not in chosen:
            continue
        if not back:
            if not isinstance(entry, dict):
                continue   # put there by hand: it comes back only when asked for
            if why_swept(said_of(media), entry.get("below")) is not None:
                continue
        to = home(media, where)
        if _taken(media, to):
            told.left.append((media, f"a file of that name is where it came from ({to})"))
        else:
            told.back.append(Move(media, to, "asked for" if back else "no longer turned down"))
    return told


def _beside(media: Path) -> list[Path]:
    """What goes where a file goes: its notes file, and any conflicted copy of it a sync service left."""
    notes = paths.beside(media)
    found = [notes] if notes.exists() else []
    stem = media.name + ".media-notes"
    for other in media.parent.glob(f"{glob_escape(stem)}*"):
        if other != notes and paths.conflicted_original(other) == notes:
            found.append(other)
    return found


def glob_escape(name: str) -> str:
    return "".join(f"[{one}]" if one in "*?[" else one for one in name)


def _taken(media: Path, to: Path) -> bool:
    """Whether anything is already where a file, its notes or a conflicted copy of them would go."""
    names = [to, paths.beside(to), *(to.parent / extra.name for extra in _beside(media))]
    return any(os.path.lexists(one) for one in names)


def taken(media: Path, to: Path) -> bool:
    """Whether a file cannot be moved to a place without writing over something: the place itself, or where its
    notes would go."""
    return _taken(media, to)


def move_with_notes(media: Path, to: Path) -> None:
    """Move a file to a place nothing is in, with its notes file and any conflicted copy of it: all of them, or
    none. Never over a file (`FileExistsError`); when the notes cannot follow, the file is put back and the error
    raised."""
    _move(Move(Path(media), Path(to), "moved"))


def _put(one: Path, to: Path) -> None:
    """Move one file to a place nothing is in. Never over a file: a place taken since the sweep was planned is an
    error, and the file stays."""
    if os.path.lexists(to):
        raise FileExistsError(17, "its place was taken", str(to))
    shutil.move(str(one), str(to))


def _move(one: Move) -> None:
    """Move a file, then what goes with it. When its notes cannot follow, the file is put back: the two are never
    left apart, where the file would seem not to have been turned down."""
    extras = _beside(one.media)
    one.to.parent.mkdir(parents=True, exist_ok=True)
    _put(one.media, one.to)
    moved: list[tuple[Path, Path]] = []
    try:
        for extra in extras:
            _put(extra, one.to.parent / extra.name)
            moved.append((extra, one.to.parent / extra.name))
    except OSError:
        for was, now in moved:
            shutil.move(str(now), str(was))
        shutil.move(str(one.to), str(one.media))
        raise


def _note(floor: Path, key: str, entry: dict[str, Any] | None) -> None:
    """Say in the floor's record that a file came (or, with no entry, went back): read and written again under a
    lock each time, so two sweeps of folders that share a floor lose nothing of each other's."""
    with store.locked(floor / RECORD):
        known = record(floor)
        if entry is None:
            known.pop(key, None)
        else:
            known[key] = entry
        _keep(floor, known)


def _emptied(folder: Path, stop: Path) -> None:
    """Take away the folders a file leaving the floor left empty, up to the floor itself."""
    while folder != stop and stop in folder.parents:
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def sweep(folder: str | Path, *, below: int | None = None, back: bool = False, floor: str | Path | None = None,
          dry: bool = False, only: Iterable[Path] | None = None, whatever: bool = False,
          settings: Settings | None = None) -> Swept:
    """Move what was turned down in a folder to the floor, and bring back what no longer belongs there."""
    told = plan(folder, below=below, back=back, floor=floor, only=only, whatever=whatever, settings=settings)
    told.dry = dry
    if dry or not (told.out or told.back):
        return told
    where = told.floor
    where.mkdir(parents=True, exist_ok=True)
    planned_out, planned_back = told.out, told.back
    told.out, told.back = [], []
    unsaid = 0
    for one in [*planned_out, *planned_back]:
        going = one in planned_out
        try:
            _move(one)
        except OSError as error:
            told.left.append((one.media, f"could not be moved: {error.strerror or error}"))
            continue
        (told.out if going else told.back).append(one)
        try:
            if going:
                _note(where, one.to.relative_to(where).as_posix(), {"at": store.now(), "why": one.why, "below": below})
            else:
                key = one.media.relative_to(where).as_posix()
                entry = record(where).get(key)
                if isinstance(entry, dict):
                    told.was[key] = entry
                _note(where, key, None)
                _emptied(one.media.parent, where)
        except (OSError, NotesError):
            unsaid += 1
    if unsaid:
        told.left.append((where / RECORD, f"could not be written: {unsaid} moved all the same, and "
                          "what went to the floor comes back only with --back"))
    return told


def undo(told: Swept) -> Swept:
    """Put every file a sweep moved back where it was, with its notes: what went to the floor comes home, and what
    came home goes to the floor again, said in its record as it was. Nothing said of a file is changed, and nothing
    is written over: a file whose old place is taken since stays where it is, and is said."""
    where = told.floor
    back = Swept(floor=where)
    if told.dry:
        return back
    for one, going in [*((one, True) for one in told.out), *((one, False) for one in told.back)]:
        again = Move(one.to, one.media, "undone")
        if not one.to.exists():
            back.left.append((one.to, "is no longer where it was moved to"))
            continue
        if _taken(one.to, one.media):
            back.left.append((one.to, f"a file of that name is where it was ({one.media})"))
            continue
        try:
            _move(again)
        except OSError as error:
            back.left.append((one.to, f"could not be moved: {error.strerror or error}"))
            continue
        (back.back if going else back.out).append(again)
        try:
            if going:
                _note(where, one.to.relative_to(where).as_posix(), None)
                _emptied(one.to.parent, where)
            else:
                key = one.media.relative_to(where).as_posix()
                _note(where, key, told.was.get(key) or {"at": store.now(), "why": "put back on the floor",
                                                       "below": None})
        except (OSError, NotesError):
            pass
    return back


def tell_database(told: Swept) -> int:
    """Say where each moved file is now in the engine's database, when there is one: how many it knew. The
    database is never needed: a file is known by its content as well, and found again by it."""
    if told.dry:
        return 0
    return tell_moved([(one.media, one.to) for one in (*told.out, *told.back)])


def tell_moved(moves: Iterable[tuple[Path, Path]]) -> int:
    """Say in the engine's database, when there is one, that each file moved from one path to another."""
    moves = list(moves)
    if not moves:
        return 0
    try:
        from .. import db

        cur = db.cursor()
        known = 0
        for was, now in moves:
            cur.execute("UPDATE media.assets SET path = %s WHERE path = %s", (str(now), str(was)))
            known += max(0, cur.rowcount)
        return known
    except Exception:  # noqa: BLE001 - no database, or a row that cannot change: the files have moved all the same
        return 0
