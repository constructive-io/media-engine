"""Where a notes file is (§3 of docs/MEDIA-NOTES.md), and which file a media file is known by.

- Beside the file: `talk.mp4` → `talk.mp4.media-notes.json`, the whole name, extension and all.
- A group (a take, an album) is `NAME.KIND.media-notes.json` (`panel-01.take.media-notes.json`) in the folder
  that holds most of its members.
- Where a folder cannot be written to, the engine's own store, by hash:
  `<home>/notes/9f/qh1-9f2c….media-notes.json` (the hash with its colon as a dash, so every file system takes it).
- A sync service's conflicted copy (`talk.mp4.media-notes (Ada's conflicted copy 2026-01-02).json`, or the
  parenthesis before `.media-notes.json`) belongs to the file named without the parenthesis.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterator
from pathlib import Path

from ..settings import Settings

SUFFIX = ".media-notes.json"
#: The kinds a group file is named with.
GROUP_KINDS = ("take", "album")
CONFLICT = re.compile(r" \([^()]*conflicted copy[^()]*\)", re.IGNORECASE)

VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".mts", ".m2ts", ".mxf", ".mpg", ".mpeg", ".3gp"}
AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aif", ".aiff", ".caf", ".wma"}
PHOTO = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".webp", ".gif", ".bmp", ".dng", ".cr2",
         ".cr3", ".arw", ".nef", ".raf", ".orf", ".rw2"}


def beside(media: str | Path) -> Path:
    """The notes file beside a media file."""
    media = Path(media)
    return media.with_name(media.name + SUFFIX)


def media_for(notes_file: str | Path) -> Path:
    """The media file a notes file beside it is about (it may not be there)."""
    notes_file = Path(notes_file)
    return notes_file.with_name(notes_file.name[: -len(SUFFIX)])


def is_notes_file(path: str | Path) -> bool:
    return Path(path).name.endswith(SUFFIX) and conflicted_original(path) is None


def conflicted_original(path: str | Path) -> Path | None:
    """The notes file a conflicted copy is a copy of, or None when `path` is not one."""
    path = Path(path)
    if "conflicted copy" not in path.name.lower():
        return None
    plain = CONFLICT.sub("", path.name)
    if plain == path.name or not plain.endswith(SUFFIX):
        return None
    return path.with_name(plain)


def group_file(name: str, kind: str, folder: str | Path) -> Path:
    return Path(folder) / f"{name}.{kind}{SUFFIX}"


def group_folder(members: list[str | Path]) -> Path:
    """The folder holding most of a group's members (the first such, on a tie)."""
    counts: dict[Path, int] = {}
    for member in members:
        parent = Path(member).parent
        counts[parent] = counts.get(parent, 0) + 1
    return max(counts, key=lambda folder: counts[folder]) if counts else Path(".")


def set_hash(hashes: list[str]) -> str:
    """A group's hash: sha256 of its members' hashes, sorted, one to a line."""
    return "set:" + hashlib.sha256("\n".join(sorted(hashes)).encode()).hexdigest()


def store_root(settings: Settings | None = None) -> Path:
    settings = settings or Settings.from_env()
    return settings.home / "notes"


def in_store(hash_: str, settings: Settings | None = None) -> Path:
    """Where the engine's store keeps the notes of the file with this hash."""
    scheme, _, digest = hash_.partition(":")
    return store_root(settings) / digest[:2] / f"{scheme}-{digest}{SUFFIX}"


def kind_of(path: str | Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in VIDEO:
        return "video"
    if suffix in AUDIO:
        return "audio"
    if suffix in PHOTO:
        return "photo"
    return "other"


def writable(folder: str | Path) -> bool:
    folder = Path(folder)
    return folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)


def walk(folder: str | Path, *, conflicted: bool = False) -> Iterator[Path]:
    """Every notes file under a folder (conflicted copies only when asked), in name order; hidden folders skipped."""
    folder = Path(folder)
    for root, folders, files in os.walk(folder):
        folders[:] = sorted(one for one in folders if not one.startswith("."))
        for name in sorted(files):
            if not name.endswith(".json") or name.startswith("."):
                continue
            path = Path(root) / name
            if conflicted:
                if conflicted_original(path) is not None:
                    yield path
            elif is_notes_file(path):
                yield path
