"""A contact sheet: moments as a grid of stills, each with its rank, grade, clip, time and what it shows, so a
person can see at a glance which are good. A moment left out says why instead."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: A cell's picture for wide footage and for tall, and the room under it for words.
WIDE, TALL = (384, 216), (216, 384)
WORDS = 58
#: Cells across, for wide footage and for tall.
ACROSS = {WIDE: 4, TALL: 6}
INK, FAINT, PAPER, GOOD, BAD = (240, 240, 240), (170, 170, 176), (18, 18, 22), (120, 220, 140), (240, 120, 110)


def contact(found: Sequence[dict[str, Any]], target: str | Path, *, title: str = "", rejects: bool = False) -> Path:
    """Draw `found` (moments as `scout.json` keeps them) into a sheet at `target`."""
    from PIL import Image, ImageDraw

    # Cells the shape most of the footage is.
    tall = sum(1 for m in found if m["size"][1] > m["size"][0])
    cell = TALL if tall > len(found) / 2 else WIDE
    across = min(ACROSS[cell], max(1, len(found)))
    rows = (len(found) + across - 1) // across
    head = 40 if title else 0
    sheet = Image.new("RGB", (across * cell[0], head + rows * (cell[1] + WORDS)), PAPER)
    draw = ImageDraw.Draw(sheet)
    small, large = _font(15), _font(20)
    if title:
        draw.text((10, 9), f"{title} ({len(found)})", fill=INK, font=large)
    for k, m in enumerate(found):
        x, y = (k % across) * cell[0], head + (k // across) * (cell[1] + WORDS)
        sheet.paste(still(m, cell), (x, y))
        name = Path(m["file"]).name
        span = f"{name}  {_clock(m['start'])}-{_clock(m['end'])}"
        colour = BAD if rejects else GOOD if k < 3 else INK
        if rejects:
            first, second, third = ", ".join(m["why_not"]), span, ""
        elif cell == TALL:     # narrow: what it shows on a line of its own
            first, second, third = f"#{k + 1}  {m['score']:.2f}", ", ".join(m["shows"][:2]), span
        else:
            first, second, third = f"#{k + 1}  {m['score']:.2f}  {', '.join(m['shows'][:3])}", span, ""
        draw.text((x + 8, y + cell[1] + 4), _fit(draw, first, large, cell[0] - 16), fill=colour, font=large)
        draw.text((x + 8, y + cell[1] + 27), _fit(draw, second, small, cell[0] - 16), fill=FAINT, font=small)
        if third:
            draw.text((x + 8, y + cell[1] + 43), _fit(draw, third, small, cell[0] - 16), fill=FAINT, font=small)
    target = Path(target)
    sheet.save(target, quality=88)
    return target


def still(m: dict[str, Any], cell: tuple[int, int] = WIDE) -> Any:
    """The moment's best frame, fitted into a cell."""
    from PIL import Image

    width, height = m["size"]
    scale = min(cell[0] / width, cell[1] / height)
    size = (max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2))
    framed = Image.new("RGB", cell, (0, 0, 0))
    try:
        if m.get("hdr"):
            # An HDR clip's frame brought down to ordinary video, as the reel shows it.
            from . import hdr

            raw = next(ffmpeg.frames(m["file"], fps=8.0, size=size, start_s=m.get("best", m["start"]), seconds=0.5,
                                     filters=hdr.filters(m["hdr"])), b"")
        else:
            raw = ffmpeg.frame(m["file"], m.get("best", m["start"]), size=size)
        picture = Image.frombytes("RGB", size, raw) if len(raw) == size[0] * size[1] * 3 else None
    except (ffmpeg.FfmpegError, ValueError):
        picture = None
    if picture is not None:
        framed.paste(picture, ((cell[0] - size[0]) // 2, (cell[1] - size[1]) // 2))
    return framed


def _font(size: int) -> Any:
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)
    except TypeError:   # an older Pillow has one size
        return ImageFont.load_default()


def _fit(draw: Any, text: str, font: Any, room: int) -> str:
    """`text`, cut short with an ellipsis to fit `room` pixels."""
    while text and draw.textlength(text, font=font) > room:
        text = text[:-2] + "…"
    return text


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"
