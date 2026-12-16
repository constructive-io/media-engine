"""Photographs: a collection put on record, dated, its people named, and put in order.

    media photos add FOLDER     every photograph on record, dated, its faces found and grouped
    media photos serve          a page to go through them on: name faces, fix dates, organize
    media photos organize       copy or rename them by when they were taken and who is in them

The pieces are `dates` (when each was taken, and how that is known),
`faces.store` (the faces in each and whose they are), `organize` (moving
files, always able to put them back) and `serve` (the page).

Photographs stay where they are. What the engine makes to show them (small
copies and the faces cut out) goes in the work folder and can be deleted.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import db
from ..settings import Settings


class PhotoError(LookupError):
    """A photograph or folder that was asked for is not there, or cannot be used."""


@dataclass(frozen=True)
class Added:
    files: int
    new: int
    failed: list[str]
    faces: int
    groups: int
    suggested: int


def add(path: str | Path, project: str | None = None, *, settings: Settings | None = None,
        using: Any = None, say: Callable[[str], None] = lambda line: None) -> Added:
    """Put every photograph in a folder on record, date it, find its faces, group them and make suggestions."""
    from .. import ingest
    from ..faces import store
    from . import sorting

    root = Path(path).expanduser()
    if not root.exists():
        raise PhotoError(f"there is nothing at {root}")
    files = [file for file in ingest.candidates(root) if file.suffix.lower() in ingest.IMAGE_EXTENSIONS]
    if not files:
        raise PhotoError(f"there are no photographs at {root}")
    say(f"{len(files)} photographs at {root}")
    new, failed = 0, []
    found: list[tuple[Any, Path]] = []
    merged = 0
    for file in files:
        sorting.reconnect(file)
        if keeper := _merged_into(file):
            # A file set aside for a better copy: that copy's, not a photograph of its own.
            found.append((keeper, file))
            merged += 1
            continue
        [result] = ingest.ingest(file, project, settings=settings)
        new += result.state == "ingested"
        if result.state.startswith(("failed", "unreadable")):
            failed.append(f"{file.name}: {result.state}")
        elif result.asset_id:
            found.append((result.asset_id, file))
    say(f"  {new} new on record, {len(files) - new - len(failed) - merged} already were"
        + (f", {merged} copies of photographs kept as a better copy" if merged else ""))
    match = "^" + _quote(str(root.resolve()))

    def progress(looked: store.Looked, number: int, total: int) -> None:
        if looked.error:
            failed.append(f"{looked.name}: {looked.error}")
        if number % 25 == 0 or number == total:
            say(f"  looked at {number} of {total} for faces")

    looked = store.look(match, using=using, settings=settings, progress=progress)
    # Each file's hash once its photograph is on record (looking made the row), and the
    # photograph's lasting id; and each second file of a photograph, kept as one.
    for asset_id, file in found:
        sorting.record(asset_id, file)
    faces = sum(item.faces for item in looked)
    sizes = store.group() if store.models() else []
    suggested = store.suggest() if store.models() else 0
    from . import alike

    alike.fingerprint_all()
    return Added(len(files), new, failed, faces, len(sizes), suggested)


def _merged_into(file: Path) -> Any:
    """The photograph kept for this file, if it was set aside as a lesser copy of one."""
    from ..ingest import quick_hash
    from .sorting import sha256

    cur = db.cursor()
    cur.execute("SELECT 1 FROM media_image.merged WHERE quick_hash = %s LIMIT 1", (quick_hash(file),))
    if not cur.fetchone():
        return None
    cur.execute("SELECT keeper FROM media_image.merged WHERE sha256 = %s", (sha256(file),))
    row = cur.fetchone()
    return row[0] if row else None


def _quote(text: str) -> str:
    """Text matched as itself in a regular expression."""
    import re

    return re.escape(text)


# What the page asks for ----------------------------------------------------------------------------


def _asked(*, who: str | None = None, folder: str | None = None, undated: bool = False, unnamed: bool = False,
           year: int | None = None, unsorted: bool = False) -> tuple[str, list[Any]]:
    """The photographs asked for, as what a query says after WHERE, and what it is given."""
    where = ["a.medium = 'image'"]
    params: list[Any] = []
    if who:
        where.append("EXISTS (SELECT 1 FROM media_image.faces f WHERE f.asset_id = a.id AND f.persona_id::text = %s)")
        params.append(who)
    if folder:
        where.append("a.path ~* %s")
        params.append(folder)
    if undated:
        where.append("p.taken_at IS NULL OR p.taken_source = 'file'")
    if unsorted:
        where.append("p.sorted_into IS NULL")
    if unnamed:
        where.append("""EXISTS (SELECT 1 FROM media_image.faces f WHERE f.asset_id = a.id AND f.persona_id IS NULL
                         AND NOT f.ignored AND f.clear)""")
    if year:
        where.append("extract(year FROM p.taken_at) = %s AND p.taken_source <> 'file'")
        params.append(year)
    return " AND ".join(f"({part})" for part in where), params


def ids(**asked: Any) -> list[str]:
    """Every photograph asked for, by its id, in the order they were taken: what `browse` gives a page of."""
    clause, params = _asked(**asked)
    cur = db.cursor()
    cur.execute(f"SELECT a.id FROM media.assets a LEFT JOIN media_image.photos p ON p.asset_id = a.id "
                f"WHERE {clause} ORDER BY p.taken_at NULLS LAST, a.path", tuple(params))
    return [str(row[0]) for row in cur.fetchall()]


def browse(*, offset: int = 0, limit: int = 200, **asked: Any) -> dict[str, Any]:
    """A page of photographs in the order they were taken, and how many there are in all."""
    clause, params = _asked(**asked)
    cur = db.cursor()
    cur.execute(f"SELECT count(*) FROM media.assets a LEFT JOIN media_image.photos p ON p.asset_id = a.id "
                f"WHERE {clause}", tuple(params))
    total = cur.fetchone()[0]
    cur.execute(
        f"""SELECT a.id, a.path, p.width, p.height, p.taken_at, p.taken_precision, p.taken_source,
                   p.done_at IS NOT NULL, p.sorted_into IS NOT NULL,
                   (SELECT count(*) FROM media_image.faces f WHERE f.asset_id = a.id AND NOT f.ignored),
                   (SELECT count(*) FROM media_image.faces f WHERE f.asset_id = a.id AND NOT f.ignored
                       AND f.persona_id IS NULL AND f.clear),
                   coalesce((SELECT array_agg(DISTINCT pe.name) FROM media_image.faces f
                              JOIN media.personas pe ON pe.id = f.persona_id WHERE f.asset_id = a.id), '{{}}')
              FROM media.assets a LEFT JOIN media_image.photos p ON p.asset_id = a.id
             WHERE {clause}
             ORDER BY p.taken_at NULLS LAST, a.path
             OFFSET %s LIMIT %s""",
        (*params, offset, limit))
    from .dates import label

    photos = [{
        "id": str(asset_id), "name": Path(path).name, "folder": str(Path(path).parent),
        "width": width, "height": height, "date": label(at, precision) if at else None,
        "source": source, "faces": faces, "unnamed": unnamed, "people": sorted(people), "done": done,
        "sorted": is_sorted,
    } for asset_id, path, width, height, at, precision, source, done, is_sorted, faces, unnamed, people
        in cur.fetchall()]
    return {"total": total, "offset": offset, "photos": photos}


def years() -> list[tuple[int | None, int]]:
    """How many photographs there are from each year, and undated: a file's own date is not a year to go by."""
    cur = db.cursor()
    cur.execute("""SELECT CASE WHEN p.taken_source = 'file' THEN NULL ELSE extract(year FROM p.taken_at)::int END,
                          count(*) FROM media.assets a
                     LEFT JOIN media_image.photos p ON p.asset_id = a.id
                    WHERE a.medium = 'image' GROUP BY 1 ORDER BY 1 NULLS LAST""")
    return cur.fetchall()


