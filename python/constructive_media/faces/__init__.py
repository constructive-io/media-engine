"""Faces: who is in a photograph.

A photograph is looked at once by a `Finder`. It answers with every face it
sees, where each is, and a row of numbers for each that sits close to the
numbers of the same person's other faces and apart from everyone else's.
What happens to those numbers is the same as for voices (`speakers`):

- `store`    every face of every photograph, with its numbers, on record.
- `groups`   faces nobody has named are put in groups that look like one person.
- `names`    someone says whose a face, or a whole group, is. Every face a
             person has named is kept as an example of them, so a face is
             compared with all of someone's faces and not with an average:
             a grandmother at five and at eighty share little but her name.
- `suggest`  each unnamed face is offered the person whose named faces it is
             closest to, as a suggestion that a person confirms or turns down.

Nothing here knows anyone until they are named.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import adapters
from ..settings import Settings


class FaceError(LookupError):
    """A photograph, face or person that was asked for is not there, or not ready."""


@dataclass(frozen=True)
class Face:
    """One face in one photograph, the photograph turned the right way up.

    The box is its top-left corner, width and height, each a share of the
    photograph from 0 to 1. `landmarks` are five points, as shares too: the
    eye on the left of the picture, the other eye, the tip of the nose and the
    corners of the mouth, left then right.
    """

    x: float
    y: float
    w: float
    h: float
    score: float
    landmarks: tuple[float, ...] = ()
    #: At unit length, in the numbers of the finder's `model`.
    embedding: Any = field(default=None, compare=False, repr=False)

    @property
    def area(self) -> float:
        return self.w * self.h


@runtime_checkable
class Finder(Protocol):
    """Something that finds faces in photographs and puts each into numbers."""

    name: str
    #: Recorded beside every face. Numbers from two models cannot be compared.
    model: str

    def find(self, images: Sequence[Path], confidence: float = 0.6) -> list[list[Face]]:
        """The faces in each image, in the order the images were given.

        Each face has its `embedding`: a numpy vector at unit length. An image
        that cannot be read raises `FaceError`.
        """
        ...


def finder(name: str | None = None, *, settings: Settings | None = None) -> Finder:
    """The chosen face finder, or the configured default."""
    return adapters.get("faces", name, settings=settings)


def upright(path: str | Path, most: int = 4096) -> Any:
    """A photograph as a Pillow RGB image, turned as its camera said it was held.

    A JPEG larger than `most` on its long side is read at a half, a quarter or
    an eighth of its size, as near `most` as that allows, which is far quicker.
    """
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(path) as image:
            image.draft("RGB", (most, most))
            turned = ImageOps.exif_transpose(image)
            return turned.convert("RGB")
    except (OSError, UnidentifiedImageError, ValueError) as error:
        raise FaceError(f"cannot read {Path(path).name} as a picture: {error}") from error
