"""Read a story the way its audience will, and point at every line that is not story.

A story made from research carries the research's habits into the telling:
"no record I have found says", "the tree says one town and the obituary
another", "so there is no pin on the map". Each is true, and
none of it belongs in front of the people the story is for. What is not
settled is a question for whoever is making the story; it goes in their
notes, and the story says what is known or says nothing.

No model is asked anything here. This is a list of the ways such lines are
written, so it finds the ones written those ways and no others: a person
still reads the story before anybody else sees it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

WORKINGS = "the workings"
DOUBT = "a doubt"
ITSELF = "the film talking about itself"
STOCK = "a stock phrase"

_SOURCE = (r"(?:family )?tree|records?|obituar(?:y|ies)|census|register|index|certificate|notice|file|sheet|"
           r"archives?|database|documents?|sources?|research")

_WAYS: tuple[tuple[str, str], ...] = (
    (WORKINGS, rf"\b(?:the|her|his|their|an?|one|two|three|both|several|some|many|that|this|these|those|no|any|every) (?:{_SOURCE})\b[^.?!]{{0,40}}?\b(?:says?|said|shows?|lists?|gives?|has|have|holds?|names?|agrees?|disagrees?|records?)\b"),
    (WORKINGS, r"\b(?:no|any) (?:record|document|source|trace|evidence|mention|proof)s?\b"),
    (WORKINGS, r"\b(?:I|we) (?:have|had|could|can)(?: not|n't|not)? (?:yet )?(?:found|find|traced?|located?|confirm(?:ed)?|verif(?:y|ied))\b"),
    (WORKINGS, r"\b(?:records?|sources?|documents?|accounts?) (?:disagree|differ|conflict|do not|don't|does not|doesn't|stop|run out|are silent|is silent)\b"),
    (WORKINGS, r"\baccording to\b"),
    (DOUBT, r"\b(?:is|are|was|were|remains?|stays?) (?:not|un)(?: yet)? ?(?:settled|established|known|certain|clear|confirmed|proven|recorded|verified)\b"),
    (DOUBT, r"\b(?:I|we) (?:can't|cannot|can not|could not|couldn't|don't|do not) (?:tell you|say|know|be sure)\b"),
    (DOUBT, r"\b(?:nobody|no one) (?:knows|wrote|said|recorded|can say|has found)\b"),
    (DOUBT, r"\b(?:unknown|unclear|unconfirmed|unverified|uncertain|disputed)\b"),
    (DOUBT, r"\b(?:may|might|could) (?:have|well have) been\b|\b(?:probably|presumably|possibly|perhaps|apparently|supposedly|allegedly)\b"),
    (ITSELF, r"\b(?:on|off|from) (?:the|this) (?:map|timeline|screen|slide|page|chart)\b"),
    (ITSELF, r"\b(?:no|a|the|this|that|each|every) (?:pin|dot|marker|slide|caption)\b"),
    (ITSELF, r"\b(?:this|the) (?:film|video|slide|chapter|presentation|recording|narration)\b"),
    (ITSELF, r"\bas (?:you can see|shown|pictured)\b"),
    (STOCK, r"\b(?:a|is a|stands as a) testament to\b|\brich tapestry\b|\bit(?:'s| is) worth noting\b|\blittle did (?:he|she|they|we) know\b"),
    (STOCK, r"\bin (?:conclusion|summary)\b|\bdelve\b|\bjourney of a lifetime\b|\bstood the test of time\b"),
)
_COMPILED = tuple((kind, re.compile(way, re.IGNORECASE)) for kind, way in _WAYS)

_SPOKEN = re.compile(r"^\s*([A-Z][A-Z0-9_ -]*?)\s*(?:\([^)]*\))?\s*:\s+(.*\S)\s*$")
_MARK = re.compile(r"<[^>]*>|\[[^\]]*\]")
_SHOWN = {"h1", "h2", "h3", "h4", "p", "cite", "figcaption", "li", "blockquote", "td", "th"}
_NEVER = {"script", "style", "template", "svg", "head"}


@dataclass(frozen=True)
class Finding:
    """One line that is not story: where it is, what kind, and the words that gave it away."""

    where: str
    line: int
    kind: str
    words: str
    text: str


@dataclass(frozen=True)
class Proof:
    lines: int
    findings: tuple[Finding, ...]

    @property
    def flagged(self) -> int:
        return len({(found.where, found.line) for found in self.findings})

    @property
    def score(self) -> int:
        """Of a hundred: the share of lines that are nothing but story."""
        return 100 if not self.lines else round(100 * (self.lines - self.flagged) / self.lines)


def said(text: str) -> list[tuple[int, str]]:
    """Every line of a script that is said aloud, with its number, without the marks inside it."""
    lines = []
    for number, line in enumerate(text.splitlines(), 1):
        match = _SPOKEN.match(line)
        if match and not line.lstrip().startswith(("#", "//")):
            lines.append((number, " ".join(_MARK.sub(" ", match.group(2)).split())))
    return lines


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[tuple[int, str]] = []
        self._open: list[tuple[str, int, list[str]]] = []
        self._never = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _NEVER:
            self._never += 1
        elif tag in _SHOWN and not self._never:
            self._open.append((tag, self.getpos()[0], []))

    def handle_endtag(self, tag: str) -> None:
        if tag in _NEVER:
            self._never = max(0, self._never - 1)
        elif self._open and self._open[-1][0] == tag:
            _, line, parts = self._open.pop()
            text = " ".join("".join(parts).split())
            if text:
                self.lines.append((line, text))

    def handle_data(self, data: str) -> None:
        if self._open and not self._never:
            self._open[-1][2].append(data)


def shown(html: str) -> list[tuple[int, str]]:
    """Every heading, paragraph and caption a page shows, with the line it starts on."""
    page = _Page()
    page.feed(html)
    page.close()
    return sorted(page.lines)


def read(text: str) -> list[tuple[str, str]]:
    """What in one line is not story: the kind, and the words. Each kind once."""
    found: dict[str, str] = {}
    for kind, way in _COMPILED:
        match = way.search(text)
        if match and kind not in found:
            found[kind] = match.group(0)
    return list(found.items())


def proof(scripts: list[str | Path], page: str | Path | None = None) -> Proof:
    """Read scripts, and a page if one is named, and return every line that is not story."""
    count = 0
    findings: list[Finding] = []

    def take(where: str, lines: list[tuple[int, str]]) -> None:
        nonlocal count
        count += len(lines)
        for number, text in lines:
            findings.extend(Finding(where, number, kind, words, text) for kind, words in read(text))

    for script in scripts:
        take(str(script), said(Path(script).read_text(encoding="utf-8")))
    if page is not None:
        file = Path(page)
        if file.is_dir():
            file = file / "index.html"
        take(str(file), shown(file.read_text(encoding="utf-8")))
    return Proof(count, tuple(findings))


def report(result: Proof) -> str:
    out = [f"{found.where}:{found.line}: {found.kind}: \"{found.words}\"\n    {found.text}" for found in result.findings]
    if result.findings:
        out.append("")
        out.append("Each of these is the making of the story, not the story. Say what is known, or leave it out;")
        out.append("what is not settled goes in the notes of whoever is making it.")
    out.append(f"{result.score} of 100: {result.lines - result.flagged} of {result.lines} lines are nothing but story")
    return "\n".join(out)
