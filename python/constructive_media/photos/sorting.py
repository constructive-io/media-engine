"""Sorting a collection: each photograph gone through, then moved to its place under a lasting name.

    2005-04-09-Ada-Ben-Cy-+2-9f2c41ab07.jpg

A photograph is named for when it was taken, as finely as that is known, the
first names of up to three of the people in it from left to right, and its
id: the first ten characters of its file's hash when it was first seen. The id
never changes, so a sorted photograph that is moved, renamed by hand or has
its file changed is found again by the id in its name.

A photograph is *done* when a person says they have gone through it. Sorting
moves done photographs into the sorted folder, in a folder for their year,
and moves the other files of the same photograph (the same picture kept
twice) into a folder beside it, to be looked over and deleted by a person:
nothing is ever deleted here. A sorted photograph whose people or date change
is renamed where it is. Every move is kept in `media_image.moves`, so a sort
is put back by `organize.undo` like any other batch.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import db
from .organize import OrganizeError, fill

#: How a sorted photograph is named, below the sorted folder.
SORT_PATTERN = "{year}/{date}-{first}-{id}"
#: Where the other files of a sorted photograph go, beside the sorted folder.
DUPLICATES = "Duplicates"
ID_LENGTH = 10
_ID_AT_END = re.compile(r"-([0-9a-f]{10})$")
_HASH_BLOCK = 1 << 20


class SortError(OrganizeError):
    """A sort that cannot be done as asked."""


# Knowing a photograph by its file ------------------------------------------------------------------


def sha256(path: Path) -> str:
    """The hash of the whole file."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(_HASH_BLOCK):
            digest.update(block)
    return digest.hexdigest()


def id_in_name(path: Path) -> str | None:
    """The id a sorted photograph carries at the end of its name, if it has one."""
    match = _ID_AT_END.search(path.stem)
    return match[1] if match else None


def reconnect(path: Path) -> bool:
    """Take a file named with a known photograph's id, whose own file is gone, as that photograph.

    So a sorted photograph changed by another program (turned, or its date
    written in) is the same photograph, with its faces and names, and not a
    new one. Returns whether it was taken.
    """
    from ..ingest import quick_hash

    photo_id = id_in_name(path)
    if not photo_id:
        return False
    cur = db.cursor()
    cur.execute("""SELECT a.id, a.path FROM media_image.photos p JOIN media.assets a ON a.id = p.asset_id
                    WHERE p.photo_id = %s""", (photo_id,))
    row = cur.fetchone()
    location = str(path.resolve())
    if not row or row[1] == location or Path(row[1]).exists():
        return False
    content_hash = quick_hash(path)
    cur.execute("SELECT 1 FROM media.assets WHERE content_hash = %s AND id <> %s", (content_hash, row[0]))
    if cur.fetchone():
        return False  # this file is another photograph on record
    with db.transaction():
        unit = db.cursor()
        unit.execute("UPDATE media.assets SET path = %s, content_hash = %s WHERE id = %s",
                     (location, content_hash, row[0]))
        unit.execute("UPDATE media_image.photos SET sha256 = NULL WHERE asset_id = %s", (row[0],))
    return True


def record(asset_id: Any, path: Path) -> None:
    """Keep that `path` is a file of this photograph, its hash, and the photograph's id if it has none yet."""
    location = str(path.resolve())
    digest = sha256(path)
    with db.transaction():
        cur = db.cursor()
        cur.execute("""INSERT INTO media_image.copies (path, asset_id, sha256) VALUES (%s, %s, %s)
                       ON CONFLICT (path) DO UPDATE SET asset_id = excluded.asset_id, sha256 = excluded.sha256""",
                    (location, asset_id, digest))
        cur.execute("SELECT path FROM media.assets WHERE id = %s", (asset_id,))
        if cur.fetchone()[0] == location:
            cur.execute("""UPDATE media_image.photos SET sha256 = %s, photo_id = coalesce(photo_id, %s)
                            WHERE asset_id = %s""", (digest, digest[:ID_LENGTH], asset_id))


# Who is called what in a file name ---------------------------------------------------------------


def short_name(name: str) -> str:
    """A person's name as a file name has it: the first word, letters and digits only."""
    name = re.sub(r"\([^)]*\)", " ", name)
    for word in name.split():
        cleaned = re.sub(r"[^A-Za-z0-9-]", "", word).strip("-")
        if cleaned:
            return cleaned[:40]
    return "Someone"


