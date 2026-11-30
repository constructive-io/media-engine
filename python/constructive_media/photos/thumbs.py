"""Small copies of photographs, and faces cut out of them, made once and kept in the work folder.

A collection of tens of thousands of photographs, each several megabytes,
cannot be scrolled through as it is. The page is shown these instead. They are
named by the photograph's file and its size and date, so a changed file gets
new ones, and the folder can be deleted at any time.
"""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

from ..faces import upright

SIZES = (256, 1600)
FACE = 160


def _key(path: Path, *extra: object) -> str:
    stat = path.stat()
    return hashlib.sha1(f"{path}|{stat.st_size}|{stat.st_mtime_ns}|{extra}".encode()).hexdigest()[:20]


def thumb(path: Path, size: int, folder: Path) -> Path:
    """A JPEG of the photograph, the right way up, no more than `size` pixels on its long side."""
    size = min(SIZES, key=lambda known: abs(known - size))
    target = folder / "thumbs" / str(size) / f"{_key(path, size)}.jpg"
    if not target.exists():
        image = upright(path, size)
        image.thumbnail((size, size))
        _write(image, target)
    return target


def face(path: Path, box: tuple[float, float, float, float], folder: Path, size: int = FACE) -> Path:
    """The face in `box` (shares of the upright photograph), with some room around it, as a square."""
    target = folder / "faces" / f"{_key(path, box, size)}.jpg"
    if not target.exists():
        # Cut from the large copy, which the page shows anyway: far quicker than the photograph.
        from PIL import Image

        with Image.open(thumb(path, SIZES[-1], folder)) as copy:
            image = copy.convert("RGB")
        width, height = image.size
        x, y, w, h = box
        side = max(w * width, h * height) * 1.5
        cx, cy = (x + w / 2) * width, (y + h / 2) * height
        square = image.crop((round(cx - side / 2), round(cy - side / 2), round(cx + side / 2), round(cy + side / 2)))
        _write(square.resize((size, size)), target)
    return target


def _write(image, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f".{target.name}.{os.getpid()}-{threading.get_ident()}.part")
    image.save(part, "JPEG", quality=82)
    part.replace(target)
