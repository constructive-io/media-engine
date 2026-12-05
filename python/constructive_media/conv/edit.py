"""Cutting a recording, as a script (the format's §11.5).

The lines placed in a recording (`[source FILE]`, `start:`, `end:`) are the cut list, in the order they are
written. The rest says how each is cut and shown:

    in: / out:          trim a line, inside its start: and end:
    source:FILE         one line cut from another recording; the lines after it from the [source] before it
    follow: zoom: x: y: offset: ease: hold:
                        framing keys on a line: held (`zoom:1.3`), moved over it (`zoom:1→1.3`,
                        `offset:-0.2/0→0.2/0`), or at seconds into it (`zoom:1@0 1.3@2.5`)
    <key zoom:1.25>     a key at a word, inside a line
    [frame …]           framing from here on: a size, follow:, zoom:, x:, y:, offset:, ease:, hold:, fit:
    fit:                where the whole picture sits, on a line or a [frame]: middle, top, bottom, content,
                        content-top, content-bottom
    [cut] [join …]      how the next line follows: dissolve, dip:white, whip:left, slide:up, …;
                        lead:S (a J-cut) and trail:S (an L-cut)
                        settle (and settle:S): the next line's first settled frame held while a slide
                        fades in under it; `settle:` on a line (auto, no, seconds) wins
    [recipe …]          what to look for, by name or by weighted signals
    [captions …]        pop, lines, card, chip or off, with font:, size:, colour:, accent: (or highlight:),
                        box:, upper, at:, shade:
    caption:            on a line: its own caption style (pop, lines, card, chip, off), the rest as [captions] says
    [name T | S …]      a name card: a title and a subtitle, from here for for: seconds, with at:, accent:,
                        colour:, font:, upper:
    [names …]           how the name cards after it look: [name]'s options, no title
    [overlay FILE …]    a picture over the short from here, with at:, size:, for:, opacity:; [overlay off]
    [look FILE]         a look: a file of [captions], [names], [overlay] and [grade] marks, read as if written here
    [grade …]           the picture's colour from here: log, lut:FILE, contrast:, saturation:, brightness:, warmth:;
                        camera:LABEL for one camera of a take; [grade off]; a line's grade: off, log or a LUT
    [output …]          a size, size:WxH, loud:LUFS

From a take (`[source take:NAME]`, several recordings of one moment on one timeline), what each line is seen and
heard through:

    [camera LABEL]      the lines after it seen through this recording; `auto` (the default) is the renderer's
    camera:LABEL        on a line: its camera
    [sound best]        each line heard through its speaker's own microphone (the default); `mix`, the take's
                        microphones mixed; or a LABEL, one recording
    [sound FILE under:DB at:T]
                        the lines after it heard through another file on the recording's (the take's) timeline
                        (cleaned voices, a stem), starting at T on it, its own sound DB under it; `[sound best]` its
                        own again
    sound:…             on a line: its sound
    mic:LABEL           on a character: the microphone they wore
    face:…              on a character: how to tell their face from the others, to follow them: a moment
                        (`52.5`), a seat (`left`, `middle`, `right`), both (`4:22 left`), or a still (`jo.jpg`)

A placed line's keys are gathered on it as `keys`: `{property, value, at, ease}`, `at` being
`{"word": N}`, `{"seconds": S}` or `{"end": True}`. Every message matches the reference parser's.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

from .schema import Plugin, number, one_of, text, time
from .values import did_you_mean

ASPECTS = ("9:16", "1:1", "4:5", "16:9", "original")
FOLLOWS = ("faces", "group", "centre", "wide", "fit")
#: Each join, and the ways it may go (the first is the default).
JOINS: dict[str, tuple[str, ...]] = {
    "cut": (), "dissolve": (), "fade": (), "dip": ("black", "white"), "whip": ("left", "right"),
    "slide": ("left", "right", "up", "down"), "wipe": ("left", "right", "up", "down"), "zoom": (),
    "circle": ("open", "close"), "radial": (), "blur": (), "pixelize": (),
}
CAPTIONS = ("pop", "lines", "card", "chip", "off")
#: Where on the picture captions and name cards go, top to bottom, as well as a share of its height.
PLACES = ("upper", "middle", "lower")
EASES = ("linear", "in", "out", "in-out", "hold")
#: Where the whole picture sits when it is shown whole: in the middle, high or low to leave one big band below or
#: above it, or its content (what differs from its background) made as big as fits: in the middle, or high or low.
FITS = ("middle", "top", "bottom", "content", "content-top", "content-bottom")
#: Where an overlay sits on the picture, as well as `X/Y`, shares of its width and height.
CORNERS = ("top-left", "top", "top-right", "left", "middle", "right", "bottom-left", "bottom", "bottom-right")
#: The marks a look file holds.
LOOK_MARKS = ("captions", "names", "overlay", "grade")
#: How the lines of a take are heard, as well as through one recording of it by its label: each through its
#: speaker's own microphone, or the take's microphones mixed to follow whoever speaks.
SOUNDS = ("best", "mix")
#: Where a character sits, left to right, as a wide shot of them all shows it: how their `face:` may be told.
SEATS = ("left", "middle", "right")
#: A still of a face, as a character's `face:` names one.
_STILL = re.compile(r".*\.(jpe?g|png|webp)\Z", re.IGNORECASE)
#: The camera a renderer chooses, which is what a take's lines are seen through until a camera is named.
AUTO = "auto"

_RANGES = {"zoom": (1, 8), "x": (-1, 1), "y": (-1, 1)}
_FRAME_KEYS = ("follow", "zoom", "x", "y", "offset", "ease", "hold", "fit")
_KEY_KEYS = ("follow", "zoom", "x", "y", "offset", "ease")
_CAPTION_KEYS = ("font", "size", "colour", "accent", "box", "upper", "at", "shade")
_NAME_KEYS = ("for", "at", "accent", "colour", "box", "font", "upper")
_OVERLAY_KEYS = ("at", "size", "for", "opacity")
_SOUND_KEYS = ("under", "at")
#: A file of sound, as a take's `[sound]` names one to hear its lines through: a sound file's own ending, or a path.
#: Anything else in a take is one of its recordings, by label.
SOUND_FILE = re.compile(r"(\.(wav|mp3|flac|m4a|aac|aiff?|ogg|opus|caf)\Z)|/", re.IGNORECASE)
#: A grade's knobs, and the values each takes: 1 (or 0) leaves the picture as it is.
GRADE_KNOBS = {"contrast": (0, 3), "saturation": (0, 3), "brightness": (-1, 1), "warmth": (-1, 1)}
_GRADE_KEYS = ("lut", *GRADE_KNOBS, "camera")
#: A LUT file, as a line's `grade:` names one.
_LUT = re.compile(r".*\.cube\Z", re.IGNORECASE)
_IN_NAME = {"%25": "%", "%5B": "[", "%5D": "]"}
_ARROW = re.compile(r"→|->")
_NUMBER = re.compile(r"\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*\Z")
_RATIO = re.compile(r"\d+:\d+\Z")

Wrong = Callable[[str], None]


def _n(value: float) -> str:
    """A number as the reference parser writes it."""
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def _whole(value: float) -> float | int:
    return int(value) if float(value).is_integer() else value


def _float(said: str) -> float:
    return float(said) if _NUMBER.match(said) else math.nan


def _words(said: str) -> list[str]:
    """Words split on spaces and commas outside quotes; a comma between two numbers reads as `/`."""
    out: list[str] = []
    buf, quote = "", None
    for i, ch in enumerate(said):
        if quote:
            if ch == quote:
                quote = None
            else:
                buf += ch
        elif ch == "," and re.search(r"\d\Z", buf) and re.match(r"[-+.\d]", said[i + 1:]):
            buf += "/"
        elif ch in "\"'":
            quote = ch
        elif ch.isspace() or ch == ",":
            if buf:
                out.append(buf)
            buf = ""
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def _keyed(word: str) -> tuple[str, str] | None:
    if _RATIO.match(word):
        return None
    i = word.find(":")
    return (word[:i], word[i + 1:]) if i > 0 else None


def _weighted(word: str) -> tuple[str, str] | None:
    i = word.rfind(":")
    return (word[:i], word[i + 1:]) if i > 0 else None


def _number(value: str, low: float, high: float, what: str, wrong: Wrong) -> float | None:
    n = _float(value)
    if not math.isfinite(n):
        wrong(f"`{what}:{value}` — {what} must be a number")
        return None
    if n < low or n > high:
        wrong(f"`{what}:{value}` — out of range; use {_n(low)} to {_n(high)}")
        return None
    return _whole(n)


def _seconds(value: str) -> float:
    if ":" in value:
        total = 0.0
        for part in value.split(":"):
            total = total * 60 + _float(part) if part.strip() else math.nan
        return total
    return _float(value)


def _signed_seconds(value: str) -> float:
    """Seconds or m:ss, with a minus before them for a moment before zero."""
    said = value.strip()
    sign = -1 if said.startswith("-") else 1
    rest = said[1:] if said[:1] in ("+", "-") else said
    if rest.lstrip()[:1] in ("+", "-"):         # one sign at most: `--3` is no time
        return math.nan
    return sign * _seconds(rest)


def _in_range(key: str, said: str, shown: str) -> float | str:
    low, high = _RANGES[key]
    n = _float(said)
    if not math.isfinite(n):
        return f"`{shown}` — {key} must be a number"
    if n < low or n > high:
        return f"`{shown}` — {said} is out of range for {key}; use {low} to {high}"
    return _whole(n)


def keys_of(key: str, said: str, ease: str) -> list[dict[str, Any]] | str:
    """A line's `zoom:`, `x:` or `y:` as keys: held, moved from its start to its end, or at seconds into it."""
    shown = f"{key}:{said}"
    timed = said.strip().split()
    if len(timed) > 1 or "@" in said:
        keys: list[dict[str, Any]] = []
        for i, part in enumerate(timed):
            value, at, *rest = part.split("@") + [None]
            if at is None or rest != [None]:
                return f"`{shown}` — each key is VALUE@SECONDS, e.g. `{key}:1@0 1.3@2.5`"
            n = _in_range(key, value, shown)
            if isinstance(n, str):
                return n
            s = _seconds(at)
            if not math.isfinite(s) or s < 0:
                return f"`{shown}` — `@{at}` must be seconds into the line, 0 or more"
            if keys and s <= keys[-1]["at"]["seconds"]:
                return f"`{shown}` — keys go in time order: `@{at}` comes after an earlier key"
            # A key at the line's start is where its value is set; any later one is reached with the ease.
            keys.append({"property": key, "value": n, "at": {"seconds": _whole(s)},
                         "ease": "hold" if i == 0 and s == 0 else ease})
        return keys
    parts = [p.strip() for p in _ARROW.split(said)]
    if len(parts) > 2:
        return f"`{shown}` — a move has one start and one end, e.g. `{key}:1→1.3`"
    values = []
    for part in parts:
        n = _in_range(key, part, shown)
        if isinstance(n, str):
            return n
        values.append(n)
    first = {"property": key, "value": values[0], "at": {"seconds": 0}, "ease": "hold"}
    return [first] if len(values) == 1 else [first, {"property": key, "value": values[1], "at": {"end": True}, "ease": ease}]


