"""Checks made on the sound of a rendered line, and the mending of its edges.

A transcriber tidies what it hears. It writes a stuttered word once and
finishes a word that was cut off, so a line can read perfectly and sound
wrong. These listen to the sound itself.

Sound is one channel of floats from -1 to 1, with its rate.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

#: The rate `repeats` is tuned at.
LISTENING_RATE = 16_000

TEXT = "text"
#: Seconds two pieces of speech are faded across each other where `join` meets them.
CROSSFADE = 0.03


@dataclass(frozen=True)
class Repeat:
    """Two moments of a sound that are nearly the same sound."""

    first_s: float
    second_s: float
    gap_s: float
    similarity: float


def repeats(samples: Any, rate: int = LISTENING_RATE, *, window: float = 0.15, least_gap: float = 0.03,
            most_gap: float = 0.5, least_similarity: float = 0.90, floor: float = 0.01,
            hop: float = 0.01) -> list[Repeat]:
    """Moments that come again within half a second, the most alike first.

    A stutter is the same sound twice in quick succession. Each window of the
    sound is laid over the ones just after it, sample against sample, and a
    pair that agree almost exactly is a repeat. Nobody says a syllable the
    same way twice down to the sample; a model that stutters does. Windows
    too quiet to hold speech are not looked at.
    """
    import numpy as np

    samples = np.asarray(samples, dtype=np.float32)
    width, step = int(window * rate), max(1, int(hop * rate))
    if len(samples) < width * 2:
        return []
    windows = np.lib.stride_tricks.sliding_window_view(samples, width)[:len(samples) - width:step]
    heard = np.sqrt(np.square(windows).mean(axis=1)) >= floor
    centred = windows - windows.mean(axis=1, keepdims=True)
    size = np.linalg.norm(centred, axis=1)
    usable = heard & (size >= 1e-6)
    found = []
    for apart in range(1, len(windows)):
        gap = apart * step / rate
        if gap < least_gap:
            continue
        if gap > most_gap:
            break
        both = usable[:-apart] & usable[apart:]
        if not both.any():
            continue
        firsts = np.flatnonzero(both)
        alike = np.einsum("ij,ij->i", centred[firsts], centred[firsts + apart]) / (size[firsts] * size[firsts + apart])
        for first, score in zip(firsts[alike >= least_similarity].tolist(), alike[alike >= least_similarity].tolist()):
            found.append(Repeat(first * step / rate, (first + apart) * step / rate, gap, float(score)))
    return sorted(found, key=lambda repeat: (-repeat.similarity, repeat.first_s, repeat.second_s))


def stutter(samples: Any, rate: int = LISTENING_RATE, **how: Any) -> Repeat | None:
    """The clearest repeat in a sound, or None when there is none."""
    found = repeats(samples, rate, **how)
    return found[0] if found else None


#: How a line ended: it died away, it may have been stopped, or it was stopped.
ENDED = "ended"
UNSURE = "unsure"
STOPPED = "stopped"


@dataclass(frozen=True)
class Ending:
    """How a line ended: `state`, how loud its last moment was and how loud the moment before it, in dB."""

    state: str
    end_db: float
    before_db: float


def _level(samples: Any) -> float:
    """How loud a stretch is taken all together (its RMS), in dB under the top of the scale."""
    import numpy as np

    if not len(samples):
        return -120.0
    return max(-120.0, 20 * math.log10(max(float(np.sqrt(np.square(samples, dtype=np.float64).mean())), 1e-6)))


def ending(samples: Any, rate: int, *, last: float = 0.05, before: float = 0.1, stopped: float = -36.0,
           unsure: float = -45.0, speaking: float = -40.0, silence: float = -90.0) -> Ending:
    """How a line ended: whether it stops in the middle of a sound.

    Speech dies away: the last twentieth of a second of a line that ended is
    breath and room, 60 dB or more under the top of the scale. A line that
    was stopped is still speech there. So the digital silence a model may
    pad a line with is dropped, and the last twentieth of a second is
    measured, all of it together and not its loudest sample. Above -36 dB
    after a tenth of a second that was speech (above -40 dB), the line was
    stopped. From -45 to -36 dB nobody can say without hearing it: that is
    `UNSURE`, something to listen to and nothing to say a line again for.

    The levels are a line's own, before anything brings a mix to its
    loudness, and suit most voices: a line said for a script is judged by
    the ones the settings give (`Settings.listen`), for a voice model that
    is quieter or louder. A line is judged however short it is, so long as it holds both
    stretches (0.15 seconds of sound); whether one word may fairly end loud
    is for whoever knows the words. The levels given are rounded; the ones
    judged are not.
    """
    import numpy as np

    sound = np.asarray(samples, dtype=np.float32)
    sounding = np.flatnonzero(np.abs(sound) > 10 ** (silence / 20.0))
    if not len(sounding):
        return Ending(ENDED, -120.0, -120.0)
    sound = sound[:int(sounding[-1]) + 1]
    tail, lead = max(1, int(rate * last)), max(1, int(rate * before))
    end_db, before_db = _level(sound[-tail:]), _level(sound[-(tail + lead):-tail])
    if len(sound) < tail + lead or before_db <= speaking or end_db <= unsure:
        state = ENDED
    else:
        state = STOPPED if end_db > stopped else UNSURE
    return Ending(state, round(end_db, 1), round(before_db, 1))


def cut_off(samples: Any, rate: int, **how: Any) -> tuple[bool, float]:
    """Whether a line stops in the middle of a sound, and how loud its last moment is in dB: see `ending`."""
    found = ending(samples, rate, **how)
    return found.state == STOPPED, found.end_db


def quiets(samples: Any, rate: int, *, least: float = 0.2, under: float = -45.0,
           frame: float = 0.02, step: float = 0.005) -> list[tuple[float, float]]:
    """Where a line goes quiet in the middle of itself: each as (when, for how long), in seconds.

    A fiftieth of a second of the line is quiet when all of it together is
    under -45 dB. That fiftieth is moved along the line a two-hundredth of a
    second at a time, so a quiet is found wherever it begins, and what the
    quiet ones cover between them is one quiet. One that lasts a fifth of a
    second or longer, to within the step it is measured in, is given. The
    quiet a line begins with and the one it ends on are not in the middle of
    it and are left out. How long and how quiet are the settings' too.
    """
    import numpy as np

    sound = np.asarray(samples, dtype=np.float32)
    width = max(1, int(rate * step))
    across = max(1, round(frame / step))
    steps = len(sound) // width
    if steps < across:
        return []
    power = np.square(sound[:steps * width], dtype=np.float64).reshape(steps, width).mean(axis=1)
    quiet = np.convolve(power, np.ones(across) / across, mode="valid") < 10 ** (under / 10.0)
    found, began = [], None
    for at, hushed in enumerate(quiet.tolist()):
        if hushed and began is None:
            began = at
        elif not hushed and began is not None:
            # One that began the line (began == 0) is not in the middle; one that ends it never gets here.
            # The last quiet fiftieth began a step before `at` and reaches `across` steps on from there.
            seconds = (at - 1 + across - began) * width / rate
            if began > 0 and seconds >= least - width / rate - 1e-9:
                found.append((round(began * width / rate, 3), round(seconds, 3)))
            began = None
    return found


def clean_start(samples: Any, rate: int, *, most_cut: float = 0.04, fade: float = 0.015,
                quiet: float = -40.0, dip: float = -18.0) -> Any:
    """A line with the quiet before it gone, a click at its start cut away, and a short fade in.

    Speech models often begin with a click: a burst a few thousandths of a
    second long, then a drop, then the voice. It is cut only when it is
    there, which is when the sound falls 18 dB under the burst within the
    first 40 thousandths of a second. A line that begins with a hard
    consonant has no such drop and keeps every sample.

    Do this once to a line. Done again, it looks for a click in what is
    already clean and may find the start of a word.
    """
    import numpy as np

    line = np.array(samples, dtype=np.float32)
    if not len(line) or float(np.abs(line).max()) <= 0:
        return line
    loud = np.abs(line)
    over = loud > (10 ** (quiet / 20.0)) * float(loud.max())
    line = line[int(np.argmax(over)):] if over.any() else line
    if len(line) < 2:
        return line
    width = max(1, int(rate * 0.005))
    frames = len(line) // width
    outline = (np.abs(line[:frames * width]).reshape(frames, width).max(axis=1) if frames
               else np.array([float(np.abs(line).max())]))
    look = outline[:max(1, int(rate * most_cut) // width) + 1]
    if len(look) >= 3 and float(look.max()) > 0:
        under = float(look.max()) * (10 ** (dip / 20.0))
        after = np.flatnonzero(look[int(np.argmax(look)) + 1:] < under)
        if len(after):
            line = line[min((int(np.argmax(look)) + 1 + int(after[0])) * width, len(line) - 1):]
    rise = int(rate * fade)
    if len(line) > rise > 0:
        line[:rise] *= np.linspace(0.0, 1.0, rise, dtype=np.float32)
    return line


def start_level(samples: Any, rate: int, *, head: float = 0.02) -> float:
    """How loud the first fiftieth of a second is against the loudest moment, in dB."""
    import numpy as np

    loud = np.abs(np.asarray(samples, dtype=np.float32))
    first = loud[:int(rate * head)]
    if not len(first) or float(loud.max()) <= 0:
        return -120.0
    return 20 * math.log10(max(float(first.max()), 1e-9) / float(loud.max()))


def starts(pieces: Sequence[tuple[str, Any]], rate: int, *, crossfade: float = CROSSFADE) -> list[float]:
    """Where each piece starts once `join` has put them end to end, in seconds."""
    placed: list[float] = []
    before, length = None, 0
    for kind, samples in pieces:
        size = len(samples)
        over = min(int(rate * crossfade), length, size) if before == kind == TEXT else 0
        placed.append((length - over) / rate)
        length += size - over
        before = kind
    return placed


def join(pieces: Iterable[tuple[str, Any]], rate: int, *, crossfade: float = CROSSFADE) -> Any:
    """Pieces of one line put end to end.

    Each piece is `(kind, samples)`. Where speech meets speech the two are
    faded across each other for a thirtieth of a second, which hides the
    small jump between two renderings of one voice. Where either side is
    anything else, a pause or a sound, they are simply put together: a fade
    into quiet would shorten the pause.
    """
    import numpy as np

    pieces = [(kind, np.asarray(samples, dtype=np.float32)) for kind, samples in pieces]
    if not pieces:
        raise ValueError("there is nothing to join")
    before, whole = pieces[0]
    for kind, samples in pieces[1:]:
        over = min(int(rate * crossfade), len(whole), len(samples)) if before == kind == TEXT else 0
        if over > 0:
            along = np.linspace(0.0, 1.0, over, dtype=np.float32)
            seam = whole[-over:] * np.sqrt(1.0 - along) + samples[:over] * np.sqrt(along)
            whole = np.concatenate([whole[:-over], seam, samples[over:]])
        else:
            whole = np.concatenate([whole, samples])
        before = kind
    return whole
