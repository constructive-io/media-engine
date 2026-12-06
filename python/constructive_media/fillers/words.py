"""A word as heard, and the word lists."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

try:  # the engine's own lists, when it is installed
    from ..edit.said import FILLERS as _ENGINE_FILLERS
    from ..edit.flags import EMPHATIC as _ENGINE_EMPHATIC
except Exception:  # pragma: no cover - the tests run without the engine
    _ENGINE_FILLERS = frozenset()
    _ENGINE_EMPHATIC = frozenset()

#: Sounds made while thinking.
FILLERS = frozenset({"um", "uh", "erm", "uhm", "mm", "hmm", "ah", "er", "eh", "umm", "uhh", "ahh", "mhm"}
                    | _ENGINE_FILLERS)
#: Words said twice on purpose.
EMPHATIC = frozenset({"yeah", "yes", "no", "okay", "ok", "oh", "very", "really", "right", "so", "well",
                      "bye", "ha", "hey", "wow", "now", "never", "please", "that", "had", "much", "far", "many",
                      "more", "over", "way"} | _ENGINE_EMPHATIC)
#: Phrases that often carry nothing, and often do. Looked at, never cut on sight.
HEDGES = (("you", "know"), ("i", "mean"), ("sort", "of"), ("like",))
#: What the acoustic model writes for a filler.
HEARD_AS_FILLER = frozenset({"a", "ah", "uh", "um", "er", "am", "m", "hm", "mm", "eh", "ahm", "aum", "erm", "uhm"})

_NOT_A_WORD = re.compile(r"[^a-z0-9']+")

try:  # numbers in words: the engine's (permissive; num2words is LGPL)
    from ..speech.numerals import words as _number_words
except Exception:  # pragma: no cover
    _number_words = None

_NUMBER = re.compile(r"^(?P<cur>[$£€])?(?P<num>\d[\d,]*(?:\.\d+)?)(?P<tail>st|nd|rd|th|s|%|k)?$", re.I)
_CURRENCY = {"$": "dollars", "£": "pounds", "€": "euros"}
_DIGIT = "oh one two three four five six seven eight nine".split()


def _number(token: str) -> str | None:
    m = _NUMBER.match(token)
    if not m or _number_words is None:
        return None
    num, tail, cur = m["num"].replace(",", ""), (m["tail"] or "").lower(), m["cur"]
    whole, _, frac = num.partition(".")
    n = int(whole)
    if tail in ("st", "nd", "rd", "th") and not frac:
        said = _number_words(n, to="ordinal")
    elif not frac and "," not in m["num"] and len(whole) == 4 and 1100 <= n <= 2099 and n % 1000 >= 10 and not cur:
        said = _number_words(n, to="year")  # 2011: twenty eleven; 1984: nineteen eighty-four
    else:
        said = _number_words(n)
        if frac:
            said += " point " + " ".join(_DIGIT[int(d)] for d in frac)
    said = said.replace(",", "").replace(" and ", " ")  # as Americans say it: "eight hundred thousand"
    if tail == "s" and not frac:
        said = said[:-1] + "ies" if said.endswith("y") else said + "s"
    elif tail == "%":
        said += " percent"
    elif tail == "k":
        said += " thousand"
    if cur:
        said += " " + _CURRENCY[cur]
    return said


def spoken(text: str) -> str:
    """How `text` is said, for lining it up with the sound: numbers written out ("800,000" →
    "eight hundred thousand", "13th" → "thirteenth", "14-16" → "fourteen sixteen"). Whisper writes
    numbers as digits, and a model that hears letters cannot place a digit: the number's sound is
    then left over, taken for an um, and cut. That took the "twenty" out of "twenty two"."""
    out = []
    for part in re.split(r"(\s+|(?<=\d)[-–](?=[$£€]?\d))", text.strip()):
        if not part or part.isspace() or part in "-–":
            continue
        bare = part.strip(".,;:!?\"'()")
        said = _number(bare)
        out.append(said if said is not None else part)
    return " ".join(out)


def norm(text: str) -> str:
    return _NOT_A_WORD.sub("", text.lower().replace("’", "'")).strip("'")


@dataclass
class Word:
    """One word: where it is in the recording, how it was written, and who heard it."""

    start: float
    end: float
    text: str
    #: plain, verbatim, acoustic: the passes that heard it.
    heard_by: set[str] = field(default_factory=set)
    #: How well the sound bears the word out (mean log-probability per frame), once aligned.
    score: float | None = None

    @property
    def key(self) -> str:
        return norm(self.text)

    @property
    def is_filler(self) -> bool:
        return self.key in FILLERS

    @property
    def length(self) -> float:
        return self.end - self.start

    def ends_sentence(self) -> bool:
        return self.text.rstrip().endswith((".", "?", "!"))
