"""Where the beats of a piece of music fall, to cut pictures on them.

The music is heard as how suddenly its sound rises, moment to moment (spectral flux: the rise in each band
of its spectrum from one moment to the next, summed). Its tempo is the beat length at which that rise most
repeats (autocorrelation), leaning towards 120 beats a minute when two are close, as a listener does. The
beats are then the times that best fit both, found by dynamic programming (Ellis, "Beat tracking by dynamic
programming", 2007): each beat falls where the sound rises, about one beat length after the one before. The
first of each bar is the beat, of every four, under which the sound rises most.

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
    times = [round(float(k * step), 4) for k in picks]
    near = [float(rise[max(0, k - 1): k + 2].max()) for k in picks]
    mean = float(np.mean(near)) if near else 1.0
    level = [float(loud[min(len(loud) - 1, k): min(len(loud), k + int(period))].mean()) if k < len(loud) else 0.0
             for k in picks]
    top = max(level) if level else 1.0
    # The bar's first beat: of the four ways to count four, the one whose beats rise most.
    if len(picks) >= 8:
        phase = max(range(4), key=lambda p: sum(near[p::4]) / max(1, len(near[p::4])))
    else:
        phase = 0
    return Beats(tempo=round(60.0 / (period * step), 2), times=times, downbeats=times[phase::4],
                 strength=[round(n / (mean or 1.0), 3) for n in near], loud=[round(v / (top or 1.0), 3) for v in level],
                 seconds=round(len(samples) / rate, 3))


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


def start_for(beats: Beats, length: float) -> float:
    """Where in the music a reel `length` seconds long should start: on the first beat of a bar, at the
    earliest stretch that is near the loudest the music gets for that long (past a quiet opening)."""
    if not beats.downbeats:
        return 0.0
    usable = [d for d in beats.downbeats if d + length <= beats.seconds + 0.5] or beats.downbeats[:1]

    def level(start: float) -> float:
        inside = [v for t, v in zip(beats.times, beats.loud) if start <= t < start + length]
        return sum(inside) / len(inside) if inside else 0.0

    levels = [(level(d), d) for d in usable]
    best = max(v for v, _ in levels)
    return next(d for v, d in levels if v >= best * 0.85)
