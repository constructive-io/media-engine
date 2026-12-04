"""The markers inside one line of dialogue.

    ADA: calm about it <break 0.5> and then it hit me.
    ADA: I hear you, {excited: but this changes everything!}
    ADA: {whisper, reverb:cathedral: come here} <sfx DOOR> {firm: we need to talk}.
    ADA: Three things matter. <slide reasons step:1> The first is time.
    ADA: Our {CVSS|C V S S} score fell {19x|nineteen times}.

`{written|said}` is a word as it is written on the screen and as it is said:
the line is said with "C V S S" and shown with "CVSS". Either side may be
empty: `1.5{M|}` is shown as "1.5M" and said "1.5", and `{|um}` is said and
never shown. A text piece carries what is said as its `text`, and what is
shown as `shown` when the two differ.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from .values import number

# What comes before a span's text is a list of `key` or `key:value`, ended by one
# colon. It is matched a piece at a time: `reverb:cathedral` is itself a key and
# a value, so "everything up to the first colon" would cut it in half.
_PIECE = r"[a-zA-Z_][A-Za-z0-9_.-]*(?::[a-zA-Z0-9_.+-]+)?"
_BEFORE = rf"(?:{_PIECE}\s*,\s*)*{_PIECE}"
_MARKER = (
    r"<break\s+([0-9.]+)>|<([0-9.]+)>"
    r"|<sfx\s+([A-Z][A-Z0-9_-]*)(?:\s+([^>]*))?>"
    rf"|\{{({_BEFORE}):([^{{}}]*)\}}"
)


#: `{written|said}`: how a word is shown, and how it is said.
_RESPELT = re.compile(r"\{([^{}|]*)\|([^{}|]*)\}")


def respelt(text: str) -> tuple[str, str]:
    """A piece of a line as it is said, and as it is shown: `{CVSS|C V S S}` is "C V S S", and "CVSS"."""
    if "|" not in text:
        return text, text

    def side(which: int) -> str:
        def one(match: re.Match[str]) -> str:
            if not match[1].strip() and not match[2].strip():
                return match[0]          # `{|}` stands for nothing, and stays words
            return match[which].strip()
        return " ".join(_RESPELT.sub(one, text).split())

    return side(2), side(1)


@lru_cache(maxsize=None)
def _markers(marks: tuple[str, ...]) -> re.Pattern[str]:
    """What is looked for in a line: the markers, and `<name …>` for each directive in `marks`."""
    names = "|".join(re.escape(name) for name in marks)
    return re.compile(_MARKER + (rf"|<({names})(?:\s+([^>]*))?>" if names else "|(?!)()()"))


@dataclass(frozen=True)
class Piece:
    """One piece of a line, before its settings are checked."""
    type: str                       # text, break, sfx or mark
    text: str = ""
    seconds: int | float | None = None
    sound: str = ""
    # The directive a mark is made by (`slide`).
    kind: str = ""
    # The settings as written: a span's (`whisper, reverb:hall`), a sound's, or what a mark's directive is given.
    raw: str = ""
    # A text piece as it is shown, when that is not as it is said (`{CVSS|C V S S}`).
    shown: str | None = None


def _said(text: str, raw: str = "") -> Piece:
    """A text piece, said as its respellings say and shown as they are written."""
    said, shown = respelt(text)
    return Piece("text", text=said, raw=raw, shown=shown if shown != said else None)


def pieces(text: str, marks: Sequence[str] = ()) -> list[Piece]:
    """A line's words as the pieces between and inside its markers, in order.

    `marks` are the directives that may be written inside a line (`<slide ID>`).
    Any other `<word …>` stays what it always was: words.

    A break whose seconds cannot be read comes back with none, and `raw` holding
    the marker, for whoever asked to report.
    """
    found: list[Piece] = []
    at, any_marker = 0, False
    for match in _markers(tuple(marks)).finditer(text):
        any_marker = True
        before = text[at:match.start()].strip()
        if before:
            found.append(_said(before))
        long, short, sound, playing, settings, words, mark, given = match.groups()
        if long is not None or short is not None:
            found.append(Piece("break", seconds=number(long if long is not None else short), raw=match[0]))
        elif sound is not None:
            found.append(Piece("sfx", sound=sound, raw=playing or ""))
        elif mark:
            found.append(Piece("mark", kind=mark, raw=(given or "").strip()))
        elif words is not None and words.strip():
            found.append(_said(words.strip(), settings))
        at = match.end()
    if not any_marker:
        return [_said(text)]
    rest = text[at:].strip()
    if rest:
        found.append(_said(rest))
    return _folded(found) or [_said(text)]


def shown(segments: Sequence[dict]) -> str:
    """A line as it is shown: its text pieces, each as it is written on the screen, one after another."""
    return " ".join(piece.get("shown") or piece["text"] for piece in segments if piece.get("type") == "text").strip()


def said(segments: Sequence[dict]) -> str:
    """A line as it is said: its text pieces, each as it is said, one after another."""
    return " ".join(piece["text"] for piece in segments if piece.get("type") == "text").strip()


def _spoken(text: str) -> bool:
    return any(unicodedata.category(letter)[0] in "LN" for letter in text)


def _folded(found: list[Piece]) -> list[Piece]:
    """Punctuation left on its own beside a span, such as the "." in `{firm: talk}.`,
    joins the words before it. Nobody says a full stop. A mark takes no room, so
    the words before a mark are the words before what follows it."""
    kept: list[Piece] = []
    for piece in found:
        at = len(kept) - 1
        while at >= 0 and kept[at].type == "mark":
            at -= 1
        if piece.type == "text" and at >= 0 and kept[at].type == "text" and not _spoken(piece.text):
            last = kept[at]
            shown = (last.shown or last.text) + (piece.shown or piece.text) if last.shown or piece.shown else None
            kept[at] = Piece("text", text=last.text + piece.text, raw=last.raw, shown=shown)
        else:
            kept.append(piece)
    return kept
