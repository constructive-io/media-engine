"""Words about a company's money: a raise, a round, burn, runway, a valuation, investors, sums of money.

A short cut from an investor update or a pitch may be for everyone, while a few of its words are for investors
only. The engine cannot know who a short is for, but it can say where money is talked about, so a person
decides. `media shorts render` warns of them, as it warns of words said off the record
(`constructive_media.offrecord`); the short is made all the same.

What is looked for (`MONEY`), matched as whole words in any case:

- a raise: "fundraising", "raise" or "raising" with money near it ("raised two million", "raising a seed round",
  "the raise"), not "raise your hand"
- a round: "seed round", "funding round", "next round", "Series A" to "Series F", "pre-seed", "bridge round"
- burn: "burn rate", "our burn", "burning cash"
- runway
- a valuation: "valuation", "valued at", "pre-money", "post-money", "cap table"
- investors: "investor", "investors", "VC", "venture capital"
- a sum: "$2M", "$ 40,000", "two million dollars", "a billion dollars"
- a grant or credits: an amount given away or won, "a 40k matching grant", "10,000 free credits", "a 50k package"
  (a figure in thousands or more, with grant, credits, package, prize, stipend or check a few words on)

What a slide shows is read too: `media shorts render` reads one frame of each line with the reading slot's reader
(`constructive_media.shorts.screen_notes`), so a figure on a slide is found as a figure said is. One frame a line
can miss a slide shown for a moment, and small print can be misread: look at the slides of a short cut from a deck
before it is shared.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SUM = r"(?:\$\s?\d[\d,.]*(?:\s?(?:k|m|mm|b|bn|thousand|million|billion|trillion))?\b|\$\s?\d[\d,.]*)"
_SIZE = r"(?:thousand|million|billion|trillion)"
#: Each kind of money talk, as it is named in a warning, and the ways of saying it, as a pattern.
MONEY: tuple[tuple[str, str], ...] = (
    ("a raise", r"\bfund-?rais(?:e|es|ed|ing)\b|\b(?:the|our|this|next|a) raise\b|\brais(?:e|ed|es|ing)\b"
                r"(?=(?:\s+\S+){0,4}?\s+(?:\$|\d[\d,.]*\s?(?:k|m|mm|b|bn)\b|" + _SIZE + r"|money\b|capital\b|funds\b"
                r"|funding\b|seed\b|series\b|round\b|from investors\b))"),
    ("a round", r"\b(?:pre-?seed|seed round|seed funding|(?:funding|investment|priced|bridge)"
                r" round|(?:next|this|our|first|last) round(?! of (?!funding|financing|investment))|series [a-f])\b"),
    ("burn", r"\bburn rate\b|\b(?:our|the|monthly|net) burn\b|\bburn(?:ing)? (?:through )?(?:cash|money|\$)"),
    ("runway", r"\brunways?\b"),
    ("a valuation", r"\bvaluations?\b|\bvalued at\b|\b(?:pre|post)-money\b|\bcap table\b"),
    ("investors", r"\binvestors?\b|\bvcs?\b|\bventure capital(?:ists?)?\b"),
    ("a grant or credits", r"\b(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s?(?:k|m|mm|b|bn)|\d+(?:\.\d+)?\s+" + _SIZE + r")\b"
                           r"(?=(?:\s+[\w-]+){0,2}?\s+(?:grants?|credits?|package|prizes?|stipends?|checks?|cheques?)\b)"),
    ("a sum of money", _SUM + r"|\b(?:\d[\d,.]*|a|one|two|three|four|five|six|seven|eight|nine|ten|\w+ty|hundred)\s+"
                       + _SIZE + r"(?:\s+\w+)?\s+dollars?\b|\b" + _SIZE + r"\s+dollars?\b"),
)
_PATTERN = re.compile("|".join(f"(?P<m{n}>{pattern})" for n, (_, pattern) in enumerate(MONEY)), re.IGNORECASE)


@dataclass(frozen=True)
class Said:
    """Money talk found: which kind, and the words as said."""

    kind: str
    text: str


def found(text: str) -> list[Said]:
    """Each piece of money talk in `text`, in order."""
    plain = text.replace("’", "'").replace("‘", "'")
    out = []
    for match in _PATTERN.finditer(plain):
        kind = next(MONEY[int(key[1:])][0] for key, value in match.groupdict().items() if value is not None)
        out.append(Said(kind, match.group(0).strip()))
    return out
