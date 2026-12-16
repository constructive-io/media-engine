"""A short's script changed as text, a line at a time: what `media shorts edit` writes beyond a line's times and
framing (`cutpage`).

Nothing here reads a file or knows of the page. Each function takes a line of a script as it is written and gives it
back changed, the rest of it as it was:

- **a line's words.** A placed line's text is taken apart as the format's reader takes it apart (`tokens`): the words
  between spaces, a `{written|said}` group kept whole, and the marks among them (`<key zoom:1.3>`). What a word is
  *said* as is what times it (the words heard in the recording are matched to it), so a caption is changed by
  changing what is *shown* and never what is said: `respelt` writes `{shown|said}`, the format's own way of showing
  a word otherwise than it is said, and takes the braces off again when the two are the same. A word's time, and
  the count of words the keys among them are placed by, are then as they were.
- **the keys among the words.** `<key …>` and `<frame …>` marks are added before a word, moved to another word,
  given other numbers or taken out (`key_added`, `key_moved`, `key_set`, `key_removed`). A key falls when its word
  is said, so a key is moved from word to word.
- **the marks between lines.** A `[cut]`, `[join …]`, `[captions …]`, `[output …]`, `[grade …]` or `[name …]` is
  written again with some of its options set (`marked`), the options it does not know kept as they are.

What a change leaves is read by the format's reader before it is written (`cutpage.Editor._write`), and the words
said and the marks of a line are compared with what they were (`same_but`), so a change that the reader would take
another way is refused and not written.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import Any

from . import ShortsError


class CutError(ShortsError):
    """Something the page asked for that cannot be done, in words."""


#: A placed line: who, what it says of itself, and its words.
_HEAD = re.compile(r"(\s*[A-Z][A-Z0-9_]*(?:\[[^\]]*\])?\s*:\s*)(.*)\Z", re.DOTALL)
#: A mark on a line of its own: `[captions pop accent:#01a1ff]`.
_ROW = re.compile(r"(\s*)\[([a-z][a-z0-9_-]*)(?:\s+([^\]]*))?\](\s*)\Z")
#: What a caption's words may not hold: the format reads each as the start or the end of something else.
_NOT_WORDS = re.compile(r"[{}|<>]")
#: The kinds of mark among a line's words that say how it is framed from a word on.
KEYS = ("key", "frame")
#: What a key at a word may set.
KEY_SETS = ("follow", "zoom", "offset", "x", "y", "ease")


@lru_cache(maxsize=1)
def _marks() -> tuple[str, ...]:
    """The directives that may be written inside a line, as the reader knows them."""
    from ..conv.plugins import defaults
    from ..conv.schema import registry

    return tuple(registry(defaults()).directives)


@lru_cache(maxsize=1)
def _mark_at() -> re.Pattern[str]:
    names = "|".join(re.escape(name) for name in _marks())
    return re.compile(rf"<(?:(break)\s+[0-9.]+|[0-9.]+|(sfx)\s+[A-Z][A-Z0-9_-]*(?:\s+[^>]*)?|({names})(?:\s+([^>]*))?)>")


def parts(body: str) -> tuple[str, str]:
    """A placed line as its head (`WHO[start:1, end:2]: `) and its words."""
    found = _HEAD.match(body)
    if not found:
        raise CutError("not a line of the script: it has no speaker and words")
    return found[1], found[2]


def tokens(text: str) -> tuple[list[dict[str, Any]], str]:
    """A line's words as they are written, in order: each word (what is between spaces, a `{…}` group kept whole)
    and each mark, with the space written before it (`gap`). A word says the words it is `said` as and `shown` as,
    as the reader takes them, where among the line's said words it starts (`word`), and whether it is plain words
    (not a span with settings, `{whisper: so}`). A mark says its kind (`mark`) and what it is given. Then the space
    left after the last of them."""
    from ..conv.segments import pieces

    out: list[dict[str, Any]] = []
    mark = _mark_at()
    at, said, end = 0, 0, len(text)
    while True:
        start = at
        while at < end and text[at].isspace():
            at += 1
        gap = text[start:at]
        if at >= end:
            return out, gap
        found = mark.match(text, at)
        if found:
            out.append({"gap": gap, "raw": found[0], "mark": found[3] or found[1] or found[2] or "break",
                        "given": (found[4] or "").strip(), "word": said})
            at = found.end()
            continue
        start = at
        while at < end and not text[at].isspace():
            if text[at] == "{":
                close = text.find("}", at)
                if close > 0 and "{" not in text[at + 1:close]:
                    at = close + 1
                    continue
            if text[at] == "<" and at > start and mark.match(text, at):
                break
            at += 1
        raw = text[start:at]
        found_in = pieces(raw, _marks())
        texts = [piece for piece in found_in if piece.type == "text"]
        mine = " ".join(piece.text for piece in texts).split()
        out.append({"gap": gap, "raw": raw, "mark": None, "said": mine,
                    "shown": " ".join(piece.shown if piece.shown is not None else piece.text for piece in texts).split(),
                    "plain": len(texts) == len(found_in) and not any(piece.raw for piece in texts), "word": said})
        said += len(mine)


def _joined(found: Sequence[dict[str, Any]], tail: str) -> str:
    return "".join(token["gap"] + token["raw"] for token in found) + tail


def said_of(item: dict[str, Any]) -> list[str]:
    """A line's words as they are said, as the reader read them."""
    return " ".join(s["text"] for s in item["segments"] if s["type"] == "text").split()