def offset_keys(said: str, ease: str) -> list[dict[str, Any]] | str:
    """`offset:X/Y`, `X/Y→X/Y` or `X/Y@0 X/Y@2.5`, as keys on x and on y."""
    def pair(p: str) -> tuple[str, str] | None:
        two = p.split("/")
        return (two[0].strip(), two[1].strip()) if len(two) == 2 else None

    bad = (f"`offset:{said}` — an offset is `X/Y`, a pan like `offset:-0.2/0→0.2/0`, or keys like "
           "`offset:0/0@0 0.2/0@3` (a slash, since a comma parts the keys)")
    timed = said.strip().split()
    if len(timed) > 1 or "@" in said:
        xp, yp = [], []
        for part in timed:
            got, at, *rest = part.split("@") + [None]
            found = pair(got)
            if not found or at is None or rest != [None]:
                return bad
            xp.append(f"{found[0]}@{at}")
            yp.append(f"{found[1]}@{at}")
        xs, ys = " ".join(xp), " ".join(yp)
    else:
        parts = [pair(p.strip()) for p in _ARROW.split(said)]
        if any(p is None for p in parts) or len(parts) > 2:
            return bad
        xs, ys = "→".join(p[0] for p in parts), "→".join(p[1] for p in parts)
    x = keys_of("x", xs, ease)
    if isinstance(x, str):
        return re.sub(r"`x:[^`]*`", lambda _: f"`offset:{said}`", x, count=1)
    y = keys_of("y", ys, ease)
    if isinstance(y, str):
        return re.sub(r"`y:[^`]*`", lambda _: f"`offset:{said}`", y, count=1)
    return x + y


