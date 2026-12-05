"""Where the whole picture sits in a frame of another shape, and where the captions go around it.

A 16:9 slide shown whole in a 4:5 or 9:16 short is a band of picture with room above and below it. `fit:`
(the format's §11.5) says where it sits:

- `middle` (the default): in the middle, with two equal bands.
- `top`, `bottom`: high or low, a little in from the edge (MARGIN of the height), so the other band is as big as
  both. A picture that nearly fills the frame sits in the middle whatever is asked.
- `content`: what differs from the picture's background (the words and pictures on a slide; `content_box`) cut
  out with a margin and made as big as fits, so a slide of a few words on black is readable on a phone. Never
  past CONTENT_MOST times the whole picture's size, never taller than CONTENT_TALL of the frame (room is left for
  the captions), and never cutting any of it off: the whole box is always shown. In the middle; `content-top`
  and `content-bottom` set it high or low as `top` and `bottom` do, so the captions have one band as big as both.
  With no content found, those place the whole picture as `top` and `bottom` do.

Captions with no `at:` of their own go in the larger band (`band`): their middle half way down it, but no further
from the picture than GAP times their size, so they read as the picture's.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: How far from the frame's edge a picture placed `top` or `bottom` sits, as a share of the frame's height.
MARGIN = 0.06
#: The margin kept around a picture's content, as a share of the picture's longer side.
CONTENT_MARGIN = 0.04
#: The most content is enlarged past where the whole picture would be.
CONTENT_MOST = 2.5
#: The tallest content is made, as a share of the frame's height, to leave room for captions.
CONTENT_TALL = 0.6
#: How much a pixel must differ from the background (0 to 255, on any of red, green and blue) to be content.
DIFFERS = 28
#: A row or column of the picture holds content when at least this many of its pixels do (specks are noise).
SPECKS = 2
#: Content that spans more than this share of the picture both ways is the whole picture.
WHOLE = 0.92
#: How far the captions' middle may be from the picture, in captions' heights.
GAP = 1.6
#: A band narrower than this many captions' heights is no band: the captions stay where they would be.
ROOM = 1.4
#: The width frames are looked at for their content.
LOOK_WIDTH = 480


@dataclass(frozen=True)
class Placed:
    """The whole picture on the frame: the part of it shown (`crop`, x, y, width, height in the picture's
    pixels; None for all of it), and where it is drawn (`x`, `y`, `width`, `height` in the frame's)."""

    x: int
    y: int
    width: int
    height: int
    crop: tuple[int, int, int, int] | None = None
    #: What is drawn around content cut out of a slide: a spot of its background (x, y in the picture's pixels),
    #: spread over the frame, not a blur of the slide, which would show its words big and soft behind them. A spot
    #: of the picture itself, so its colour is the slide's however the recording stores colour.
    fill: tuple[int, int] | None = None


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def placed(picture: tuple[int, int], size: tuple[int, int], how: str = "middle",
           box: tuple[float, float, float, float] | None = None, fill: tuple[float, float] | None = None) -> Placed:
    """Where the whole `picture` (width, height) goes in a frame of `size`, as `fit:` says (`how`). With `content`
    (`content-top`, `content-bottom`), `box` is the content (`content_box`, shares of the picture) and `fill` a spot
    of its background (shares); without a box, it is as `middle` (`top`, `bottom`)."""
    pw, ph = picture
    w, h = size
    whole = min(w / pw, h / ph)
    crop = None
    content, _, side = how.partition("-")
    if content == "content":
        how = side or "middle"
    if content == "content" and box is not None:
        spare = CONTENT_MARGIN * max(pw, ph)
        x0, y0 = max(0, int(box[0] * pw - spare)), max(0, int(box[1] * ph - spare))
        x1, y1 = min(pw, int(round(box[2] * pw + spare))), min(ph, int(round(box[3] * ph + spare)))
        cw, ch = max(2, x1 - x0) // 2 * 2, max(2, y1 - y0) // 2 * 2
        scale = min(w / cw, h * CONTENT_TALL / ch, whole * CONTENT_MOST)
        if scale > whole * 1.02:
            crop = (x0, y0, cw, ch)
            fw, fh = min(_even(cw * scale), w), min(_even(ch * scale), h)
            spot = None if fill is None else (min(int(fill[0] * pw), pw - 2), min(int(fill[1] * ph), ph - 2))
            return Placed((w - fw) // 2 // 2 * 2, _high_or_low((h - fh) // 2 // 2 * 2, fh, h, how), fw, fh, crop, spot)
    fw, fh = min(_even(pw * whole), w), min(_even(ph * whole), h)
    return Placed((w - fw) // 2, _high_or_low((h - fh) // 2 // 2 * 2, fh, h, how), fw, fh)


def _high_or_low(middle: int, tall: int, height: int, how: str) -> int:
    """Where a picture `tall` high sits in a frame `height` high: in the `middle`, or `top` or `bottom`, MARGIN of
    the height in from the edge (no further than the middle)."""
    if how not in ("top", "bottom"):
        return middle
    inset = min(int(MARGIN * height) // 2 * 2, middle)
    return inset if how == "top" else height - tall - inset


def band(where: Placed, size: tuple[int, int], tall: float) -> float | None:
    """Where captions `tall` pixels high go around a picture placed `where` in a frame of `size`: their middle, as a
    share of the frame's height, in the larger band; None when neither band has room for them."""
    _, h = size
    above, below = where.y, h - where.y - where.height
    room = max(above, below)
    if room < ROOM * tall:
        return None
    reach = min(room / 2, GAP * tall)
    middle = where.y + where.height + reach if below >= above else where.y - reach
    return round(middle / h, 4)


def content_box(frames: Iterable[Any]) -> tuple[float, float, float, float] | None:
    """The content of pictures of one slide (numpy arrays, height x width x 3): the box around every pixel that
    differs from the background, the colour most of the picture's edge is, in any of them; as shares of the
    picture (left, top, right, bottom). None when nothing differs, or it is the whole picture."""
    found = content(frames)
    return found[0] if found else None


def content(frames: Iterable[Any]) -> tuple[tuple[float, float, float, float], tuple[float, float]] | None:
    """The content of pictures of one slide (`content_box`), and a spot on the edge of the first that is its
    background colour (x, y, shares of the picture)."""
    import numpy as np

    union, spot = None, None
    for frame in frames:
        picture = np.asarray(frame, dtype=np.int16)
        if picture.ndim != 3 or picture.shape[0] < 4 or picture.shape[1] < 4:
            continue
        edge = np.concatenate([picture[0], picture[-1], picture[:, 0], picture[:, -1]])
        background = np.median(edge, axis=0)
        if spot is None:
            height, width = picture.shape[:2]
            ring = [(x, 0) for x in range(width)] + [(x, height - 1) for x in range(width)] \
                + [(0, y) for y in range(height)] + [(width - 1, y) for y in range(height)]
            near = np.abs(edge - background).max(axis=1)
            x, y = ring[int(np.argmin(near))]
            spot = (round(x / width, 4), round(y / height, 4))
        differs = (np.abs(picture - background) > DIFFERS).any(axis=2)
        union = differs if union is None else (union | differs)
    if union is None:
        return None
    height, width = union.shape
    rows = np.flatnonzero(union.sum(axis=1) >= SPECKS)
    columns = np.flatnonzero(union.sum(axis=0) >= SPECKS)
    if not len(rows) or not len(columns):
        return None
    box = (columns[0] / width, rows[0] / height, (columns[-1] + 1) / width, (rows[-1] + 1) / height)
    if box[2] - box[0] > WHOLE and box[3] - box[1] > WHOLE:
        return None
    return tuple(round(float(v), 4) for v in box), spot  # type: ignore[return-value]


def content_of(source: str | Path, first: float, seconds: float, *, rate: float = 1.0,
               picture: tuple[int, int] | None = None) -> tuple[tuple[float, float, float, float],
                                                                tuple[float, float]] | None:
    """The content of a stretch of a recording and a spot of its background (`content`), looked at `rate` times a
    second; None when it cannot be read or numpy is missing."""
    try:
        from ..video import pixels
    except ImportError:
        return None
    if picture is None:
        shown = ffmpeg.probe(source)
        if shown is None or not shown.width or not shown.height:
            return None
        picture = (int(shown.width), int(shown.height))
    width = min(LOOK_WIDTH, picture[0])
    height = max(2, round(width * picture[1] / picture[0] / 2) * 2)
    try:
        frames = [pixels.image(raw, width, height)
                  for raw in ffmpeg.frames(source, fps=rate, size=(width, height), start_s=first,
                                           seconds=max(seconds, 1.0 / rate))]
    except ffmpeg.FfmpegError:
        return None
    return content(frames)


def spans_at(spans: Sequence[tuple[float, float]], t: float) -> bool:
    """Whether `t` falls in one of `spans` (from, to)."""
    return any(a <= t < b for a, b in spans)