def set_short_name(person: Any, short: str | None) -> str:
    """Give a person the name used for them in file names, or with None go back to their first name."""
    cur = db.cursor()
    cur.execute("SELECT name FROM media.personas WHERE id::text = %s", (str(person),))
    row = cur.fetchone()
    if not row:
        raise SortError(f"there is nobody with the id {person}")
    if short is None or not short.strip():
        cur.execute("DELETE FROM media_image.people WHERE persona_id::text = %s", (str(person),))
        return short_name(row[0])
    short = re.sub(r"\s+", "-", short.strip())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", short) or len(short) > 40:
        raise SortError(f"{short!r} cannot be in a file name: use letters, digits and hyphens")
    cur.execute("""INSERT INTO media_image.people (persona_id, short_name) VALUES (%s, %s)
                   ON CONFLICT (persona_id) DO UPDATE SET short_name = excluded.short_name""", (str(person), short))
    return short


def rename_person(person: Any, name: str) -> None:
    """Change a person's name, as it is shown everywhere."""
    name = " ".join(name.split())
    if not name:
        raise SortError("a person needs a name")
    cur = db.cursor()
    cur.execute("UPDATE media.personas SET name = %s, updated_at = now() WHERE id::text = %s", (name, str(person)))
    if not cur.rowcount:
        raise SortError(f"there is nobody with the id {person}")


# Done --------------------------------------------------------------------------------------------


def mark_done(asset_ids: Iterable[Any], done: bool = True) -> int:
    """Say these photographs have been gone through, or with done=False that they have not."""
    cur = db.cursor()
    cur.execute(f"""UPDATE media_image.photos SET done_at = {'coalesce(done_at, now())' if done else 'NULL'}
                     WHERE asset_id::text = ANY(%s)""", ([str(asset_id) for asset_id in asset_ids],))
    return cur.rowcount


_READY = """NOT EXISTS (SELECT 1 FROM media_image.faces f WHERE f.asset_id = p.asset_id
                         AND f.persona_id IS NULL AND NOT f.ignored AND f.clear)"""
_NAMED = "EXISTS (SELECT 1 FROM media_image.faces f WHERE f.asset_id = p.asset_id AND f.persona_id IS NOT NULL)"
_DATED = "p.taken_at IS NOT NULL AND p.taken_source <> 'file'"


def ready(*, named_only: bool = True) -> list[str]:
    """The photographs not done yet whose every clear face is named or set aside: those with a named face, or all."""
    cur = db.cursor()
    cur.execute(f"""SELECT p.asset_id FROM media_image.photos p
                     WHERE p.done_at IS NULL AND {_READY} {'AND ' + _NAMED if named_only else ''}
                     ORDER BY p.taken_at NULLS LAST""")
    return [str(row[0]) for row in cur.fetchall()]


def state() -> dict[str, int]:
    """How far the collection is: what is sorted, done, ready, and what is left to do and why."""
    cur = db.cursor()
    cur.execute(f"""SELECT count(*),
                           count(*) FILTER (WHERE p.sorted_into IS NOT NULL),
                           count(*) FILTER (WHERE p.done_at IS NOT NULL AND p.sorted_into IS NULL),
                           count(*) FILTER (WHERE p.done_at IS NULL AND {_READY} AND {_NAMED}),
                           count(*) FILTER (WHERE p.done_at IS NULL AND NOT {_READY}),
                           count(*) FILTER (WHERE p.done_at IS NULL AND NOT ({_DATED})),
                           (SELECT count(*) FROM media_image.copies c JOIN media.assets a ON a.id = c.asset_id
                             WHERE c.path <> a.path)
                      FROM media_image.photos p""")
    total, sorted_, done, ready_, faces_left, undated, duplicates = cur.fetchone()
    return {"photos": total, "sorted": sorted_, "unsorted": total - sorted_, "done": done, "ready": ready_,
            "facesLeft": faces_left, "undated": undated, "duplicates": duplicates}


def waiting(kind: str, limit: int = 2000) -> list[dict[str, Any]]:
    """The photographs not sorted yet, of one kind: done, ready, facesLeft or undated, each with the name it would get."""
    where = {
        "done": "p.done_at IS NOT NULL AND p.sorted_into IS NULL",
        "ready": f"p.done_at IS NULL AND {_READY} AND {_NAMED}",
        "facesLeft": f"p.done_at IS NULL AND NOT {_READY}",
        "undated": f"p.done_at IS NULL AND NOT ({_DATED})",
    }.get(kind)
    if where is None:
        raise SortError(f"there is no list of {kind}")
    rows = _facts(where + " ORDER BY p.taken_at NULLS LAST, a.path LIMIT %s", (limit,))
    return [{"id": str(asset_id), "path": path, "name": Path(path).name, "willBe": _name(row) + Path(path).suffix.lower(),
             "dated": at is not None}
            for row in rows for asset_id, path, at, *_ in [row]]


