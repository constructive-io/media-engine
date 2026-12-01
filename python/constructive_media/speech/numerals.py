"""A number written out in English words, as it is said aloud.

A speech model is handed sounds, and what turns writing into sounds looks
words up. `1984` is not a word. Before anything can be looked up it has to
be *nineteen eighty-four*, or *one thousand, nine hundred and eighty-four*,
or *the nineteen hundred and eighty-fourth*, and which of those is for
whoever read the sentence to say.

    numerals.words(1234)                  # 'one thousand, two hundred and thirty-four'
    numerals.words(21, to="ordinal")      # 'twenty-first'
    numerals.words(1984, to="year")       # 'nineteen eighty-four'
    numerals.words(3.14)                  # 'three point one four'
    numerals.aloud("got 800,000 downloads")  # 'got eight hundred thousand downloads'

The usual package for this, `num2words`, is LGPL, and the engine neither
asks for nor leans on anything that is not MIT, Apache-2.0 or BSD. Kokoro's
text front end imports that package by name. `stand_in()` is a module to
put where it would be when it is not installed: it has the one function
the front end calls, and answers for English only.
"""

from __future__ import annotations

import re
import types
from decimal import Decimal
from typing import Any

UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
#: What each further three digits are called.
THOUSANDS = ("thousand million billion trillion quadrillion quintillion sextillion septillion octillion nonillion "
             "decillion undecillion duodecillion tredecillion quattuordecillion quindecillion sexdecillion "
             "septendecillion octodecillion novemdecillion vigintillion").split()
#: Counting words whose place in a row is not the word with `th` on it.
PLACES = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
          "twelve": "twelfth"}
ENDINGS = {1: "st", 2: "nd", 3: "rd"}
#: The name the package this stands in for is imported by.
STANDS_FOR = "num2words"
KINDS = ("cardinal", "ordinal", "ordinal_num", "year")


def words(number: int | float | str | Decimal, to: str = "cardinal") -> str:
    """`number` in words: counted (`cardinal`), placed in a row (`ordinal`, `ordinal_num`) or as a `year`."""
    if to not in KINDS:
        raise NotImplementedError(f"a number is written out as one of {', '.join(KINDS)}, not as {to!r}")
    if isinstance(number, str):
        number = Decimal(number.replace(",", "").strip())
    if isinstance(number, Decimal):
        number = int(number) if number == number.to_integral_value() else float(number)
    if isinstance(number, float):
        if number != number or number in (float("inf"), float("-inf")):
            raise ValueError(f"{number!r} is not a number that can be said")
        if not number.is_integer():
            if to != "cardinal":
                raise TypeError(f"only a whole number has a place in a row or is a year: {number!r}")
            return _fraction(number)
    whole = int(number)
    if to == "ordinal":
        return _placed(whole)
    if to == "ordinal_num":
        return f"{whole}{_ending(whole)}"
    if to == "year":
        return _year(whole)
    return _counted(whole)


def _under_hundred(number: int) -> str:
    if number < 20:
        return UNITS[number]
    tens, units = divmod(number, 10)
    return TENS[tens - 2] + (f"-{UNITS[units]}" if units else "")


def _under_thousand(number: int) -> str:
    hundreds, rest = divmod(number, 100)
    if not hundreds:
        return _under_hundred(rest)
    return f"{UNITS[hundreds]} hundred" + (f" and {_under_hundred(rest)}" if rest else "")


def _counted(number: int) -> str:
    if number < 0:
        return f"minus {_counted(-number)}"
    if number < 1000:
        return _under_thousand(number)
    groups: list[int] = []
    while number:
        number, group = divmod(number, 1000)
        groups.append(group)
    if len(groups) > len(THOUSANDS) + 1:
        # No name reaches this far, so it is read out a figure at a time.
        figures = "".join(f"{group:03d}" for group in reversed(groups)).lstrip("0")
        return " ".join(UNITS[int(figure)] for figure in figures)
    said = [f"{_under_thousand(group)} {THOUSANDS[at - 1]}" for at, group in enumerate(groups) if at and group]
    said.reverse()
    last = groups[0]
    if not last:
        return ", ".join(said)
    # 'one thousand and one', but 'one thousand, one hundred and one'.
    return ", ".join(said) + (" and " if last < 100 else ", ") + _under_thousand(last)


def _placed(number: int) -> str:
    if number < 0:
        return f"minus {_placed(-number)}"
    counted = _counted(number)
    at = max(counted.rfind(" "), counted.rfind("-")) + 1
    start, last = counted[:at], counted[at:]
    if last in PLACES:
        return start + PLACES[last]
    return start + (f"{last[:-1]}ieth" if last.endswith("y") else f"{last}th")


