"""Put a collection of photographs in order: named for when they were taken and who is in them.

Nothing is moved until it has been shown. `plan` says where each photograph
would go; `apply` does it, as one batch kept in `media_image.moves`; `undo`
puts a batch back.

Two ways to do it:

- **copy** (the default) writes each photograph into a new folder, in
  subfolders if the pattern has them. The originals are not touched, so a
  pattern that turns out wrong costs nothing but a folder to delete.
- **rename** renames each photograph where it is. The pattern is then a file
  name only, and the record of the photograph follows it to its new name.

A pattern is made of these, around any words and folders:

    {year} {month} {day}   of the date, or "undated" ({year}) and nothing (the others)
    {date}                 the date as finely as it is known: 2005-06-12, 2005-06, 2005, 1980s
    {time}                 the time, as 1430, where the camera gave one
    {people}               who is in it, named by a person: "Ada, Ben and Cy", or "Ada, Ben +3"
    {name}                 the file's name as it is now, without its extension
    {folder}               the folder it is in now
    {camera}               the camera that took it

The extension is always kept. Two photographs that would get one name are
numbered: "2005-06-12 Ada (2).jpg". A file is never written over.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import db
from ..ingest import quick_hash
from .dates import from_name, label

#: A date a file name begins with: 2005-06-12, 20050612, 2005_06_12, and a time after it.
_LEADING_DATE = re.compile(r"(?:19|20)\d\d[-_. ]?\d\d[-_. ]?\d\d(?:[-_. T]?\d\d[-_.:h ]?\d\d[-_.:m ]?\d\d)?(?!\d)")

DEFAULT_COPY = "{year}/{date} {people} {name}"
DEFAULT_RENAME = "{date} {people} {name}"
#: More people than this are written as the first few and how many more.
MOST_PEOPLE = 3
TOKENS = ("year", "month", "day", "date", "time", "people", "first", "id", "name", "folder", "camera")


class OrganizeError(RuntimeError):
    """A pattern, folder or batch that cannot be used."""


@dataclass(frozen=True)
class Move:
    asset_id: Any
    source: Path
    target: Path


def people_words(names: list[str]) -> str:
    if not names:
        return ""
    if len(names) > MOST_PEOPLE:
        return f"{', '.join(names[:MOST_PEOPLE - 1])} +{len(names) - MOST_PEOPLE + 1}"
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def first_words(names: list[str]) -> str:
    """Names joined by hyphens, as many as MOST_PEOPLE, then how many more: "Ada-Ben-Cy-+2"."""
    names = [re.sub(r"\s+", "-", name.strip()) for name in names if name.strip()]
    if len(names) <= MOST_PEOPLE:
        return "-".join(names)
    return "-".join(names[:MOST_PEOPLE]) + f"-+{len(names) - MOST_PEOPLE}"


def fill(pattern: str, *, at: datetime | None, precision: str | None, people: list[str], path: Path,
         camera: str | None, first: list[str] | None = None, photo_id: str = "") -> str:
    """A pattern with one photograph's facts put in."""
    fine = {"time": 4, "day": 3, "month": 2, "year": 1, "decade": 0}.get(precision or "", -1)
    values = {
        "year": f"{at:%Y}" if at and fine >= 1 else (f"{at.year // 10 * 10}s" if at else "undated"),
        "month": f"{at:%m}" if at and fine >= 2 else "",
        "day": f"{at:%d}" if at and fine >= 3 else "",
        "date": label(at, precision).replace(":", "") if at else "undated",
        "time": f"{at:%H%M}" if at and fine >= 4 else "",
        "people": people_words(people),
        "first": first_words(first if first is not None else people),
        "id": photo_id,
        "name": _without_date(path.stem, at, precision),
        "folder": path.parent.name,
        "camera": camera or "",
    }
    if at and fine >= 4:
        values["date"] = f"{at:%Y-%m-%d}"

    def put(match: re.Match) -> str:
        key = match[1]
        if key not in values:
            raise OrganizeError(f"{{{key}}} is not something a pattern can hold; it can hold "
                                + ", ".join(f"{{{token}}}" for token in TOKENS))
        return _clean(values[key])

    filled = re.sub(r"\{(\w+)\}", put, pattern)
    parts = [re.sub(r"-{2,}", "-", re.sub(r"\s+", " ", part)).strip(" .-_,") for part in filled.split("/")]
    parts = [part for part in parts if part]
    if not parts:
        parts = [path.stem]
    return "/".join(parts)