def shown_of(item: dict[str, Any]) -> list[str]:
    return " ".join(s["shown"] if s.get("shown") is not None else s["text"]
                    for s in item["segments"] if s["type"] == "text").split()


def _marks_of(item: dict[str, Any]) -> list[tuple[str, str]]:
    return [(s.get("kind") or s["type"], repr(sorted((s.get("data") or s).items(), key=str)))
            for s in item["segments"] if s["type"] != "text"]


def told(body: str, item: dict[str, Any]) -> dict[str, Any]:
    """A line's words and the keys among them, as the page shows them: `words`, each as it is said and as it is
    shown, with where among the said words it starts; and `keys`, each `<key …>` or `<frame …>` with the word it
    stands before and what it sets. A line whose words this cannot take apart as the reader did has `why_not`, and
    is left to the file."""
    try:
        _, text = parts(body)
    except CutError as error:
        return {"words": [], "keys": [], "why_not": str(error)}
    found, _ = tokens(text)
    words = [token for token in found if token["mark"] is None]
    marks = [token for token in found if token["mark"] in KEYS]
    read = [s for s in item["segments"] if s["type"] == "mark" and s["kind"] in KEYS]
    if [w for token in words for w in token["said"]] != said_of(item) or len(marks) != len(read) \
            or [w for token in words for w in token["shown"]] != shown_of(item):
        return {"words": [], "keys": [], "why_not": "its words are written in a way this page leaves as it is"}
    keys = []
    for n, (token, segment) in enumerate(zip(marks, read)):
        data = segment.get("data") or {}
        one: dict[str, Any] = {"n": n, "kind": token["mark"], "word": token["word"], "ease": "hold", "plain": True}
        if token["mark"] == "key":
            for key in data.get("keys", []):
                one[key["property"]] = key["value"]
                if key["property"] != "follow":
                    one["ease"] = key["ease"]
        else:
            for prop in ("follow", "zoom", "x", "y"):
                if isinstance(data.get(prop), dict):
                    one["plain"] = False                       # `<frame zoom:1→1.3>`: a move of its own
                elif data.get(prop) is not None:
                    one[prop] = data[prop]
            if any(key not in ("follow", "zoom", "x", "y") for key in data):
                one["plain"] = False                           # a size, `hold:`: more than a key says
        keys.append(one)
    return {"words": [{"said": " ".join(token["said"]), "shown": " ".join(token["shown"]), "word": token["word"],
                       "count": len(token["said"]), "plain": token["plain"]} for token in words],
            "keys": keys, "why_not": None}


# ------------------------------------------------------------------------------------------------ a line's words


