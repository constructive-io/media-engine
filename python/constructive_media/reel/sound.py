"""Whether someone is talking in a clip, from its sound: a reel is for the music, a talk is for a short.

A clip of someone talking to the camera looks like good footage: a held camera, a sharp face, good light.
What gives it away is the sound. Speech rises and falls with its syllables, three to seven times a second,
and drops between words; it sits in the voice's band (300 to 3400 hertz). Music, a crowd and a room hum
are steadier, or rise and fall with the beat, about twice a second. So each half second is heard over the
two seconds around it and given three numbers, each 0 to 1:

- `syllables`: how much of the voice band's rise and fall is at the pace of syllables;
- `band`: how much of the sound is in the voice's band;
- `gaps`: how much of the time the voice band drops well below its loudest, as between words.

And `near`, how far the voice band stands above the clip's own quietest, in decibels: a voice close to the
microphone, not a crowd across the room. `speech` puts the band, the gaps and the nearness together; the pace
of syllables is kept for the record (at a party it told talk from chatter no better than chance). No model is
run; it is arithmetic on the samples, with numpy.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: Samples a second the sound is read at, and each look's step and size in samples (10 ms and 32 ms).
RATE, HOP, SIZE = 16000, 160, 512
#: The voice's band, in hertz.
VOICE = (300.0, 3400.0)
#: The pace of syllables, rises a second, and the whole range of rise and fall looked at.
SYLLABLES, PACES = (3.0, 7.0), (0.5, 12.0)
#: Each half second is heard over this many seconds around it.
AROUND = 2.0
#: A step, in seconds.
STEP = 0.5
#: How far below the loudest a look must fall to count as a gap between words, in decibels.
GAP_DB = 15.0


def heard(path: str | Path, seconds: float | None = None) -> list[dict[str, float]]:
    """Each STEP of a clip's sound, from its start: `syllables`, `band`, `gaps` and `near` (see the module).
    Nothing for a clip with no sound."""
    import numpy as np

    try:
        raw = b"".join(ffmpeg.samples(path, rate=RATE))
    except ffmpeg.FfmpegError:
        return []
    if len(raw) < SIZE * 8:
        return []
    samples = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    return listen(samples, seconds=seconds)


def listen(samples: Any, rate: int = RATE, *, seconds: float | None = None) -> list[dict[str, float]]:
    """`heard`, for samples already read (one channel, -1 to 1, at RATE)."""
    import numpy as np

    count = 1 + max(0, (len(samples) - SIZE) // HOP)
    if count < 8:
        return []
    looks = np.lib.stride_tricks.as_strided(samples, shape=(count, SIZE), strides=(samples.strides[0] * HOP,
                                                                                    samples.strides[0]))
    pitches = np.fft.rfftfreq(SIZE, 1.0 / rate)
    voice = (pitches >= VOICE[0]) & (pitches <= VOICE[1])
    window = np.hanning(SIZE).astype(np.float32)
    in_band = np.zeros(count)
    whole = np.zeros(count)
    for first in range(0, count, 4096):    # a piece at a time: an hour is not held at once
        power = np.abs(np.fft.rfft(looks[first:first + 4096] * window, axis=1)) ** 2
        in_band[first:first + len(power)] = power[:, voice].sum(axis=1)
        whole[first:first + len(power)] = power.sum(axis=1)
    level = 10.0 * np.log10(in_band + 1e-10)
    floor = float(np.percentile(level, 10))
    pace = rate / HOP                       # looks a second
    reach = int(round(AROUND * pace / 2))
    step = int(round(STEP * pace))
    steps = int(math.ceil((seconds if seconds is not None else len(samples) / rate) / STEP))
    out = []
    for k in range(steps):
        middle = int(round((k + 0.5) * step))
        a, b = max(0, middle - reach), min(count, middle + reach)
        if b - a < pace:                    # less than a second of sound here
            out.append({"syllables": 0.0, "band": 0.0, "gaps": 0.0, "near": 0.0})
            continue
        part = level[a:b]
        moving = part - part.mean()
        spectrum = np.abs(np.fft.rfft(moving * np.hanning(len(moving)))) ** 2
        rates = np.fft.rfftfreq(len(moving), 1.0 / pace)
        paced = spectrum[(rates >= SYLLABLES[0]) & (rates <= SYLLABLES[1])].sum()
        every = spectrum[(rates >= PACES[0]) & (rates <= PACES[1])].sum()
        loudest = float(np.percentile(part, 95))
        out.append({"syllables": round(float(paced / every) if every > 0 else 0.0, 3),
                    "band": round(float(in_band[a:b].sum() / (whole[a:b].sum() + 1e-10)), 3),
                    "gaps": round(float((part < loudest - GAP_DB).mean()), 3),
                    "near": round(loudest - floor, 1)})
    return out


#: Ramps (from, to) over which each number counts as speech: the share in the voice's band, the gaps, and how
#: far the voice stands above the clip's quietest (decibels: close to the microphone, not across the room).
BAND, GAPS, NEAR = (0.6, 0.85), (0.15, 0.35), (16.0, 24.0)


def speech(band: float, gaps: float, near: float) -> float:
    """How surely a stretch is someone talking close to the microphone, 0 to 1, from its sound's numbers:
    most of the sound in the voice's band, gaps as between words, and the voice well above the room. Music
    fills the gaps; a crowd across the room is not near. A laugh or a shout at a party passes too, so one
    stretch of speech says little: a talk is speech kept up (`scouting.steps`)."""
    def ramp(value: float, low_high: tuple[float, float]) -> float:
        low, high = low_high
        return min(max((value - low) / (high - low), 0.0), 1.0)

    return ramp(band, BAND) * ramp(gaps, GAPS) * ramp(near, NEAR)