# Naming and moving -------------------------------------------------------------------------------


def _facts(where: str, params: tuple = ()) -> list[tuple]:
    """Each photograph's asset, path, date (a file's own date is no date), people's names for files left to
    right, id and sorted folder."""
    cur = db.cursor()
    cur.execute(
        f"""SELECT a.id, a.path,
                   CASE WHEN p.taken_source = 'file' THEN NULL ELSE p.taken_at END,
                   CASE WHEN p.taken_source = 'file' THEN NULL ELSE p.taken_precision END,
                   coalesce((SELECT array_agg(n.short ORDER BY n.first_x)
                               FROM (SELECT coalesce(min(pp.short_name), min(pe.name)) AS short, min(f.x) AS first_x
                                       FROM media_image.faces f JOIN media.personas pe ON pe.id = f.persona_id
                                       LEFT JOIN media_image.people pp ON pp.persona_id = pe.id
                                      WHERE f.asset_id = a.id GROUP BY pe.id) n), '{{}}'),
                   p.photo_id, p.sorted_into
              FROM media.assets a JOIN media_image.photos p ON p.asset_id = a.id
             WHERE a.medium = 'image' AND {where}""", params)
    return cur.fetchall()


def _name(row: tuple) -> str:
    _, path, at, precision, shorts, photo_id, _ = row
    return fill(SORT_PATTERN, at=at, precision=precision, people=[], path=Path(path), camera=None,
                first=[short_name(short) for short in shorts], photo_id=photo_id or "")


@dataclass(frozen=True)
class Step:
    asset_id: Any
    source: Path
    target: Path
    #: `sort` into the sorted folder, `rename` a sorted photograph where it is, `aside` a second file of it.
    mode: str


def plan(into: Path, photos: Iterable[Any] | None = None) -> list[Step]:
    """Where each done photograph not yet sorted would go, and the other files of it. Nothing is changed.

    With `photos`, only those (marked done or not: they are marked done when sorted).
    """
    root = into.expanduser().resolve()
    if photos is None:
        rows = _facts("p.done_at IS NOT NULL AND p.sorted_into IS NULL ORDER BY p.taken_at NULLS LAST, a.path")
    else:
        rows = _facts("p.sorted_into IS NULL AND a.id::text = ANY(%s) ORDER BY p.taken_at NULLS LAST, a.path",
                      ([str(photo) for photo in photos],))
    duplicates = root.parent / DUPLICATES
    if duplicates == root or root in duplicates.parents:
        raise SortError(f"the sorted folder cannot hold {DUPLICATES}")
    taken: set[Path] = set()
    steps = []
    cur = db.cursor()
    for row in rows:
        asset_id, path, *_, photo_id, _ = row
        if not photo_id:
            raise SortError(f"{Path(path).name} has no id yet: run `media photos add` on its folder again")
        source = Path(path)
        target = _free(root / (_name(row) + source.suffix.lower()), taken, source)
        taken.add(target)
        steps.append(Step(asset_id, source, target, "sort"))
        cur.execute("SELECT path FROM media_image.copies WHERE asset_id = %s AND path <> %s ORDER BY path",
                    (asset_id, path))
        for (other,) in cur.fetchall():
            other_path = Path(other)
            if other_path.exists() and root not in other_path.parents and duplicates not in other_path.parents:
                aside = _free(duplicates / target.relative_to(root), taken, other_path)
                taken.add(aside)
                steps.append(Step(asset_id, other_path, aside, "aside"))
    return steps


def stale(photos: Iterable[Any] | None = None) -> list[Step]:
    """The sorted photographs whose name no longer says their date or people, renamed where they belong."""
    if photos is None:
        rows = _facts("p.sorted_into IS NOT NULL")
    else:
        rows = _facts("p.sorted_into IS NOT NULL AND a.id::text = ANY(%s)", ([str(photo) for photo in photos],))
    taken: set[Path] = set()
    steps = []
    for row in rows:
        asset_id, path, *_, sorted_into = row
        source = Path(path)
        target = Path(sorted_into) / (_name(row) + source.suffix.lower())
        if target == source:
            continue
        target = _free(target, taken, source)
        if target != source:
            taken.add(target)
            steps.append(Step(asset_id, source, target, "rename"))
    return steps