def _ending(number: int) -> str:
    return "th" if abs(number) % 100 in (11, 12, 13) else ENDINGS.get(abs(number) % 10, "th")


def _year(number: int) -> str:
    if number < 0:
        return f"{_year(-number)} BC"
    centuries, rest = divmod(number, 100)
    # 'two thousand and five' and 'forty-two' are counted; 'nineteen oh-five' is said in two halves.
    if not centuries or centuries >= 100 or (centuries % 10 == 0 and rest < 10):
        return _counted(number)
    start = _under_hundred(centuries)
    if not rest:
        return f"{start} hundred"
    return f"{start} oh-{UNITS[rest]}" if rest < 10 else f"{start} {_under_hundred(rest)}"


def _fraction(number: float) -> str:
    written = format(Decimal(repr(abs(number))), "f")
    whole, _, after = written.partition(".")
    said = f"{_counted(int(whole))} point {' '.join(UNITS[int(figure)] for figure in after)}"
    return f"minus {said}" if number < 0 else said


#: A tail written straight after a number: a place in a row, a plural, a percent, "or more",
#: a scale ("10k", "1.5M", "2B", "3bn") or a times ("10x").
_WRITTEN = re.compile(r"(?<![\w.])(?P<neg>-)?(?P<cur>[$£€])?(?P<num>\d[\d,]*(?:\.\d+)?)"
                      r"(?P<tail>(?i:st|nd|rd|th|k|x)|s| ?\+ ?%|%|\+|M|B|bn)?(?![\w])")
_CURRENCY = {"$": "dollars", "£": "pounds", "€": "euros"}
_ONE_CURRENCY = {"$": "dollar", "£": "pound", "€": "euro"}
#: What a hundredth of each currency is called, one and more than one.
_CENTS = {"$": ("cent", "cents"), "£": ("penny", "pence"), "€": ("cent", "cents")}
_SCALES = {"k": "thousand", "m": "million", "b": "billion", "bn": "billion"}
#: Figures grouped in thousands as they are written: "1,000", "12,345,678". "1,2" is two numbers.
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_SAID_FIGURES = ["oh", *UNITS[1:10]]
#: A range written with a dash between two numbers ("14-16") is said "fourteen to sixteen".
_RANGE = re.compile(r"(?<=\d)[-–](?=[$£€]?\d)")
#: Money with its scale written as a word after it: "$1.5 million" is "one point five million dollars".
_MONEY_SCALED = re.compile(r"(?<![\w.])(?P<cur>[$£€])(?P<num>\d[\d,]*(?:\.\d+)?)\s+(?P<scale>thousand|million|billion|trillion)\b")
#: Cents written with their sign, before or after: "¢50", "50¢".
_CENT_SIGN = re.compile(r"(?<![\w.])¢(?P<a>\d+)(?!\w)|(?<![\w.])(?P<b>\d+)¢")
#: A quarter of a year: "Q1" is "Q one".
_QUARTER = re.compile(r"\bQ(?P<n>[1-4])\b")
#: Every hour of every day.
_ALWAYS = re.compile(r"(?<![\w/])24/7(?![\w/])")
#: A time of day: "3:30" is "three thirty", "3:05" "three oh five", "3:00" "three o'clock".
_TIME = re.compile(r"(?<![\w:.])(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?![\w:])")


def aloud(text: str) -> str:
    """`text` with every number written in figures said in words, the way a person reading it
    out would say it: "800,000" is *eight hundred thousand*, "13th" *thirteenth*, "2011"
    *twenty eleven*, "0.5%" *zero point five percent*, "$5" *five dollars*, "$3.50" *three
    dollars fifty*, "$1.5 million" and "$1.5M" *one point five million dollars*, "14-16"
    *fourteen to sixteen*, "70+%" *seventy plus percent*, "the 1000s" *the thousands*,
    "10x" *ten x*, "Q1" *Q one*, "3:30" *three thirty*. Counted numbers leave out the "and"
    an American leaves out.

    It serves both ends of a line. On the way to a voice, so that a model that looks words
    up is handed words. And in the check after: a transcriber writes "800,000" where a
    script says "eight hundred thousand", or the other way round, and the two have to be
    compared word for word.
    """
    text = _RANGE.sub(" to ", text)
    text = _MONEY_SCALED.sub(_money_scaled, text)
    text = _CENT_SIGN.sub(_cent_sign, text)
    text = _QUARTER.sub(lambda match: "Q " + UNITS[int(match["n"])], text)
    text = _TIME.sub(_time, text)
    text = _ALWAYS.sub("twenty-four seven", text)
    return _WRITTEN.sub(_said, text)