def respelt(body: str, first: int, last: int, shown: str) -> str:
    """A line with its words `first` to `last` (counted from 0 among `told`'s words) shown as `shown`, and said as
    they were: written `{shown|said}`, or as the words alone when they are shown as they are said. Shown as nothing
    they are said and have no caption (`{|said}`); a word that was only shown (`{million|}`) is taken out."""
    head, text = parts(body)
    found, tail = tokens(text)
    words = [k for k, token in enumerate(found) if token["mark"] is None]
    if not (isinstance(first, int) and isinstance(last, int)) or isinstance(first, bool) or isinstance(last, bool) \
            or not 0 <= first <= last < len(words):
        raise CutError(f"a caption is changed on one of the line's {len(words)} words, or on some that follow each other")
    a, b = words[first], words[last]
    span = found[a:b + 1]
    if any(token["mark"] is not None for token in span):
        raise CutError("a mark is written between those words (a key, a name, a break): change them one at a time")
    if any(not token["plain"] for token in span):
        raise CutError("those words are written with settings of their own (`{whisper: …}`), which this page leaves "
                       "as they are: change them in the file")
    if not isinstance(shown, str):
        raise CutError("a caption is words")
    shown = " ".join(shown.split())
    if _NOT_WORDS.search(shown) or len(shown) > 400:
        raise CutError("a caption is words: it takes no `{`, `}`, `|`, `<` or `>`")
    said = " ".join(word for token in span for word in token["said"])
    if shown == said:
        raw = said
    elif shown or said:
        raw = "{" + shown + "|" + said + "}"
    else:
        raw = ""
    if raw:
        found[a:b + 1] = [{**span[0], "raw": raw}]
    else:
        del found[a:b + 1]
        if a == 0 and found:
            found[0] = {**found[0], "gap": ""}
    if not any(token["mark"] is None for token in found):
        raise CutError("a line says something: that would leave it no words")
    return head + _joined(found, tail)


def same_but(before: dict[str, Any], after: dict[str, Any], *, shown: bool = False, marks: bool = False) -> str | None:
    """Why a line read again is not the line it was, apart from what was meant to change (`shown`: how its words are
    shown; `marks`: the marks among them): its words are said as they were, so each is timed as it was. None when it
    is."""
    if said_of(before) != said_of(after):
        return "the words said would not be the words they were, and they time the captions"
    if not shown and shown_of(before) != shown_of(after):
        return "the words shown would change too"
    if not marks and _marks_of(before) != _marks_of(after):
        return "the marks among the words would be read another way"
    return None


# ------------------------------------------------------------------------------------------ the keys among them


def _number(value: float, places: int = 3) -> str:
    return f"{round(float(value), places) + 0.0:g}"


def key_given(sets: dict[str, Any]) -> str:
    """What a key is given, written: `zoom:1.3 offset:0.2/0 ease:hold`."""
    said = []
    if sets.get("follow") is not None:
        said.append(f"follow:{sets['follow']}")
    if sets.get("zoom") is not None:
        said.append(f"zoom:{_number(sets['zoom'])}")
    if sets.get("x") is not None or sets.get("y") is not None:
        said.append(f"offset:{_number(sets.get('x') or 0)}/{_number(sets.get('y') or 0)}")
    if sets.get("ease") is not None:
        said.append(f"ease:{sets['ease']}")
    if not said:
        raise CutError("a key sets something: a zoom, an offset, or who to follow")
    return " ".join(said)


def _keyed(found: list[dict[str, Any]], n: Any) -> int:
    marks = [k for k, token in enumerate(found) if token["mark"] in KEYS]
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(marks):
        raise CutError(f"the line has {len(marks)} key{'' if len(marks) == 1 else 's'} at its words, counted from 0")
    return marks[n]


def _put(found: list[dict[str, Any]], word: int, token: dict[str, Any]) -> int:
    """A mark put before the word that starts at said word `word` (or the first after it), after any mark already
    there; past the last word, at the line's end. Says which of the line's keys it is now."""
    at = next((k for k, one in enumerate(found) if one["mark"] is None and one["word"] >= word and one["said"]),
              len(found))
    put = {**token, "gap": " " if at else "", "word": found[at]["word"] if at < len(found) else word}
    if at < len(found) and not found[at]["gap"]:
        found[at] = {**found[at], "gap": " "}
    found.insert(at, put)
    return sum(1 for one in found[:at] if one["mark"] in KEYS)