def _free(target: Path, taken: set[Path], source: Path) -> Path:
    candidate, number = target, 1
    while candidate in taken or (candidate.exists() and candidate != source):
        number += 1
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
    return candidate


@dataclass(frozen=True)
class Sorted:
    batch: Any
    sorted: int
    renamed: int
    aside: int
    failed: list[tuple[str, str]]


def apply(steps: list[Step], into: Path | None = None) -> Sorted:
    """Move every photograph as planned, as one batch that `organize.undo` puts back.

    A photograph sorted is marked done. A file is never written over, and a
    second file of a photograph is moved aside only once the photograph itself
    has been sorted.
    """
    root = str(into.expanduser().resolve()) if into else None
    batch = uuid.uuid4()
    counts = {"sort": 0, "rename": 0, "aside": 0}
    failed: list[tuple[str, str]] = []
    sorted_ok: set[Any] = set()
    for step in steps:
        if step.mode == "aside" and step.asset_id not in sorted_ok:
            continue
        try:
            if step.target.exists():
                raise SortError("something is already there")
            if not step.source.exists():
                raise SortError("it is not there any more")
            step.target.parent.mkdir(parents=True, exist_ok=True)
            _move(step.source, step.target)
        except (OSError, SortError) as error:
            failed.append((str(step.source), str(error)))
            continue
        with db.transaction():
            cur = db.cursor()
            cur.execute("INSERT INTO media_image.moves (batch, asset_id, mode, from_path, to_path, done_at) "
                        "VALUES (%s, %s, %s, %s, %s, clock_timestamp())", (batch, step.asset_id, step.mode, str(step.source), str(step.target)))
            moved(cur, step.source, step.target)
            if step.mode != "aside":
                cur.execute("UPDATE media.assets SET path = %s WHERE id = %s", (str(step.target), step.asset_id))
            if step.mode == "sort":
                cur.execute("""UPDATE media_image.photos SET sorted_into = %s, done_at = coalesce(done_at, now())
                                WHERE asset_id = %s""", (root or str(step.target.parent.parent), step.asset_id))
        counts[step.mode] += 1
        if step.mode == "sort":
            sorted_ok.add(step.asset_id)
    for step in steps:
        if step.mode == "sort":
            _tidy(step.source.parent)
    return Sorted(batch, counts["sort"], counts["rename"], counts["aside"], failed)


def _move(source: Path, target: Path) -> None:
    try:
        os.rename(source, target)
    except OSError as error:
        if error.errno != 18:  # another disk: copy, then remove
            raise
        shutil.move(source, target)


def moved(cur: Any, source: Path, target: Path) -> None:
    """Keep that the file at `source` is now at `target`."""
    cur.execute("UPDATE media_image.copies SET path = %s WHERE path = %s", (str(target), str(source)))


def _tidy(folder: Path) -> None:
    """Remove a folder a sort left empty, but nothing above it."""
    try:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    except OSError:
        pass


# Keeping what people said, apart from the database ----------------------------------------------


