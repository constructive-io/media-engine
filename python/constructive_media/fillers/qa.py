"""Listening back to the cut, the way `media say` listens back to a line it made.

`media say` makes a line, transcribes it, compares what was heard with what was meant,
and tries again when it is wrong. Here the cut is the line, and what was meant is the
edited transcript. Each join is asked:

- `chopped`   Is the word either side of it still all there? Two ways of knowing:
              *by its sound*: how much of the word's own energy, as it was in the
              recording, falls inside the cut; and *by ear*: Whisper is played the three
              seconds round the join in the cut, and the same words in the recording, and a
              word it heard in the recording but not in the cut was lost by the cut.
- `residual`  Is a filler still heard there? Verbatim Whisper on the same three seconds,
              and the acoustic model, with the words aligned to the cut.
- `click`     A burst of high frequencies right at the join.

A join with a problem is mended (`mend`) and the cut listened to again, up to three
rounds. What is still wrong then is put down for a person to hear.

And before and after every round, each cut is asked what it takes out (`taken`): the
acoustic model's letters inside it, in the recording. Every stretch of letters there has
to be an um, or a word that was meant to go. Anything else is a kept word being cut,
and the cut is put back whole (`put_back`): a filler left in is harmless, a word lost
changes what someone said. This is the check that caught every bad join by hand; Whisper
cannot do it, because its language model fills the gap in. The picture is judged
separately (`render.jumps`).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from math import gcd

import numpy as np

from . import asr
from .acoustic import FRAME_S, listen
from .align import align
from .media import LISTEN_RATE
from .plan import KEEP_AFTER_WORD, KEEP_BEFORE_WORD, Cut, to_output
from .transcript import WORD_ONSET_S, WORD_TAIL_S, Token
from .words import HEARD_AS_FILLER, norm, spoken

#: A word losing more than this share of its energy to a cut is chopped.
CHOPPED_SHARE = 0.08
CLICK_RATIO = 6.0
WINDOW_S = 1.6
NUDGE_S = 0.025


@dataclass
class Problem:
    join: int  # index into the cuts, in order
    kind: str  # chopped, residual, click
    side: str  # before, after, both
    detail: str
    at: float  # where in the cut, in seconds
    by: float = NUDGE_S  # how far the join should move to mend it


@dataclass
class Verdict:
    problems: list[Problem] = field(default_factory=list)
    word_error: float | None = None
    heard: str = ""
    #: Per join: Whisper's word error on the three seconds round it.
    local_error: dict[int, float] = field(default_factory=dict)

    def at(self, join: int) -> list[Problem]:
        return [p for p in self.problems if p.join == join]


def to_listen(sound: np.ndarray, rate: int) -> np.ndarray:
    from scipy.signal import resample_poly

    mono = sound.mean(1) if sound.ndim > 1 else sound
    g = gcd(rate, LISTEN_RATE)
    return resample_poly(mono, LISTEN_RATE // g, rate // g).astype(np.float32)


def check(cut_sound: np.ndarray, rate: int, cuts: Sequence[Cut], tokens: Sequence[Token], removed: set[int],
          source: np.ndarray, *, model: str, by_ear: bool = True) -> Verdict:
    cuts = sorted(cuts, key=lambda c: c.start)
    verdict = Verdict()
    joins = [to_output(c.start, cuts) for c in cuts]
    level = _level(source, rate)
    for j, (c, at) in enumerate(zip(cuts, joins)):
        for side, idx in (("before", c.word_before), ("after", c.word_after)):
            if idx is None:
                continue
            # A word's sound stops where the next thing heard (a filler, glued on) begins.
            bound = (tokens[idx + 1].start if idx + 1 < len(tokens) else None) if side == "before" else \
                (tokens[idx - 1].end if idx > 0 else None)
            share, overlap = _lost(level, tokens[idx], c, side, bound)
            if share > CHOPPED_SHARE:
                verdict.problems.append(Problem(j, "chopped", side,
                                                f"{share:.0%} of the sound of {tokens[idx].text!r} is in the cut",
                                                at, max(NUDGE_S, overlap + 0.01)))
        ratio = _click(cut_sound, rate, at)
        if ratio > CLICK_RATIO:
            verdict.problems.append(Problem(j, "click", "both", f"high frequencies {ratio:.1f}x the room's", at))
    x = to_listen(cut_sound, rate)
    _acoustic_residuals(verdict, x, cuts, joins, tokens, removed)
    if by_ear:
        _by_ear(verdict, x, to_listen(source, rate), cuts, joins, tokens, removed, model)
    return verdict


def _level(sound: np.ndarray, rate: int) -> np.ndarray:
    mono = sound.mean(1) if sound.ndim > 1 else sound
    hop = rate // 1000
    n = len(mono) // hop
    return (mono[: n * hop].reshape(n, hop) ** 2).mean(1)


def _lost(level: np.ndarray, word: Token, cut: Cut, side: str, bound: float | None = None) -> tuple[float, float]:
    """The share of a word's energy, tail or onset included, that the cut takes; and how far into it."""
    end = word.end + WORD_TAIL_S if bound is None or side != "before" else min(word.end + WORD_TAIL_S, max(word.end, bound))
    start = word.start - WORD_ONSET_S if bound is None or side != "after" else max(word.start - WORD_ONSET_S, min(word.start, bound))
    lo, hi = int(start * 1000), int(end * 1000)
    lo, hi = max(0, lo), min(len(level), hi)
    if hi <= lo:
        return 0.0, 0.0
    seg = level[lo:hi]
    peak = seg.max() + 1e-12
    # The word's sound ends (or begins) where it falls 30 dB below its loudest.
    end_i, start_i = int(word.end * 1000), int(word.start * 1000)
    if side == "before":
        tail = np.where(level[end_i:hi] < peak * 1e-3)[0]
        hi = end_i + int(tail[0]) if len(tail) else hi
    else:
        onset = np.where(level[lo:start_i][::-1] < peak * 1e-3)[0]
        lo = start_i - int(onset[0]) if len(onset) else lo
    seg = level[lo:hi]
    total = seg.sum() + 1e-12
    a, b = int(cut.start * 1000), int(cut.end * 1000)
    inside = level[max(lo, a): min(hi, b)].sum() if b > lo and a < hi else 0.0
    overlap = (min(hi, b) - max(lo, a)) / 1000 if b > lo and a < hi else 0.0
    return float(inside / total), max(0.0, overlap)


