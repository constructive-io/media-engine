"""A short's title held to what is said in it.

An editor's title can name what nobody said: "$10k a month" for "five figures a month", "10x" for "a lot faster", a
company's name for "they". A title is a short's file name and the first thing a person reads of it, so a fact in it
must be one of the short's own. Three kinds of fact are looked for, by what can be counted, with no model:

- **a number or an amount**: a figure (`5`, `40%`, `10x`, `$10k`, `1.5M`) or a number in words (`five`, `forty
  thousand`). It is in the short when the same value is said there, in figures or in words.
- **a name**: a word written in capitals or with a capital inside it (`API`, `GitHub`), or, in a title not written
  in capitals word by word, a word with a capital that does not start it. It is in the short when the word is said,
  in any case. In a title with a capital on every word, an ordinary name (`Lovable`) cannot be told from any other
  word, and is not looked for.

A title with a fact that is not said is not used: the short is titled by its opening words instead (`shorts._title`),
and a note says why.
"""

from __future__ import annotations

import re
from collections.abc import Callable

#: Numbers in words, and what each is worth.
UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000,
          "trillion": 1_000_000_000_000}
#: A figure's letter after it, and what it multiplies it by.
SUFFIXES = {"k": 1_000, "m": 1_000_000, "mm": 1_000_000, "b": 1_000_000_000, "bn": 1_000_000_000,
            "t": 1_000_000_000_000}
#: Words a title in capitals word by word leaves small.
SMALL = {"a", "an", "the", "and", "or", "but", "nor", "of", "to", "in", "on", "at", "for", "by", "with", "from", "as",
         "is", "vs", "via", "up", "out", "into", "over", "per", "it", "its"}
_FIGURE = re.compile(r"(?<![\w.])\$?(\d[\d,]*(?:\.\d+)?)\s*(k|mm|m|bn|b|t|x|%)?(?![\w])", re.IGNORECASE)


def _value(number: str, suffix: str | None) -> float:
    value = float(number.replace(",", ""))
    return value * SUFFIXES.get((suffix or "").lower(), 1)


def numbers(text: str) -> set[float]:
    """Every value a text names, in figures (`$10k`, `1.5M`, `40%`, `40 thousand`) or in words (`forty thousand`,
    `nine`)."""
    found = {_value(m[1], m[2]) for m in _FIGURE.finditer(text)}
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s+(hundred|thousand|million|billion|trillion)", text.lower()):
        found.add(_value(m[1], None) * SCALES[m[2]])
    total, current, going = 0.0, 0.0, False
    for word in [*re.findall(r"[a-z]+", text.lower().replace("-", " ")), ""]:
        if word in UNITS:
            current += UNITS[word]
            going = True
        elif word in SCALES and going:
            if word == "hundred":
                current = (current or 1) * 100
            else:
                total, current = total + (current or 1) * SCALES[word], 0.0
        elif word == "and" and going:
            continue
        else:
            if going:
                found.add(total + current)
            total, current, going = 0.0, 0.0, False
    return found


def _named(title: str) -> list[str]:
    """The words of a title that are names, as far as can be told (see the module's notes)."""
    words = re.findall(r"[A-Za-z][\w'’/&.-]*", title)
    # A title with a capital on every word but the small ones ("Why the Cloud Lost Us"): a capital says nothing.
    big = [w for w in words[1:] if w.lower() not in SMALL]
    every = bool(big) and all(w[0].isupper() for w in big)
    out = []
    for k, word in enumerate(words):
        bare = word.strip(".-'’")
        if len(bare) < 2:
            continue
        # Each part of a word joined by a hyphen or a slash (`Bare-Metal`, `CI/CD`) on its own.
        pieces = [x for x in re.split(r"[-/&]", bare) if x]
        inner = any(any(c.isupper() for c in x[1:]) and not x.isupper() for x in pieces)
        if inner or any(x.isupper() and len(re.sub(r"[^A-Za-z]", "", x)) >= 2 for x in pieces):
            out.append(bare)
        elif not every and k > 0 and bare[0].isupper():
            out.append(bare)
    return out


def unsaid(title: str, said: str) -> list[str]:
    """The facts a title names that are not in what is said: its figures and numbers, and its names."""
    out = []
    known = numbers(said)
    for m in _FIGURE.finditer(title):
        value = _value(m[1], m[2])
        if not any(abs(value - k) <= 1e-6 * max(1.0, abs(k)) for k in known):
            out.append(m[0].strip())
    worded = numbers(_FIGURE.sub(" ", title)) - {_value(m[1], m[2]) for m in _FIGURE.finditer(title)}
    for value in sorted(worded):
        if not any(abs(value - k) <= 1e-6 * max(1.0, abs(k)) for k in known):
            out.append(f"{value:g}")
    heard = set(re.findall(r"[a-z0-9]+", said.lower()))
    for name in _named(title):
        parts = [p for p in re.findall(r"[a-z0-9]+", name.lower()) if p]
        if parts and not all(p in heard for p in parts):
            out.append(name)
    return list(dict.fromkeys(out))


def checked(title: str | None, said: str, fallback: Callable[[], str]) -> tuple[str, str | None]:
    """A title that names only what is said in the short (`said`), or the title `fallback` gives in its place, and a
    note saying why; the title as it is, and None, when it holds."""
    if not title:
        return fallback(), None
    missing = unsaid(title, said)
    if not missing:
        return title, None
    instead = fallback()
    return instead, (f"title \"{title}\" names {', '.join(missing)}, not said in the short: titled \"{instead}\" "
                     "by its opening words instead")