def export(path: Path) -> int:
    """Write everything a person said about the collection to one file, each photograph by its hash.

    One line for the people, then one line for each photograph a person said
    something of: its date, if a person gave it; whether it is done; and each
    face named or set aside, with its box. The faces' numbers and groups are
    not kept: looking at the photographs again makes them. Returns how many
    photographs were written.
    """
    cur = db.cursor()
    cur.execute("""SELECT pe.name, pp.short_name FROM media.personas pe
                     LEFT JOIN media_image.people pp ON pp.persona_id = pe.id
                    WHERE pe.kind = 'person' AND (pp.short_name IS NOT NULL OR EXISTS
                          (SELECT 1 FROM media_image.faces f WHERE f.persona_id = pe.id)) ORDER BY pe.name""")
    people = [{"name": name, **({"short": short} if short else {})} for name, short in cur.fetchall()]
    cur.execute(
        """SELECT p.sha256, p.photo_id, a.path, p.done_at IS NOT NULL, p.taken_at, p.taken_precision, p.taken_source,
                  coalesce((SELECT array_agg(c.path ORDER BY c.path) FROM media_image.copies c WHERE c.asset_id = a.id), '{}'),
                  coalesce((SELECT json_agg(json_build_object('box', json_build_array(round(f.x::numeric, 4), round(f.y::numeric, 4),
                                                                                      round(f.w::numeric, 4), round(f.h::numeric, 4)),
                                                             'who', pe.name, 'ignored', f.ignored, 'drawn', f.model = 'person')
                                            ORDER BY f.x)
                              FROM media_image.faces f LEFT JOIN media.personas pe ON pe.id = f.persona_id
                             WHERE f.asset_id = a.id AND (f.persona_id IS NOT NULL OR f.ignored)), '[]')
             FROM media_image.photos p JOIN media.assets a ON a.id = p.asset_id
            WHERE p.sha256 IS NOT NULL AND (p.done_at IS NOT NULL OR p.taken_source = 'person' OR EXISTS
                  (SELECT 1 FROM media_image.faces f WHERE f.asset_id = a.id AND (f.persona_id IS NOT NULL OR f.ignored)))
            ORDER BY p.sha256""")
    lines = [json.dumps({"people": people}, ensure_ascii=False)]
    for digest, photo_id, main, done, at, precision, source, copies, faces in cur.fetchall():
        faces = json.loads(faces) if isinstance(faces, str) else faces
        entry: dict[str, Any] = {"sha256": digest, "id": photo_id, "seen_as": sorted(set(copies) | {main})}
        if source == "person":
            entry["date"] = {"at": at.isoformat(), "precision": precision}
        if done:
            entry["done"] = True
        entry["faces"] = [{k: v for k, v in face.items() if v not in (None, False)} for face in faces]
        lines.append(json.dumps(entry, ensure_ascii=False))
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_text("\n".join(lines) + "\n")
    temporary.replace(path)
    return len(lines) - 1


@dataclass(frozen=True)
class Imported:
    photos: int
    unknown: int
    named: int
    drawn: int


def import_(path: Path) -> Imported:
    """Put back what an export says, onto the photographs on record with the same hash.

    A face is given its name where a face found now covers the same place;
    where none does, it is drawn as a person would draw it.
    """
    from datetime import datetime

    from ..faces import store
    from .dates import When, set_by_person

    lines = Path(path).expanduser().read_text().splitlines()
    head = json.loads(lines[0]) if lines else {}
    cur = db.cursor()
    for person in head.get("people", []):
        persona = store._person(person["name"], True)
        if person.get("short"):
            set_short_name(persona, person["short"])
    photos = unknown = named = drawn = 0
    for line in lines[1:]:
        entry = json.loads(line)
        cur.execute("""SELECT asset_id FROM media_image.photos WHERE sha256 = %s
                       UNION SELECT asset_id FROM media_image.copies WHERE sha256 = %s LIMIT 1""",
                    (entry["sha256"], entry["sha256"]))
        row = cur.fetchone()
        if not row:
            unknown += 1
            continue
        asset_id = row[0]
        photos += 1
        if entry.get("id"):
            cur.execute("UPDATE media_image.photos SET photo_id = %s WHERE asset_id = %s AND photo_id IS DISTINCT FROM %s "
                        "AND NOT EXISTS (SELECT 1 FROM media_image.photos WHERE photo_id = %s)",
                        (entry["id"], asset_id, entry["id"], entry["id"]))
        if entry.get("date"):
            set_by_person([asset_id], When(datetime.fromisoformat(entry["date"]["at"]), entry["date"]["precision"], "person"))
        if entry.get("done"):
            mark_done([asset_id])
        for face in entry.get("faces", []):
            x, y, w, h = face["box"]
            cur.execute("SELECT id, x, y, w, h FROM media_image.faces WHERE asset_id = %s", (asset_id,))
            best, overlap = None, 0.5
            for face_id, *box in cur.fetchall():
                if (score := _iou((x, y, w, h), box)) >= overlap:
                    best, overlap = face_id, score
            if best is None and face.get("who"):
                store.draw(asset_id, x, y, w, h, face["who"], new=True)
                drawn += 1
            elif best is not None and face.get("who"):
                named += store.name_faces([best], face["who"], new=True)
            elif best is not None and face.get("ignored"):
                store.ignore([best])
    if named or drawn:
        store.suggest()
    return Imported(photos, unknown, named, drawn)


def _iou(a: tuple, b: Iterable[float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    h = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    both = w * h
    return both / (aw * ah + bw * bh - both) if both else 0.0
