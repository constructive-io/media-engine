"""Where the beats of a piece of music fall, to cut pictures on them.

The music is heard as how suddenly its sound rises, moment to moment (spectral flux: the rise in each band
of its spectrum from one moment to the next, summed). Its tempo is the beat length at which that rise most
repeats (autocorrelation), leaning towards 120 beats a minute when two are close, as a listener does. The
beats are then the times that best fit both, found by dynamic programming (Ellis, "Beat tracking by dynamic
programming", 2007): each beat falls where the sound rises, about one beat length after the one before. The
first of each bar is the beat, of every four, under which the sound rises most.

A look at the sound is 93 ms long, so where in it the beat lands is only known to a few hundredths of a second;
a cut that far early is seen as early. So each beat is then found again in the samples themselves: where the
sound's level, a millisecond at a time, rises most steeply within 80 ms of it. How far that lies from the beat,
the middle over all the beats, is how far every beat is moved (`offset`), so the grid stays even.

A drop is a beat where the music comes back in: the bar after it at least RISE times as loud as the bar
before, and loud (`drops_of`). A reel opens two bars before one (`start_for`).

Nothing here runs a model; it is arithmetic on the samples, with numpy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: The rate music is heard at, and the step and size of each look at it, in samples.
RATE, HOP, SIZE = 22050, 512, 2048
#: The tempo a listener leans towards, in beats a minute, and the slowest and fastest looked for.
LEAN, SLOWEST, FASTEST = 120.0, 60.0, 190.0
#: How firmly each beat keeps to the beat length: higher keeps steadier time.
TIGHT = 100.0
#: How many looks are worked out at once.
BATCH = 2048


@dataclass
class Beats:
    """A piece of music's beats. Times are seconds from its start; `strength` is how much the sound rose on
    each beat (its mean is 1), and `loud` how loud the music is through each beat, 0 to 1."""

    tempo: float
    times: list[float] = field(default_factory=list)
    downbeats: list[float] = field(default_factory=list)
    strength: list[float] = field(default_factory=list)
    loud: list[float] = field(default_factory=list)
    seconds: float = 0.0
    drops: list[float] = field(default_factory=list)
    offset: float = 0.0     # how far the beats were moved onto where the sound itself rises, in seconds

    @property
    def period(self) -> float:
        return 60.0 / self.tempo if self.tempo else 0.5


def hear(path: str | Path) -> Any:
    """The music's samples, one channel, -1 to 1, at RATE."""
    import numpy as np

    raw = b"".join(ffmpeg.samples(path, rate=RATE))
    if len(raw) < HOP * 8:
        raise ffmpeg.FfmpegError(f"{Path(path).name} has no sound to find beats in")
    return np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0


def find(path: str | Path) -> Beats:
    """The beats of a music file."""
    return track(hear(path))


def track(samples: Any, rate: int = RATE) -> Beats:
    """The beats in samples of music."""
    import numpy as np

    rise, loud = envelope(samples)
    step = HOP / rate
    period = tempo_of(rise, step)
    picks = beats_of(rise, period)
    offset = onset_offset(samples, [k * step for k in picks], rate)
    times = [round(float(k * step + offset), 4) for k in picks]
    near = [float(rise[max(0, k - 1): k + 2].max()) for k in picks]
    mean = float(np.mean(near)) if near else 1.0
    level = [float(loud[min(len(loud) - 1, k): min(len(loud), k + int(period))].mean()) if k < len(loud) else 0.0
             for k in picks]
    top = max(level) if level else 1.0
    loudness = [round(v / (top or 1.0), 3) for v in level]
    strength = [round(n / (mean or 1.0), 3) for n in near]
    drops = drops_of(times, loudness, strength)
    # The bar's first beat: where the drops land, the music's own ones; else, of the four ways to count four,
    # the one whose beats rise most.
    if drops:
        phases = [times.index(d) % 4 for d in drops]
        phase = max(range(4), key=lambda p: (phases.count(p), -phases.index(p) if p in phases else 0))
    elif len(picks) >= 8:
        phase = max(range(4), key=lambda p: sum(near[p::4]) / max(1, len(near[p::4])))
    else:
        phase = 0
    return Beats(tempo=round(60.0 / (period * step), 2), times=times, downbeats=times[phase::4], strength=strength,
                 loud=loudness, seconds=round(len(samples) / rate, 3), drops=drops, offset=round(offset, 4))