def _without_date(stem: str, at: datetime | None, precision: str | None) -> str:
    """A file name without the date it begins with, when that is the date the pattern already puts in."""
    found = from_name(stem)
    begins = _LEADING_DATE.match(stem)
    if not (at and found and begins and found.at.date() == at.date() and precision in ("day", "time")):
        return stem
    return stem[begins.end():].strip(" -_.,") or stem


def _clean(text: str) -> str:
    """Text that is safe in a file name on every system."""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", text)


def _photos(match: str | None, who: str | None) -> list[tuple]:
    cur = db.cursor()
    cur.execute(
        # A file's own date is when it was last copied or saved, often years after the picture was
        # taken (every scan of an old print), so it does not file a photograph: it goes undated.
        """SELECT a.id, a.path, CASE WHEN p.taken_source = 'file' THEN NULL ELSE p.taken_at END,
                  CASE WHEN p.taken_source = 'file' THEN NULL ELSE p.taken_precision END, p.camera,
                  coalesce((SELECT array_agg(n.name ORDER BY n.first_x)
                              FROM (SELECT pe.name, min(f.x) AS first_x FROM media_image.faces f
                                      JOIN media.personas pe ON pe.id = f.persona_id
                                     WHERE f.asset_id = a.id GROUP BY pe.name) n), '{}')
             FROM media.assets a
             LEFT JOIN media_image.photos p ON p.asset_id = a.id
            WHERE a.medium = 'image' AND (%s = '' OR a.path ~* %s)
              AND (%s = '' OR EXISTS (SELECT 1 FROM media_image.faces f JOIN media.personas pe ON pe.id = f.persona_id
                                       WHERE f.asset_id = a.id AND (pe.slug = %s OR lower(pe.name) = lower(%s))))
            ORDER BY p.taken_at NULLS LAST, a.path""",
        (match or "", match or "", who or "", who or "", who or ""))
    return cur.fetchall()


def plan(*, into: Path | None, pattern: str | None = None, rename: bool = False, match: str | None = None,
         who: str | None = None) -> list[Move]:
    """Where each photograph would go. Nothing is changed."""
    if rename and "/" in (pattern or ""):
        raise OrganizeError("a rename keeps each photograph in its folder, so its pattern cannot have a / in it")
    if not rename and into is None:
        raise OrganizeError("say which folder to copy into (--into), or rename the photographs where they are "
                            "(--rename)")
    pattern = pattern or (DEFAULT_RENAME if rename else DEFAULT_COPY)
    root = into.expanduser().resolve() if into else None
    taken: set[Path] = set()
    moves = []
    for asset_id, path, at, precision, camera, names in _photos(match, who):
        source = Path(path)
        relative = fill(pattern, at=at, precision=precision, people=list(names), path=source, camera=camera)
        target = (source.parent if rename else root) / (relative + source.suffix.lower())
        if rename and target == source:
            continue
        target = _free(target, taken, source)
        taken.add(target)
        moves.append(Move(asset_id, source, target))
    return moves


def _free(target: Path, taken: set[Path], source: Path) -> Path:
    """`target`, or the first numbered name beside it that nothing has and nothing else is going to."""
    candidate, number = target, 1
    while candidate in taken or (candidate.exists() and candidate != source):
        number += 1
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
    return candidate


@dataclass(frozen=True)
class Done:
    batch: Any
    moved: int
    failed: list[tuple[Path, str]]


def apply(moves: list[Move], *, rename: bool = False) -> Done:
    """Copy or rename every photograph as planned, as one batch that can be undone."""
    batch = uuid.uuid4()
    failed = []
    moved = 0
    for move in moves:
        try:
            if move.target.exists():
                raise OrganizeError("something is already there")
            move.target.parent.mkdir(parents=True, exist_ok=True)
            if rename:
                os.rename(move.source, move.target)
            else:
                shutil.copy2(move.source, move.target)
        except (OSError, OrganizeError) as error:
            failed.append((move.source, str(error)))
            continue
        with db.transaction():
            unit = db.cursor()
            unit.execute("INSERT INTO media_image.moves (batch, asset_id, mode, from_path, to_path, done_at) "
                        "VALUES (%s, %s, %s, %s, %s, clock_timestamp())",
                        (batch, move.asset_id, "rename" if rename else "copy", str(move.source), str(move.target)))
            if rename:
                unit.execute("UPDATE media.assets SET path = %s WHERE id = %s", (str(move.target), move.asset_id))
                unit.execute("UPDATE media_image.copies SET path = %s WHERE path = %s", (str(move.target), str(move.source)))
        moved += 1
    return Done(batch, moved, failed)


