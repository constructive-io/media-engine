"""Media notes: a file beside a picture, a recording or a video that says what it is, what it was made from, and
what people and models have said about it (`media-notes/1`, docs/MEDIA-NOTES.md).

    from constructive_media import notes

    found = notes.gather("talk.mp4")             # beside it, in the store, and in every take it is part of
    now = found.view(kinds=["speaker"])          # what is true now: people over models, newer over older
    notes.add("short-01.mp4", notes.note("person:ada", "verdict", value={"value": "keep", "stars": 4}))
                                                 # written safely, and carried back to what the short was cut from

The standard library alone: nothing here needs a package, the database or a model.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from .clocks import clock, span, stretch
from .flow import Flowed, flow_back
from .model import CORE_KINDS, SPEC, Note, Notes, NotesError, check_note, parse, warnings
from .paths import SUFFIX, beside, conflicted_original, in_store, is_notes_file, set_hash
from .store import (Added, Gathered, LockedError, add, append, append_new, gather, identify, load, locked, merge,
                    note, read, subject_for, write)
from .ulid import new as new_id
from .view import View, view


def schema_path() -> Path:
    """The JSON Schema of the file, shipped with the engine."""
    return Path(str(resources.files(__package__) / "media-notes.schema.json"))


__all__ = [
    "CORE_KINDS", "SPEC", "SUFFIX", "Added", "Flowed", "Gathered", "LockedError", "Note", "Notes", "NotesError",
    "View", "add", "append", "append_new", "beside", "check_note", "clock", "conflicted_original", "flow_back", "gather",
    "identify", "in_store", "is_notes_file", "load", "locked", "merge", "new_id", "note", "parse", "read",
    "schema_path", "set_hash", "span", "stretch", "subject_for", "view", "warnings", "write",
]