def _click(sound: np.ndarray, rate: int, at: float) -> float:
    mono = sound.mean(1) if sound.ndim > 1 else sound
    hf = np.abs(np.diff(mono))
    i, w, ctx = int(at * rate), int(0.0015 * rate), int(0.06 * rate)
    here = hf[max(0, i - w): i + w]
    around = np.concatenate([hf[max(0, i - ctx): max(0, i - 4 * w)], hf[i + 4 * w: i + ctx]])
    if not len(here) or not len(around):
        return 0.0
    return float(here.max() / (np.percentile(around, 99) + 1e-6))


def _left_in(cuts, tokens, removed) -> list[tuple[float, float]]:
    return [(to_output(t.start, cuts), to_output(t.end, cuts)) for i, t in enumerate(tokens)
            if t.kind == "filler" and i not in removed]


def _acoustic_residuals(verdict, x, cuts, joins, tokens, removed) -> None:
    heard = listen(x)
    keep = [t for i, t in enumerate(tokens) if t.kind == "word" and i not in removed]
    placed = [(t, to_output(t.start, cuts), to_output(t.end, cuts)) for t in keep]
    left = _left_in(cuts, tokens, removed)
    for p in asr.pieces(x):
        mine = [t for t, s, e in placed if p.start <= (s + e) / 2 < p.end]
        lo, hi = int(p.start / FRAME_S), min(heard.frames, int(p.end / FRAME_S))
        for f in align(heard, [t.text for t in mine], (lo, hi)):
            if f.kind != "filler" or f.end - f.start < 0.08 or f.against_blank < 2.0:
                continue
            if heard.voiced[int(f.start / FRAME_S): int(f.end / FRAME_S) + 1].mean() < 0.5:
                continue
            if any(s < f.end + 0.1 and e > f.start - 0.1 for s, e in left):
                continue
            for j, at in enumerate(joins):
                if f.start - 0.3 <= at <= f.end + 0.3:
                    side = "before" if (f.start + f.end) / 2 < at else "after"
                    by = (at - f.start) if side == "before" else (f.end - at)
                    verdict.problems.append(Problem(j, "residual", side, f"the acoustic model still hears a filler "
                                                    f"{f.start:.2f}-{f.end:.2f}s", at, max(NUDGE_S, by + 0.01)))


