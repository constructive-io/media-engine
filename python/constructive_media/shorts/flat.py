"""Whether a camera recorded flat, in a log profile, so that a short made from it wants `[grade log]`.

A camera set to a log profile keeps as much of the light as it can for grading later: its picture is grey and
washed out, its blacks lifted well above black and its colours faint. A short made from it as it is looks foggy on
a phone. Nothing a recording says of itself tells (its colour tags are the same as any other's), so a few frames are
looked at, small, and three things measured on each:

- **black**: the luma under which the darkest 2% of the picture lies, 0 to 1. Footage that is not flat nearly always
  has something black in it (a shadow, a jacket, a cable): under 0.05. Log lifts it: 0.15 and more.
- **white**: the luma over which the brightest 2% lies. Log keeps it low: 0.7 or less.
- **colour**: how strong the strongest colours are, the 90th percentile of each pixel's spread from its greyest to its
  most coloured channel. Ordinary footage: 0.3 and more. Log: under 0.15.

A camera is flat when, in the middle of the frames looked at, its black is at least BLACK, its white at most WHITE and
its colour under COLOUR. Measured on real cameras: two in a log profile had black 0.16, white 0.53-0.72 and colour
0.11-0.15; a handheld camera and an edited talk that were not had black 0.00-0.04, white 0.69-0.82 and colour
0.30-0.47.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: A picture is flat when its darkest 2% is no darker than this (0 black, 1 white) ...
BLACK = 0.10
#: ... its brightest 2% no brighter than this ...
WHITE = 0.80
#: ... and its strongest colours weaker than this.
COLOUR = 0.20
#: The size frames are looked at.
SIZE = (480, 270)


def measure(source: str | Path, moments: Sequence[float]) -> dict[str, Any] | None:
    """How flat a recording's picture is, from one frame at each of `moments` (seconds in it): `black`, `white` and
    `colour` (the middle of the frames' own), `flat` (whether it is, by BLACK, WHITE and COLOUR) and `frames` (how
    many were looked at). None when no frame could be read, or numpy is missing."""
    try:
        import numpy as np

        from ..video import pixels
    except ImportError:
        return None
    width, height = SIZE
    found: list[tuple[float, float, float]] = []
    for at in moments:
        try:
            raw = next(iter(ffmpeg.frames(source, fps=1, size=SIZE, start_s=max(at, 0.0), seconds=1.0)), None)
        except ffmpeg.FfmpegError:
            raw = None
        if raw is None:
            continue
        rgb = pixels.image(raw, width, height).astype(np.float32) / 255.0
        luma = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        spread = rgb.max(axis=2) - rgb.min(axis=2)
        low, high = np.percentile(luma, [2, 98])
        found.append((float(low), float(high), float(np.percentile(spread, 90))))
    if not found:
        return None
    black, white, colour = (round(statistics.median(f[k] for f in found), 3) for k in range(3))
    return {"black": black, "white": white, "colour": colour, "frames": len(found),
            "flat": black >= BLACK and white <= WHITE and colour < COLOUR}


def said(name: str, measured: dict[str, Any]) -> str:
    """A camera's measures, in a few words, for a script's notes."""
    return (f"{name} {'is flat, as a log profile records' if measured['flat'] else 'is not flat'} (black "
            f"{measured['black']:.0%}, white {measured['white']:.0%}, strong colour {measured['colour']:.0%}, "
            f"{measured['frames']} frame{'s' if measured['frames'] != 1 else ''})")


def grades(measured: dict[str, dict[str, Any] | None]) -> tuple[list[str], list[str]]:
    """The `[grade]` marks a short's script is written with, given each camera's measures (by its label, or the one
    recording's name): `[grade log]` when every camera measured is flat, `[grade log camera:LABEL]` for each flat one
    when only some are; and a note for each camera, saying why."""
    from .cameras import _word

    known = {name: m for name, m in measured.items() if m is not None}
    flat = [name for name, m in known.items() if m["flat"]]
    notes = [said(name, m) for name, m in known.items()]
    if not flat:
        return [], notes
    if len(flat) == len(known) and len(known) == len(measured):
        return ["[grade log]"], notes
    return [f"[grade log camera:{_word(name)}]" for name in flat], notes