def _taken(found: list[dict[str, Any]], at: int) -> dict[str, Any]:
    token = found.pop(at)
    if at == 0 and found:
        found[0] = {**found[0], "gap": ""}
    return token


def key_added(body: str, word: int, given: str) -> tuple[str, int]:
    """A line with a `<key …>` before said word `word`. Says which of its keys the new one is."""
    head, text = parts(body)
    found, tail = tokens(text)
    n = _put(found, max(int(word), 0), {"raw": f"<key {given}>", "mark": "key", "given": given})
    return head + _joined(found, tail), n


def key_moved(body: str, n: int, word: int) -> tuple[str, int]:
    """A line with one of its keys before another word. Says which of its keys it is then."""
    head, text = parts(body)
    found, tail = tokens(text)
    token = _taken(found, _keyed(found, n))
    now = _put(found, max(int(word), 0), token)
    return head + _joined(found, tail), now


def key_removed(body: str, n: int) -> str:
    head, text = parts(body)
    found, tail = tokens(text)
    _taken(found, _keyed(found, n))
    return head + _joined(found, tail)


def key_set(body: str, n: int, changes: dict[str, str | None]) -> str:
    """A line with one of its keys given other values (None takes one off), the rest of what it says kept. An
    `offset:` takes the place of `x:` and `y:` written apart."""
    head, text = parts(body)
    found, tail = tokens(text)
    at = _keyed(found, n)
    given = found[at]["given"].split()
    if "offset" in changes:
        changes = {**changes, "x": None, "y": None}
    for key, value in changes.items():
        if key not in KEY_SETS:
            raise CutError(f"a key sets {', '.join(KEY_SETS)}")
        where = [k for k, word in enumerate(given) if word.partition(":")[0].lower() == key]
        if value is None:
            given = [word for k, word in enumerate(given) if k not in where]
        elif where:
            given[where[0]] = f"{key}:{value}"
            given = [word for k, word in enumerate(given) if k not in where[1:]]
        else:
            given.append(f"{key}:{value}")
    if not [word for word in given if word.partition(":")[0].lower() != "ease"]:
        raise CutError("a key sets something: a zoom, an offset, or who to follow. Take the key away instead")
    found[at] = {**found[at], "raw": f"<{found[at]['mark']} {' '.join(given)}>", "given": " ".join(given)}
    return head + _joined(found, tail)


def split(body: str, word: int) -> tuple[str, str]:
    """A line's words in two: those before said word `word`, and those from it on, each with the marks written
    before its words. Either may be empty of words, which the one who asks looks at."""
    _, text = parts(body)
    found, tail = tokens(text)
    at = next((k for k, one in enumerate(found) if one["mark"] is None and one["word"] >= word and one["said"]),
              len(found))
    while at > 0 and found[at - 1]["mark"] is not None:
        at -= 1                                               # a mark before the word goes with the word
    first, second = found[:at], found[at:]
    if second:
        second[0] = {**second[0], "gap": ""}
    return _joined(first, ""), _joined(second, tail)


# ------------------------------------------------------------------------------------- the marks between lines


def row(body: str) -> tuple[str, str, str, str] | None:
    """A mark on a line of its own, as the space before it, its kind, what it is given and the space after; None
    for any other line."""
    found = _ROW.match(body)
    return (found[1], found[2], (found[3] or "").strip(), found[4]) if found else None


def given_words(said: str) -> list[str]:
    """What a mark is given, a word at a time as written: parted at spaces and commas outside quotes, a quoted
    value kept with its quotes."""
    out: list[str] = []
    buf, quote = "", None
    for ch in said:
        if quote:
            buf += ch
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf += ch
        elif ch.isspace() or ch == ",":
            if buf:
                out.append(buf)
            buf = ""
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def _key_of(word: str) -> str | None:
    at = word.find(":")
    return word[:at].lower() if at > 0 and not re.match(r"\d+:\d+\Z", word) and word[0] not in "\"'" else None