def _fuzzy(a: str, b: str) -> bool:
    return a == b or (len(a) > 3 and SequenceMatcher(None, a, b).ratio() >= 0.75)


def _by_ear(verdict, x, xs, cuts, joins, tokens, removed, model) -> None:
    keep = [(i, t) for i, t in enumerate(tokens) if t.kind == "word" and i not in removed]
    total_out, total_src = len(x) / LISTEN_RATE, len(xs) / LISTEN_RATE
    out_win, src_win, expected = [], [], []
    for at in joins:
        lo, hi = max(0.0, at - WINDOW_S), min(total_out, at + WINDOW_S)
        words = [(i, t) for i, t in keep if to_output(t.start, cuts) >= lo and to_output(t.end, cuts) <= hi]
        expected.append(words)
        out_win.append(asr.Piece(lo, hi))
        if words:
            src_win.append(asr.Piece(max(0.0, words[0][1].start - 0.1), min(total_src, words[-1][1].end + 0.1)))
        else:
            src_win.append(asr.Piece(0.0, 0.1))
    heard_out = asr.transcribe_each(x, out_win, model=model, prompt=None)
    heard_src = asr.transcribe_each(xs, src_win, model=model, prompt=None)
    verbatim_out = asr.transcribe_each(x, out_win, model=model, prompt=asr.VERBATIM_PROMPT)
    left = _left_in(cuts, tokens, removed)
    from ..audio.check import word_error

    for j, (c, at) in enumerate(zip(cuts, joins)):
        meant = " ".join(t.text for _, t in expected[j])
        verdict.local_error[j] = word_error(meant, " ".join(w.text for w in heard_out[j])) if meant else 0.0
        out_keys = [w.key for w in heard_out[j]]
        src_keys = [w.key for w in heard_src[j]]
        for side, idx in (("before", c.word_before), ("after", c.word_after)):
            if idx is None or not any(i == idx for i, _ in expected[j]):
                continue
            key = norm(tokens[idx].text)
            # Counted, not looked for: with "go" twice in the window, the one left elsewhere
            # must not stand in for the one beside the join.
            meant_gone = sum(1 for i in removed if tokens[i].kind == "word" and _fuzzy(key, norm(tokens[i].text))
                             and src_win[j].start <= tokens[i].start < src_win[j].end)
            in_src = sum(_fuzzy(key, k) for k in src_keys)
            # The kept word itself must be heard at least once, whatever else Whisper missed.
            if in_src and sum(_fuzzy(key, k) for k in out_keys) < max(1, in_src - meant_gone):
                if _heard_on(side, key, at, c, tokens, expected[j], heard_out[j], cuts):
                    continue
                verdict.problems.append(Problem(j, "chopped", side, f"Whisper hears {tokens[idx].text!r} in the "
                                                f"recording but not in the cut", at))
        for w in verbatim_out[j]:
            if w.is_filler and abs((w.start + w.end) / 2 - at) <= 0.6:
                if any(s < w.end + 0.15 and e > w.start - 0.15 for s, e in left):
                    continue
                side = "before" if (w.start + w.end) / 2 < at else "after"
                verdict.problems.append(Problem(j, "residual", side, f"verbatim Whisper still hears {w.text!r}", at, 0.04))


