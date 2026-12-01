"""One verbatim transcript from three listeners.

- Whisper `plain` writes the words, spelled right, and leaves fillers out.
- Whisper `verbatim` writes fillers too, and sometimes makes things up.
- The acoustic model hears every sound and spells badly.

The words are plain Whisper's, plus any word only the verbatim pass heard *that the
acoustic model heard too* (two of three: that is how a sentence plain Whisper dropped
comes back, and how a line verbatim Whisper invented stays out). Then the words are
aligned to the sound with an optional filler between every two (`align`), which says
where every word begins and ends and where the fillers are. Each filler is then given
the votes of the passes that heard one there.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import numpy as np

from .acoustic import FRAME_S, Heard
from .align import align
from .asr import Piece
from .words import HEARD_AS_FILLER, Word, norm

#: How near (seconds) a pass's filler must be to count as a vote for one found.
VOTE_S = 0.35


@dataclass
class Token:
    """A word or a filler, as it ends up in the transcript."""

    kind: str  # "word" or "filler"
    start: float
    end: float
    text: str
    score: float = 0.0
    #: For a filler: how much likelier than silence the sound there is, per frame.
    strength: float = 0.0
    votes: set[str] = field(default_factory=set)
    recovered: bool = False
    #: For a filler: how much of it is voice rather than the room, 0 to 1.
    voiced: float = 0.0  # a word only verbatim Whisper wrote, borne out by the acoustic model

    @property
    def key(self) -> str:
        return norm(self.text)

    @property
    def length(self) -> float:
        return self.end - self.start


def _fuzzy(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or (len(a) > 2 and (a in b or b in a))
                              or SequenceMatcher(None, a, b).ratio() >= 0.6)


def merge(plain: Sequence[Word], verbatim: Sequence[Word], acoustic: Sequence[tuple[str, float, float]]
          ) -> tuple[list[Word], list[Word]]:
    """The words to align, and the fillers verbatim Whisper heard (as votes)."""
    words = [Word(w.start, w.end, w.text, {"plain"}) for w in plain if not w.is_filler]
    plain_fillers = [w for w in plain if w.is_filler]
    a, b = [w.key for w in words], [w.key for w in verbatim]
    hints = [Word(w.start, w.end, w.text, {"plain"}) for w in plain_fillers]
    added: list[tuple[int, list[Word]]] = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                words[i].heard_by.add("verbatim")
            continue
        theirs = list(verbatim[j1:j2])
        hints += [w for w in theirs if w.is_filler]
        real = [w for w in theirs if not w.is_filler]
        if op == "insert" and real:
            lo, hi = real[0].start - 0.4, real[-1].end + 0.4
            near = [t for t, s, e in acoustic if e >= lo and s <= hi]
            borne = sum(any(_fuzzy(w.text, t) for t in near) for w in real)
            if borne >= max(1, round(0.6 * len(real))):
                added.append((i1, [Word(w.start, w.end, w.text, {"verbatim", "acoustic"}) for w in real]))
    for at, ws in sorted(added, key=lambda x: -x[0]):
        words[at:at] = ws
    return words, sorted(hints, key=lambda w: w.start)


def build(heard: Heard, parts: Sequence[Piece], plain: Sequence[Word], verbatim: Sequence[Word]) -> list[Token]:
    """The verbatim transcript, word by word and filler by filler, in the recording's seconds."""
    acoustic = heard.greedy()
    words, hints = merge(plain, verbatim, acoustic)
    recovered = {id(w) for w in words if "plain" not in w.heard_by}
    tokens: list[Token] = []
    # Align piece by piece: each piece's words against its own frames.
    for p in parts:
        mine = [w for w in words if p.start <= (w.start + w.end) / 2 < p.end]
        lo, hi = int(p.start / FRAME_S), min(heard.frames, int(p.end / FRAME_S))
        found = align(heard, [w.text for w in mine], (lo, hi))
        for f in found:
            if f.kind == "word":
                w = mine[f.index]
                tokens.append(Token("word", f.start, f.end, w.text, f.score, recovered=id(w) in recovered,
                                    votes=set(w.heard_by)))
            else:
                tokens.append(Token("filler", f.start, f.end, "", f.score, f.against_blank, {"acoustic-align"}))
    tokens.sort(key=lambda t: t.start)
    _extend(tokens, heard)
    tokens += _unexplained(tokens, heard)
    tokens.sort(key=lambda t: t.start)
    _vote(tokens, hints, acoustic)
    return tokens


#: The acoustic model marks a word's last letter early; this much voice after it is still the word.
WORD_TAIL_S = 0.08
#: And this much before its first letter.
WORD_ONSET_S = 0.04
#: Unexplained voice shorter than this is let be.
UNEXPLAINED_S = 0.14


