"""What one frame looks like, and how the camera moved since the last, in numbers that cost almost nothing.

Everything here takes numpy arrays and returns plain numbers, so it can be tested on pictures made up on the
spot. A frame is looked at small (ANALYSIS_WIDTH wide): enough to tell a sharp picture from a blurred one, a
lit room from a dark one and a held camera from a shaking one, and fast enough to look at every clip of an
evening eight times a second.

- `still`   the frame alone: how sharp, how bright, how much of it is crushed or blown, how colourful, how
            much of it is warm low sun or neon, how much there is in it to look at, and where across it; the
            colour of its light, whether a light itself is in it, and how much of it is blank (a hand or a back
            over the lens).
- `step`    the frame against the one before: how far the whole picture slid (the camera moving), how
            sure that is, and how much changed once the slide is taken out (people moving).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..video import pixels

#: How wide a frame is looked at.
ANALYSIS_WIDTH = 320
#: How many columns the picture's interest is kept in, to place a tall frame on what there is to see.
COLUMNS = 24
#: Below this brightness (0-255) a pixel is dark.
DARK = 24
#: A pixel is lit colour, as a neon sign or stage light is, at this saturation and brightness.
NEON_SATURATION, NEON_VALUE = 0.55, 0.45
#: A pixel is warm low light, as golden hour or a lamp-lit room is, at a hue of 12 to 50 degrees and this
#: saturation and brightness.
WARM_HUES, WARM_SATURATION, WARM_VALUE = (12.0, 50.0), 0.3, 0.35


@dataclass
class Still:
    """A frame on its own. Shares are 0 to 1; brightness 0 to 255."""

    bright: float          # mean brightness
    contrast: float        # its spread
    dark: float            # share of dark pixels
    clipped: float         # share crushed to black or blown to white
    sharp: float           # log10 of the variance of the Laplacian: about 1 is blurred, 2.5 crisp
    colour: float          # colourfulness (Hasler and Süsstrunk): under 15 dull, 33 fair, over 60 vivid
    warm: float            # share of warm low light
    neon: float            # share of lit colour against the dark
    detail: float          # entropy of the brightness, in bits: under 5 a wall, a floor or a pocket
    columns: list[float] = field(default_factory=list)   # interest across the picture, left to right
    signature: Any = None  # a tiny grey copy and the colours, to tell two shots alike
    rg: float = 0.0        # the colour of the light: red against green, its mean over the picture
    yb: float = 0.0        # and yellow against blue
    hot: float = 0.0       # share at the top of the scale in a channel: a lamp, a spotlight, a laser's source
    blank: float = 0.0     # share of the picture in blocks with nothing in them: a back, a hand, a hat on the lens


def still(rgb: np.ndarray) -> Still:
    """Measure one RGB frame (height x width x 3, 0-255)."""
    grey = pixels.luma(rgb)
    hue, saturation, value = pixels.hsv(rgb)
    red, green, blue = (rgb[..., i].astype(np.float32) for i in range(3))
    rg, yb = red - green, 0.5 * (red + green) - blue
    colour = math.hypot(float(rg.std()), float(yb.std())) + 0.3 * math.hypot(float(rg.mean()), float(yb.mean()))
    low, high = WARM_HUES
    warm = float(((hue >= low) & (hue <= high) & (saturation >= WARM_SATURATION) & (value >= WARM_VALUE)).mean())
    lit = (saturation >= NEON_SATURATION) & (value >= NEON_VALUE)
    # Neon is lit colour that is not warm light: the blues, purples, pinks and greens of signs and stage lights.
    neon = float((lit & ((hue < low) | (hue > 70.0))).mean()) if float(grey.mean()) < 110 else 0.0
    counts = np.bincount(grey.astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    shares = counts[counts > 0] / counts.sum()
    detail = float(-(shares * np.log2(shares)).sum())
    return Still(
        bright=float(grey.mean()), contrast=float(grey.std()), dark=float((grey < DARK).mean()),
        clipped=pixels.clipped(grey), sharp=math.log10(pixels.sharpness(grey) + 1.0), colour=colour,
        warm=warm, neon=neon, detail=detail, columns=_columns(grey, saturation),
        signature=_signature(grey, hue, saturation), rg=float(rg.mean()), yb=float(yb.mean()),
        hot=float((rgb.max(axis=2) >= HOT).mean()), blank=_blank(grey),
    )


#: A pixel this high in any channel (0-255) is a light itself, not something lit.
HOT = 248
#: The blocks a picture is cut into to find the blank ones, across and down; a block whose brightness spreads
#: less than BLANK_SPREAD (0-255) has nothing in it.
BLOCKS, BLANK_SPREAD = (12, 8), 6.0


def _blank(grey: np.ndarray) -> float:
    """The share of the picture in blocks with nothing in them: something close over the lens (a back, an arm,
    a hat) is out of focus and flat."""
    rows = np.array_split(grey, BLOCKS[1], axis=0)
    flat = sum(int(float(block.std()) < BLANK_SPREAD) for row in rows for block in np.array_split(row, BLOCKS[0], axis=1))
    return flat / (BLOCKS[0] * BLOCKS[1])


def _columns(grey: np.ndarray, saturation: np.ndarray) -> list[float]:
    """How much there is to look at in each of COLUMNS strips across the picture: edges, and colour."""
    edges = np.abs(np.diff(grey, axis=1))[:-1] + np.abs(np.diff(grey, axis=0))[:, :-1]
    interest = edges / 32.0 + saturation[:-1, :-1]
    strips = np.array_split(interest.mean(axis=0), COLUMNS)
    return [round(float(s.mean()), 4) for s in strips]


def _signature(grey: np.ndarray, hue: np.ndarray, saturation: np.ndarray) -> np.ndarray:
    """A unit vector that sits near another shot's when the two look alike: an 8 x 6 grey copy, its own
    brightness taken out, and the share of each of twelve hues weighed by how saturated."""
    height, width = grey.shape
    rows = np.array_split(np.arange(height), 6)
    cols = np.array_split(np.arange(width), 8)
    small = np.array([[grey[np.ix_(r, c)].mean() for c in cols] for r in rows], dtype=np.float64).ravel()
    small = (small - small.mean()) / (small.std() + 1.0)
    hues = np.bincount(np.minimum((hue / 30.0).astype(int), 11).ravel(), weights=saturation.ravel(), minlength=12)
    hues = hues / (hues.sum() + 1e-9) * 4.0
    both = np.concatenate([small / math.sqrt(small.size), hues])
    return both / (np.linalg.norm(both) or 1.0)


@dataclass
class Step:
    """How the picture changed since the frame before. A slide is a share of the frame's width and height
    (negative: left or up); `sure` is how plainly the whole picture slid (0 to 1: under LOST it could not be
    told, as in a whip pan or a cut); `change` is what moved once the slide is taken out, 0 to 1."""

    dx: float
    dy: float
    sure: float
    change: float


#: Below this, a slide could not be found: the picture changed too much (a whip pan, a cut, a hand over the lens).
LOST = 0.06


def step(before: np.ndarray, grey: np.ndarray) -> Step:
    """How far the whole picture slid from `before` to `grey` (two grey frames the same size), by phase
    correlation: the slide that lines the two up best, and how plainly it stands out."""
    height, width = grey.shape
    window = np.outer(np.hanning(height), np.hanning(width))
    a = np.fft.fft2((before - before.mean()) * window)
    b = np.fft.fft2((grey - grey.mean()) * window)
    cross = b * np.conj(a)
    cross /= np.abs(cross) + 1e-9
    surface = np.fft.ifft2(cross).real
    peak = int(surface.argmax())
    py, px = divmod(peak, width)
    sure = float(surface.flat[peak])
    sy = py - height if py > height // 2 else py
    sx = px - width if px > width // 2 else px
    # What changed once the slide is taken out, over the part both frames see.
    moved = np.roll(before, (sy, sx), axis=(0, 1))
    y0, y1 = max(sy, 0), height + min(sy, 0)
    x0, x1 = max(sx, 0), width + min(sx, 0)
    if y1 - y0 < 4 or x1 - x0 < 4:
        change = 1.0
    else:
        change = float(np.abs(grey[y0:y1, x0:x1] - moved[y0:y1, x0:x1]).mean()) / 255.0
    return Step(dx=sx / width, dy=sy / height, sure=min(max(sure, 0.0), 1.0), change=change)


def shrink(rgb: np.ndarray, width: int = ANALYSIS_WIDTH) -> np.ndarray:
    """A frame made `width` wide by averaging blocks of pixels, when it is a whole number of times wider."""
    height, wide = rgb.shape[:2]
    times = wide // width
    if times <= 1 or wide % width:
        return rgb
    tall = height // times
    block = rgb[: tall * times, : width * times].reshape(tall, times, width, times, -1).mean(axis=(1, 3))
    return block.astype(np.uint8)