def _ease_in(given: list[str], wrong: Wrong) -> str:
    chosen = None
    for word in given:
        found = _keyed(word)
        if not found or found[0] != "ease":
            continue
        ease = found[1].lower()
        if ease not in EASES:
            wrong(f"`ease:{found[1]}` — one of {', '.join(EASES)}" + did_you_mean(ease, EASES))
        elif chosen is not None:
            wrong(f"`ease:{found[1]}` — one ease to a mark; it is already `ease:{chosen}`")
        else:
            chosen = ease
    return chosen or "in-out"


def _frame_value(key: str, value: str, ease: str, wrong: Wrong) -> Any:
    parts = [p.strip() for p in _ARROW.split(value)]
    if len(parts) > 2:
        wrong(f"`{key}:{value}` — a move has one start and one end, e.g. `{key}:1→1.3`")
        return None
    values = []
    for part in parts:
        n = _in_range(key, part, f"{key}:{value}")
        if isinstance(n, str):
            wrong(n)
            return None
        values.append(n)
    return values[0] if len(values) == 1 else {"from": values[0], "to": values[1], "ease": ease}


def _frame(said: str, wrong: Wrong) -> dict[str, Any]:
    out: dict[str, Any] = {}
    given = _words(said)
    ease = _ease_in(given, wrong)
    for word in given:
        found = _keyed(word)
        if found:
            key, value = found
            if key not in _FRAME_KEYS:
                wrong(f"`{key}:` isn't a frame option" + did_you_mean(key, _FRAME_KEYS)
                      + " — use " + ", ".join(f"`{k}:`" for k in _FRAME_KEYS))
            elif key == "follow":
                out["follow"] = value
            elif key == "hold":
                n = _number(value, 0, 60, "hold", wrong)
                if n is not None:
                    out["hold"] = n
            elif key == "fit":
                if value.lower() in FITS:
                    out["fit"] = value.lower()
                else:
                    wrong(f"`fit:{value}` — where the whole picture sits: `middle`, `top`, `bottom`, `content`, "
                          "`content-top` or `content-bottom`" + did_you_mean(value.lower(), FITS))
            elif key == "offset":
                parts = [p.split("/") for p in _ARROW.split(value)]
                if len(parts) > 2 or any(len(p) != 2 for p in parts):
                    wrong(f"`offset:{value}` — an offset is `X/Y`, or a pan like `offset:-0.2/0→0.2/0`")
                else:
                    x = _frame_value("x", "→".join(p[0] for p in parts), ease, wrong)
                    y = _frame_value("y", "→".join(p[1] for p in parts), ease, wrong)
                    if x is not None:
                        out["x"] = x
                    if y is not None:
                        out["y"] = y
            elif key != "ease":
                v = _frame_value(key, value, ease, wrong)
                if v is not None:
                    out[key] = v
        elif word.lower() in ASPECTS and "aspect" not in out:
            out["aspect"] = word.lower()
        elif _RATIO.match(word):
            wrong(f"`{word}` isn't a size — sizes: {', '.join(ASPECTS)}")
        elif word.lower() in FOLLOWS and "follow" not in out:
            out["follow"] = word.lower()
        else:
            wrong(f"`{word}` — a frame takes a size ({', '.join(ASPECTS)}), one of {', '.join(FOLLOWS)}, "
                  "or `follow:WHO`, `zoom:N` (`zoom:1→1.3` to move), `offset:X/Y`, `x:N`, `y:N`, `ease:`, `hold:S`")
    if not given:
        wrong("`[frame]` needs how to frame, e.g. `[frame 9:16 follow:HOST]`, `[frame wide]` or `[frame zoom:1.4]`")
    return out


def _key(said: str, wrong: Wrong) -> dict[str, Any]:
    given = _words(said)
    ease = _ease_in(given, wrong)
    keys: list[dict[str, Any]] = []
    for word in given:
        found = _keyed(word)
        if not found or found[0] not in _KEY_KEYS:
            wrong(f"`{word}` — a key sets " + ", ".join(f"`{k}:`" for k in _KEY_KEYS if k != "ease")
                  + " (and `ease:`), e.g. `<key zoom:1.25 offset:0.1/0>`"
                  + (did_you_mean(found[0], _KEY_KEYS) if found else ""))
            continue
        key, value = found
        if key == "ease":
            continue
        if key == "follow":
            keys.append({"property": "follow", "value": value, "ease": "hold"})
        elif key == "offset":
            two = value.split("/")
            if len(two) != 2 or _ARROW.search(value):
                wrong(f"`offset:{value}` — a key's offset is one `X/Y`; the move comes from the keys around it")
                continue
            for axis, said_axis in (("x", two[0]), ("y", two[1])):
                n = _in_range(axis, said_axis, f"offset:{value}")
                if isinstance(n, str):
                    wrong(n)
                else:
                    keys.append({"property": axis, "value": n, "ease": ease})
        else:
            n = _in_range(key, value, f"{key}:{value}")
            if isinstance(n, str):
                wrong(n)
            else:
                keys.append({"property": key, "value": n, "ease": ease})
    if not given:
        wrong("`<key>` needs what it sets, e.g. `<key zoom:1.25>`")
    return {"keys": keys}


#: The longest a line's first frame may be held while its picture settles, in seconds.
SETTLE_MOST = 3


def _settled(value: str) -> str | float | int | None:
    """How long a line's picture is held at its first settled frame: `auto` (the renderer finds when the picture
    stops changing) or seconds, above 0 and up to SETTLE_MOST; None when it can't be read."""
    if value.strip().lower() == "auto":
        return "auto"
    s = _seconds(value)
    return _whole(s) if math.isfinite(s) and 0 < s <= SETTLE_MOST else None


