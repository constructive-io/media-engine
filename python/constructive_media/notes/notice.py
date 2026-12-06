"""`media notice FOLDER|FILE`: what the engine's database already knows of each file, said in its notes.

The engine's commands keep what they found in tables of their own: who said each line and the voices heard
(`media transcript`, `media diarize`, `media name`), things seen in frames (`media detect`), flags (`media flag`,
`media fillers`, the checks), shots kept or preferred, faces named in photographs. Noticing a file turns its rows
into notes (`recognition.export`) and adds them to its notes file, so they travel with it and every command reads
them the same way: `speaker`, `object`, `filler`, `quality`, `avoid`, `cut`, `moment`, `person`, `date`.

No model is run: only what the database holds is said. A file is found in the database by its path, then by where
`media heard` saw it (`media_video.sightings`), then by its hash when it is on this disk; a file kept only in the
cloud is never read. Noticing again says nothing twice (`store.append_new`), so a run that stopped is run again.
Recordings' notes go beside them (the engine's store when a folder cannot be written to); photographs' go in the
store unless `beside` (`faces.noted`).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..settings import Settings
from . import paths, store

MEDIA = paths.VIDEO | paths.AUDIO | paths.PHOTO


@dataclass
class Noticed:
    files: int = 0
    known: int = 0
    added: int = 0
    unknown: list[str] = field(default_factory=list)
    written: list[tuple[Path, int]] = field(default_factory=list)


def media_files(target: str | Path) -> Iterator[Path]:
    """The pictures, recordings and videos at `target`: the file, or those under the folder (hidden ones skipped),
    in name order."""
    target = Path(target).expanduser()
    if target.is_file():
        yield target
        return
    for root, folders, files in os.walk(target):
        folders[:] = sorted(one for one in folders if not one.startswith("."))
        for name in sorted(files):
            if name.startswith(".") or name.endswith(".json"):
                continue
            if Path(name).suffix.lower() in MEDIA:
                yield Path(root) / name


def asset_of(cur: Any, media: Path) -> tuple[Any, str] | None:
    """A file's asset in the database, and its hash: by path, then where it was seen by fingerprint, then by its
    own hash when it can be read without a download."""
    where = str(media.resolve()) if media.exists() else str(media)
    for path in dict.fromkeys((where, str(media))):
        cur.execute("SELECT id, content_hash FROM media.assets WHERE path = %s OR proxy_path = %s "
                    "ORDER BY ingested_at DESC LIMIT 1", (path, path))
        row = cur.fetchone()
        if row:
            return row[0], row[1]
    fingerprint = None
    cur.execute("SELECT to_regclass('media_video.sightings') IS NOT NULL")
    if cur.fetchone()[0]:
        cur.execute("SELECT fingerprint FROM media_video.sightings WHERE path = %s", (where,))
        row = cur.fetchone()
        fingerprint = row[0] if row else None
    if fingerprint is None:
        found = store.identify(media)
        fingerprint = found.split(":", 1)[1] if found else None
    if fingerprint is None:
        return None
    cur.execute("SELECT id, content_hash FROM media.assets WHERE content_hash = %s ORDER BY ingested_at DESC LIMIT 1",
                (fingerprint,))
    row = cur.fetchone()
    return (row[0], row[1]) if row else None


def notice(target: str | Path, *, beside: bool | None = None, settings: Settings | None = None,
           say: Callable[[str], None] | None = None, dry: bool = False) -> Noticed:
    """Every media file at `target` given the notes the database holds of it. `beside` puts photographs' notes
    beside them (by default, the engine's store); with `dry`, nothing is written."""
    from .. import db
    from ..faces.noted import notes_file, place
    from . import recognition

    settings = settings or Settings.from_env()
    by = store.person(settings)
    told = Noticed()
    cur = db.cursor()
    for media in media_files(target):
        told.files += 1
        found = asset_of(cur, media)
        if found is None:
            told.unknown.append(str(media))
            continue
        told.known += 1
        asset_id, content_hash = found
        hash_ = content_hash if ":" in content_hash else f"qh1:{content_hash}"
        exported = recognition.export(asset_id, person=by)
        if not exported["notes"]:
            continue
        if dry:
            told.written.append((media, len(exported["notes"])))
            if say:
                say(f"{media.name}: {len(exported['notes'])} notes to say")
            continue
        if paths.kind_of(media) == "photo":
            where, create = notes_file(media, hash_, place(settings, beside), settings)
        else:
            try:
                where, create = store.notes_file_for(media, settings=settings, hash_=hash_)
            except Exception:  # noqa: BLE001 - its folder cannot be written to and nothing says its hash
                where, create = notes_file(media, hash_, "store", settings)
        where.parent.mkdir(parents=True, exist_ok=True)
        try:
            added = store.append_new(where, exported["notes"], create=create)
        except store.NotesError as error:          # past the size a notes file may hold, say
            told.unknown.append(f"{media}: {str(error).splitlines()[-1].strip()[:200]}")
            continue
        if exported.get("people"):
            _people(where, exported["people"])
        told.added += len(added)
        told.written.append((where, len(added)))
        if say:
            say(f"{media.name}: {len(added)} new of {len(exported['notes'])} notes" +
                (f" ({where.name} in the engine's store)" if where.parent.parent == paths.store_root(settings) else ""))
    return told


def _people(where: Path, people: dict[str, str]) -> None:
    from ..faces.noted import _people as named

    named(where, people)
