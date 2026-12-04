"""A phone's HDR video (HLG or PQ) brought down to ordinary video (BT.709), so it looks as it did on the phone.

An HDR clip shown as if it were ordinary video looks flat and grey: its signal is spread over a far wider
range of light, in wider colours. ffmpeg's own way down (`zscale` and `tonemap`, or `libplacebo`) needs
libraries that not every build has. This needs none: the whole conversion is worked out here, once, as a
3D look-up table (`lut3d`, in every ffmpeg) from the clip's colours, as numbers, to ordinary video's:

1. the signal as light: HLG's inverse curve and its system gamma (ITU-R BT.2100) for a 1000-nit screen,
   or PQ's curve (SMPTE ST 2084), in nits;
2. BT.2020's colours as BT.709's (the primaries' matrix), what falls outside pulled in;
3. WHITE nits as ordinary video's white, and the highlights above KNEE of it rolled off smoothly to it, on
   each colour's brightest channel so its hue is kept. WHITE is 400, not HDR's 203-nit reference white
   (ITU-R BT.2408): a phone's HLG puts lit faces and walls well above 203, and at 400 they come out within
   a few levels of where a hardware decoder's own conversion to ordinary video puts them (measured on five
   frames of party footage: 8 levels in 255 apart on average, against 30 at 203);
4. BT.709's curve (gamma 2.4, as a BT.1886 screen shows it).

So the frame is read as BT.2020 numbers (`in_color_matrix=bt2020`), the table applied, and written as
BT.709. A clip that says it is ordinary video is left alone.
"""

from __future__ import annotations

import json
import math
import tempfile
from functools import cache
from pathlib import Path

from .. import ffmpeg

#: The transfer each kind of HDR names itself by, as ffprobe says it.
KINDS = {"arib-std-b67": "hlg", "smpte2084": "pq"}
#: How many points along each side the table has.
POINTS = 33
#: The light shown as ordinary video's white, in nits; the brightest screen HLG's system gamma is set for.
WHITE, PEAK = 400.0, 1000.0
#: Up to this share of white the light is kept as it is; above it, rolled off towards white.
KNEE = 0.75
#: BT.2020's colours as BT.709's.
TO_709 = ((1.6605, -0.5876, -0.0728), (-0.1246, 1.1329, -0.0083), (-0.0182, -0.1006, 1.1187))


def kind(path: str | Path) -> str | None:
    """`hlg` or `pq` for an HDR clip, by what its video says of its transfer; None for ordinary video."""
    try:
        told = json.loads(ffmpeg.run(ffmpeg.FFPROBE, "-v", "quiet", "-print_format", "json", "-select_streams",
                                     "v:0", "-show_entries", "stream=color_transfer", path).stdout)
    except (ffmpeg.FfmpegError, json.JSONDecodeError):
        return None
    stream = (told.get("streams") or [{}])[0]
    return KINDS.get(str(stream.get("color_transfer") or ""))


def _hlg_light(signal: float) -> float:
    """HLG's signal (0 to 1) as scene light (0 to 1)."""
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    return signal * signal / 3.0 if signal <= 0.5 else (math.exp((signal - c) / a) + b) / 12.0


def _pq_nits(signal: float) -> float:
    """PQ's signal (0 to 1) as light, in nits."""
    m1, m2, c1, c2, c3 = 0.1593017578125, 78.84375, 0.8359375, 18.8515625, 18.6875
    p = max(signal, 0.0) ** (1.0 / m2)
    return 10000.0 * (max(p - c1, 0.0) / (c2 - c3 * p)) ** (1.0 / m1)


def _roll(x: float) -> float:
    """Light as a share of white, rolled off above KNEE so that however bright it never passes 1."""
    if x <= KNEE:
        return x
    room = 1.0 - KNEE
    return KNEE + room * (1.0 - math.exp(-(x - KNEE) / room))


def ordinary(rgb: tuple[float, float, float], which: str) -> tuple[float, float, float]:
    """One HDR colour (BT.2020 signal, each 0 to 1) as ordinary video's (BT.709 signal, each 0 to 1)."""
    if which == "hlg":
        light = [_hlg_light(v) for v in rgb]
        # The system gamma: a screen of PEAK nits shows scene light brighter where the scene is brighter.
        lum = 0.2627 * light[0] + 0.6780 * light[1] + 0.0593 * light[2]
        gamma = 1.2 + 0.42 * math.log10(PEAK / 1000.0)
        nits = [PEAK * (lum ** (gamma - 1.0) if lum > 0 else 0.0) * v for v in light]
    else:
        nits = [_pq_nits(v) for v in rgb]
    shown = [sum(m * v for m, v in zip(row, nits)) / WHITE for row in TO_709]
    shown = [max(v, 0.0) for v in shown]
    top = max(shown)
    if top > KNEE:
        shown = [v * _roll(top) / top for v in shown]
    return tuple(min(1.0, v) ** (1.0 / 2.4) for v in shown)   # type: ignore[return-value]


def table(which: str, points: int = POINTS) -> str:
    """The conversion for `hlg` or `pq` as a `.cube` file's text."""
    lines = [f"# {which.upper()} (BT.2020) to BT.709, worked out by media reel", f"LUT_3D_SIZE {points}"]
    step = 1.0 / (points - 1)
    # A .cube file lists red fastest, then green, then blue.
    for b in range(points):
        for g in range(points):
            for r in range(points):
                out = ordinary((r * step, g * step, b * step), which)
                lines.append(" ".join(f"{v:.5f}" for v in out))
    return "\n".join(lines) + "\n"


@cache
def table_file(which: str) -> Path:
    """The `.cube` file for `hlg` or `pq`, written once a run, in the system's temporary folder."""
    where = Path(tempfile.gettempdir()) / f"media-reel-{which}-to-bt709-{POINTS}.cube"
    if not where.exists() or where.stat().st_size < 1000:
        held = where.with_suffix(".part")
        held.write_text(table(which), encoding="ascii")
        held.replace(where)
    return where


def filters(which: str | None) -> str:
    """The filters that bring a frame of an HDR clip down to ordinary video (BT.709, full range RGB, 16 bits a
    channel), to put before the rest; nothing for ordinary video."""
    if which not in ("hlg", "pq"):
        return ""
    cube = str(table_file(which)).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return (f"scale=in_color_matrix=bt2020:in_range=tv:out_range=pc,format=rgb48le,"
            f"lut3d=file='{cube}':interp=tetrahedral,")