@dataclass(frozen=True)
class Batch:
    batch: Any
    mode: str
    files: int
    done_at: datetime
    undone: bool


def batches() -> list[Batch]:
    cur = db.cursor()
    cur.execute("""SELECT batch, min(mode), count(*), min(done_at), bool_and(undone_at IS NOT NULL)
                     FROM media_image.moves GROUP BY batch ORDER BY min(done_at) DESC""")
    return [Batch(*row) for row in cur.fetchall()]


def undo(batch: Any | None = None) -> tuple[Any, int, list[tuple[str, str]]]:
    """Put a batch back: the latest one not yet undone, unless one is named.

    A rename, a sort, a file set aside or dropped for a better copy, or one
    put in the trash, is moved back. A copy is removed, but
    only while it is still the same file that was copied: a copy someone has
    since changed is left.
    """
    cur = db.cursor()
    if batch is None:
        cur.execute("""SELECT batch FROM media_image.moves WHERE undone_at IS NULL
                        GROUP BY batch ORDER BY max(done_at) DESC LIMIT 1""")
        row = cur.fetchone()
        if not row:
            raise OrganizeError("nothing has been moved that is not already put back")
        batch = row[0]
    cur.execute("""SELECT id, asset_id, mode, from_path, to_path FROM media_image.moves
                    WHERE batch::text LIKE %s AND undone_at IS NULL ORDER BY done_at DESC""", (f"{batch}%",))
    rows = cur.fetchall()
    if not rows:
        raise OrganizeError(f"no batch {batch} with anything left to put back")
    failed = []
    undone = 0
    copies = [Path(row[4]).parent for row in rows if row[2] == "copy"]
    root = Path(os.path.commonpath(copies)) if copies else None
    for move_id, asset_id, mode, source, target in rows:
        source_path, target_path = Path(source), Path(target)
        try:
            if mode in _MOVED:
                if source_path.exists():
                    raise OrganizeError("something is back where it came from")
                if not target_path.exists():
                    raise OrganizeError("it is not where it was put (emptied from the trash?)")
                source_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.rename(target_path, source_path)
                except OSError as error:
                    if error.errno != 18:  # another disk: copy, then remove
                        raise
                    shutil.move(target_path, source_path)
                if mode in ("sort", "aside", "drop"):
                    _tidy(target_path.parent, Path(os.path.commonpath([source_path, target_path])))
            elif mode == "copy":
                cur.execute("SELECT content_hash FROM media.assets WHERE id = %s", (asset_id,))
                known = cur.fetchone()
                if known and target_path.exists() and quick_hash(target_path) != known[0]:
                    raise OrganizeError("the copy has been changed since, so it is left")
                target_path.unlink(missing_ok=True)
                _tidy(target_path.parent, root)
            else:
                raise OrganizeError(f"a move of the kind {mode!r} cannot be put back by this version")
        except (OSError, OrganizeError) as error:
            failed.append((target, str(error)))
            continue
        with db.transaction():
            unit = db.cursor()
            unit.execute("UPDATE media_image.moves SET undone_at = now() WHERE id = %s", (move_id,))
            if mode in ("rename", "sort", "aside"):
                unit.execute("UPDATE media_image.copies SET path = %s WHERE path = %s", (source, target))
            if mode in ("rename", "sort"):
                unit.execute("UPDATE media.assets SET path = %s WHERE id = %s", (source, asset_id))
            if mode == "sort":
                unit.execute("UPDATE media_image.photos SET sorted_into = NULL WHERE asset_id = %s", (asset_id,))
            if mode in ("drop", "trash"):
                # Back, and no longer a copy of the one kept: added again, it is a photograph of its own.
                unit.execute("DELETE FROM media_image.merged WHERE sha256 = %s", (_sha256(source_path),))
        undone += 1
    return batch, undone, failed


#: Moves undone by moving the file back.
_MOVED = ("rename", "sort", "aside", "drop", "trash")


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def _tidy(folder: Path, root: Path | None) -> None:
    """Remove the folders below `root` that copies were put in and that are now empty."""
    try:
        while root and folder != root and root in folder.parents and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    except OSError:
        pass
