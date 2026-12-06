"""Faces named in photographs, as notes (docs/MEDIA-NOTES.md, "How existing recognition maps to notes").

When a face is named (`media faces name`, the photos page), set right (someone it is not) or drawn by hand, the
photograph's notes get a `person` note: who, by the person naming, with the face's box and id, so the naming goes
wherever the photograph goes and every other command reads one name for one person (`persona:SLUG`). Naming a face
again replaces what was said of it before; un-naming it withdraws it.

Photographs come in libraries of many thousands, so their notes go in the engine's store by default, by the
photograph's hash, and never into the library's folders; `CONSTRUCTIVE_MEDIA_PHOTO_NOTES=beside` (or `--beside`)
writes them beside each photograph instead.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .. import db
from ..settings import Settings

#: Where a photograph's notes go: the engine's store (by its hash), or beside it.
PLACES = ("store", "beside")


def place(settings: Settings | None = None, beside: bool | None = None) -> str:
    if beside is not None:
        return "beside" if beside else "store"
    said = (settings or Settings.from_env()).photo_notes
    return said if said in PLACES else "store"


def notes_file(photo: Path, hash_: str, where: str, settings: Settings | None = None) -> tuple[Path, Any]:
    """Where a photograph's notes go, and how to start the file."""
    from ..notes import paths, store

    if where == "beside" and paths.writable(photo.parent):
        return store.notes_file_for(photo, settings=settings, hash_=hash_)

    def create() -> dict[str, Any]:
        subject: dict[str, Any] = {"kind": "photo", "name": photo.name, "hash": hash_, "first_seen": store.now()}
        return store.new_file(subject)

    return paths.in_store(hash_, settings), create


def write_faces(face_ids: Iterable[Any], *, beside: bool | None = None, settings: Settings | None = None) -> int:
    """The photographs of these faces given notes saying who each face is (or is not), as the database says now.
    How many notes were written."""
    from ..notes import paths, recognition, store
    from ..notes.view import view

    ids = [str(face_id) for face_id in face_ids]
    if not ids:
        return 0
    cur = db.cursor()
    cur.execute("""SELECT f.*, a.path, a.content_hash FROM media_image.faces f
                     JOIN media.assets a ON a.id = f.asset_id WHERE f.id = ANY(%s::uuid[])""", (ids,))
    names = [column[0] for column in cur.description]
    faces = [dict(zip(names, row)) for row in cur.fetchall()]
    if not faces:
        return 0
    slugs, people = recognition.personas(cur)
    by = store.person(settings)
    where = place(settings, beside)
    written = 0
    by_photo: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for face in faces:
        by_photo.setdefault((face["path"], face["content_hash"]), []).append(face)
    for (path, content_hash), mine in by_photo.items():
        hash_ = content_hash if ":" in content_hash else f"qh1:{content_hash}"
        target, create = notes_file(Path(path), hash_, where, settings)
        # What was said of its faces before, wherever it was written: beside it and in the store.
        held = [note for place_ in dict.fromkeys((paths.beside(Path(path)), paths.in_store(hash_, settings)))
                if place_.exists() for note in store.read(place_).notes]
        standing = view(list(held), kinds=["person"]).standing
        new: list[dict[str, Any]] = []
        for face in mine:
            said = [one for one in recognition.face_notes(face, slugs=slugs, person=by) if one["by"] == by]
            key = f"face:{face['id']}"
            before = [one.note for one in standing if one.note.by_person and (one.note.where or {}).get("face") == key]
            named = [one for one in said if one.get("sign") != -1]
            if not named and any(one.sign != -1 for one in before):
                new.append(store.note(by, "withdraw", withdraws=[one.id for one in before if one.sign != -1]))
            for one in said:
                same = [n for n in before if list(n.who) == one["who"] and (n.sign == -1) == (one.get("sign") == -1)]
                if same:
                    continue
                replaced = [n.id for n in before if (n.sign == -1) == (one.get("sign") == -1)]
                if replaced:
                    one["replaces"] = replaced
                one["at"] = store.now()
                new.append(one)
        if new:
            target.parent.mkdir(parents=True, exist_ok=True)
            written += len(store.append(target, new, create=create))
            _people(target, {who: name for who, name in people.items()
                             if any(who in one.get("who", []) for one in new)})
    return written


def _people(target: Path, people: dict[str, str]) -> None:
    """The names of the people a photograph's notes mention, for a reader with no database."""
    from ..notes import store

    if not people:
        return
    with store.locked(target):
        data = store.load(target)
        known = data.get("people") or {}
        if all(known.get(who) == name for who, name in people.items()):
            return
        data["people"] = {**known, **people}
        store.write(target, data)


def noted(face_ids: Iterable[Any], *, beside: bool | None = None, settings: Settings | None = None) -> str | None:
    """`write_faces`, saying in a line why not when the notes could not be written: naming a face never fails for
    them."""
    try:
        write_faces(face_ids, beside=beside, settings=settings)
    except Exception as error:  # noqa: BLE001
        return f"the photographs' notes were not written: {str(error).splitlines()[0][:200]}"
    return None
