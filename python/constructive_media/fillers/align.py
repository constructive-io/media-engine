"""Lining the words up with the sound, and finding the fillers between them.

The words are known (from Whisper). What is not known is exactly where each begins and
ends, and whether anything was said between two of them that nobody wrote down. Both are
answered at once by forcing the acoustic model's letters onto the words (CTC forced
alignment, Viterbi), with an *optional filler* allowed between every two words and at
each end:

    word  |  [filler  |]  word  |  [filler  |]  word ...

A filler is one state that hears any of the sounds people make while thinking (the
letters A U M E R H O, whichever is likeliest each frame). It is optional: the path
takes it only where the sound is better explained with it than without, and pays a
price to enter it, so a breath or a lingering vowel is not called an um. Where the path
takes it, its frames are exactly where the um is.

States alternate blank / letter, as CTC does. An optional run of states can be skipped
by an arc from the two states before it to the state after it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .acoustic import FRAME_S, Heard
from .words import norm, spoken

FILLER_SOUNDS = "AUMERHO"
#: What entering a filler costs, in nats. Higher finds fewer.
ENTER_FILLER = 1.5
#: What a frame the model calls blank costs inside a filler: little where there is voice
#: (the model marks an "uhhh" with one spike and blanks), a lot where there is only the room.
BLANK_IN_VOICE = 0.15
BLANK_IN_ROOM = 3.0

_FIL = -1  # a filler state
_ANY = -2  # a word the alphabet cannot spell (digits, symbols): any letter will do


@dataclass
class Found:
    """What one stretch of the alignment came to."""

    kind: str  # "word" or "filler"
    index: int  # the word's index; for a filler, the index of the word it comes before
    start: float
    end: float
    score: float  # mean log-probability per frame of what was heard there
    against_blank: float  # for a filler: how much likelier than silence, per frame


def spell(text: str, alphabet: dict[str, int]) -> list[int]:
    said = spoken(text)
    letters = [alphabet["|"] if c == " " and "|" in alphabet else alphabet[c]
               for c in " ".join(norm(w) for w in said.split()).upper() if c in alphabet]
    while letters and "|" in alphabet and letters[-1] == alphabet["|"]:
        letters.pop()
    return letters or [_ANY]


class _Graph:
    def __init__(self, blank: int, space: int):
        self.labels: list[int] = [blank]
        self.blank, self.space = blank, space
        self.owner: list[tuple[str, int] | None] = [None]
        self.skips: dict[int, list[int]] = {}
        self.starts = {0, 1}
        self.ends: set[int] = set()

    def add(self, label: int, owner: tuple[str, int] | None) -> None:
        self.labels += [label, self.blank]
        self.owner += [owner, owner if label != self.space else None]

    def optional(self, run: Sequence[tuple[int, tuple[str, int] | None]]) -> tuple[int, int]:
        first = len(self.labels)
        for label, owner in run:
            self.add(label, owner)
        last = len(self.labels) - 1
        return first, last


def align(heard: Heard, words: Sequence[str], frames: tuple[int, int], *, first_index: int = 0,
          enter: float = ENTER_FILLER) -> list[Found]:
    """Align `words` to the frames from `frames[0]` to `frames[1]`, fillers allowed between them."""
    lo, hi = frames
    lp = heard.logprobs[lo:hi]
    if len(lp) == 0:
        return []
    blank, space = heard.blank, heard.space
    fil_cols = [heard.alphabet[c] for c in FILLER_SOUNDS]
    letter_cols = [i for c, i in heard.alphabet.items() if len(c) == 1 and c.isalpha()]
    voiced = heard.voiced[lo:hi] if heard.voiced is not None else np.zeros(len(lp))
    cost = BLANK_IN_ROOM - (BLANK_IN_ROOM - BLANK_IN_VOICE) * voiced
    fil = np.maximum(lp[:, fil_cols].max(1), lp[:, blank] - cost)
    anyl = lp[:, letter_cols].max(1)

    g = _Graph(blank, space)
    runs: list[tuple[int, int]] = []
    n = len(words)
    for i in range(n + 1):
        # An optional filler before word i (i == n: after the last word).
        if i == 0:
            runs.append(g.optional([(_FIL, ("filler", first_index)), (space, None)]))
        elif i == n:
            runs.append(g.optional([(space, None), (_FIL, ("filler", first_index + n))]))
        else:
            g.add(space, None)
            runs.append(g.optional([(_FIL, ("filler", first_index + i)), (space, None)]))
        if i < n:
            for letter in spell(words[i], heard.alphabet):
                g.add(letter, ("word", first_index + i))
    labels = np.array(g.labels)
    S = len(labels)
    for first, last in runs:
        target = last + 1
        if target < S:
            g.skips.setdefault(target, []).extend([first - 1, first - 2])
        else:
            g.ends |= {first - 1, first - 2}
    g.ends |= {S - 1, S - 2}
    first, last = runs[0]
    g.starts |= {last + 1}

    # Emissions, state by state.
    cols = np.where(labels >= 0, labels, 0)
    em = lp[:, cols]
    em[:, labels == _FIL] = fil[:, None]
    em[:, labels == _ANY] = anyl[:, None]

    # Predecessors: self, s-1, s-2 (a letter unlike the one two back), and up to two skips.
    idx = np.arange(S)
    p2_ok = (labels != blank) & (idx >= 2)
    p2_ok[2:] &= labels[2:] != labels[:-2]
    skip_a = np.full(S, -1)
    skip_b = np.full(S, -1)
    for target, sources in g.skips.items():
        good = [s for s in sources if s >= 0]
        if good:
            skip_a[target] = good[0]
        if len(good) > 1:
            skip_b[target] = good[1]
    # Entering a filler costs `enter`.
    entering = np.zeros((5, S))
    is_fil = labels == _FIL
    entering[1:, is_fil] = -enter

    NEG = -1e9
    T = len(lp)
    score = np.full(S, NEG)
    starts = [s for s in g.starts if s < S]
    score[starts] = em[0, starts]
    back = np.zeros((T, S), np.int8)
    sa, sb = np.where(skip_a >= 0, skip_a, 0), np.where(skip_b >= 0, skip_b, 0)
    for t in range(1, T):
        prev = score
        c1 = np.concatenate(([NEG], prev[:-1]))
        c2 = np.where(p2_ok, np.concatenate(([NEG, NEG], prev[:-2])), NEG)
        c3 = np.where(skip_a >= 0, prev[sa], NEG)
        c4 = np.where(skip_b >= 0, prev[sb], NEG)
        cand = np.stack([prev, c1, c2, c3, c4]) + entering
        choice = cand.argmax(0)
        score = cand[choice, idx] + em[t]
        back[t] = choice
    ends = [s for s in g.ends if 0 <= s < S]
    s = max(ends, key=lambda e: score[e])
    path = np.empty(T, np.int64)
    for t in range(T - 1, -1, -1):
        path[t] = s
        c = back[t, s]
        s = s if c == 0 else s - 1 if c == 1 else s - 2 if c == 2 else skip_a[s] if c == 3 else skip_b[s]

    # Stretches of the path by owner. A word runs from its first letter to its last.
    spans: dict[tuple[str, int], list[int]] = {}
    for t, state in enumerate(path):
        owner = g.owner[state]
        if owner is not None and (labels[state] != blank or owner[0] == "word"):
            spans.setdefault(owner, []).append(t)
    found: list[Found] = []
    for (kind, index), ts in spans.items():
        if kind == "word":
            letter_ts = [t for t in ts if labels[path[t]] != blank]
            if not letter_ts:
                continue
            t0, t1 = letter_ts[0], letter_ts[-1]
            inside = [t for t in ts if t0 <= t <= t1]
            sc = float(np.mean([em[t, path[t]] for t in inside]))
            found.append(Found("word", index, (lo + t0) * FRAME_S, (lo + t1 + 1) * FRAME_S, sc, 0.0))
        else:
            fil_ts = [t for t in ts if labels[path[t]] == _FIL]
            if not fil_ts:
                continue
            t0, t1 = fil_ts[0], fil_ts[-1]
            sc = float(np.mean(fil[t0:t1 + 1]))
            vs = float(np.mean(fil[t0:t1 + 1] - lp[t0:t1 + 1, blank]))
            found.append(Found("filler", index, (lo + t0) * FRAME_S, (lo + t1 + 1) * FRAME_S, sc, vs))
    found.sort(key=lambda f: (f.start, f.kind))
    return found