def _money_scaled(match: re.Match) -> str:
    said = _said_plain(match["num"], "", None, match)
    return f"{said} {match['scale']} {_CURRENCY[match['cur']]}"


def _cent_sign(match: re.Match) -> str:
    n = int(match["a"] or match["b"])
    return f"{_counted(n).replace(',', '').replace(' and ', ' ')} {'cent' if n == 1 else 'cents'}"


def _time(match: re.Match) -> str:
    hour, minute = int(match["h"]), int(match["m"])
    said = _under_hundred(hour)
    if not minute:
        return f"{said} o'clock"
    return f"{said} {'oh ' + UNITS[minute] if minute < 10 else _under_hundred(minute)}"


def _said(match: re.Match) -> str:
    number, tail, currency = match["num"], (match["tail"] or "").replace(" ", ""), match["cur"]
    ending = ""
    if number.endswith(","):
        number, ending = number[:-1], ","
    if "," in number and not _GROUPED.fullmatch(number):
        # Not thousands but a list: each number said on its own.
        parts = number.split(",")
        said = ", ".join(_said_plain(part, "", None, match) for part in parts[:-1])
        said += ", " + _said_plain(parts[-1], tail, currency, match)
    else:
        said = _said_plain(number, tail, currency, match)
    return ("minus " if match["neg"] else "") + said + ending


def _said_plain(number: str, tail: str, currency: str | None, match: re.Match) -> str:
    grouped = "," in number
    whole, _, after = number.replace(",", "").partition(".")
    if not whole.isdigit():
        return match[0]
    n = int(whole)
    scale = _SCALES.get(tail.lower()) if tail not in ("", "s") else None
    if tail.lower() in ("st", "nd", "rd", "th") and not after:
        said = _placed(n)
    elif currency and len(after) == 2 and not scale:
        # Money to the cent is said as money is: "three dollars fifty", "fifty cents".
        return _to_the_cent(n, int(after), currency)
    elif not after and not grouped and not currency and not scale and len(whole) == 4 and 1100 <= n <= 2099 \
            and n % 1000 >= 10:
        said = _year(n)
    else:
        said = _counted(n)
        if after:
            said += " point " + " ".join(_SAID_FIGURES[int(figure)] for figure in after)
    said = said.replace(",", "").replace(" and ", " ")
    if tail == "s" and not after:
        # "the 1000s" are the thousands, not the one thousands.
        first, _, rest = said.partition(" ")
        if first == "one" and rest in ("hundred", "thousand", "million", "billion", "trillion"):
            said = rest
        said = said[:-1] + "ies" if said.endswith("y") else said + "s"
    elif tail == "%":
        said += " percent"
    elif tail == "+%":
        said += " plus percent"
    elif tail == "+":
        said += " plus"
    elif tail.lower() == "x":
        said += " x"
    elif scale:
        said += " " + scale
    if currency:
        said += " " + (_ONE_CURRENCY if n == 1 and not after and not scale else _CURRENCY)[currency]
    return said


def _to_the_cent(n: int, cents: int, currency: str) -> str:
    whole = _counted(n).replace(",", "").replace(" and ", " ")
    one, many = _CENTS[currency]
    if not n:
        return f"{_under_hundred(cents)} {one if cents == 1 else many}" if cents else f"zero {_CURRENCY[currency]}"
    said = f"{whole} {(_ONE_CURRENCY if n == 1 else _CURRENCY)[currency]}"
    if not cents:
        return said
    return f"{said} {_under_hundred(cents)}"


def num2words(number: Any, ordinal: bool = False, lang: str = "en", to: str = "cardinal", **_: Any) -> str:
    """`words`, asked for the way the package this stands in for is asked."""
    if lang.replace("-", "_").split("_")[0].lower() != "en":
        raise NotImplementedError(f"only English numbers are written out here; for {lang!r}, pip install {STANDS_FOR}")
    return words(number, "ordinal" if ordinal else to)


def stand_in() -> types.ModuleType:
    """A module to put where `num2words` would be: the one function, for English."""
    module = types.ModuleType(STANDS_FOR)
    module.__doc__ = "English numbers in words, from constructive-media, where num2words is not installed."
    module.num2words = num2words    # type: ignore[attr-defined]
    module.stand_in = True          # type: ignore[attr-defined]
    return module