#: How far from a beat (seconds) the sound's steepest rise is looked for, and the level's step (seconds).
REACH, FINE = 0.08, 0.001


def onset_offset(samples: Any, times: list[float], rate: int = RATE) -> float:
    """How far, in seconds, the sound rises most steeply after the beats found (before, when negative): the
    middle over the beats of where, within REACH of each, the level (FINE at a time, in decibels) climbs
    fastest. Beats where nothing much rises are not counted."""
    import numpy as np

    size = max(1, int(round(FINE * rate)))
    count = len(samples) // size
    if count < 50 or not times:
        return 0.0
    power = (samples[: count * size].astype(np.float64) ** 2).reshape(count, size).mean(axis=1)
    smooth = np.convolve(power, np.ones(5) / 5, mode="same")
    level = 10.0 * np.log10(smooth + 1e-10)
    climb = np.convolve(np.diff(level, prepend=level[:1]), np.ones(3) / 3, mode="same")
    block = size / rate                 # a block's length in seconds: a whole number of samples, near FINE
    reach = int(round(REACH / block))
    found, steep = [], []
    for t in times:
        middle = int(round(t / block))
        a, b = max(0, middle - reach), min(count, middle + reach + 1)
        if b - a < reach:
            continue
        k = a + int(climb[a:b].argmax())
        found.append(k * block - t)
        steep.append(float(climb[k]))
    if not found:
        return 0.0
    clear = sorted(steep)[len(steep) // 2]
    kept = [f for f, s in zip(found, steep) if s >= clear] or found
    return float(np.median(kept))


#: A drop: the bar after a beat at least this many times as loud as the bar before it, and at least LOUD of
#: the loudest the music gets (and the two bars after at least KEPT of it).
RISE, LOUD, KEPT = 1.5, 0.6, 0.5


def drops_of(times: list[float], loud: list[float], strength: list[float] | None = None) -> list[float]:
    """The beats where the music comes back in: the four beats from there at least RISE times as loud as the
    four before, at least LOUD of the loudest, and the eight from there at least KEPT. Of such beats within
    a bar of each other, the one that both jumps most and lands hardest (its `strength`): a riser's last beat
    gets loud too, but the kick comes back on the drop."""
    found: list[tuple[int, float]] = []
    for k in range(4, len(times) - 7):
        before = sum(loud[k - 4: k]) / 4
        after = sum(loud[k: k + 4]) / 4
        kept = sum(loud[k: k + 8]) / 8
        if after >= LOUD and kept >= KEPT and after >= RISE * max(before, 1e-6):
            found.append((k, after / max(before, 1e-6) * (strength[k] if strength else 1.0)))
    out: list[int] = []
    for k, worth in found:
        if out and k - out[-1] < 4:
            if worth > dict(found)[out[-1]]:
                out[-1] = k
            continue
        if out and k - out[-1] < 8:
            continue
        out.append(k)
    return [times[k] for k in out]


def envelope(samples: Any) -> tuple[Any, Any]:
    """How suddenly the sound rises at each HOP, made to sit at 0 on average and 1 at a typical beat, and how
    loud it is there."""
    import numpy as np

    # Each look centred on its time, as a listener hears a beat where it lands and not a look's length later.
    samples = np.concatenate([np.zeros(SIZE // 2, dtype=np.float32), samples.astype(np.float32),
                              np.zeros(SIZE // 2, dtype=np.float32)])
    count = 1 + max(0, (len(samples) - SIZE) // HOP)
    shape = (count, SIZE)
    strides = (samples.strides[0] * HOP, samples.strides[0])
    looks = np.lib.stride_tricks.as_strided(samples, shape=shape, strides=strides)
    window = np.hanning(SIZE).astype(np.float32)
    rise = np.zeros(count, dtype=np.float32)
    loud = np.zeros(count, dtype=np.float32)
    before = None
    # A batch of looks at a time, so an hour of music takes no more memory than a few seconds of it.
    for first in range(0, count, BATCH):
        part = looks[first: first + BATCH]
        heard = np.log1p(100.0 * np.abs(np.fft.rfft(part * window, axis=1))).astype(np.float32)
        loud[first: first + len(part)] = np.sqrt((part ** 2).mean(axis=1))
        rise[first: first + len(part)] = np.maximum(
            np.diff(heard, axis=0, prepend=heard[:1] if before is None else before), 0.0).mean(axis=1)
        before = heard[-1:]
    # What rises above its own neighbourhood, so a crescendo does not read as a beat.
    reach = max(1, int(0.4 * RATE / HOP))
    kernel = np.ones(2 * reach + 1) / (2 * reach + 1)
    rise = np.maximum(rise - np.convolve(rise, kernel, mode="same"), 0.0)
    spread = rise.std() or 1.0
    return rise / spread, loud


def tempo_of(rise: Any, step: float) -> float:
    """The beat length, in HOPs, at which the rise most repeats, leaning towards LEAN."""
    import numpy as np

    centred = (rise - rise.mean()).astype(np.float64)
    shortest = max(1, int(60.0 / FASTEST / step))
    longest = min(len(centred) - 2, int(60.0 / SLOWEST / step) + 1)
    # Only the lags a tempo can have, each one dot product: not the whole autocorrelation.
    full = np.zeros(max(longest + 2, 1))
    for lag in range(max(0, shortest - 1), longest + 2):
        full[lag] = float(np.dot(centred[: len(centred) - lag], centred[lag:]))
    if longest <= shortest:
        return 60.0 / LEAN / step
    lags = np.arange(shortest, longest + 1)
    bpm = 60.0 / (lags * step)
    lean = np.exp(-0.5 * (np.log2(bpm / LEAN) / 0.9) ** 2)
    weighed = full[shortest: longest + 1] * lean
    best = int(lags[int(weighed.argmax())])
    # Between whole lags, where the peak's top would be.
    if shortest < best < longest:
        a, b, c = full[best - 1], full[best], full[best + 1]
        bend = a - 2 * b + c
        if bend < 0:
            return float(best + 0.5 * (a - c) / bend)
    return float(best)


def beats_of(rise: Any, period: float) -> list[int]:
    """The HOPs the beats fall on: dynamic programming over where the sound rises, each beat about `period`
    after the one before."""
    import numpy as np

    count = len(rise)
    score = rise.astype(np.float64).copy()
    back = np.full(count, -1)
    nearest, farthest = max(1, int(round(period / 2))), max(2, int(round(period * 2)))
    offsets = np.arange(nearest, farthest + 1)
    cost = -TIGHT * np.log(offsets / period) ** 2
    for t in range(nearest, count):
        before = t - offsets
        valid = before >= 0
        if not valid.any():
            continue
        tried = score[before[valid]] + cost[valid]
        k = int(tried.argmax())
        if tried[k] > 0:
            score[t] = rise[t] + tried[k]
            back[t] = before[valid][k]
    # The last beat: the best scoring in the last beat length.
    tail = max(0, count - int(math.ceil(period)))
    t = int(tail + score[tail:].argmax()) if count else 0
    picks = []
    while t >= 0:
        picks.append(t)
        t = int(back[t])
    return picks[::-1]


def start_for(beats: Beats, length: float, lead: int = 8) -> float:
    """Where in the music a reel `length` seconds long should start: `lead` beats (two bars) before a drop,
    the drop whose music is loudest for the reel's length, when the music has one with room enough before
    and after it; else on the first beat of a bar, at the earliest stretch that is near the loudest the music
    gets for that long (past a quiet opening)."""
    if not beats.downbeats:
        return 0.0

    def level(start: float) -> float:
        inside = [v for t, v in zip(beats.times, beats.loud) if start <= t < start + length]
        return sum(inside) / len(inside) if inside else 0.0

    fitting = []
    for drop in beats.drops:
        k = beats.times.index(drop) if drop in beats.times else None
        if k is None or k < lead:
            continue
        start = beats.times[k - lead]
        if start + length <= beats.seconds + 0.5:
            fitting.append((level(drop), start))
    if fitting:
        best = max(v for v, _ in fitting)
        return next(start for v, start in fitting if v >= best * 0.97)
    usable = [d for d in beats.downbeats if d + length <= beats.seconds + 0.5] or beats.downbeats[:1]
    levels = [(level(d), d) for d in usable]
    best = max(v for v, _ in levels)
    return next(d for v, d in levels if v >= best * 0.85)


def drop_after(beats: Beats, start: float, within: int = 12) -> int | None:
    """How many beats after `start` a drop comes, when one comes within `within` beats: the reel's opening
    leads up to it."""
    times = [t for t in beats.times if t >= start - 0.02]
    for n, t in enumerate(times[: within + 1]):
        if any(abs(t - d) < 0.02 for d in beats.drops):
            return n
    return None