def _unexplained(tokens: Sequence[Token], heard: Heard) -> list[Token]:
    """Voice between two words that no word or filler accounts for: a filler glued to a word."""
    if heard.voiced is None:
        return []
    v = heard.voiced
    ordered = sorted(tokens, key=lambda t: t.start)
    out = []
    for t0, t1 in zip(ordered, ordered[1:]):
        lo = t0.end + (WORD_TAIL_S if t0.kind == "word" else 0.0)
        hi = t1.start - (WORD_ONSET_S if t1.kind == "word" else 0.0)
        if hi - lo < 0.04:
            continue
        a, b = int(round(lo / FRAME_S)), int(round(hi / FRAME_S))
        runs, run = [], None
        for f in range(a, b):
            if v[f] > 0.6:
                run = (run[0], f) if run else (f, f)
            else:
                if run:
                    runs.append(run)
                run = None
        if run:
            runs.append(run)
        for r0, r1 in runs:
            s0, s1 = r0 * FRAME_S, (r1 + 1) * FRAME_S
            # Voice touching a filler is the rest of it: the "m" of an "um" sounds unlike the "u".
            if t0.kind == "filler" and s0 - t0.end <= 0.04:
                t0.end = s1
                continue
            if t1.kind == "filler" and t1.start - s1 <= 0.04:
                t1.start = s0
                continue
            if s1 - s0 >= UNEXPLAINED_S:
                out.append(Token("filler", s0, s1, "", 0.0, 0.0, {"voice"}, voiced=float(v[r0: r1 + 1].mean())))
    return out


#: How alike a frame must be to the middle of a filler to be part of it.
ALIKE = 0.75
#: A filler is never longer than this; past it, it is words nobody wrote down.
LONGEST_FILLER_S = 1.6


def _extend(tokens: list[Token], heard: Heard) -> None:
    """Grow each filler from where the model marked it over the voice that is steady like it."""
    if heard.voiced is None or heard.spectra is None:
        return
    v, spec = heard.voiced, heard.spectra
    for n, tok in enumerate(tokens):
        if tok.kind != "filler":
            continue
        prev_end = max((t.end for t in tokens[:n] if t.kind == "word"), default=0.0)
        next_start = min((t.start for t in tokens[n + 1:] if t.kind == "word"), default=heard.frames * FRAME_S)
        lo_f, hi_f = int(round(prev_end / FRAME_S)), int(round(next_start / FRAME_S)) - 1
        a, b = int(tok.start / FRAME_S), int(round(tok.end / FRAME_S)) - 1
        a, b = max(a, lo_f), min(max(a, b), hi_f)
        if a > b:
            continue
        core = spec[max(lo_f, a - 2): min(hi_f, b + 2) + 1]
        # The core is the loudest few frames near the mark.
        loud = v[max(lo_f, a - 2): min(hi_f, b + 2) + 1]
        centre = core[loud >= loud.max() - 0.2].mean(0) if len(core) else spec[a]
        centre /= np.linalg.norm(centre) + 1e-8
        while a - 1 >= lo_f and v[a - 1] > 0.25 and spec[a - 1] @ centre >= ALIKE:
            a -= 1
        while b + 1 <= hi_f and v[b + 1] > 0.25 and spec[b + 1] @ centre >= ALIKE:
            b += 1
        tok.start, tok.end = a * FRAME_S, (b + 1) * FRAME_S
        tok.voiced = float(v[a: b + 1].mean())


def _vote(tokens: list[Token], hints: Sequence[Word], acoustic: Sequence[tuple[str, float, float]]) -> None:
    """Who else heard a filler where each was found, and what to call it."""
    word_spans = sorted((t.start, t.end) for t in tokens if t.kind == "word")
    starts = [s for s, _ in word_spans]

    def inside_a_word(s: float, e: float) -> bool:
        i = bisect_left(starts, e)
        return any(ws < e - 0.02 and we > s + 0.02 for ws, we in word_spans[max(0, i - 2): i + 1])

    loose = [(t, s, e) for t, s, e in acoustic if norm(t) in HEARD_AS_FILLER and not inside_a_word(s, e)]
    for tok in tokens:
        if tok.kind != "filler":
            continue
        mid = (tok.start + tok.end) / 2
        for h in hints:
            if abs((h.start + h.end) / 2 - mid) <= VOTE_S + tok.length / 2:
                tok.votes.add("verbatim" if "plain" not in h.heard_by else "plain")
                tok.text = tok.text or h.key
        for t, s, e in loose:
            if s <= tok.end + 0.1 and e >= tok.start - 0.1:
                tok.votes.add("acoustic")
        tok.text = tok.text or "uh"
