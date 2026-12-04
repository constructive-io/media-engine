"""Where exactly each cut goes.

A filler comes out with the right amount of pause left round it. Taken out of
"important, um, mostly", the two pauses either side of the um would add up to one
pause too long, so the join leaves the speaker's own pause (their median, kept within
0.15–0.25 s, longer at the end of a sentence) and never tightens what was already tight.

The ends of the cut are found in the sound, not in the word timings (the acoustic model
marks a word's end early and its start late, and in a hall a word rings on): the out-point
goes where the word before has fallen quiet, the in-point where the next word starts to
sound, less the share of the pause left on that side, so the pause is real quiet.

Often there is no quiet: "careful-um" is said as one sound. Then the cut goes where the
word runs into the filler, and the word is let ring out (`ring`): the sound after the
out-point dies away over RING_S, as it would in the room, instead of stopping dead.
Where the next word is sounding too ("like a- kind of a"), the in-point is moved a few
milliseconds to where the two waveforms are in step (`voiced`), and crossfaded longer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

import numpy as np

from .decide import Edit
from .transcript import Token

#: Never closer than this to a word kept, on each side.
KEEP_AFTER_WORD = 0.08  # the acoustic model marks a word's end early: its tail is kept
KEEP_BEFORE_WORD = 0.035
SNAP_S = 0.03
#: Above the room by this much, somebody is sounding.
VOICE_DB = 15.0
#: How long a word cut while it sounds takes to die away.
RING_S = 0.09
#: Where both sides sound, the in-point may move this far to be in step, and the crossfade is this long.
STEP_S = 0.006
VOICED_CROSSFADE = 0.035
#: The most pause a cut leaves after a sentence, and inside one.
SENTENCE_PAUSE = 0.6
PHRASE_PAUSE = 0.3


@dataclass
class Cut:
    """One stretch of the recording taken out, in its seconds, and what it was for."""

    start: float
    end: float
    edits: list[int]  # indexes into the list of edits
    #: The words kept either side, for the listening back.
    word_before: int | None = None
    word_after: int | None = None
    crossfade: float = 0.020
    #: The word before is still sounding at the out-point: let it die away rather than stop.
    ring: bool = False
    #: Sound on both sides of the join: the in-point is in step with the out-point.
    voiced: bool = False
    notes: list[str] = field(default_factory=list)
    #: Sides where the word and the filler are one sound: the word wins and the join stays.
    locked: list[str] = field(default_factory=list)

    @property
    def length(self) -> float:
        return self.end - self.start

    def json(self) -> dict:
        out = asdict(self)
        out["start"], out["end"] = round(self.start, 4), round(self.end, 4)
        return out


def speaker_pause(tokens: Sequence[Token]) -> float:
    words = [t for t in tokens if t.kind == "word"]
    gaps = [b.start - a.end for a, b in zip(words, words[1:]) if 0.08 < b.start - a.end < 1.0]
    return float(np.clip(np.median(gaps), 0.15, 0.25)) if gaps else 0.2


def plan(tokens: Sequence[Token], edits: Sequence[Edit], chosen: Sequence[int], sound: np.ndarray, rate: int,
         *, gap: float | None = None, crossfade: float = 0.020) -> list[Cut]:
    """The cuts that take out the chosen edits."""
    pause = gap if gap is not None else speaker_pause(tokens)
    removed: set[int] = set()
    for n in chosen:
        removed.update(edits[n].tokens)
    words = [(i, t) for i, t in enumerate(tokens) if t.kind == "word" and i not in removed]
    starts = [t.start for _, t in words]

    # Edits with no kept word between them become one cut.
    spans = sorted((edits[n].start, edits[n].end, n) for n in chosen)
    groups: list[list] = []
    last_k = None
    for s, e, n in spans:
        k = int(np.searchsorted(starts, s))
        if groups and (k == last_k or s <= groups[-1][1] + 0.03):
            groups[-1][1] = max(groups[-1][1], e)
            groups[-1][2].append(n)
        else:
            groups.append([s, e, [n]])
        last_k = k

    # One mono copy for every edge, not one per edge: a long recording has hundreds.
    mono = sound.mean(1) if sound.ndim > 1 else sound
    level = _level(mono, rate)
    db = 10 * np.log10(level + 1e-12)
    room = float(np.percentile(db, 10))
    cuts: list[Cut] = []
    for s, e, ns in groups:
        k = int(np.searchsorted(starts, s))
        before = words[k - 1] if k else None
        after = words[k] if k < len(words) else None
        while after and after[1].start < e - 0.01:  # a kept word inside the span: stop short of it
            e = after[1].start
            after = words[k + 1] if k + 1 < len(words) else None
            break
        pe = before[1].end if before else 0.0
        nx = after[1].start if after else len(sound) / rate
        only_pause = all(edits[n].kind == "pause" for n in ns)
        if only_pause or before is None or after is None:
            # A pause, or the lead-in or tail of the clip: only what was chosen comes out.
            a, b = s, e
        else:
            lg, rg = max(0.0, s - pe), max(0.0, nx - e)
            sentence = bool(before and before[1].text.rstrip().endswith((".", "?", "!")))
            # The longer of the two pauses either side, as the speaker paused there, but no
            # longer than a pause ought to be, and no shorter than their own.
            cap = SENTENCE_PAUSE if sentence else PHRASE_PAUSE
            leave = min(lg + rg, max(pause, min(max(lg, rg), cap)))
            if lg + rg > 0:
                keep_l = leave * lg / (lg + rg)
            else:
                keep_l = 0.0
            keep_l = max(keep_l, min(lg, KEEP_AFTER_WORD))
            keep_r = max(leave - keep_l, min(rg, KEEP_BEFORE_WORD))
            a, b = min(s, pe + keep_l), max(e, nx - keep_r)
            # Never into a kept word.
            a, b = max(a, pe), min(b, nx)
        ring = voiced = False
        if not (only_pause or before is None or after is None):
            gone = [tokens[i] for n in ns for i in edits[n].tokens if tokens[i].kind == "word"]
            a, b, ring, voiced = _edges(db, room, pe, s, e, nx, leave, keep_l,
                                        min((t.start for t in gone), default=None),
                                        max((t.end for t in gone), default=None))
        else:
            a = _quietest(level, rate, a, lo=max(pe, a - SNAP_S), hi=min(a + SNAP_S, s + 0.02 if not only_pause else a + SNAP_S))
            b = _quietest(level, rate, b, lo=max(e - 0.02 if not only_pause else b - SNAP_S, b - SNAP_S), hi=min(nx, b + SNAP_S))
        a = _zero(mono, rate, a)
        b = _in_step(mono, rate, a, b) if voiced else _zero(mono, rate, b)
        # Snapping and matching move an edge a few milliseconds: never into a kept word.
        if before is not None:
            a = max(a, pe)
        if after is not None:
            b = min(b, nx)
        if b - a < 0.03:
            continue
        if cuts and a < cuts[-1].end + 0.03:  # never two cuts that touch: one
            cuts[-1].end = max(cuts[-1].end, b)
            cuts[-1].edits += ns
            cuts[-1].word_after = after[0] if after else None
            continue
        cuts.append(Cut(a, b, ns, before[0] if before else None, after[0] if after else None,
                        VOICED_CROSSFADE if voiced else crossfade, ring=ring, voiced=voiced))
    return cuts


def _sounding(db: np.ndarray, room: float, t: float) -> bool:
    i = int(t * 1000)
    return 0 <= i < len(db) and db[i] - room > VOICE_DB


def _edges(db: np.ndarray, room: float, pe: float, s: float, e: float, nx: float,
           leave: float, keep_l: float, first_word: float | None = None,
           last_word: float | None = None) -> tuple[float, float, bool, bool]:
    """The out- and in-point of a cut between kept words, from the sound.

    `pe` and `nx` are where the acoustic model puts the end of the word before and the
    start of the word after; `s`, `e` the stretch to take out; `leave` the pause wanted.
    `first_word`, `last_word`: where the first word taken out starts and the last ends, if
    words are taken out. A filler's edges may be cut a little into; a word's never: a
    stop inside a word ("li-ke", "basica-lly") is a moment of quiet that is not a gap.
    """
    ms = lambda t: int(round(t * 1000))  # noqa: E731
    loud = db - room > VOICE_DB
    # The word before falls quiet: the first 15 ms of quiet after its end, before the filler is well under way.
    off = None
    latest = first_word - 0.02 if first_word is not None else s + 0.02
    earliest = last_word + 0.02 if last_word is not None else max(s, e - 0.08)
    for i in range(ms(pe), ms(max(pe, latest + 0.01))):
        if i + 15 <= len(loud) and not loud[i:i + 15].any():
            off = i / 1000
            break
    # The word after starts to sound: back from where the model puts it, to the start of that sound.
    on = nx
    i = ms(nx)
    while i > ms(max(e - 0.02, pe)) and i - 1 < len(loud) and loud[i - 1]:
        i -= 1
    on = min(nx, i / 1000)
    # The filler falls quiet.
    q = None
    for i in range(ms(earliest), ms(on)):
        if i + 10 <= len(loud) and not loud[i:i + 10].any():
            q = i / 1000
            break
    voiced = q is None or on - q < 0.01
    if off is not None:
        # Quiet after the word: out a little into it, the hall's echo let fade naturally.
        a = off + min(keep_l, 0.06, max(0.0, latest - off))
        ring = False
        left = a - off
    else:
        # Said as one sound: out half way between the word kept and the first taken out (the
        # model marks each near its middle, so either edge alone cuts into one of them), the word let ring out.
        a = max(pe + 0.02, min((pe + s) / 2, e - 0.03, latest))
        ring = True
        left = RING_S
    if voiced:
        # Half way between the last word taken out and the next kept, likewise.
        b = max((e + nx) / 2, a + 0.03, earliest if last_word is not None else 0.0)
    else:
        want = max(0.02, leave - left)
        b = max(q, on - want, earliest if last_word is not None else 0.0)
    return a, b, ring, voiced


def _in_step(sound: np.ndarray, rate: int, a: float, b: float) -> float:
    """The in-point moved, by up to STEP_S, to where the sound after it is most like the sound after `a`."""
    mono = sound.mean(1) if sound.ndim > 1 else sound
    w, d = int(0.012 * rate), int(STEP_S * rate)
    ia, ib = int(a * rate), int(b * rate)
    ref = mono[ia: ia + w]
    if len(ref) < w or ib - d < 0 or ib + d + w > len(mono):
        return b
    best, at = -2.0, ib
    for k in range(ib - d, ib + d + 1):
        seg = mono[k: k + w]
        c = float(np.dot(ref, seg) / (np.linalg.norm(ref) * np.linalg.norm(seg) + 1e-9))
        if c > best:
            best, at = c, k
    return at / rate


def _level(sound: np.ndarray, rate: int) -> np.ndarray:
    """Loudness every millisecond, over a 10 ms window."""
    mono = sound.mean(1) if sound.ndim > 1 else sound
    hop = rate // 1000
    n = len(mono) // hop
    power = (mono[: n * hop].reshape(n, hop) ** 2).mean(1)
    kernel = np.ones(10) / 10
    return np.convolve(power, kernel, mode="same")


def _quietest(level: np.ndarray, rate: int, at: float, *, lo: float, hi: float) -> float:
    lo_i, hi_i = int(lo * 1000), int(hi * 1000)
    if hi_i - lo_i < 2:
        return at
    seg = level[max(0, lo_i): min(len(level), hi_i)]
    if not len(seg):
        return at
    # Quietest, preferring the planned point when it is nearly as quiet.
    here = int(at * 1000) - max(0, lo_i)
    best = int(np.argmin(seg))
    if 0 <= here < len(seg) and seg[here] <= seg[best] * 1.5:
        return at
    return (max(0, lo_i) + best) / 1000


def _zero(sound: np.ndarray, rate: int, at: float, within: float = 0.002) -> float:
    mono = sound.mean(1) if sound.ndim > 1 else sound
    i = int(at * rate)
    w = int(within * rate)
    seg = mono[max(0, i - w): i + w]
    if len(seg) < 2:
        return at
    crossings = np.where(np.signbit(seg[:-1]) != np.signbit(seg[1:]))[0]
    if not len(crossings):
        return at
    best = crossings[np.argmin(np.abs(crossings - (i - max(0, i - w))))]
    return (max(0, i - w) + best) / rate


def kept(cuts: Sequence[Cut], total: float) -> list[tuple[float, float]]:
    """The stretches left, in the recording's seconds."""
    out, at = [], 0.0
    for c in sorted(cuts, key=lambda c: c.start):
        if c.start > at:
            out.append((at, c.start))
        at = max(at, c.end)
    if at < total:
        out.append((at, total))
    return out


