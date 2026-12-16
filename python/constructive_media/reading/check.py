"""Checks on what was read, the way `media say` listens back to each line.

No reader is believed alone. Each page is read by a main reader, a second
reader and, when there is one, a witness, and what they read is compared:

- **Word by word.** Where the main and the second reader disagree, the
  witnesses are asked which of the two they read, with a word either side. A
  disagreement no witness settles, or one where the witnesses side with the
  second reader against the main, is for a person to look at, with a crop of
  the page. A fast model that quietly puts a word right (a misspelt "from"
  read as "form") is caught here: the others read the page as printed.
- **Words counted.** A reader that read far more words than the others has
  very likely gone round in a loop; far fewer, it has dropped some.
- **Loops.** The same words over and over, or a reader that stopped for want
  of room.
- **Sums.** A row that says it is a total is added up from the rows above it.
- **Hard to read.** Lines the reader that says how sure it is was unsure of:
  handwriting, stamps, a smudge. No reader reads handwriting reliably.

What is compared is each reader's words, put in one form first: markup taken
off (Markdown, HTML tables), quotes and dashes made plain, rows of dots left out.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from . import Line, Reading

#: A reader whose count of words is this far from the readers' median (as a share of it, and at least `APART_WORDS`
#: words) read the page differently from the rest.
APART_SHARE, APART_WORDS = 0.2, 12
#: The same run of up to `LOOP_LONGEST` words, this many times running and this many words in all, is a loop.
LOOP_TIMES, LOOP_WORDS, LOOP_LONGEST = 4, 24, 16
#: A line the reader is less sure of than this is hard to read.
UNSURE = 0.75
#: How many words either side of a disagreement a witness must also have read.
CONTEXT = 2
#: A row with more words than this that are not numbers is a sentence, not a row of a table.
TABLE_WORDS = 4
#: Two sums agree within this share of the total, or a hundredth.
SUM_SHARE = 0.0005


@dataclass(frozen=True)
class Word:
    """A word as read, and where it is in the reader's cleaned text."""

    text: str
    start: int
    end: int

    @property
    def key(self) -> str:
        return key(self.text)


@dataclass
class Difference:
    """Where the main and the second reader disagree on a page."""

    main: str
    second: str
    before: str
    after: str
    #: The witnesses that read what the main reader read, and those that read what the second did.
    for_main: list[str] = field(default_factory=list)
    for_second: list[str] = field(default_factory=list)
    #: What a person settled it as, and who: kept (`store`) and put into the text.
    chosen: str | None = None
    chosen_by: str = ""

    @property
    def told(self) -> dict[str, str]:
        """What it is known by, where it is kept."""
        return {"main": self.main, "second": self.second, "before": self.before, "after": self.after}

    @property
    def settled(self) -> bool:
        """Whether the witnesses side with the main reader and none with the second: the main reading stands."""
        return bool(self.for_main) and not self.for_second

    @property
    def why(self) -> str:
        if self.settled:
            return "the witnesses read what the main reader read"
        if self.for_second and not self.for_main:
            return "the witnesses read what the second reader read: the main reader may have put it wrong"
        if self.for_main and self.for_second:
            return "the witnesses are split"
        return "no witness read either"

    def as_dict(self) -> dict[str, Any]:
        return {"main": self.main, "second": self.second, "before": self.before, "after": self.after,
                "for_main": self.for_main, "for_second": self.for_second, "settled": self.settled,
                "why": self.why, "chosen": self.chosen, "chosen_by": self.chosen_by}


@dataclass
class Sum:
    """A row that says it is a total, added up from the rows above it, by one reader."""

    reader: str
    row: str
    rows: int
    told: list[float]
    added: list[float]
    #: Rows above it with more numbers than most: a number read as two ("45 00" for 45.00) or a stray mark.
    odd: list[str] = field(default_factory=list)

    @property
    def right(self) -> bool:
        return all(_same(a, b) for a, b in zip(self.told, self.added))

    def as_dict(self) -> dict[str, Any]:
        return {"reader": self.reader, "row": self.row, "rows": self.rows, "told": self.told, "added": self.added,
                "right": self.right, "odd": self.odd}


@dataclass
class Checked:
    """What the checks found on one page."""

    counts: dict[str, int] = field(default_factory=dict)
    apart: dict[str, str] = field(default_factory=dict)
    loops: dict[str, str] = field(default_factory=dict)
    differences: list[Difference] = field(default_factory=list)
    sums: list[Sum] = field(default_factory=list)
    unsure: list[Line] = field(default_factory=list)

    @property
    def to_look_at(self) -> list[Difference]:
        return [d for d in self.differences if not d.settled and d.chosen is None]

    def as_dict(self) -> dict[str, Any]:
        return {"counts": self.counts, "apart": self.apart, "loops": self.loops,
                "differences": [d.as_dict() for d in self.differences], "sums": [s.as_dict() for s in self.sums],
                "unsure": [line.as_dict() for line in self.unsure]}


