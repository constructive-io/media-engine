"""Take away what a finished render kept to be worked on.

`media say` keeps, beside what it writes, every line as it was said
(`NAME.lines`) and, with `--stems`, each track on its own (`NAME.stems`). They
are what `--only` and `--keep` render again from, and what a person listens
through. They are also most of what a render weighs, and once it is done they
are never read again.

    found = purge.find(["out"])            # every render under a folder
    purge.clear(found)                     # take away what the finished ones kept

A render is known by its manifest, `NAME.manifest.json`, which stays: it is
small, and it is the record of how each line was judged and where everything
fell, which `media film` reads. The file that was rendered stays. Nothing is
taken from a render whose output is gone, since what it kept is then all
there is of it, nor from one with a line still waiting to be listened to,
unless told to.

After this, saying the script again says every line again.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

MANIFEST = ".manifest.json"
#: What a render keeps beside its output, by the ending of the folder.
KEPT = (".lines", ".stems")

DONE, NO_OUTPUT, NEEDS_REVIEW, NOTHING = "done", "no output", "needs review", "nothing kept"


@dataclass(frozen=True)
class Render:
    """One render, and what it kept."""

    manifest: Path
    #: The file it wrote, where it would be beside the manifest.
    output: Path
    #: The folders it kept, that are there.
    kept: tuple[Path, ...]
    #: How much they weigh, in bytes.
    size: int
    #: Lines no take of which passed, still to be listened to.
    needs_review: int
    #: `done`, or why nothing is taken from it.
    state: str


def _size(folder: Path) -> int:
    return sum(one.stat().st_size for one in folder.rglob("*") if one.is_file() and not one.is_symlink())


def read(manifest: str | Path) -> Render | None:
    """The render a manifest is of, or None when the file is not a render's manifest."""
    manifest = Path(manifest)
    if not manifest.name.endswith(MANIFEST) or not manifest.is_file():
        return None
    try:
        told = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(told, dict) or not isinstance(told.get("output"), str) or not isinstance(told.get("lines"), list):
        return None
    base = manifest.name[: -len(MANIFEST)]
    # Where the manifest is now, and not where it says it was: a folder of renders can have been moved.
    output = manifest.with_name(Path(told["output"]).name)
    kept = tuple(folder for folder in (manifest.with_name(base + ending) for ending in KEPT)
                 if folder.is_dir() and not folder.is_symlink())
    waiting = told.get("needs_review")
    waiting = waiting if isinstance(waiting, int) else 0
    state = NOTHING if not kept else NO_OUTPUT if not output.is_file() else NEEDS_REVIEW if waiting else DONE
    return Render(manifest, output, kept, sum(_size(folder) for folder in kept), waiting, state)


def find(paths: list[str | Path]) -> list[Render]:
    """Every render at these places: a rendered file, its manifest, or a folder looked through to the bottom."""
    found: dict[Path, Render] = {}
    for given in paths:
        path = Path(given)
        if path.is_dir():
            among = sorted(path.rglob("*" + MANIFEST))
        elif path.name.endswith(MANIFEST):
            among = [path]
        else:
            among = [Path(f"{path.with_suffix('')}{MANIFEST}")]
        for manifest in among:
            # What a render kept is not looked into for renders of its own.
            if any(part.endswith(KEPT) for part in manifest.parent.parts):
                continue
            render = read(manifest)
            if render is not None:
                found.setdefault(manifest.resolve(), render)
    return list(found.values())


def clear(renders: list[Render], *, unreviewed: bool = False) -> list[Render]:
    """Take away what the finished renders kept. Returns the ones it was taken from.

    With `unreviewed`, also from a render with a line still to be listened
    to. Never from one whose output is gone.
    """
    cleared = []
    for render in renders:
        if render.state != DONE and not (unreviewed and render.state == NEEDS_REVIEW):
            continue
        for folder in render.kept:
            shutil.rmtree(folder)
        cleared.append(render)
    return cleared