def _joined(said: str, outer: Wrong, fixed: str | None = None) -> dict[str, Any] | None:
    out: dict[str, Any] = {}
    told = []

    def wrong(message: str) -> None:
        told.append(message)
        outer(message)

    kind = fixed
    for word in _words(said):
        found = _keyed(word)
        if not found and word.lower() == "settle":
            out["settle"] = "auto"
            continue
        if found and found[0] == "settle":
            held = _settled(found[1])
            if held is None:
                wrong(f"`settle:{found[1]}` — seconds, above 0 and up to {SETTLE_MOST}, or `settle` alone for when the "
                      "picture settles")
            else:
                out["settle"] = held
            continue
        if found and found[0] == "for":
            s = _seconds(found[1])
            if not math.isfinite(s) or s <= 0 or s > 10:
                wrong(f"`for:{found[1]}` — seconds, above 0 and up to 10")
            else:
                out["for"] = _whole(s)
            continue
        if found and found[0] in ("lead", "trail"):
            s = _seconds(found[1])
            if not math.isfinite(s) or s <= 0 or s > 5:
                wrong(f"`{found[0]}:{found[1]}` — seconds, above 0 and up to 5")
            else:
                out[found[0]] = _whole(s)
            continue
        name, way = found if found else (word, None)
        lower = name.lower()
        if kind is None and lower in JOINS:
            kind = lower
            ways = JOINS[lower]
            if way is not None:
                if way.lower() not in ways:
                    wrong(f"`{word}` — a {lower} goes {', '.join(ways)}" if ways
                          else f"`{word}` — a {lower} has no way to go; write `{lower}`")
                else:
                    out["way"] = way.lower()
            elif ways:
                out["way"] = ways[0]
            continue
        if found and lower not in JOINS:
            wrong(f"`{found[0]}:` isn't a join option — use `for:`, `lead:`, `trail:` or `settle`")
            continue
        wrong(f"`{word}` isn't a join" + did_you_mean(lower, JOINS) + " — joins: "
              + ", ".join(f"{k}:{'|'.join(w)}" if w else k for k, w in JOINS.items()))
    if kind is None:
        if not told:
            wrong(f"`[join]` needs how, e.g. `[join dissolve for:0.4]` — joins: {', '.join(JOINS)}")
        return None
    if kind == "cut":
        if "for" in out:
            wrong("a cut takes no time: `[cut]`, or `[cut lead:0.4]` for the sound to come first")
        out.pop("for", None)
        return {"kind": kind, **out}
    return {"kind": kind, **out, "for": out.get("for", 0.5)}


def _recipe(said: str, wrong: Wrong) -> dict[str, Any] | None:
    given = _words(said)
    if not given:
        wrong("`[recipe]` needs a name or what to look for, e.g. `[recipe conversation]` or "
              "`[recipe talking:1 laughing:0.5]`")
        return None
    weights: dict[str, Any] = {}
    name = None
    for word in given:
        found = _weighted(word)
        if not found:
            if name is None and re.match(r"[a-z0-9][a-z0-9_-]*\Z", word) and len(given) == 1:
                name = word
            else:
                wrong(f"`{word}` — a recipe is a name alone (`[recipe conversation]`) or signals with weights "
                      "(`talking:1`, `\"a phrase\":0.5`)")
            continue
        weight = _number(found[1], 0, 10, found[0], wrong)
        if weight is not None:
            weights[found[0]] = weight
    return {"name": name} if name is not None else {"weights": weights}


def _colour_of(key: str, value: str, wrong: Wrong) -> str | None:
    if not re.match(r"#?[0-9a-fA-F]{6}\Z", value):
        wrong(f"`{key}:{value}` — a colour is six hex digits, e.g. `#01a1ff`")
        return None
    return "#" + value.replace("#", "", 1).lower()


def _yes_no(key: str, value: str, wrong: Wrong) -> bool | None:
    if value.lower() in ("yes", "no"):
        return value.lower() == "yes"
    wrong(f"`{key}:{value}` — `{key}:yes` or `{key}:no`")
    return None


def _at(value: str, wrong: Wrong) -> str | float | None:
    """Where on the picture, top to bottom: `upper`, `middle`, `lower`, or a share of the height, 0…1."""
    if value.lower() in PLACES:
        return value.lower()
    n = _float(value)
    if math.isfinite(n) and 0 <= n <= 1:
        return _whole(n)
    wrong(f"`at:{value}` — {', '.join(PLACES)}, or a share of the height from the top, 0 to 1")
    return None


def _captions(said: str, wrong: Wrong) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for word in _words(said):
        found = _keyed(word)
        if not found:
            if word.lower() in CAPTIONS and "style" not in out:
                out["style"] = word.lower()
            elif word.lower() == "upper" and "upper" not in out:
                out["upper"] = True
            else:
                wrong(f"`{word}` isn't a caption style" + did_you_mean(word.lower(), CAPTIONS)
                      + f" — styles: {', '.join(CAPTIONS)}")
            continue
        key, value = found
        if key == "font":
            out["font"] = value
        elif key == "size":
            n = _number(value, 8, 400, "size", wrong)
            if n is not None:
                out["size"] = n
        elif key in ("colour", "color", "highlight", "accent", "box"):
            colour = _colour_of(key, value, wrong)
            if colour is not None:
                out[{"color": "colour", "accent": "highlight"}.get(key, key)] = colour
        elif key == "upper":
            yes = _yes_no(key, value, wrong)
            if yes is not None:
                out["upper"] = yes
        elif key == "at":
            at = _at(value, wrong)
            if at is not None:
                out["at"] = at
        elif key == "shade":
            if value.lower() in ("yes", "no"):
                out["shade"] = value.lower() == "yes"
            else:
                n = _float(value)
                if not math.isfinite(n) or n < 0 or n > 1:
                    wrong(f"`shade:{value}` — `shade:yes`, `shade:no`, or how dark at the bottom, 0 to 1")
                else:
                    out["shade"] = _whole(n)
        else:
            wrong(f"`{key}:` isn't a caption option" + did_you_mean(key, _CAPTION_KEYS)
                  + " — use " + ", ".join(f"`{k}:`" for k in _CAPTION_KEYS))
    if not _words(said):
        wrong(f"`[captions]` needs a style or options — styles: {', '.join(CAPTIONS)}")
    return out


