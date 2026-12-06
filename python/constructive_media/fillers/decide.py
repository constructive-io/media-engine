"""What comes out: each filler, stutter, hedge and long pause, with a ruling and the reason.

Three levels, from the least to the most taken out:

- `gentle`    sure fillers only: um, uh, er, heard by the sound and by one other pass
- `standard`  also fillers glued to a word that two passes agree on, a word stuttered
              twice ("I I"), and pauses over 1.5 s brought down to 0.8 s
- `tight`     also phrases said twice, and pauses over 0.8 s brought down to 0.5 s

Words can be asked for by name (`--remove basically`, `--remove "like@1:05-1:40"`): each is
cut wherever it is said, or only within the stretch given, except where it plainly means
something ("I'd like", "looks like", "who you know"); those are left in and put up for review.

Otherwise, hedges ("you know", "I mean", "like", "sort of") are never cut on sight at any level:
they are often meaning ("who you know"). They are put up for review, marked as likelier
filler when only the verbatim pass heard them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass

from .transcript import Token
from .words import EMPHATIC, HEDGES, norm

CUT, REVIEW = "cut", "review"


@dataclass
class Edit:
    kind: str  # filler, stutter, repeat, hedge, pause
    start: float
    end: float
    text: str
    ruling: str  # cut or review
    confidence: float
    why: str
    #: The tokens it covers, by index into the transcript.
    tokens: tuple[int, ...] = ()

    def json(self) -> dict:
        out = asdict(self)
        out["tokens"] = list(self.tokens)
        out["start"], out["end"] = round(self.start, 3), round(self.end, 3)
        out["confidence"] = round(self.confidence, 2)
        return out


PAUSES = {"gentle": None, "standard": (1.5, 0.8), "tight": (0.8, 0.5)}


@dataclass(frozen=True)
class Request:
    """Words somebody asked to have taken out, everywhere or within one stretch of the clip."""

    phrase: tuple[str, ...]
    start: float = 0.0
    end: float = float("inf")

    @classmethod
    def parse(cls, text: str) -> "Request":
        """`basically`, `you know`, or `like@1:05-1:40` (minutes:seconds, or seconds)."""
        words, _, section = text.partition("@")
        phrase = tuple(norm(w) for w in words.split() if norm(w))
        if not phrase:
            raise ValueError(f"nothing to remove in {text!r}")
        if not section:
            return cls(phrase)
        a, _, b = section.partition("-")
        return cls(phrase, _seconds(a) if a else 0.0, _seconds(b) if b else float("inf"))

    def where(self) -> str:
        if self.start == 0.0 and self.end == float("inf"):
            return "everywhere"
        return f"{_clock(self.start)}-{_clock(self.end) if self.end != float('inf') else 'end'}"


def _seconds(text: str) -> float:
    parts = [float(p) for p in text.strip().split(":")]
    out = 0.0
    for p in parts:
        out = out * 60 + p
    return out


def _clock(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


#: The words before "like" that make it a verb or a comparison, not a filler.
LIKE_MEANS = frozenset({"would", "i'd", "you'd", "we'd", "they'd", "he'd", "she'd", "look", "looks", "looked",
                        "feel", "feels", "felt", "seem", "seems", "seemed", "sound", "sounds", "sounded",
                        "something", "anything", "nothing", "just", "much", "more", "really", "don't",
                        "didn't", "doesn't", "i", "we", "they", "you", "people", "to"})


#: The words before "kind of" that make it mean a kind: "what kind of", "some kind of".
KIND_MEANS = frozenset({"what", "which", "some", "any", "every", "this", "that", "these", "those", "the", "a",
                        "one", "same", "other", "different", "no", "all", "two", "many", "that's", "kinds"})


def _means(phrase: tuple[str, ...], before: str, after: str) -> str | None:
    """Why this occurrence is likely meaning, not filler; None when it reads as filler.

    A form said short ("kinda", "y'know") is judged as the words it stands for.
    """
    phrase = SPOKEN.get(phrase, phrase)
    if phrase == ("like",):
        if before in LIKE_MEANS:
            return f"\"{before} like\" is usually meaning"
        if after in ("this", "that", "it", "him", "her", "them") and before not in ("", "it's", "was", "is"):
            return f"\"like {after}\" is usually meaning"
    if phrase == ("you", "know") and before in ("who", "what", "do", "did", "if", "that", "people", "don't"):
        return f"\"{before} you know\" is usually meaning"
    if phrase in (("kind", "of"), ("sort", "of")) and before in KIND_MEANS:
        return f"\"{before} {phrase[0]} of\" is usually meaning"
    return None


#: How a word is said, and how Whisper writes it.
SPOKEN = {("kinda",): ("kind", "of"), ("sorta",): ("sort", "of"), ("gonna",): ("going", "to"),
          ("wanna",): ("want", "to"), ("ya", "know"): ("you", "know"), ("y'know",): ("you", "know")}


def _forms(phrase: tuple[str, ...]) -> list[tuple[str, ...]]:
    forms = [phrase]
    for said, written in SPOKEN.items():
        if phrase == said:
            forms.append(written)
        if phrase == written:
            forms.append(said)
    return forms


def _asked(words: Sequence[tuple[int, Token]], requests: Sequence[Request]) -> list[Edit]:
    out = []
    keys = [t.key for _, t in words]
    taken: set[int] = set()
    for asked in requests:
        for form in _forms(asked.phrase):
            n = len(form)
            for k in range(len(words) - n + 1):
                if tuple(keys[k:k + n]) != form or k in taken:
                    continue
                ts = [words[k + m][1] for m in range(n)]
                if not (asked.start <= ts[0].start and ts[-1].end <= asked.end):
                    continue
                taken.add(k)
                # A word broken off ("a-") is a false start, not the word before.
                before = keys[k - 1] if k and not words[k - 1][1].text.rstrip(",").endswith("-") else ""
                after = keys[k + n] if k + n < len(keys) else ""
                why = _means(form, before, after)
                text = " ".join(t.text for t in ts)
                ids = tuple(words[k + m][0] for m in range(n))
                name = " ".join(asked.phrase)
                if why:
                    out.append(Edit("asked", ts[0].start, ts[-1].end, text, REVIEW, 0.3,
                                    f"asked to remove {name!r}, but {why}: left in", ids))
                else:
                    out.append(Edit("asked", ts[0].start, ts[-1].end, text, CUT, 0.95,
                                    f"asked to remove {name!r} ({asked.where()})", ids))
    return out


def unheard(requests: Sequence[Request], tokens: Sequence[Token]) -> list[Request]:
    """The words asked to be taken out that are not said anywhere in the stretch they were asked for."""
    words = [t for t in tokens if t.kind == "word"]
    keys = [t.key for t in words]
    missing = []
    for asked in requests:
        heard = any(tuple(keys[k:k + len(form)]) == form
                    and asked.start <= words[k].start and words[k + len(form) - 1].end <= asked.end
                    for form in _forms(asked.phrase) for k in range(len(words) - len(form) + 1))
        if not heard:
            missing.append(asked)
    return missing


def decide(tokens: Sequence[Token], level: str = "standard", requests: Sequence[Request] = ()) -> list[Edit]:
    edits: list[Edit] = []
    words = [(i, t) for i, t in enumerate(tokens) if t.kind == "word"]
    for i, t in enumerate(tokens):
        if t.kind == "filler":
            e = _filler(i, t, level)
            if e:
                edits.append(e)
    asked = _asked(words, requests)
    claimed = {i for e in asked for i in e.tokens}
    edits += asked
    edits += [e for e in _stutters(words, level) if not set(e.tokens) & claimed]
    edits += [e for e in _hedges(words) if not set(e.tokens) & claimed]
    edits += _restarts(words, edits)
    edits += _pauses(tokens, level)
    edits.sort(key=lambda e: e.start)
    return edits


def _restarts(words: Sequence[tuple[int, Token]], edits: Sequence[Edit]) -> list[Edit]:
    """A word broken off ("a-") and said again once what is cut between is gone: "a- uh kind of a red flag"."""
    cut = {i for e in edits if e.ruling == CUT for i in e.tokens}
    out = []
    for n, (i, t) in enumerate(words):
        if i in cut or not t.text.rstrip(",.?!").endswith("-"):
            continue
        later = [(j, u) for j, u in words[n + 1:] if j not in cut]
        if later and later[0][1].key == t.key and later[0][1].start - t.end < 1.5:
            out.append(Edit("restart", t.start, t.end, t.text, CUT, 0.7,
                            f"broken off and said again: {t.text!r} … {later[0][1].text!r}; the first is cut", (i,)))
    return out


def _filler(i: int, t: Token, level: str) -> Edit | None:
    others = t.votes - {"acoustic-align", "voice"}
    if "acoustic-align" in t.votes:
        if t.voiced < 0.4 or t.length < 0.06:
            return None
        confidence = min(0.99, 0.45 + 0.2 * len(others) + 0.06 * max(0.0, min(t.strength, 4.0)))
        sure = t.voiced >= 0.5 and t.length >= 0.08 and (others or t.strength >= 2.5)
        why = "the sound has a filler here" + (f", and {_names(others)} heard one" if others else "")
        return Edit("filler", t.start, t.end, t.text, CUT if sure else REVIEW, confidence, why, (i,))
    # Voice that no word accounts for, beside a word.
    if others:
        ruling = CUT if level in ("standard", "tight") else REVIEW
        return Edit("filler", t.start, t.end, t.text or "uh", ruling, 0.6 + 0.1 * len(others),
                    f"voice no word accounts for, and {_names(others)} heard a filler here", (i,))
    if t.length >= 0.2:
        return Edit("filler", t.start, t.end, "?", REVIEW, 0.35,
                    "voice no word accounts for; nothing else heard a filler (a drawn-out word?)", (i,))
    return None


def _names(votes: set[str]) -> str:
    named = {"verbatim": "verbatim Whisper", "plain": "plain Whisper", "acoustic": "the acoustic model"}
    return " and ".join(named.get(v, v) for v in sorted(votes))


def _stutters(words: Sequence[tuple[int, Token]], level: str) -> list[Edit]:
    out = []
    keys = [t.key for _, t in words]
    n = 0
    while n < len(words):
        found = False
        # Said three times or more, whole each time ("talk, talk, talk", "blah, blah, blah",
        # "Steve, Steve, Steve"): that is said on purpose. A stutter breaks off ("I- I- I").
        run = 1
        while n + run < len(keys) and keys[n + run] == keys[n]:
            run += 1
        if run >= 3 and not any(t.text.rstrip().endswith(("-", "—")) for _, t in words[n:n + run]):
            n += run
            continue
        for size in (3, 2, 1):
            a, b = keys[n:n + size], keys[n + size:n + 2 * size]
            if len(a) < size or a != b:
                continue
            first, after = words[n][1], words[n + size][1]
            if after.start - words[n + size - 1][1].end > 0.6:
                continue
            if words[n + size - 1][1].text.rstrip("\"')”’").endswith((".", "?", "!")):
                continue    # a sentence ends, and the next starts with the same word: "built by agents. Agents ..."
            if size == 1 and a[0] in EMPHATIC:
                continue
            ruling = CUT if (size == 1 and level != "gentle") or (size > 1 and level == "tight") else REVIEW
            kind = "stutter" if size == 1 else "repeat"
            out.append(Edit(kind, first.start, words[n + size - 1][1].end, " ".join(a), ruling,
                            0.8 if size == 1 else 0.6, f"said twice: {' '.join(a)!r}; the first is cut",
                            tuple(words[n + k][0] for k in range(size))))
            n += size
            found = True
            break
        if not found:
            n += 1
    return out


def _hedges(words: Sequence[tuple[int, Token]]) -> list[Edit]:
    out = []
    keys = [t.key for _, t in words]
    for n in range(len(words)):
        for phrase in HEDGES:
            if tuple(keys[n:n + len(phrase)]) != phrase:
                continue
            ts = [words[n + k][1] for k in range(len(phrase))]
            before = keys[n - 1] if n else ""
            if phrase == ("you", "know") and before in ("who", "what", "do", "did", "people", "that", "if"):
                continue  # "who you know", "do you know": meaning
            if phrase == ("like",) and (before in ("i", "you", "we", "they", "would", "looks", "feel", "just")
                                        or n + 1 < len(keys) and keys[n + 1] in ("a", "the", "this", "that")):
                pass  # "like" before a noun can be either; still only a review
            only_verbatim = all(t.recovered for t in ts)
            out.append(Edit("hedge", ts[0].start, ts[-1].end, " ".join(phrase), REVIEW,
                            0.5 if only_verbatim else 0.25,
                            "often filler, often meaning" + ("; only the verbatim pass wrote it" if only_verbatim else ""),
                            tuple(words[n + k][0] for k in range(len(phrase)))))
    return out


def _pauses(tokens: Sequence[Token], level: str) -> list[Edit]:
    rule = PAUSES[level]
    if not rule:
        return []
    longest, leave = rule
    out = []
    words = [t for t in tokens if t.kind == "word"]
    if not words:
        return []
    # Only between the first word and the last: the lead-in and the tail of a clip are not pauses.
    first, last = words[0].start, words[-1].end
    spoken = [t for t in tokens if first <= t.start and t.end <= last]
    for a, b in zip(spoken, spoken[1:]):
        gap = b.start - a.end
        if gap > longest:
            mid = (a.end + b.start) / 2
            out.append(Edit("pause", mid - (gap - leave) / 2, mid + (gap - leave) / 2, f"{gap:.1f}s", CUT,
                            0.9, f"a pause of {gap:.1f}s brought down to {leave:.1f}s"))
    return out
