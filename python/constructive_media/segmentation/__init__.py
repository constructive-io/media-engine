"""Segmentation: what each part of a picture shows, apart from what tells it.

A `Segmenter` is given one picture and names in words ("grass", "sidewalk",
"sand") and answers, for every name, how well each pixel fits it. Where a
detector draws a box round a thing, this colours the ground in: it is for what
has no edges of its own to box, as a lawn, a road or bare earth seen from
above.

What comes back is a `Segments`: the scores, and from them the one name each
pixel fits best. `shapes` turns that into outlines, as GeoJSON, placed on a
map when the picture's corners are known.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import adapters
from ..settings import Settings

#: What a pixel that fits no name well enough is marked as.
NOTHING = -1


class SegmentationError(RuntimeError):
    """A picture could not be told apart into the names given."""


@dataclass(frozen=True)
class Segments:
    """One picture told apart: `scores` is `names x tall x wide`, each from 0 to 1."""

    names: tuple[str, ...]
    scores: Any

    def labels(self, confidence: float = 0.3) -> Any:
        """The name each pixel fits best, as its place in `names`, or `NOTHING` where none fits that well."""
        best = self.scores.argmax(axis=0)
        best[self.scores.max(axis=0) < confidence] = NOTHING
        return best


@runtime_checkable
class Segmenter(Protocol):
    """Something that can tell the parts of a picture apart by name."""

    name: str
    #: What is recorded beside each answer, so results can be told apart.
    model: str

    def segment(self, image: Path, names: Sequence[str], tile: int | None = None) -> Segments:
        """How well each pixel of `image` fits each name. `tile` is the side, in pixels, of the squares a large
        picture is looked at in, so small things in it are still seen."""
        ...


def segmenter(name: str | None = None, *, settings: Settings | None = None) -> Segmenter:
    """The chosen segmenter, or the configured default."""
    return adapters.get("segmentation", name, settings=settings)