def _name_words(said: str) -> list[tuple[str, bool]]:
    """A name card's words, split on spaces outside quotes, each with whether it was quoted (then it is text). A
    quote opens only at the start of a word or after an option's colon (`font:"Inter Black"`), so an apostrophe
    inside a name (`O'Connor`) is kept as it is. A quoted word ends at its closing quote."""
    out: list[tuple[str, bool]] = []
    buf, quote, quoted, started = "", None, False, False
    for ch in said:
        if quote:
            if ch != quote:
                buf += ch
                continue
            quote = None
            # A quoted word ends at its closing quote: what follows (`"A | B"|C`) is a word of its own.
            if quoted:
                out.append((buf, True))
                buf, quoted, started = "", False, False
        elif ch in "\"'" and (not buf or buf.endswith(":")):
            quote = ch
            quoted = quoted or not buf
            started = True
        elif ch.isspace() or ch == "|":
            # A bar outside quotes is a word of its own, so a quote may open right after it.
            if started:
                out.append((buf, quoted))
            if ch == "|":
                out.append(("|", False))
            buf, quoted, started = "", False, False
        else:
            buf += ch
            started = True
    if started:
        out.append((buf, quoted))
    return out


def _name(said: str, wrong: Wrong) -> dict[str, Any] | None:
    out: dict[str, Any] = {}
    # The title and the subtitle: a bar outside quotes parts them; a quoted word is kept whole.
    parts: list[list[str]] = [[]]
    for word, quoted in _name_words(said):
        found = None if quoted else re.match(r"([a-z]+):(.+)\Z", word)
        if not found and not quoted and ":" in word:
            wrong(f"`{word}` — a word with a colon is a name card option; quote text that has one, "
                  "e.g. `[name \"Note: draft\"]`")
            continue
        if not found:
            if quoted:
                parts[-1].append(word)
            else:
                for i, piece in enumerate(word.split("|")):
                    if i:
                        parts.append([])
                    if piece:
                        parts[-1].append(piece)
            continue
        _name_option(found[1], found[2], out, wrong)
    title, subtitle, *more = [" ".join(p).strip() for p in parts] + [""]
    if more[:-1]:
        wrong("a name card is a title and one subtitle: `[name TITLE | SUBTITLE]`")
        return None
    if not title:
        wrong("`[name]` needs a title, e.g. `[name Jo Example | Host for:3]`")
        return None
    return {"title": title, **({"subtitle": subtitle} if subtitle else {}), **out}


def _name_option(key: str, value: str, out: dict[str, Any], wrong: Wrong) -> None:
    """One of a name card's options (`for:`, `at:`, `accent:`, `colour:`, `box:`, `font:`, `upper:`), into `out`."""
    if key == "for":
        s = _seconds(value)
        if not math.isfinite(s) or s <= 0 or s > 60:
            wrong(f"`for:{value}` — seconds, above 0 and up to 60")
        else:
            out["for"] = _whole(s)
    elif key in ("accent", "colour", "color", "box"):
        colour = _colour_of(key, value, wrong)
        if colour is not None:
            out["colour" if key == "color" else key] = colour
    elif key == "at":
        at = _at(value, wrong)
        if at is not None:
            out["at"] = at
    elif key == "font":
        out["font"] = value
    elif key == "upper":
        yes = _yes_no(key, value, wrong)
        if yes is not None:
            out["upper"] = yes
    else:
        wrong(f"`{key}:` isn't a name card option" + did_you_mean(key, _NAME_KEYS)
              + " — use " + ", ".join(f"`{k}:`" for k in _NAME_KEYS))


def _names(said: str, wrong: Wrong) -> dict[str, Any]:
    out: dict[str, Any] = {}
    given = _name_words(said)
    text = []
    for word, quoted in given:
        found = None if quoted else re.match(r"([a-z]+):(.+)\Z", word)
        if not found and not quoted and ":" in word:
            wrong(f"`{word}` — an option needs a value, e.g. `for:3`")
            continue
        if not found:
            text.append(word)
            continue
        _name_option(found[1], found[2], out, wrong)
    if text:
        wrong(f"`{' '.join(text)}` — `[names]` sets how the name cards after it look, so it takes only options; "
              "a card is `[name TITLE | SUBTITLE]`")
    if not given:
        wrong("`[names]` needs options, e.g. `[names accent:#01a1ff at:upper for:3]`")
    return out


def _file_name(said: str) -> str:
    """A file named in a mark: `%5B`, `%5D` and `%25` are `[`, `]` and `%`, as in `[source]`."""
    return re.sub(r"%(25|5B|5D)", lambda m: _IN_NAME["%" + m[1].upper()], said.strip(), flags=re.IGNORECASE)


def face_of(said: str) -> dict[str, Any] | str:
    """A character's `face:`: a moment in the recording it is seen at (`52`, `1:02.5`), where it sits in a wide shot
    of them all (`left`, `middle`, `right`), a moment and a seat (`4:22 left`: the face on the left then), or a still
    of it (`faces/jo.jpg`, written as in `[source]`). A message instead, when it is none of them."""
    parts = said.strip().split()
    seat = parts[-1].lower() if parts and len(parts) <= 2 and parts[-1].lower() in SEATS else None
    when = parts[:-1] if seat is not None else parts
    if len(when) == 1 and re.match(r"[\d:.]+\Z", when[0]):
        at = _seconds(when[0])
        if math.isfinite(at) and at >= 0:
            return {"at": _whole(at)} if seat is None else {"at": _whole(at), "seat": seat}
    if not when and seat is not None:
        return {"seat": seat}
    if seat is None and _STILL.match(_file_name(said)):
        return {"file": _file_name(said)}
    return (f"`face:{said.strip()}` — a moment the face is seen (seconds or m:ss), where it sits ({', '.join(SEATS)}), "
            "both (`face: 4:22 left`), or a still of it (`face: faces/jo.jpg`)")


def _one_recording(mark: str, said: str, example: str, wrong: Wrong) -> str | None:
    """The one recording a `[camera]` or `[sound]` names, or None after saying what is wrong."""
    given = _words(said)
    if len(given) == 1 and _file_name(given[0]):
        return _file_name(given[0])
    wrong(f"`[{mark} {said.strip()}]` — one recording at a time, e.g. `{example}`; quote a label with spaces"
          if len(given) > 1 else f"`[{mark}]` needs a recording of the take, e.g. `{example}`")
    return None


