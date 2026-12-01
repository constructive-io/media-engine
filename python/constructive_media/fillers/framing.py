"""The punch-in: a jump cut hidden as a change of camera.

Where a cut jumps, the shot after it is shown a little closer (`ZOOM`), framed on the
speaker, and the next shot that jumps goes back out. A viewer reads a change of size as a
second camera, not as a jump; an editor does this by hand on every panel. Nothing in the
picture is made up, so nothing can melt. The price is softness: the closer shot is the
same pixels made bigger.

The speaker is found by the engine's `faces` slot: of the faces seen clearly, the
biggest. The crop puts their eyes a little above the middle,
the way a camera operator would, and never goes past the edge of the frame.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

ZOOM = 1.15
#: Where the speaker's eyes sit in the closer shot, from the top.
EYES_AT = 0.38
#: How sure the face finder must be of a face.
PERSON = 0.7


@dataclass(frozen=True)
class Punch:
    """A crop of the frame, in pixels, shown at the frame's full size."""

    x: int
    y: int
    width: int
    height: int


def speaker(image: Path, width: int, height: int, finder: Any = None) -> tuple[float, float] | None:
    """Where the speaker's eyes are in a frame (pixels): the biggest face seen clearly, or None.

    Faces are found by the engine's `faces` slot, so the model is a setting like any other.
    """
    if finder is None:
        from ..faces import finder as faces_finder

        finder = faces_finder()
    found = [face for face in finder.find([Path(image)], confidence=PERSON)[0] if len(face.landmarks) >= 4]
    if not found:
        return None
    face = max(found, key=lambda face: face.w)
    left_x, left_y, right_x, right_y = face.landmarks[:4]
    return (left_x + right_x) / 2 * width, (left_y + right_y) / 2 * height


def punch(width: int, height: int, eyes: tuple[float, float] | None, zoom: float = ZOOM) -> Punch:
    """The closer framing: `zoom` times closer, on the speaker's eyes, inside the frame."""
    w = int(round(width / zoom / 2)) * 2
    h = int(round(height / zoom / 2)) * 2
    ex, ey = eyes if eyes else (width / 2, height * EYES_AT)
    x = min(max(0, int(round(ex - w / 2))), width - w)
    y = min(max(0, int(round(ey - h * EYES_AT))), height - h)
    return Punch(x, y, w, h)