def to_output(t: float, cuts: Sequence[Cut]) -> float:
    """Where a moment of the recording lands in the cut."""
    removed = sum(min(c.end, t) - c.start for c in cuts if c.start < t)
    return t - removed


#: The shortest a shot may be, in seconds: a stretch kept between two joins that is shorter shows as a flash.
SHORTEST_SHOT = 1.0


def shot_lengths(cuts: Sequence[Cut], total: float) -> dict:
    """How many joins the cuts make, and how long the shortest stretch kept between them (or beside the clip's
    start or end) is."""
    spans = kept(cuts, total)
    joins = sum(1 for c in cuts if 0.0 < c.start and c.end < total)
    lengths = [b - a for a, b in spans] if cuts else []
    return {"joins": joins, "shortest": round(min(lengths), 3) if lengths else None,
            "under_a_second": sum(1 for n in lengths if n < 1.0)}


def steady(cuts: list[Cut], tokens: Sequence[Token], total: float, shortest: float = SHORTEST_SHOT, *,
           keep=lambda cut: False, join: bool = True, room: Sequence[tuple[float, float]] = (),
           loud=lambda a, b: False, stuck: set | None = None) -> list[dict]:
    """Every shot at least `shortest` seconds long, the cuts changed in place; what was changed, in order.

    A stretch kept between two cuts with nothing said in it (a breath between two ums) is cut out with them, as
    one cut (`join`), and so is the clip's first or last moment beside a cut. Not when it is the room (`room`:
    laughter or applause kept, as (start, end)) or something can be heard in it (`loud(start, end)`): what
    nobody said may still be worth hearing. Otherwise a short shot is joined to the one beside it by putting
    back the shorter of the cuts either side: a short filler left in is better than a flash in the picture. A
    cut `keep` says must stay (asked for by name or in the script) is never put back; a shot it leaves short is
    told once, however often this is run with the same `stuck`."""
    changed: list[dict] = []
    stuck = set() if stuck is None else stuck
    eps = 1e-6
    while True:
        order = sorted(cuts, key=lambda c: c.start)
        short = [(b - a, a, b) for a, b in kept(order, total)
                 if b - a < shortest and (round(a, 4), round(b, 4)) not in stuck]
        if not order or not short:
            return changed
        _, a, b = min(short)
        # The cuts either side: the last to end where the shot starts, the first to start where it ends; none at
        # the clip's own start or end.
        before = max((c for c in order if c.end <= a + eps), key=lambda c: c.end, default=None) if a > eps else None
        after = min((c for c in order if c.start >= b - eps), key=lambda c: c.start, default=None) \
            if b < total - eps else None
        said = [t for t in tokens if a < (t.start + t.end) / 2 < b]
        heard = any(x < b and a < y for x, y in room) or loud(a, b)
        what = {"at": round(a, 3), "shot": round(b - a, 3)}
        if not said and not heard and join and (before is not None or after is not None):
            if before is not None and after is not None:
                before.end, before.edits = after.end, before.edits + after.edits
                before.word_after, before.voiced = after.word_after, after.voiced
                before.crossfade = max(before.crossfade, after.crossfade)
                before.notes.append(f"joined with the next cut: the {b - a:.2f}s between them held no word")
                cuts.remove(after)
                changed.append({**what, "how": "cut with the cuts either side: nothing is said in it"})
            elif before is not None:
                before.end = total
                changed.append({**what, "how": "cut with the cut before: the clip's last moment, nothing said"})
            else:
                after.start = 0.0
                changed.append({**what, "how": "cut with the cut after: the clip's first moment, nothing said"})
            continue
        sides = [c for c in (before, after) if c is not None and not keep(c)]
        if not sides:
            stuck.add((round(a, 4), round(b, 4)))
            changed.append({**what, "how": "left short: the cuts either side were asked for"})
            continue
        back = min(sides, key=lambda c: c.length)
        cuts.remove(back)
        changed.append({**what, "how": f"put back the {back.length:.2f}s cut {'before' if back is before else 'after'} it",
                        "put_back": {"start": round(back.start, 3), "end": round(back.end, 3)}, "edits": list(back.edits)})