def _heard_on(side, key, at, cut, tokens, expected, heard, cuts) -> bool:
    """Whether the word on `side` of the join is the one heard, when the same word is on both sides.

    With "go um go" cut to "go go" and only one "go" heard, which one went missing is told by
    where Whisper heard it; without this both edges would be pulled in for one lost word.
    """
    other = cut.word_after if side == "before" else cut.word_before
    if other is None or not _fuzzy(key, norm(tokens[other].text)):
        return False

    def on(start, end):
        return ((start + end) / 2 < at) == (side == "before")

    meant = sum(1 for _, t in expected if _fuzzy(key, norm(t.text)) and on(to_output(t.start, cuts), to_output(t.end, cuts)))
    got = sum(1 for w in heard if _fuzzy(key, w.key) and on(w.start, w.end))
    across = sum(1 for _, t in expected if _fuzzy(key, norm(t.text))
                 and not on(to_output(t.start, cuts), to_output(t.end, cuts)))
    got_across = sum(1 for w in heard if _fuzzy(key, w.key) and not on(w.start, w.end))
    # Only clear when this side has all of its own and the other side is the one short.
    return got >= meant and got_across < across


#: How far inside a cut a letter must be to count: the model marks letters near their middle,
#: and the very edge of a word either side can show up as one letter.
INSIDE_MARGIN_S = 0.03
#: Letters an um is heard as.
FILLER_LETTERS = set("AUMERHO")
#: How the letter model spells an um or an uh: vowels, a hum, sometimes a stop either side.
UM_LIKE = re.compile(r"^(?:[DH]?[AEIOUYH]+[MN]*[DB]?|[MN]+[DB]?)+$")


def _letters(heard, offset: float) -> list[tuple[str, float]]:
    """The model's best letters, each with its time in the recording; a space as "_"."""
    best = heard.logprobs.argmax(1)
    names = {i: c for c, i in heard.alphabet.items()}
    out, last = [], None
    for t, i in enumerate(best):
        if i != last and i != heard.blank:
            out.append(("_" if i == heard.space else names.get(int(i), "?"), offset + (t + 0.5) * FRAME_S))
        last = i
    return out


def taken(source16: np.ndarray, cut: Cut, tokens: Sequence[Token]) -> tuple[str, list[str]]:
    """What the acoustic model hears inside `cut` in the recording, and the stretches of it
    that are neither an um nor a word meant to go."""
    pad = 0.4
    a = max(0.0, cut.start - pad)
    b = min(len(source16) / LISTEN_RATE, cut.end + pad)
    heard = listen(source16[int(a * LISTEN_RATE): int(b * LISTEN_RATE)])
    inside = "".join(c for c, t in _letters(heard, a) if cut.start + INSIDE_MARGIN_S <= t <= cut.end - INSIDE_MARGIN_S)
    lo = cut.word_before + 1 if cut.word_before is not None else 0
    hi = cut.word_after if cut.word_after is not None else len(tokens)
    meant = [norm(w).upper() for t in tokens[lo:hi] if t.kind == "word" for w in spoken(t.text).split()]
    joined = "".join(meant)
    bad = []
    for chunk in (c.replace("'", "") for c in inside.split("_")):
        if len(chunk) < 2 or chunk.lower() in HEARD_AS_FILLER or (len(chunk) <= 3 and set(chunk) <= FILLER_LETTERS):
            continue
        if UM_LIKE.match(chunk):
            continue  # an um as the letter model spells it: "IM", "AN", "AND", "DUMB", "AMAN"
        if joined:
            if chunk in joined or any(SequenceMatcher(None, chunk, w).ratio() >= 0.6 for w in meant):
                continue
            m = SequenceMatcher(None, chunk, joined).find_longest_match(0, len(chunk), 0, len(joined))
            if m.size >= 0.6 * len(chunk):
                continue
            if len(chunk) <= 3:
                continue  # words meant to go, said fast: the letters come out garbled
        bad.append(chunk)
    return inside, bad