def marked(body: str | None, kind: str, *, keys: dict[str, str | None] | None = None, bare: Iterable[str] | None = None,
           known: Iterable[str] = (), same: dict[str, str] | None = None) -> str:
    """A mark written again (or, given None, written new): `[kind …]` with its bare words that are among `known`
    replaced by `bare` (when `bare` is given), and its `key:value` options set from `keys` (None takes one off).
    `same` names keys that mean the same (`highlight` is `accent`): the one written is kept. What it does not know,
    in the order written, stays."""
    lead, tail, given = "", "", []
    if body is not None:
        found = row(body)
        if found is None or found[1] != kind:
            raise CutError(f"not a `[{kind}]` mark")
        lead, _, said, tail = found
        given = given_words(said)
    same = same or {}
    if bare is not None:
        wanted = {name.lower() for name in known}
        given = [word for word in given if not (
            (_key_of(word) is None and word.lower() in wanted) or (_key_of(word) in wanted))]
        given = [*bare, *given]
    for key, value in (keys or {}).items():
        names = {key, *(k for k, v in same.items() if v == key), *([same[key]] if key in same else [])}
        where = [k for k, word in enumerate(given) if _key_of(word) in names]
        if value is None:
            given = [word for k, word in enumerate(given) if k not in where]
        elif where:
            given[where[0]] = f"{_key_of(given[where[0]])}:{value}"
            given = [word for k, word in enumerate(given) if k not in where[1:]]
        else:
            given.append(f"{key}:{value}")
    return f"{lead}[{kind}{' ' if given else ''}{' '.join(given)}]{tail}"


def quoted(text: str, *, also: str = "") -> str:
    """Words as a mark takes them as one value: bare when they are one plain word, else in quotes."""
    text = " ".join(str(text).split())
    if "]" in text or "[" in text or ('"' in text and "'" in text):
        raise CutError("those words cannot be written in a mark: they hold a square bracket, or both kinds of quote")
    if text and not re.search(rf"[\s:|\"',{also}]", text):
        return text
    return f"'{text}'" if '"' in text else f'"{text}"'


def name_written(body: str | None, title: str, subtitle: str | None, keys: dict[str, str | None]) -> str:
    """A `[name TITLE | SUBTITLE …]` mark with these words, its options kept (or set from `keys`)."""
    title, subtitle = " ".join(str(title).split()), " ".join(str(subtitle or "").split())
    if not title:
        raise CutError("a name card says a name")
    lead, tail, options = "", "", []
    if body is not None:
        found = row(body)
        if found is None or found[1] != "name":
            raise CutError("not a `[name]` mark")
        lead, _, said, tail = found
        from ..conv.edit import _name_words

        options = [word for word, was_quoted in _name_words(said)
                   if not was_quoted and re.match(r"[a-z]+:.+\Z", word)]
        # A value that was quoted (`font:"Inter Black"`) is read without its quotes: written with them again.
        options = [f"{word.partition(':')[0]}:{quoted(word.partition(':')[2])}" if re.search(r"\s", word) else word
                   for word in options]
    for key, value in keys.items():
        where = [k for k, word in enumerate(options) if word.partition(":")[0] == key]
        if value is None:
            options = [word for k, word in enumerate(options) if k not in where]
        elif where:
            options[where[0]] = f"{key}:{value}"
        else:
            options.append(f"{key}:{value}")
    words = f'"{title}"' if '"' not in title else quoted(title)
    if '"' in title and "'" in title:
        raise CutError("a name cannot hold both kinds of quote")
    if subtitle:
        if '"' in subtitle and "'" in subtitle:
            raise CutError("a name cannot hold both kinds of quote")
        words += " | " + (f'"{subtitle}"' if '"' not in subtitle else f"'{subtitle}'")
    if re.search(r"[\[\]]", title + subtitle):
        raise CutError("a name card's words take no square brackets")
    return f"{lead}[name {words}{' ' if options else ''}{' '.join(options)}]{tail}"
