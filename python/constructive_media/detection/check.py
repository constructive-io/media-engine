"""How well a detector did on a picture whose things are known.

A picture's things are written beside it in a `.txt` of the same name, one a
line: the thing's name, then the centre, width and height of its box as shares
of the picture.

    person 0.42 0.55 0.20 0.70
    dining table 0.50 0.85 0.90 0.25

That is the layout labelling tools export as "YOLO", with the name written
out in place of a number. A picture with nothing in it has an empty file.

A box the detector gives agrees with a known one when both have the same name
and overlap by at least half of the ground they cover together. Each known
thing is found at most once: a second box on it is one made up.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from . import Detection, common

#: The least two boxes of one name must share, of the ground they cover together, to be one thing.
OVERLAP = 0.5

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")


class LabelError(ValueError):
    """A file of known things could not be read."""


@dataclass(frozen=True)
class Known:
    """One thing a person marked in a picture."""

    label: str
    cx: float
    cy: float
    w: float
    h: float


@dataclass(frozen=True)
class Agreement:
    """What a detector found in one picture against what is there."""

    found: tuple[tuple[Known, Detection], ...]
    missed: tuple[Known, ...]
    made_up: tuple[Detection, ...]

    @property
    def value(self) -> float:
        """From 0 to 1: 1 when everything there was found and nothing made up (the F1 score)."""
        there = 2 * len(self.found) + len(self.missed) + len(self.made_up)
        return 2 * len(self.found) / there if there else 1.0


def known(path: str | Path) -> list[Known]:
    """The things marked in the `.txt` beside a picture."""
    things = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            if len(words) < 5:
                raise ValueError
            cx, cy, w, h = (float(word) for word in words[-4:])
            if not (0 <= cx <= 1 and 0 <= cy <= 1 and 0 < w <= 1 and 0 < h <= 1):
                raise ValueError
        except ValueError:
            raise LabelError(f"{path}:{number}: a thing is its name, then its centre, width and height as shares "
                             f"of the picture, such as `person 0.42 0.55 0.20 0.70`, not `{line.strip()}`") from None
        things.append(Known(common(" ".join(words[:-4])), cx, cy, w, h))
    return things


def pictures(folder: str | Path) -> list[tuple[Path, Path]]:
    """Each picture in a folder that has its things written beside it, with that file."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise LabelError(f"{folder}: no such folder")
    return [(picture, picture.with_suffix(".txt")) for picture in sorted(folder.iterdir())
            if picture.suffix.lower() in PICTURES and picture.with_suffix(".txt").is_file()]


def overlap(a: Known | Detection, b: Known | Detection) -> float:
    """The share of the ground two boxes cover together that both cover."""
    wide = min(a.cx + a.w / 2, b.cx + b.w / 2) - max(a.cx - a.w / 2, b.cx - b.w / 2)
    tall = min(a.cy + a.h / 2, b.cy + b.h / 2) - max(a.cy - a.h / 2, b.cy - b.h / 2)
    if wide <= 0 or tall <= 0:
        return 0.0
    both = wide * tall
    return both / (a.w * a.h + b.w * b.h - both)


def agree(things: Sequence[Known], found: Sequence[Detection], *, least: float = OVERLAP) -> Agreement:
    """Pair what a detector found with what is there, the surest box first.

    Each box takes the known thing of its name it overlaps most, if that is
    at least `least` and nothing surer took it.
    """
    left = list(things)
    pairs, made_up = [], []
    for box in sorted(found, key=lambda one: -one.confidence):
        name = common(box.label)
        best = max((thing for thing in left if thing.label == name), key=lambda thing: overlap(thing, box),
                   default=None)
        if best is not None and overlap(best, box) >= least:
            left.remove(best)
            pairs.append((best, box))
        else:
            made_up.append(box)
    return Agreement(tuple(pairs), tuple(left), tuple(made_up))
