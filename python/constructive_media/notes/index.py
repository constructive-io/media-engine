"""Notes files mirrored into the engine's database (`media.notes`), for questions across many files at once.

The files are the record; the table is an index of them that can be dropped and built again from the files. A
note is one row by its id; reading a file again brings each row up to date and says where the file was last seen.
A file whose subject has no hash yet is left out until it has one.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .. import db
from .model import Notes, NotesError
from .store import read

UPSERT = """
INSERT INTO media.notes (id, subject_hash, kind, said_by, said_for, at, start_s, end_s, place, who, value, sign,
                         sure, why, via, via_note, replaces, withdraws, note, path)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::text[], %s::jsonb, %s, %s, %s, %s::jsonb, %s, %s::text[],
        %s::text[], %s::jsonb, %s)
ON CONFLICT (id) DO UPDATE SET subject_hash = EXCLUDED.subject_hash, kind = EXCLUDED.kind,
  said_by = EXCLUDED.said_by, said_for = EXCLUDED.said_for, at = EXCLUDED.at, start_s = EXCLUDED.start_s,
  end_s = EXCLUDED.end_s, place = EXCLUDED.place, who = EXCLUDED.who, value = EXCLUDED.value, sign = EXCLUDED.sign,
  sure = EXCLUDED.sure, why = EXCLUDED.why, via = EXCLUDED.via, via_note = EXCLUDED.via_note,
  replaces = EXCLUDED.replaces, withdraws = EXCLUDED.withdraws, note = EXCLUDED.note, path = EXCLUDED.path
"""


@dataclass
class Indexed:
    files: int = 0
    notes: int = 0
    skipped: list[str] = field(default_factory=list)


def ready() -> str | None:
    """None when the database can be reached and has `media.notes`; else why not, in a few words."""
    try:
        cur = db.cursor()
        cur.execute("SELECT to_regclass('media.notes') IS NOT NULL")
        if not cur.fetchone()[0]:
            return "the database has no media.notes table (deploy media-core)"
    except Exception as error:  # noqa: BLE001 - no database is a reason to skip, said in a line
        return f"the database could not be reached ({type(error).__name__})"
    return None


def mirror(notes: Notes, path: Path) -> int:
    """One notes file's notes into the table. How many rows were written."""
    hash_ = notes.hash
    if not hash_:
        return 0
    cur = db.cursor()
    for note in notes.notes:
        when = note.when
        cur.execute(UPSERT, (
            note.id, hash_, note.kind, note.by, note.for_, note.at,
            None if when is None else when[0], None if when is None else when[1],
            None if note.where is None else db.jsonb(note.where), list(note.who), db.jsonb(note.value),
            note.sign, note.sure, note.why, None if note.via is None else db.jsonb(note.via),
            (note.via or {}).get("note"), list(note.replaces), list(note.withdraws), db.jsonb(note.to_json()),
            str(path),
        ))
    return len(notes.notes)


def index(files: Iterable[Path]) -> Indexed:
    told = Indexed()
    for path in files:
        try:
            notes = read(path)
        except NotesError as error:
            told.skipped.append(f"{path}: {error.problems[0]}" + (" (and more)" if len(error.problems) > 1 else ""))
            continue
        if not notes.hash:
            told.skipped.append(f"{path}: no hash yet")
            continue
        with db.transaction():
            told.notes += mirror(notes, path)
        told.files += 1
    return told