def _camera(said: str, wrong: Wrong) -> dict[str, Any] | None:
    camera = _one_recording("camera", said, "[camera CAM2]", wrong)
    return None if camera is None else {"camera": AUTO if camera.lower() == AUTO else camera}


def _sound(said: str, wrong: Wrong) -> dict[str, Any] | None:
    """`[sound best|mix|LABEL]` in a take; `[sound FILE under:DB at:T]` (checked in `_gather`)."""
    out: dict[str, Any] = {}
    named: list[str] = []
    for word in _words(said):
        # The recording is the first word that isn't `under:` or `at:`, a colon in its name or not.
        found = None if not named and (_keyed(word) or ("",))[0] not in _SOUND_KEYS else _keyed(word)
        if not found:
            named.append(word)
            continue
        key, value = found
        if key == "under":
            n = _number(value, -60, 0, "under", wrong)
            if n is not None:
                out["under"] = n
        elif key == "at":
            # Where the file starts on the recording's timeline (the take's, in a take), before it with a minus.
            at = _signed_seconds(value)
            if math.isfinite(at):
                out["at"] = _whole(at)
            else:
                wrong(f"`at:{value}` — where the file starts on the recording's timeline: seconds or m:ss, e.g. "
                      "`at:12.5`, or `at:-3` for a file started before it")
        else:
            wrong(f"`{key}:` isn't a sound option" + did_you_mean(key, _SOUND_KEYS) + " — use `under:` or `at:`")
    if len(named) != 1 or not _file_name(named[0]):
        wrong(f"`[sound {said.strip()}]` — one recording at a time, e.g. `[sound best]`; quote a label with spaces"
              if len(named) > 1 else
              "`[sound]` needs a recording, e.g. `[sound best]`, or a file of sound: `[sound mix.wav under:-14]`")
        return None
    sound = _file_name(named[0])
    return {"sound": sound.lower() if sound.lower() in SOUNDS else sound, **out}


def _grade(said: str, wrong: Wrong) -> dict[str, Any] | None:
    out: dict[str, Any] = {}
    given = _words(said)
    for word in given:
        found = _keyed(word)
        if not found:
            bare = word.lower()
            if bare in ("log", "off") and bare not in out:
                out[bare] = True
            else:
                wrong(f"`{word}` — a grade is `log`, `off`, `lut:FILE.cube`, or "
                      + ", ".join(f"`{k}:`" for k in _GRADE_KEYS if k != "lut") + did_you_mean(bare, ("log", "off")))
            continue
        key, value = found
        if key == "lut":
            if not _file_name(value):
                wrong("`lut:` needs a LUT file, e.g. `lut:looks/warm.cube`")
            else:
                out["lut"] = _file_name(value)
        elif key == "camera":
            if not _file_name(value):
                wrong("`camera:` needs a recording of the take, e.g. `camera:CAM2`")
            else:
                out["camera"] = _file_name(value)
        elif key in GRADE_KNOBS:
            low, high = GRADE_KNOBS[key]
            n = _number(value, low, high, key, wrong)
            if n is not None:
                out[key] = n
        else:
            wrong(f"`{key}:` isn't a grade option" + did_you_mean(key, _GRADE_KEYS)
                  + " — use " + ", ".join(f"`{k}:`" for k in _GRADE_KEYS) + ", `log` or `off`")
    if not given:
        wrong("`[grade]` needs how, e.g. `[grade log]`, `[grade lut:looks/warm.cube]`, `[grade saturation:1.2]` or "
              "`[grade off]`")
        return None
    if out.get("off") and any(k not in ("off", "camera") for k in out):
        wrong("`[grade off]` ends the grade; it takes no other options than `camera:`")
        return None
    return out


def _look(said: str, wrong: Wrong) -> dict[str, Any] | None:
    file = _file_name(said)
    if not file:
        wrong("`[look]` needs a look file, e.g. `[look looks/show.look]`")
        return None
    return {"file": file}


def _overlay_at(value: str, wrong: Wrong) -> str | dict[str, Any] | None:
    """Where an overlay goes: a corner or side (`top-right`), `middle`, or `X/Y`, shares of the width and height."""
    if value.lower() in CORNERS:
        return value.lower()
    two = value.split("/")
    shares = [_float(v) for v in two]
    if len(two) == 2 and all(math.isfinite(n) and 0 <= n <= 1 for n in shares):
        return {"x": _whole(shares[0]), "y": _whole(shares[1])}
    wrong(f"`at:{value}` — {', '.join(CORNERS)}, or `X/Y`, shares of the width and height, 0 to 1"
          + did_you_mean(value.lower(), CORNERS))
    return None


def _overlay(said: str, wrong: Wrong) -> dict[str, Any] | None:
    out: dict[str, Any] = {}
    file = None
    for word in _words(said):
        found = _keyed(word)
        # The picture is the first word that isn't one of the options, a colon in its name or not.
        if file is None and found and found[0] not in _OVERLAY_KEYS:
            found = None
        if not found:
            if file is None:
                file = _file_name(word)
            else:
                wrong(f"`{word}` — an overlay is one picture, e.g. `[overlay logo.png at:top-right size:0.12]`; "
                      "quote a name with spaces")
            continue
        key, value = found
        if key == "at":
            at = _overlay_at(value, wrong)
            if at is not None:
                out["at"] = at
        elif key == "size":
            n = _float(value)
            if not math.isfinite(n) or n <= 0 or n > 1:
                wrong(f"`size:{value}` — a share of the picture's width, above 0 and up to 1")
            else:
                out["size"] = _whole(n)
        elif key == "for":
            s = _seconds(value)
            if not math.isfinite(s) or s <= 0:
                wrong(f"`for:{value}` — seconds, above 0")
            else:
                out["for"] = _whole(s)
        elif key == "opacity":
            n = _number(value, 0, 1, "opacity", wrong)
            if n is not None:
                out["opacity"] = n
        else:
            wrong(f"`{key}:` isn't an overlay option" + did_you_mean(key, _OVERLAY_KEYS)
                  + " — use " + ", ".join(f"`{k}:`" for k in _OVERLAY_KEYS))
    if not file:
        wrong("`[overlay]` needs a picture, e.g. `[overlay logo.png at:top-right size:0.12]`, or `[overlay off]`")
        return None
    if file.lower() == "off":
        if out:
            wrong("`[overlay off]` ends the overlays showing; it takes no options")
        return {"off": True}
    return {"file": file, **out}


