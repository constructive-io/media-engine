"""Old, beep, new: one moment of two recordings, back to back, to judge by ear.

    ab.make("talk.mp4", "talk-cleaned.wav", "out/the-s-in-the-name.mp3", at=61.2)
    ab.make("take-1.wav", "take-2.wav", "out/the-pause.mp3", at=(12.0, 14.35), seconds=3)

Two ways of one sound are best told apart a few seconds at a time, the one
straight after the other: the old way, a short beep, the new way. Longer, and
the ear forgets the first before the second is done. So a slice is at most
ten seconds, and each side is `seconds` long (4.5 by default).

Both sides are brought to one loudness first, because the louder of two
sounds is heard as the better one. Each is turned up or down whole, nothing
else; when that would take a side's peaks over the ceiling, both are brought
to the loudness the quieter can reach, so they stay matched.

`at` is where in both recordings the moment starts, or a pair of times when
they are not on one clock (a take recorded again, a stem cut shorter). The
file's name says what to listen for, so a folder of slices reads as a list of
questions: `the-s-in-the-name.mp3`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from . import scene

#: Seconds of each side, and the longest a whole slice may be.
SECONDS = 4.5
LONGEST = 10.0
#: The beep between the sides: its pitch, its length, the quiet either side of it, and how far under the sides.
BEEP_HZ = 1000
BEEP_S = 0.2
QUIET_S = 0.2
BEEP_UNDER_DB = 12.0
SINE_LUFS = -21.0
#: The loudness both sides are brought to, in LUFS, and the most their peaks may reach, in dB.
LOUDNESS = -18.0
PEAK = -1.0
RATE = 48_000
#: The shortest a side may be: under this, no loudness can be measured and nothing can be heard.
SHORTEST = 0.5
#: A side fades in and out over this long, so it starts and stops without a click.
EDGE_S = 0.01

_CODECS: dict[str, tuple[str, ...]] = {
    ".mp3": ("-c:a", "libmp3lame", "-q:a", "2"),
    ".wav": ("-c:a", "pcm_s16le"),
    ".flac": ("-c:a", "flac"),
    ".m4a": ("-c:a", "aac", "-b:a", "192k"),
}
KINDS = tuple(_CODECS)


class SliceError(RuntimeError):
    """A slice that cannot be made as it was asked for."""


def longest_side() -> float:
    """The most seconds a side may be, for the whole slice to stay within `LONGEST`."""
    return (LONGEST - BEEP_S - 2 * QUIET_S) / 2


def named(what: str) -> str:
    """A file name for what to listen for: `The "s" in the name` is `the-s-in-the-name`."""
    return re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")[:80] or "slice"


def make(first: str | Path, second: str | Path, target: str | Path, *, at: float | Sequence[float],
         seconds: float = SECONDS, loudness: float = LOUDNESS) -> dict[str, Any]:
    """Write `first`, a beep, then `second`, each `seconds` long from `at`, matched in loudness, to `target`.

    `at` is one time for both, or one for each. The kind of file is the one
    `target`'s ending names: .mp3, .wav, .flac or .m4a. Returns what was done:
    each side's file, where it started, how loud it was and the gain it was
    given, the loudness both were brought to, and how long the slice is.
    """
    target = Path(target)
    if target.suffix.lower() not in _CODECS:
        raise SliceError(f"{target.name}: a slice is written as {', '.join(KINDS)}")
    starts = [float(at)] * 2 if isinstance(at, (int, float)) else [float(when) for when in at]
    if len(starts) != 2:
        raise SliceError("give one time for both recordings, or one for each")
    most = longest_side()
    if seconds > most + 1e-9:
        raise SliceError(f"a slice is {LONGEST:g} seconds at most, the beep and its quiet with it: "
                         f"each side can be {most:g} seconds, not {seconds:g}")
    if seconds < SHORTEST:
        raise SliceError(f"each side is {SHORTEST:g} seconds at least, to be heard and measured")
    sides = [_side(Path(file), start, seconds) for file, start in zip((first, second), starts)]
    length = min(side["seconds"] for side in sides)
    for side in sides:
        side["seconds"] = length                # both sides the same length, or the longer one sounds fuller
        side["measured"] = scene.metered(side["file"], start=side["at"], seconds=length)

    heard = [side["measured"] for side in sides if side["measured"] is not None]
    # Both at one loudness: the one asked for, or the most the side with the least room under its peaks can reach.
    level = min([loudness] + [one["loudness"] + PEAK - one["peak"] for one in heard])
    for side in sides:
        side["gain"] = round(level - side["measured"]["loudness"], 2) if side["measured"] is not None else 0.0

    graph = []
    for place, side in enumerate(sides):
        graph.append(f"[{place}:a]aformat=sample_rates={RATE}:channel_layouts=stereo,volume={side['gain']:.2f}dB,"
                     f"afade=t=in:d={EDGE_S},afade=t=out:st={max(0.0, length - EDGE_S):.3f}:d={EDGE_S}[s{place}]")
    # ffmpeg's sine is an eighth of full scale, about -21 LUFS at this pitch.
    beep = level - BEEP_UNDER_DB - SINE_LUFS
    graph.append(f"sine=frequency={BEEP_HZ}:duration={BEEP_S}:sample_rate={RATE},"
                 f"aformat=sample_rates={RATE}:channel_layouts=stereo,volume={beep:.2f}dB,"
                 f"afade=t=in:d=0.01,afade=t=out:st={BEEP_S - 0.01:.3f}:d=0.01[beep]")
    for name in ("q0", "q1"):
        graph.append(f"anullsrc=r={RATE}:cl=stereo,atrim=duration={QUIET_S}[{name}]")
    graph.append("[s0][q0][beep][q1][s1]concat=n=5:v=0:a=1[out]")
    inputs: list[str | Path] = []
    for side in sides:
        inputs += ["-ss", f"{side['at']:.3f}", "-t", f"{length:.3f}", "-i", side["file"]]
    target.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex",
               ";".join(graph), "-map", "[out]", "-ar", str(RATE), *_CODECS[target.suffix.lower()], target)
    return {
        "output": str(target.resolve()),
        "seconds": round(2 * length + BEEP_S + 2 * QUIET_S, 3),
        "loudness": round(level, 2),
        "sides": [{"file": str(side["file"]), "at": side["at"], "seconds": round(length, 3), "gain": side["gain"],
                   "loudness": side["measured"]["loudness"] if side["measured"] else None} for side in sides],
    }


def _side(file: Path, start: float, seconds: float) -> dict[str, Any]:
    if not file.is_file():
        raise SliceError(f"{file}: no such file")
    found = ffmpeg.probe(file)
    if found is None or not found.has_audio:
        raise SliceError(f"{file}: " + ("not a recording ffmpeg can read" if found is None else "no sound in it"))
    if start < 0:
        raise SliceError(f"{file.name}: a time is seconds from the start, not {start:g}")
    left = (found.duration_s or 0.0) - start
    if left < SHORTEST:
        raise SliceError(f"{file.name} is {found.duration_s or 0:.2f} seconds long: nothing is left of it at {start:g}")
    return {"file": file, "at": start, "seconds": min(seconds, left)}
