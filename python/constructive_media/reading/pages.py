"""The pages of a document: a picture is one page, a PDF is its pages.

A page of a PDF that carries its own text (one made by a program, not a
scanner) is taken as it is: nothing reads better than the words the PDF holds.
A page without is drawn as a picture, to be read. PDFs are opened with
pypdfium2 (BSD-3-Clause or Apache-2.0), which bundles PDFium (BSD-3-Clause),
and is imported only when a PDF is opened.

Every page is known by `key`: the SHA-256 of the file it is in, and for a page
of a PDF its number and how finely it is drawn. A page read before is known
again by it, wherever the file has been moved.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import ReadingError

#: How finely a page of a PDF is drawn to be read, in dots an inch.
DPI = 200
#: A page of a PDF whose own text has at least this many words is taken as it is, not read.
TEXT_WORDS = 10
#: Files read as pictures.
PICTURES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"}


@dataclass(frozen=True)
class Page:
    """One page: its number from 1, its key, the picture to read, and the PDF's own text when it has some."""

    number: int
    key: str
    picture: Path | None = None
    text: str | None = None


def digest(path: Path) -> str:
    """A file's SHA-256."""
    found = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            found.update(chunk)
    return found.hexdigest()


def wanted(chosen: str | None, count: int) -> list[int]:
    """The page numbers a choice such as `1-3,7` names, from 1, within a document of `count` pages; all of them
    when there is no choice."""
    if not chosen:
        return list(range(1, count + 1))
    out: list[int] = []
    for part in chosen.split(","):
        found = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not found:
            raise ReadingError(f"--pages {chosen!r}: write page numbers and ranges, such as 1-3,7")
        first, last = int(found.group(1)), int(found.group(2) or found.group(1))
        if first < 1 or last < first:
            raise ReadingError(f"--pages {chosen!r}: {part.strip()} is not a range of pages")
        out += [n for n in range(first, last + 1) if n <= count and n not in out]
    if not out:
        raise ReadingError(f"--pages {chosen!r}: the document has {count} pages")
    return out


def pages(source: Path, work: Path, *, chosen: str | None = None, dpi: int = DPI,
          own_text: bool = True) -> Iterator[Page]:
    """The pages of `source`, a picture or a PDF, those `chosen` only (`wanted`). A page of a PDF with text of its
    own comes with it, unless `own_text` is false; one without is drawn into `work`, once."""
    source = Path(source).expanduser()
    if not source.is_file():
        raise ReadingError(f"{source}: no such file")
    kind = source.suffix.lower()
    if kind in PICTURES:
        if wanted(chosen, 1) != [1]:
            raise ReadingError(f"{source} is one picture, so its only page is 1")
        yield Page(1, digest(source), picture=source)
        return
    if kind != ".pdf":
        raise ReadingError(f"{source}: a picture (PNG, JPEG, TIFF, ...) or a PDF is read, not a {kind or 'file without a kind'}")
    yield from _pdf_pages(source, work, chosen, dpi, own_text)


def _pdf_pages(source: Path, work: Path, chosen: str | None, dpi: int, own_text: bool) -> Iterator[Page]:
    import pypdfium2 as pdfium

    sha = digest(source)
    try:
        document = pdfium.PdfDocument(str(source))
    except pdfium.PdfiumError as error:
        raise ReadingError(f"{source}: not a PDF that can be opened ({error})") from None
    try:
        for number in wanted(chosen, len(document)):
            page = document[number - 1]
            try:
                text = None
                if own_text:
                    found = page.get_textpage()
                    try:
                        text = found.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
                    finally:
                        found.close()
                key = f"{sha}:p{number}@{dpi}"
                if text is not None and len(text.split()) >= TEXT_WORDS:
                    yield Page(number, key, text=text.strip())
                    continue
                picture = work / f"{sha[:16]}-p{number:04d}@{dpi}.png"
                if not picture.is_file():
                    picture.parent.mkdir(parents=True, exist_ok=True)
                    drawn = page.render(scale=dpi / 72).to_pil()
                    part = picture.with_name(f".{picture.name}.part")
                    drawn.save(part, format="PNG")
                    part.replace(picture)
                yield Page(number, key, picture=picture)
            finally:
                page.close()
    finally:
        document.close()


def numbered(pages: Sequence[Page]) -> str:
    """Page numbers in a few words: `1-3, 7`."""
    out: list[str] = []
    numbers = sorted(page.number for page in pages)
    k = 0
    while k < len(numbers):
        j = k
        while j + 1 < len(numbers) and numbers[j + 1] == numbers[j] + 1:
            j += 1
        out.append(str(numbers[k]) if j == k else f"{numbers[k]}-{numbers[j]}")
        k = j + 1
    return ", ".join(out)