def photo(asset_id: str) -> dict[str, Any]:
    """One photograph, its date and every face in it."""
    from .dates import label

    cur = db.cursor()
    cur.execute("""SELECT a.id, a.path, p.width, p.height, p.camera, p.taken_at, p.taken_precision, p.taken_source,
                          p.photo_id, p.done_at IS NOT NULL, p.sorted_into
                     FROM media.assets a LEFT JOIN media_image.photos p ON p.asset_id = a.id
                    WHERE a.id::text = %s AND a.medium = 'image'""", (asset_id,))
    row = cur.fetchone()
    if not row:
        raise PhotoError(f"there is no photograph {asset_id}")
    _, path, width, height, camera, at, precision, source, photo_id, done, sorted_into = row
    cur.execute(
        """SELECT f.id, f.x, f.y, f.w, f.h, f.clear, f.ignored, f.persona_id, pe.name, f.suggested_id, su.name,
                  f.likeness, f.group_no
             FROM media_image.faces f
             LEFT JOIN media.personas pe ON pe.id = f.persona_id
             LEFT JOIN media.personas su ON su.id = f.suggested_id
            WHERE f.asset_id::text = %s ORDER BY f.x""", (asset_id,))
    faces = [{
        "id": str(face_id), "x": x, "y": y, "w": w, "h": h, "clear": is_clear, "ignored": ignored,
        "person": str(persona) if persona else None, "name": name,
        "suggested": str(suggested) if suggested else None, "suggestedName": suggested_name,
        "likeness": round(likeness, 3) if likeness is not None else None, "group": group_no,
    } for face_id, x, y, w, h, is_clear, ignored, persona, name, suggested, suggested_name, likeness, group_no
        in cur.fetchall()]
    return {
        "id": asset_id, "name": Path(path).name, "path": path, "width": width, "height": height, "camera": camera,
        "date": label(at, precision) if at else None, "source": source, "faces": faces,
        "photoId": photo_id, "done": done, "sorted": sorted_into is not None,
        "willBe": _will_be(asset_id) if photo_id else None,
    }


def _will_be(asset_id: str) -> str | None:
    """The name sorting gives a photograph now."""
    from . import sorting

    rows = sorting._facts("a.id::text = %s", (asset_id,))
    return sorting._name(rows[0]) + Path(rows[0][1]).suffix.lower() if rows else None


def asset_path(asset_id: str) -> Path:
    cur = db.cursor()
    cur.execute("SELECT path FROM media.assets WHERE id::text = %s AND medium = 'image'", (asset_id,))
    row = cur.fetchone()
    if not row:
        raise PhotoError(f"there is no photograph {asset_id}")
    return Path(row[0])


def face_box(face_id: str) -> tuple[Path, tuple[float, float, float, float]]:
    cur = db.cursor()
    cur.execute("""SELECT a.path, f.x, f.y, f.w, f.h FROM media_image.faces f
                     JOIN media.assets a ON a.id = f.asset_id WHERE f.id::text = %s""", (face_id,))
    row = cur.fetchone()
    if not row:
        raise PhotoError(f"there is no face {face_id}")
    return Path(row[0]), tuple(row[1:])