def clean(text: str) -> str:
    """What a reader wrote, in one plain form: no front matter, pictures, HTML or Markdown marks; plain quotes and
    dashes; a table's cells apart by spaces and its rows by lines."""
    text = re.sub(r"\A\s*---\s*\n.*?\n---\s*\n", "", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    # A table row written a cell to a line is one row.
    text = re.sub(r"<tr\b.*?</tr>", lambda row: " ".join(row.group().split()), text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(td|th)>", " ", text, flags=re.I)
    text = re.sub(r"</tr>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    # LaTeX a model wrote for underlining or bold: \(\underline{\text{Contract}}\) is "Contract".
    text = re.sub(r"\\(?:underline|text|textbf|textit|textrm|mathrm|mathbf|emph)\s*\{", "", text)
    text = re.sub(r"\\[()\[\]]", " ", text)
    text = re.sub(r"(?<=\w)\}+|\}+(?=[\s.,;:)])", "", text)
    for old, new in (("“", '"'), ("”", '"'), ("„", '"'), ("’", "'"), ("‘", "'"), ("–", "-"), ("—", "-"),
                     ("\u00a0", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&nbsp;", " ")):
        text = text.replace(old, new)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*$", "", text)       # a Markdown table's rule
    text = text.replace("|", " ")
    text = re.sub(r"\*\*|__|(?<!\w)\*(?=\w)|(?<=\w)\*(?!\w)", "", text)
    text = re.sub(r"\\([_$\-.()\"*#\[\]{}!&%])", r"\1", text)
    return text


def words(text: str) -> list[Word]:
    """A reader's words, in its cleaned text, leaving out rows of dots and lone marks."""
    return [Word(m.group(), m.start(), m.end()) for m in re.finditer(r"\S+", text)
            if not re.fullmatch(r"[.\s·•…_|-]{2,}|[.|•·_]", m.group())]


def key(word: str) -> str:
    """A word as it is compared: in small letters, without the marks around it."""
    plain = word.lower().strip(".,;:!?()[]{}\"'*")
    return plain or word.lower()


def misread(meant: str, read: str) -> float:
    """The share of the words on a page that were read wrong, from 0 to 1: each word put wrong, left out or made
    up counts once, as a transcription is scored (`audio.check.word_error`), but words keep their marks of money
    and their case is ignored, so "$12" read as "S12" is wrong and "Owner" read as "owner" is not."""
    wanted = [w.key for w in words(clean(meant))]
    got = [w.key for w in words(clean(read))]
    if not wanted:
        return 0.0 if not got else 1.0
    previous = list(range(len(got) + 1))
    for i, a in enumerate(wanted, start=1):
        current = [i] + [0] * len(got)
        for j, b in enumerate(got, start=1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a != b))
        previous = current
    return min(1.0, previous[-1] / len(wanted))


def counted(readings: dict[str, Reading]) -> dict[str, int]:
    """How many words each reader read."""
    return {name: len(words(clean(reading.text))) for name, reading in readings.items()}


def apart(counts: dict[str, int]) -> dict[str, str]:
    """The readers whose count of words is far from the readers' median, and which way: a loop, or words dropped."""
    if len(counts) < 2:
        return {}
    middle = median(counts.values())
    out = {}
    for name, count in counts.items():
        room = max(APART_WORDS, APART_SHARE * middle)
        if count > middle + room:
            out[name] = f"{count} words where the readers' median is {middle:g}: more than the others (a loop?)"
        elif count < middle - room:
            out[name] = f"{count} words where the readers' median is {middle:g}: fewer than the others (words dropped?)"
    return out


def loop(reading: Reading) -> str | None:
    """How a reader went round in a loop, if it did: the same words over and over, or it ran out of room."""
    keys = [w.key for w in words(clean(reading.text))]
    for length in range(1, LOOP_LONGEST + 1):
        k = 0
        while k + 2 * length <= len(keys):
            times = 1
            while keys[k + times * length:k + (times + 1) * length] == keys[k:k + length]:
                times += 1
            if times >= LOOP_TIMES and times * length >= LOOP_WORDS:
                said = " ".join(keys[k:k + length])
                return f'"{said[:60]}" {times} times running'
            k += max(1, (times - 1) * length) if times > 1 else 1
    if reading.cut_off:
        return "it stopped where it ran out of room"
    return None


def compare(main: Reading, second: Reading, witnesses: dict[str, Reading]) -> list[Difference]:
    """Where the main and the second reader disagree, word by word, and which the witnesses side with. A page
    number one reader has at the top or bottom and the other left out is not a disagreement."""
    mine, theirs = words(clean(main.text)), words(clean(second.text))
    a, b = [w.key for w in mine], [w.key for w in theirs]
    said = {name: " " + " ".join(w.key for w in words(clean(reading.text))) + " "
            for name, reading in witnesses.items()}
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if _page_number(a, b, i1, i2, j1, j2):
            continue
        # Two words either side, so that a word one reader left out is not found merely because the words
        # around it are.
        left, right = a[max(0, i1 - CONTEXT):i1], a[i2:i2 + CONTEXT]
        phrase_a = " ".join([*left, *a[i1:i2], *right])
        phrase_b = " ".join([*left, *b[j1:j2], *right])
        out.append(Difference(
            main=" ".join(w.text for w in mine[i1:i2]), second=" ".join(w.text for w in theirs[j1:j2]),
            before=" ".join(w.text for w in mine[max(0, i1 - 6):i1]), after=" ".join(w.text for w in mine[i2:i2 + 6]),
            for_main=[name for name, text in said.items() if f" {phrase_a} " in text],
            for_second=[name for name, text in said.items() if f" {phrase_b} " in text],
        ))
    return out


def _page_number(a: list[str], b: list[str], i1: int, i2: int, j1: int, j2: int) -> bool:
    """Whether a difference is only a page number, such as `12` or `-12-`, that one reader has at the top or the
    bottom of the page and the other left out."""
    one, other = (a[i1:i2], b[j1:j2]) if i2 > i1 else (b[j1:j2], a[i1:i2])
    if other or not 1 <= len(one) <= 3 or not re.fullmatch(r"-?(\d{1,4}|[ivxlc]{1,6})-?|page\d+", "".join(one)):
        return False
    return i1 in (0, len(a)) or i2 in (0, len(a)) or j1 in (0, len(b)) or j2 in (0, len(b))


_NUMBER = re.compile(r"(?<![\w.])[-(]?\$?\d[\d,]*(?:\.\d+)?\)?%?(?![\w])")


def numbers(row: str) -> list[float]:
    """The numbers in a row of a table, as written there: `2,450` is 2450, `(12)` is -12, `$5` is 5."""
    out = []
    for found in _NUMBER.findall(row):
        plain = found.replace("$", "").replace(",", "").rstrip("%")
        negative = plain.startswith("(") and plain.endswith(")")
        plain = plain.strip("()")
        try:
            out.append(-float(plain) if negative else float(plain))
        except ValueError:
            continue
    return out


def tabular(row: str) -> bool:
    """Whether a row reads as a row of a table: some numbers, and few other words."""
    found = numbers(row)
    others = [w for w in row.split() if not _NUMBER.fullmatch(w)]
    return bool(found) and len(others) <= TABLE_WORDS


def sums(name: str, reading: Reading) -> list[Sum]:
    """Each row of a table a reader read that says it is a total, added up from the rows of the table just above
    it: the last numbers of each row, as many as the total has, column by column. A sentence that mentions a total
    is no table."""
    rows = [row.strip() for row in clean(reading.text).splitlines() if row.strip()]
    out = []
    for k, row in enumerate(rows):
        if not re.search(r"\btotals?\b", row, flags=re.I) or not tabular(row):
            continue
        told = numbers(row)
        above: list[tuple[str, list[float]]] = []
        for earlier in reversed(rows[max(0, k - 80):k]):
            found = numbers(earlier)
            if tabular(earlier) and len(found) >= len(told):
                above.append((earlier, found))
            elif above:
                break
        if len(above) < 2:
            continue
        added = [round(sum(found[-len(told):][c] for _, found in above), 6) for c in range(len(told))]
        most = max(set(len(found) for _, found in above), key=lambda n: sum(1 for _, f in above if len(f) == n))
        odd = [earlier for earlier, found in reversed(above) if len(found) > most]
        out.append(Sum(name, row, len(above), told, added, odd))
    return out


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.01, SUM_SHARE * max(abs(a), abs(b)))


def unsure(readings: dict[str, Reading]) -> list[Line]:
    """The lines a reader that says how sure it is was unsure of."""
    for reading in readings.values():
        if any(line.confidence is not None for line in reading.lines):
            return [line for line in reading.lines if line.confidence is not None and line.confidence < UNSURE]
    return []


def check(readings: dict[str, Reading], order: Sequence[str]) -> Checked:
    """Every check on one page, read by the readers in `order`: the main reader first, then the second, then the
    witnesses."""
    out = Checked(counts=counted(readings))
    for name in order:
        found = loop(readings[name])
        if found:
            out.loops[name] = found
    # A reader that looped is not counted in the median it would drag up.
    steady = {name: count for name, count in out.counts.items() if name not in out.loops}
    out.apart = apart(steady) if len(steady) >= 2 else {
        name: why for name, why in apart(out.counts).items() if name in out.loops}
    if len(order) >= 2:
        out.differences = compare(readings[order[0]], readings[order[1]], {n: readings[n] for n in order[2:]})
    for name in order:
        out.sums += sums(name, readings[name])
    out.unsure = unsure(readings)
    return out


def chosen(checked: Checked, order: Sequence[str]) -> str:
    """Whose reading of a page to keep: the main reader's, unless it looped, or read far more or fewer words than
    the others, and another did not."""
    def sound(name: str) -> bool:
        return name not in checked.loops and name not in checked.apart

    if not order or sound(order[0]):
        return order[0] if order else ""
    return next((name for name in order[1:] if sound(name)), order[0])


def place(difference: Difference, lines: Sequence[Line]) -> Line | None:
    """The line of a page a disagreement is on, by a reader that says where its lines are: the one that holds the
    most of the words around it."""
    if not lines:
        return None
    target = " ".join([*difference.before.split()[-4:], difference.main or difference.second,
                       *difference.after.split()[:3]]).lower()
    best, size = None, 0
    for line in lines:
        if line.box is None:
            continue
        text = line.text.lower()
        found = difflib.SequenceMatcher(None, text, target, autojunk=False).find_longest_match(
            0, len(text), 0, len(target)).size
        if found > size:
            best, size = line, found
    return best if size >= 4 else None


#: How tall the label above a crop is, in its pixels.
LABEL = 30


def _strip(box: tuple[float, float, float, float], height: int) -> tuple[int, int]:
    """The rows of a page a crop of `box` takes: the box, and as much again above and below it."""
    _, top, _, tall = box
    pad = max(int(tall * height), 20)
    y0 = max(0, int(top * height) - pad)
    return y0, max(min(height, int((top + tall) * height) + pad), y0 + 1)


def boxed(box: tuple[float, float, float, float], height: int) -> tuple[float, float, float, float]:
    """Where a box of a page `height` pixels tall is in the crop made of it, under the crop's label: left, top,
    width and height as shares of the strip, for a page that shows the crop to start on the place."""
    left, top, wide, tall = box
    y0, y1 = _strip(box, height)
    return (round(left, 4), round((top * height - y0) / (y1 - y0), 4), round(wide, 4),
            round(tall * height / (y1 - y0), 4))


def crop(picture: Path, box: tuple[float, float, float, float], target: Path, label: str) -> Path:
    """The strip of a page a box is in, the page's whole width, with a label above it."""
    from PIL import Image, ImageDraw

    with Image.open(picture) as opened:
        page = opened.convert("RGB")
    width, height = page.size
    left, top, wide, tall = box
    y0, y1 = _strip(box, height)
    strip = page.crop((0, y0, width, y1))
    draw = ImageDraw.Draw(strip)
    draw.rectangle((max(0, int(left * width) - 4), int(top * height) - y0 - 4,
                    min(width - 1, int((left + wide) * width) + 4), int((top + tall) * height) - y0 + 4),
                   outline=(220, 40, 40), width=2)
    out = Image.new("RGB", (width, strip.size[1] + LABEL), "white")
    ImageDraw.Draw(out).text((10, 8), label, fill=(200, 0, 0))
    out.paste(strip, (0, LABEL))
    target.parent.mkdir(parents=True, exist_ok=True)
    out.save(target)
    return target


def settle(text: str, difference: Difference, chosen: str) -> str | None:
    """The main reader's text, as it wrote it, with a disagreement put as a person settled it: the main reader's
    words there replaced by `chosen`, or taken out with the space beside them when it is nothing. Found by the
    words either side, up to three before and two after; None when they are not found once and once only, so
    nothing is put in the wrong place."""
    raw = list(re.finditer(r"\S+", text))
    keys = [key(m.group()) for m in raw]
    before = [key(w) for w in difference.before.split()][-3:]
    main = [key(w) for w in difference.main.split()]
    after = [key(w) for w in difference.after.split()][:2]
    places = []
    for at in range(len(before), len(keys) - len(main) - len(after) + 1):
        if (keys[at - len(before):at] == before and keys[at:at + len(main)] == main
                and keys[at + len(main):at + len(main) + len(after)] == after):
            places.append(at)
    if len(places) != 1:
        return None
    at = places[0]
    if main:
        start, end = raw[at].start(), raw[at + len(main) - 1].end()
        if not chosen:
            # Nothing is there: the space that set the words apart goes with them, and the line is left a line.
            after_it = re.match(r"[ \t]+", text[end:])
            if after_it:
                end += after_it.end()
            else:
                start -= len(text[:start]) - len(text[:start].rstrip(" \t"))
        return text[:start] + chosen + text[end:]
    if not chosen:
        return text
    if at > 0:
        where = raw[at - 1].end()
        return text[:where] + " " + chosen + text[where:]
    where = raw[at].start() if raw else 0
    return text[:where] + chosen + " " + text[where:]
