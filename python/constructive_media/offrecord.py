"""Words that say what follows is not for everyone: "off the record", "we don't talk about this publicly".

A recording of a talk or an interview can hold something said for the room and not for the world. The
engine cannot know what is secret, but people often say so out loud, and those words can be looked for.
`media shorts` never picks a stretch with them in it; `media fillers` and `media shorts render` say where
they are, so a person decides.

The phrases looked for (`PHRASES`), each in a few ways of saying it:

- off the record
- we don't talk about this publicly; we don't talk about that in public
- between us (not "between us and them"); between you and me
- don't share this; don't post that; don't repeat this
- not public yet; isn't public yet; hasn't been announced
- keep this quiet; keep it to yourself; keep this under wraps
- under NDA; under embargo
- this is confidential; strictly confidential

They are matched whole, in any case, with "do not" as "don't" and a curly apostrophe as a straight one.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

#: Each phrase, as it is named in a report, and the ways of saying it, as a pattern of whole words.
PHRASES: tuple[tuple[str, str], ...] = (
    ("off the record", r"off the record"),
    ("don't talk about this publicly", r"(?:don't|never|can't|shouldn't) (?:really )?talk about (?:this|that|it) "
                                       r"(?:publicly|in public)"),
    ("between us", r"(?:just )?between (?:us|ourselves)(?! and\b)|(?:just )?between you and (?:me|i)"),
    ("don't share this", r"(?:don't|can't|shouldn't|please don't) (?:share|post|repeat|tweet|quote) (?:this|that|it)"),
    ("not public yet", r"(?:not|isn't|aren't|wasn't) (?:made |been made )?public yet|(?:hasn't|haven't) "
                       r"(?:been )?(?:announced|made public)(?: (?:this|that|it))?(?: yet)?"),
    ("keep this quiet", r"keep (?:this|that|it) (?:quiet|to yourselves|to yourself|under wraps|between us)"),
    ("under NDA", r"under (?:an )?(?:nda|embargo)"),
    ("confidential", r"(?:this is|that's|it's|this|that|strictly) confidential"),
)
_PATTERN = re.compile(r"\b(?:" + "|".join(f"(?P<p{n}>{pattern})" for n, (_, pattern) in enumerate(PHRASES))
                      + r")\b")


@dataclass(frozen=True)
class Said:
    """A phrase found: which, the words as said, and, when it was found in timed words, when."""

    phrase: str
    text: str
    start: float | None = None
    end: float | None = None


def _plain(text: str) -> str:
    """Lower case, curly apostrophes straight, "do not" as "don't", punctuation and spaces as one space."""
    return _plain_owned(text, [0] * len(text))[0]


def _plain_owned(text: str, owner: Sequence[int]) -> tuple[str, list[int]]:
    """`_plain`, keeping for each letter what `owner` says of the letter it came from (the word it is in)."""
    text = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    owned = list(owner)
    for pattern, made in ((r"\b(do|does|did|can|should|is|are|was|has|have) not\b", lambda m: m.group(1) + "n't"),
                          (r"\bcann't\b|\bcannot\b", lambda m: "can't"), (r"[^\w']+", lambda m: " ")):
        text, owned = _sub(pattern, made, text, owned)
    return text, owned


def _sub(pattern: str, made: Any, text: str, owner: list[int]) -> tuple[str, list[int]]:
    """`re.sub`, each letter put in keeping the owner of the first letter it replaces."""
    out, owned, at = [], [], 0
    for match in re.finditer(pattern, text):
        out.append(text[at:match.start()])
        owned.extend(owner[at:match.start()])
        put = made(match)
        out.append(put)
        owned.extend([owner[match.start()]] * len(put))
        at = match.end()
    out.append(text[at:])
    owned.extend(owner[at:])
    return "".join(out), owned


def found(text: str) -> list[Said]:
    """Each phrase said in `text`, in order."""
    plain = _plain(text)
    return [Said(_name(match), match.group(0)) for match in _PATTERN.finditer(plain)]


def found_in_words(words: Sequence[dict[str, Any]]) -> list[Said]:
    """Each phrase said in timed words (`{"start", "end", "text"}`), with when it was said. The words are joined
    and then made plain together, as `found` makes text plain, so "do not" said as two words is "don't" here too."""
    joined, owner = "", []
    for k, word in enumerate(words):
        piece = str(word["text"]).strip()
        if not piece:
            continue
        if joined:
            joined += " "
            owner.append(k)
        joined += piece
        owner.extend([k] * len(piece))
    plain, kept = _plain_owned(joined, owner)
    out = []
    for match in _PATTERN.finditer(plain):
        first, last = kept[match.start()], kept[max(match.end() - 1, match.start())]
        out.append(Said(_name(match), match.group(0), float(words[first]["start"]), float(words[last]["end"])))
    return out


def _name(match: re.Match[str]) -> str:
    return next(PHRASES[int(key[1:])][0] for key, value in match.groupdict().items() if value is not None)