def _output(said: str, wrong: Wrong) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for word in _words(said):
        found = _keyed(word)
        if not found:
            if word.lower() in ASPECTS and "aspect" not in out:
                out["aspect"] = word.lower()
            else:
                wrong(f"`{word}` isn't a size — sizes: {', '.join(ASPECTS)}")
            continue
        key, value = found
        if key == "size":
            size = re.match(r"(\d+)[xX](\d+)\Z", value)
            if not size or int(size[1]) % 2 or int(size[2]) % 2:
                wrong(f"`size:{value}` — two even numbers of pixels, e.g. `size:1080x1920`")
            else:
                out["width"], out["height"] = int(size[1]), int(size[2])
        elif key == "loud":
            n = _number(value, -40, -5, "loud", wrong)
            if n is not None:
                out["loud"] = n
        else:
            wrong(f"`{key}:` isn't an output option" + did_you_mean(key, ("size", "loud"))
                  + " — use `size:WxH` and `loud:LUFS`")
    if not _words(said):
        wrong("`[output]` needs what to make, e.g. `[output 9:16 loud:-14]`")
    return out


def _gather(scene: dict[str, Any], problem: Callable[[dict[str, Any], str], None]) -> None:
    names = set(scene["characters"])
    roster = ", ".join(scene["characters"]) or "none declared"

    def who_ok(who: str) -> bool:
        return who in FOLLOWS or who in names

    def who_hint(who: str) -> str:
        return f"`follow:{who}` — follow a character ({roster}) or one of {', '.join(FOLLOWS)}"

    # Cameras and microphones are a take's: they are named after `[source take:NAME]`.
    take = False

    def needs_take(said: str) -> str:
        return f"`{said}` — cameras and microphones are recordings of a take: cut from one first, `[source take:NAME]`"

    # A character's microphone is a label like any other: `[`, `]` and `%` written as in `[source]`.
    for character in scene["characters"].values():
        if isinstance(character.get("mic"), str):
            character["mic"] = _file_name(character["mic"])
    # A character's face, to tell it from the others by: a moment it is seen, where it sits, both, or a still.
    for name, character in scene["characters"].items():
        if not isinstance(character.get("face"), str):
            continue
        face = face_of(character["face"])
        if isinstance(face, str):
            line = scene.get("index", {}).get("character", {}).get(name, {}).get("line", 1)
            problem({"type": "mark", "line": line, "kind": "face", "data": {}}, face)
        else:
            character["face"] = face
    # A script cut from a take anywhere takes no line from a file of its own, wherever that line is.
    take_script = any(item["type"] == "mark" and item["kind"] == "source" and "take" in item["data"]
                      for item in scene["items"])
    for item in scene["items"]:
        if item["type"] == "mark" and item["kind"] == "source":
            take = "take" in item["data"]
        if item["type"] == "mark" and not take and item["kind"] == "camera":
            problem(item, needs_take(f"[camera {item['data']['camera']}]"))
        # `[sound FILE]` is a file of sound on the recording's timeline (the take's, in a take), and `[sound best]` the
        # recording's own sound again; mixing microphones is a take's. In a take, a file with `under:` or `at:` is named
        # by its ending or its path: a label is one of the take's own recordings, which take neither.
        if item["type"] == "mark" and item["kind"] == "sound":
            data = item["data"]
            unfiled = data["sound"] in SOUNDS or (take and not SOUND_FILE.search(data["sound"]))
            own = "the take's own sound" if take else "the recording's own sound"
            named = (f"; `{data['sound']}` is read as a recording of the take: name a file of sound with its ending "
                     "(`.wav`)") if take and data["sound"] not in SOUNDS else ""
            if not take and data["sound"] == "mix":
                problem(item, needs_take("[sound mix]"))
            elif "under" in data and unfiled:
                problem(item, f"`under:{_n(data['under'])}` plays {own} under a file of sound, as in "
                              "`[sound mix.wav under:-14]`" + named)
            if "at" in data and unfiled:
                problem(item, f"`at:{_n(data['at'])}` says where a file of sound starts on the "
                              f"{'take' if take else 'recording'}'s timeline, as in `[sound mix.wav at:12.5]`" + named)
        if item["type"] == "mark" and not take and item["kind"] == "grade" and "camera" in item["data"]:
            problem(item, needs_take(f"camera:{item['data']['camera']}"))
        if item["type"] == "line":
            o = item["overrides"]
            # A label on a line is one word, with `[`, `]` and `%` written as in `[source]`.
            if isinstance(o.get("camera"), str):
                o["camera"] = AUTO if o["camera"].lower() == AUTO else _file_name(o["camera"])
            if isinstance(o.get("sound"), str):
                o["sound"] = o["sound"].lower() if o["sound"].lower() in SOUNDS else _file_name(o["sound"])
            for key in ("camera", "sound"):
                if not take and o.get(key) is not None:
                    problem(item, needs_take(f"{key}:{o[key]}"))
                elif isinstance(o.get(key), str) and re.search(r"\s", o[key]):
                    label = o[key]
                    pattern = re.sub(r"\s+", ".", label)
                    problem(item, f"`{key}:{label}` — a label on a line is one word: quote it in a mark "
                                  f"(`[{key} \"{label}\"]`), or write a pattern that fits it (`{key}:{pattern}`)")
            if isinstance(o.get("grade"), str):
                if o["grade"].lower() in ("off", "log"):
                    o["grade"] = o["grade"].lower()
                elif _LUT.match(_file_name(o["grade"])):
                    o["grade"] = _file_name(o["grade"])
                else:
                    problem(item, f"`grade:{o['grade']}` — a line's grade is `off`, `log` or a LUT file, e.g. "
                                  "`grade:looks/warm.cube`")
            if isinstance(o.get("settle"), str):
                # How long the line's first settled frame is held: `auto`, `no`, or seconds.
                held = "no" if o["settle"].strip().lower() == "no" else _settled(o["settle"])
                if held is None:
                    problem(item, f"`settle:{o['settle']}` — a line's settle is `auto` (hold its first frame until the "
                                  f"picture settles), `no`, or seconds above 0 and up to {SETTLE_MOST}")
                else:
                    o["settle"] = held
            if isinstance(o.get("source"), str):
                # One line cut from another recording, written as in `[source]`: a file, not a take.
                said = o["source"]
                if re.match(r"take:", said.strip(), re.IGNORECASE):
                    problem(item, f"`source:{said}` — a line's own source is a recording file; a take is the script's "
                                  "`[source take:NAME]`")
                elif take_script:
                    problem(item, f"`source:{said}` — a short is cut from a take or from recordings, not both: this "
                                  "script's lines are the take's")
                elif o.get("start") is None or o.get("end") is None:
                    problem(item, f"`source:{said}` names the recording a line is cut from: give it `start:` and `end:` too")
                else:
                    o["source"] = _file_name(said)
            for segment in item["segments"]:
                if segment["type"] == "mark" and segment["kind"] == "grade":
                    problem(item, "a grade is set between lines (`[grade …]`) or on a line (`grade:`), not at a word")
                if segment["type"] == "mark" and segment["kind"] in ("camera", "sound"):
                    problem(item, f"a {segment['kind']} is set between lines (`[{segment['kind']} …]`) or on a line "
                                  f"(`{segment['kind']}:…`), not at a word")
        if item["type"] == "mark":
            if item["kind"] == "key":
                problem(item, "a key belongs inside a line, before the word it falls at: "
                              "`HOST: and then <key zoom:1.3> this`")
            follow = item["data"].get("follow")
            if item["kind"] == "frame" and follow is not None and not who_ok(follow):
                problem(item, who_hint(follow))
            continue
        if item["type"] != "line":
            continue
        o = item["overrides"]
        ease = o.get("ease", "in-out")
        keys: list[dict[str, Any]] = []
        for key in ("zoom", "x", "y"):
            if not isinstance(o.get(key), str):
                continue
            found = keys_of(key, o[key], ease)
            if isinstance(found, str):
                problem(item, found)
            else:
                keys += found
            del o[key]
        if isinstance(o.get("offset"), str):
            if any(k["property"] in ("x", "y") for k in keys):
                problem(item, "give a line `offset:` or `x:`/`y:`, not both")
            found = offset_keys(o["offset"], ease)
            if isinstance(found, str):
                problem(item, found)
            else:
                keys += found
            del o["offset"]
        o.pop("ease", None)
        if isinstance(o.get("follow"), str):
            if not who_ok(o["follow"]):
                problem(item, who_hint(o["follow"]))
            keys.append({"property": "follow", "value": o["follow"], "at": {"seconds": 0}, "ease": "hold"})
            del o["follow"]
        # The line's own keys in time order, its end last; then keys at words, in word order.
        keys.sort(key=lambda k: k["at"].get("seconds", math.inf))
        said = 0
        for segment in item["segments"]:
            if segment["type"] == "text":
                said += len(segment["text"].split())
            if segment["type"] == "mark" and segment["kind"] in ("look", "names"):
                problem(item, "a look is set between lines, not inside one: `[look looks/show.look]` on a line of its own"
                        if segment["kind"] == "look" else
                        "how name cards look is set between lines, not inside one: `[names for:3]` on a line of its own")
            if segment["type"] == "mark" and segment["kind"] == "frame":
                follow = segment["data"].get("follow")
                if follow is not None and not who_ok(follow):
                    problem(item, who_hint(follow))
                if segment["data"].get("fit") is not None:
                    problem(item, "where the whole picture sits is set between lines (`[frame fit:top]`) or on a line "
                                  "(`fit:top`), not at a word")
            if segment["type"] != "mark" or segment["kind"] != "key":
                continue
            at = {"word": said}
            segment["data"]["at"] = at
            for k in segment["data"].get("keys", []):
                if k["property"] == "follow" and not who_ok(str(k["value"])):
                    problem(item, who_hint(str(k["value"])))
                keys.append({"property": k["property"], "value": k["value"], "at": dict(at), "ease": k["ease"]})
        if keys:
            item["keys"] = keys
        start, end, cut_in, cut_out = o.get("start"), o.get("end"), o.get("in"), o.get("out")
        if (cut_in is not None or cut_out is not None) and (start is None or end is None):
            problem(item, "`in:` and `out:` trim a line placed in a recording: give it `start:` and `end:` too")
            continue
        first = cut_in if cut_in is not None else start
        last = cut_out if cut_out is not None else end
        if cut_in is not None and start is not None and cut_in < start:
            problem(item, f"`in:` ({_n(cut_in)}) is before the line's `start:` ({_n(start)})")
        if cut_out is not None and end is not None and cut_out > end:
            problem(item, f"`out:` ({_n(cut_out)}) is after the line's `end:` ({_n(end)})")
        if (cut_in is not None or cut_out is not None) and first is not None and last is not None and last <= first:
            problem(item, f"`out:` ({_n(last)}) must come after `in:` ({_n(first)})")
        # One message for keys past the end, however many there are.
        late = next((k for k in keys if "seconds" in k["at"] and first is not None and last is not None
                     and k["at"]["seconds"] > last - first), None)
        if late is not None:
            problem(item, f"a key at {_n(late['at']['seconds'])} s falls after the line ends "
                          f"(it plays {_n(round(last - first, 3))} s)")


def edit() -> Plugin:
    """Cutting a recording: trims, framing keys, joins, what to look for, captions, name cards, overlays, looks and
    what is made."""
    return Plugin(
        name="edit",
        keys={"line": {"in": time(), "out": time(), "follow": text(), "zoom": text(), "x": text(), "y": text(),
                       "offset": text(), "ease": one_of(*EASES), "hold": number(0, 60), "fit": one_of(*FITS),
                       "source": text(), "caption": one_of(*CAPTIONS), "camera": text(),
                       "sound": text(), "grade": text(), "settle": text()},
              "character": {"mic": text(), "face": text()}},
        directives={"frame": _frame, "key": _key, "cut": lambda said, wrong: _joined(said, wrong, "cut"),
                    "join": _joined, "recipe": _recipe, "captions": _captions, "name": _name, "names": _names, "look": _look,
                    "overlay": _overlay, "camera": _camera, "sound": _sound, "grade": _grade, "output": _output},
        finalize=_gather,
    )