def put_back(cuts: list[Cut], source16: np.ndarray, tokens: Sequence[Token], checked: dict,
             trusted=lambda cut: False) -> list[tuple[Cut, str, list[str]]]:
    """Take out of `cuts` every cut that would take a kept word with it. `checked` remembers
    cuts already heard (by their edges), so a round only listens to what moved. A cut a
    person asked for by ear (`trusted`) is left alone."""
    gone = []
    for c in list(cuts):
        if trusted(c):
            continue
        key = (round(c.start, 3), round(c.end, 3))
        if key not in checked:
            checked[key] = taken(source16, c, tokens)
        inside, bad = checked[key]
        if bad:
            cuts.remove(c)
            gone.append((c, inside, bad))
    return gone


def mend(cuts: list[Cut], verdict: Verdict, tokens: Sequence[Token]) -> int:
    """Move each join that has a problem. Returns how many were moved."""
    order = sorted(range(len(cuts)), key=lambda n: cuts[n].start)
    changed = 0
    for j, n in enumerate(order):
        c = cuts[n]
        problems = verdict.at(j)
        if not problems:
            continue
        before = tokens[c.word_before].end if c.word_before is not None else 0.0
        after = tokens[c.word_after].start if c.word_after is not None else c.end + 1
        # A word being taken out is never given back: the edges stop at the first and last of them.
        lo_i = c.word_before + 1 if c.word_before is not None else 0
        hi_i = c.word_after if c.word_after is not None else len(tokens)
        out_words = [t for t in tokens[lo_i:hi_i] if t.kind == "word"]
        latest_start = out_words[0].start - 0.02 if out_words else c.end - 0.03
        earliest_end = out_words[-1].end + 0.02 if out_words else c.start + 0.03
        done = set()
        kinds = {(p.kind, p.side) for p in problems}
        for side in ("before", "after"):
            # Chopped and residual on one side, or one after the other: the word runs into the
            # filler. The word wins, the join is left there, and a person is asked to listen.
            before_now = {k for k in ("chopped", "residual") if any(f"[{side}:{k}]" in n for n in c.notes)}
            now = {k for k, s_ in kinds if s_ == side}
            if side not in c.locked and ({"chopped", "residual"} <= now
                                         or "chopped" in now and "residual" in before_now
                                         or "residual" in now and "chopped" in before_now):
                c.locked.append(side)
                c.notes.append(f"the word {side} it runs into the filler: kept whole, for a person to hear")
        for p in problems:
            if (p.kind, p.side) in done or (p.side in c.locked and p.kind == "residual"):
                continue
            done.add((p.kind, p.side))
            if p.side in c.locked and p.kind == "chopped" and any(f"[{p.side}:chopped" in n for n in c.notes):
                continue
            tag = f" [{p.side}:{p.kind}]"
            if p.kind == "chopped" and p.side == "before" and c.start + p.by < min(c.end - 0.03, latest_start):
                c.start += p.by
                c.notes.append(f"moved {p.by * 1000:.0f} ms later to give back the end of the word before" + tag)
            elif p.kind == "chopped" and p.side == "after" and c.end - p.by > max(c.start + 0.03, earliest_end):
                c.end -= p.by
                c.notes.append(f"moved {p.by * 1000:.0f} ms earlier to give back the start of the word after" + tag)
            elif p.kind == "residual" and p.side == "before" and c.start - KEEP_AFTER_WORD / 2 > before:
                was = c.start
                c.start = max(before + KEEP_AFTER_WORD / 2, c.start - p.by)
                c.notes.append(f"widened {1000 * (was - c.start):.0f} ms: a filler was still heard before it" + tag)
            elif p.kind == "residual" and p.side == "after" and c.end + KEEP_BEFORE_WORD / 2 < after:
                was = c.end
                c.end = min(after - KEEP_BEFORE_WORD / 2, c.end + p.by)
                c.notes.append(f"widened {1000 * (c.end - was):.0f} ms: a filler was still heard after it" + tag)
            elif p.kind == "click" and c.crossfade < 0.04:
                c.crossfade = round(c.crossfade + 0.01, 3)
                c.notes.append(f"crossfade lengthened to {c.crossfade * 1000:.0f} ms against a click")
            else:
                continue
            changed += 1
    return changed
