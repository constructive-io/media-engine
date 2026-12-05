"""Captions: the words said in a video, drawn on it as they are said.

    media captions talk.mp4 talk-captioned.mp4                      # transcribes it, then draws the words
    media captions talk.mp4 short.mp4 --from 61 --to 105 --style pop --upper
    media captions talk.mp4 talk-subs.mp4 --style lines --save-words talk.words.json

The words come from the transcription slot, with when each was said, and are
kept in a words file (`save_words`, `load_words`) so a recording is heard once
and captioned as often as wanted.

Four styles:

- `pop`: a few words at a time (`max_words`, 3), big, in the middle of the
  bottom third, the word being said in the highlight colour and a little
  larger: the captions of a short vertical video;
- `lines`: one or two lines of subtitles at the bottom, a sentence at a time;
- `card`: up to three words in capitals on a solid box (`box`, white), with a
  block of the accent colour the same size set off down and to the left behind
  it; the word being said is in the accent colour, the rest dark;
- `chip`: up to three words as they are written, white with a soft shadow, the
  word being said on a rounded chip of the accent colour. The bottom half of
  the picture is shaded darker behind them (`shade`), so white words read on a
  light wall.

`card` and `chip` sit at 0.70 of the height (`at`): in the lower third, above
the buttons a phone's apps draw at the bottom.

Everything about the look is a setting: the font (a font file, or a name
looked for among the fonts on this machine), its size (by default from the
picture's shorter side, so it reads the same at 9:16 and 16:9), the colour, the
highlight (the accent), the outline, the box, where on the picture (`lower`,
`middle`, `upper`, or `at`, a share of the height from the top), the shade and
capitals or not. The defaults are plain: white, black, a yellow accent. Any
other colours come from whoever asks for the captions.

`name_card` draws a title and a subtitle on a slanted bar of the accent colour,
with a white copy of the bar set off behind it: who is speaking, for the first
seconds of a short.

`still` lays a picture (a logo, a mark) on a clear picture the size of the
video, in a corner or at a side, or with its middle where asked, at a share of
the width and an opacity: an overlay.

The captions are drawn as pictures (with Pillow) and laid over the video by
ffmpeg's `overlay`, which every ffmpeg has: they look the same on every
machine, whatever fonts or libraries its ffmpeg was built with. `ass` also
writes them as an Advanced SubStation file, for an editing program.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings

STYLES = ("pop", "lines", "card", "chip")
POSITIONS = ("lower", "middle", "upper")
#: Where each position is, as a share of the picture's height from the top.
PLACES = {"upper": 0.16, "middle": 0.50, "lower": 0.80}
WHITE = "#FFFFFF"
#: The highlight for the word being said: a warm yellow that reads on most pictures.
YELLOW = "#FFD60A"
OUTLINE = "#000000"
#: The dark of words on a light box.
INK = "#111111"
#: Where `card` and `chip` captions sit: in the lower third, above the buttons a phone's apps draw.
LOWER_THIRD = 0.70
#: How dark the bottom of the picture is made behind `chip` captions, 0 to 1.
SHADE = 0.65
#: Words and letters at a time, by style, when none are given.
GROUPS = {"pop": (3, 24), "lines": (8, 38), "card": (3, 18), "chip": (3, 18)}
#: A pause this long, in seconds, starts a new caption.
PAUSE_S = 0.6
#: How long a caption stays after its last word, unless the next one comes sooner.
HOLD_S = 0.35
#: Fonts looked for when none is named, best first: bold, plain, on a Mac and on Linux.
FONTS = ("Arial Rounded MT Bold", "Arial Bold", "Helvetica Neue Bold", "Avenir Next Heavy", "DejaVuSans-Bold",
         "LiberationSans-Bold", "Arial", "DejaVuSans")
FONT_DIRS = ("/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts", "~/Library/Fonts",
             "/usr/share/fonts", "/usr/local/share/fonts", "~/.fonts", "~/.local/share/fonts")


class CaptionError(RuntimeError):
    """A video could not be captioned."""


# The words


def words_of(recording: str | Path, *, settings: Settings | None = None, transcriber: Any = None,
             language: str = "en", glossary: Any = None, again: bool = False) -> list[dict[str, Any]]:
    """Every word said in `recording`, with when it starts and ends, in seconds: `{"start", "end", "text"}`.
    `glossary` (`transcription.glossary`) gives the recogniser names to listen for and mends those misheard.
    A recording heard before the same way is not heard again (`transcription.hearings`), unless `again`."""
    from ..transcription import clean, hearings
    from ..transcription import transcriber as default_transcriber

    source = Path(recording).expanduser()
    if not source.is_file():
        raise CaptionError(f"{source}: no such recording")
    listens = transcriber if transcriber is not None else default_transcriber(settings=settings)
    prompt = glossary.prompt if glossary is not None else None
    heard = hearings.hear(source, transcriber=listens, language=language, prompt=prompt, again=again,
                          settings=settings)
    segments = clean(heard, prompt)
    return words_in(glossary.mend_segments(segments) if glossary is not None else segments)


def words_in(segments: Any) -> list[dict[str, Any]]:
    """The words of transcribed segments, with when each starts and ends: `{"start", "end", "text"}`; a mark of
    punctuation heard on its own goes on the word before."""
    words: list[dict[str, Any]] = []
    for segment in segments:
        heard = segment.words or ()
        if not heard and segment.text.strip():
            # A recogniser that gives no words: the segment's text, spread evenly over its time.
            parts = segment.text.split()
            step = (segment.end - segment.start) / max(len(parts), 1)
            heard = [type("W", (), {"start": segment.start + k * step, "end": segment.start + (k + 1) * step,
                                    "text": part})() for k, part in enumerate(parts)]
        for word in heard:
            text = str(word.text).strip()
            if not text:
                continue
            if words and _is_punctuation(text):
                words[-1]["text"] += text
                words[-1]["end"] = max(words[-1]["end"], round(float(word.end), 3))
                continue
            words.append({"start": round(float(word.start), 3), "end": round(float(word.end), 3), "text": text})
    return words


def as_written(words: Sequence[dict[str, Any]], text: str, *, seconds: float | None = None) -> list[dict[str, Any]]:
    """The words of `text`, as it is written, timed by `words` heard when it was said.

    A recogniser spells a word its own way ("C V S S" for CVSS, "nineteen x"
    for 19x) and may miss one or add one. The words heard and the words
    written are lined up; a word written and heard keeps the time it was heard
    at, a run of words written one way and heard another shares the time of
    what was heard for it, and a word written and not heard shares the time of
    the word before it. Nothing heard at all, and `seconds` given, spreads the
    words over that time. Each word keeps any other keys the heard word had.
    """
    written = text.split()
    if not written:
        return []
    heard = [dict(word) for word in words if str(word.get("text", "")).strip()]
    if not heard:
        if not seconds or seconds <= 0:
            return []
        return _spread(written, 0.0, float(seconds), {})
    blocks: list[tuple[int, int, int, int]] = []
    matcher = difflib.SequenceMatcher(None, [_bare(w["text"]) for w in heard], [_bare(w) for w in written],
                                      autojunk=False)
    for kind, i1, i2, j1, j2 in matcher.get_opcodes():
        if kind == "equal":
            blocks += [(i1 + k, i1 + k + 1, j1 + k, j1 + k + 1) for k in range(i2 - i1)]
        else:
            blocks.append((i1, i2, j1, j2))
    # Words written and never heard go with the block before them, or after them at the start.
    joined: list[tuple[int, int, int, int]] = []
    for block in blocks:
        if block[0] == block[1] and joined:
            i1, i2, j1, _ = joined[-1]
            joined[-1] = (i1, i2, j1, block[3])
        else:
            joined.append(block)
    if joined and joined[0][0] == joined[0][1] and len(joined) > 1:
        _, _, j1, _ = joined.pop(0)
        i1, i2, _, j2 = joined[0]
        joined[0] = (i1, i2, j1, j2)
    timed: list[dict[str, Any]] = []
    for i1, i2, j1, j2 in joined:
        if j1 == j2 or i1 == i2:
            continue   # heard and not written: a recogniser's extra word, or nothing to time it by
        first, last = heard[i1], heard[i2 - 1]
        rest = {key: value for key, value in first.items() if key not in ("start", "end", "text")}
        timed += _spread(written[j1:j2], float(first["start"]), float(last["end"]), rest)
    return timed


def _bare(word: str) -> str:
    return re.sub(r"[^\w]", "", word.lower())


def _spread(words: Sequence[str], start: float, end: float, rest: dict[str, Any]) -> list[dict[str, Any]]:
    """Words sharing the time from `start` to `end`, each as long as its letters."""
    sizes = [max(1, len(_bare(word))) for word in words]
    whole, at, spread = sum(sizes), start, []
    for word, size in zip(words, sizes):
        until = at + (end - start) * size / whole
        spread.append({**rest, "start": round(at, 3), "end": round(max(until, at + 0.001), 3), "text": word})
        at = until
    return spread


def save_words(words: Sequence[dict[str, Any]], path: str | Path) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"words": list(words)}, indent=1, ensure_ascii=False), encoding="utf-8")
    return target


def load_words(path: str | Path) -> list[dict[str, Any]]:
    held = Path(path).expanduser()
    try:
        told = json.loads(held.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaptionError(f"{held}: {error}") from None
    words = told.get("words") if isinstance(told, dict) else told
    if not isinstance(words, list) or not all(isinstance(w, dict) and {"start", "end", "text"} <= set(w)
                                              for w in words):
        raise CaptionError(f"{held}: a words file is a list of {{start, end, text}}, as save_words writes")
    return [{**w, "start": float(w["start"]), "end": float(w["end"]), "text": str(w["text"])} for w in words]


def _is_punctuation(text: str) -> bool:
    return bool(re.fullmatch(r"[^\w]+", text))


# What is shown when


@dataclass(frozen=True)
class Caption:
    """What is on the picture from `start` to `end`: some words, one of them (or none) being said."""

    start: float
    end: float
    lines: tuple[tuple[str, ...], ...]
    #: The word being said, as (line, place in it), or None.
    said: tuple[int, int] | None = None


def captions(words: Sequence[dict[str, Any]], *, style: str = "pop", start: float = 0.0, end: float | None = None,
             max_words: int = 3, max_chars: int = 38, uppercase: bool = False) -> list[Caption]:
    """What to show and when, timed from `start`: one caption a word (the word being said), or for `lines` one a
    sentence or so."""
    if style not in STYLES:
        raise CaptionError(f"a style is {' or '.join(STYLES)}, not {style!r}")
    if max_words < 1 or max_chars < 4:
        raise CaptionError("max_words is 1 or more and max_chars 4 or more")
    kept = [w for w in words if w["end"] > start and (end is None or w["start"] < end)]
    if uppercase:
        kept = [{**w, "text": w["text"].upper()} for w in kept]
    made: list[Caption] = []
    groups = _groups(kept, style, max_words, max_chars)
    for n, group in enumerate(groups):
        following = groups[n + 1][0]["start"] if n + 1 < len(groups) else None
        until = group[-1]["end"] + HOLD_S
        if following is not None:
            until = min(until, following)
        if style != "lines":
            texts = tuple(w["text"] for w in group)
            for k, word in enumerate(group):
                upto = group[k + 1]["start"] if k + 1 < len(group) else until
                made.append(Caption(word["start"], max(upto, word["end"]) if k + 1 == len(group) else upto,
                                    (texts,), (0, k)))
        else:
            made.append(Caption(group[0]["start"], until, _wrapped([w["text"] for w in group], max_chars)))
    # One after another, never over each other: each ends by the time the next begins.
    made = [Caption(c.start, min(c.end, made[n + 1].start) if n + 1 < len(made) else c.end, c.lines, c.said)
            for n, c in enumerate(made)]
    # Timed from the start of the stretch, and inside it.
    shown = []
    for c in made:
        a, b = max(c.start, start) - start, (min(c.end, end) if end is not None else c.end) - start
        if b > a + 0.01:
            shown.append(Caption(round(a, 3), round(b, 3), c.lines, c.said))
    return shown


def _groups(words: Sequence[dict[str, Any]], style: str, max_words: int, max_chars: int) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for word in words:
        if groups:
            last = groups[-1]
            pause = word["start"] - last[-1]["end"]
            ended = bool(re.search(r"[.!?]$", last[-1]["text"]))
            if style != "lines":
                full = len(last) >= max_words or len(" ".join(w["text"] for w in last + [word])) > max_chars
            else:
                full = len(_wrapped([w["text"] for w in last + [word]], max_chars)) > 2
            if not (full or pause >= PAUSE_S or ended):
                last.append(word)
                continue
        groups.append([word])
    return groups


def _wrapped(texts: Sequence[str], max_chars: int) -> tuple[tuple[str, ...], ...]:
    lines: list[list[str]] = [[]]
    for text in texts:
        if lines[-1] and len(" ".join(lines[-1] + [text])) > max_chars:
            lines.append([])
        lines[-1].append(text)
    return tuple(tuple(line) for line in lines)


# How it looks


@dataclass(frozen=True)
class Look:
    font: str
    size: int
    colour: str = WHITE
    highlight: str = YELLOW
    outline: str = OUTLINE
    outline_width: int = 0
    position: str = "lower"
    grow: float = 1.12
    style: str = "pop"
    #: The box behind `card` captions.
    box: str = WHITE
    #: Where the captions' middle is, as a share of the height from the top; None: from `position`.
    at: float | None = None
    #: How dark the bottom of the picture is made behind the captions, 0 (not at all) to 1.
    shade: float = 0.0


def look(width: int, height: int, *, style: str = "pop", font: str | None = None, size: int | None = None,
         colour: str | None = None, highlight: str = YELLOW, outline: str = OUTLINE, position: str | None = None,
         box: str = WHITE, at: float | str | None = None, shade: float | bool | None = None) -> Look:
    """How the captions are drawn on a picture this size, from what was asked and good defaults. Where they go:
    `at` if given, else `position` if given, else the lower third (0.70) for `card` and `chip` and `lower` for
    the rest."""
    if style not in STYLES:
        raise CaptionError(f"a style is {' or '.join(STYLES)}, not {style!r}")
    if position is not None and position not in POSITIONS:
        raise CaptionError(f"a position is {', '.join(POSITIONS)}, not {position!r}")
    colour = colour or (INK if style == "card" else WHITE)
    for name, value in (("colour", colour), ("highlight", highlight), ("outline", outline), ("box", box)):
        _rgba(value, name)
    short = min(width, height)
    size = size or round(short * {"pop": 0.075, "lines": 0.048, "card": 0.10, "chip": 0.093}[style])
    if size < 6:
        raise CaptionError(f"size is a height in pixels, 6 or more, not {size}")
    if at is not None:
        where: float | None = place(at)
    elif position is not None:
        where = PLACES[position]
    else:
        where = LOWER_THIRD if style in ("card", "chip") else None
    dark = (SHADE if style == "chip" else 0.0) if shade is None else (SHADE if shade is True else float(shade or 0))
    if not 0 <= dark <= 1:
        raise CaptionError(f"shade is 0 (none) to 1 (black at the bottom), not {shade}")
    return Look(font=find_font(font), size=size, colour=colour, highlight=highlight, outline=outline,
                outline_width=max(2, round(size * (0.09 if style == "pop" else 0.07))), position=position or "lower",
                style=style, box=box, at=where, shade=dark)


def place(at: float | str) -> float:
    """Where on the picture, as a share of its height from the top: `upper`, `middle`, `lower`, or a share."""
    if isinstance(at, str) and at in PLACES:
        return PLACES[at]
    try:
        share = float(at)
    except (TypeError, ValueError):
        share = -1.0
    if not 0 <= share <= 1:
        raise CaptionError(f"where on the picture is {', '.join(PLACES)} or a share of its height, 0 to 1; not {at!r}")
    return share


def find_font(named: str | None = None) -> str:
    """A font file: the one named (a path, or a name looked for among this machine's fonts), else a good default."""
    if named:
        held = Path(named).expanduser()
        if held.is_file():
            return str(held)
        found = _font_named(named)
        if found:
            return found
        raise CaptionError(f"no font named {named!r} on this machine: give a font file's path, or another name")
    for name in FONTS:
        found = _font_named(name)
        if found:
            return found
    return ""   # Pillow's own


def _font_named(name: str) -> str | None:
    wanted = re.sub(r"[^a-z0-9]", "", name.lower())
    files = []
    for folder in FONT_DIRS:
        root = Path(folder).expanduser()
        if root.is_dir():
            files += [p for p in root.rglob("*") if p.suffix.lower() in (".ttf", ".otf", ".ttc")]
    exact = [p for p in files if re.sub(r"[^a-z0-9]", "", p.stem.lower()) == wanted]
    if exact:
        return str(sorted(exact)[0])
    if shutil.which("fc-match"):
        try:
            matched = subprocess.run(["fc-match", "-f", "%{file}", name], capture_output=True, text=True,
                                     timeout=10).stdout.strip()
            if matched and Path(matched).is_file() and wanted[:6] in re.sub(r"[^a-z0-9]", "", matched.lower()):
                return matched
        except subprocess.TimeoutExpired:
            pass
    return None


def _rgba(value: str, name: str = "colour") -> tuple[int, int, int, int]:
    found = re.fullmatch(r"#?([0-9a-fA-F]{6})([0-9a-fA-F]{2})?", value.strip())
    if not found:
        raise CaptionError(f"{name} is a colour as #RRGGBB, not {value!r}")
    rgb = tuple(int(found.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    return (*rgb, int(found.group(2), 16) if found.group(2) else 255)  # type: ignore[return-value]


def _luminance(value: str) -> float:
    def linear(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b, _ = _rgba(value)
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def contrast(one: str, other: str) -> float:
    """How far apart two colours are to the eye: 1 (the same) to 21 (black and white)."""
    a, b = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def readable(wanted: str, on: str) -> str:
    """`wanted`, unless it would hardly show on `on`: then white or dark, whichever shows more."""
    if contrast(wanted, on) >= 2.5:
        return wanted
    return INK if contrast(INK, on) > contrast(WHITE, on) else WHITE


def _face(path: str, size: int) -> Any:
    from PIL import ImageFont

    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)


def _fitted(pen: Any, words: Sequence[str], path: str, size: int, room: float) -> tuple[Any, list[float], float, float]:
    """The face, at `size` or smaller, that puts `words` on one row no wider than `room`; each word's width, a
    space's, and the row's."""
    while True:
        face = _face(path, size)
        widths = [pen.textlength(w, font=face) for w in words]
        space = pen.textlength(" ", font=face)
        total = sum(widths) + space * (len(words) - 1)
        if total <= room or size <= 8:
            return face, widths, space, total
        size = max(8, min(size - 1, int(size * min(0.92, room / total))))


def shading(width: int, height: int, strength: float = SHADE) -> Any:
    """A picture's bottom half made darker, from clear at the middle to `strength` black a fifth further down."""
    from PIL import Image

    top, ramp = height * 0.50, height * 0.22
    alpha = Image.new("L", (1, height))
    alpha.putdata([round(255 * strength * min(1.0, max(0.0, (y - top) / ramp))) for y in range(height)])
    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    picture.putalpha(alpha.resize((width, height)))
    return picture


def _said_index(caption: Caption) -> int | None:
    if caption.said is None:
        return None
    return sum(len(line) for line in caption.lines[:caption.said[0]]) + caption.said[1]


def _draw_card(caption: Caption, width: int, height: int, looks: Look) -> Any:
    """Words on a solid box, a block of the accent colour set off down-left behind it, the said word in the accent."""
    from PIL import Image, ImageDraw

    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    words = [w for line in caption.lines for w in line]
    said = _said_index(caption)
    face, widths, space, total = _fitted(pen, words, looks.font, looks.size, width * 0.80)
    size = face.size if hasattr(face, "size") else looks.size
    # The box is as tall as capitals, and as a descender when there are small letters, so it doesn't jump.
    top = pen.textbbox((0, 0), "H", font=face, anchor="ls")[1]
    bottom = pen.textbbox((0, 0), "g", font=face, anchor="ls")[3] if any(c.islower() for c in "".join(words)) else 0
    middle = (looks.at if looks.at is not None else PLACES[looks.position]) * height
    pad_x, pad_y = size * 0.41, size * 0.40
    base = middle - (bottom + top) / 2
    x0, x1 = width / 2 - total / 2 - pad_x, width / 2 + total / 2 + pad_x
    y0, y1 = base + top - pad_y, base + bottom + pad_y
    off = max(2, round(min(width, height) * 20 / 1080))
    pen.rectangle((x0 - off, y0 + off, x1 - off, y1 + off), fill=_rgba(looks.highlight))
    pen.rectangle((x0, y0, x1, y1), fill=_rgba(looks.box, "box"))
    x = width / 2 - total / 2
    for k, (word, wide) in enumerate(zip(words, widths)):
        pen.text((x, base), word, font=face, anchor="ls", fill=_rgba(looks.highlight if k == said else looks.colour))
        x += wide + space
    return picture


def _draw_chip(caption: Caption, width: int, height: int, looks: Look) -> Any:
    """White words with a soft shadow, the said word on a rounded chip of the accent colour."""
    from PIL import Image, ImageDraw, ImageFilter

    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen, dark = ImageDraw.Draw(picture), ImageDraw.Draw(shadow)
    words = [w for line in caption.lines for w in line]
    said = _said_index(caption)
    face, widths, space, total = _fitted(pen, words, looks.font, looks.size, width * 0.86)
    size = face.size if hasattr(face, "size") else looks.size
    middle = (looks.at if looks.at is not None else PLACES[looks.position]) * height
    step = size / 100
    x = width / 2 - total / 2
    for k, (word, wide) in enumerate(zip(words, widths)):
        if k == said:
            pen.rounded_rectangle((x - 16 * step, middle - 62 * step, x + wide + 16 * step, middle + 58 * step),
                                  radius=max(1, round(14 * step)), fill=_rgba(looks.highlight))
        else:
            dark.text((x + 3 * step, middle + 5 * step), word, font=face, anchor="lm", fill=(0, 0, 0, 170))
        x += wide + space
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(1.0, 7 * step)))
    on_chip = readable(looks.colour, looks.highlight)
    x = width / 2 - total / 2
    for k, (word, wide) in enumerate(zip(words, widths)):
        pen.text((x, middle), word, font=face, anchor="lm", fill=_rgba(on_chip if k == said else looks.colour))
        x += wide + space
    return Image.alpha_composite(shadow, picture)


def name_card(width: int, height: int, title: str, subtitle: str | None = None, *, accent: str = YELLOW,
              colour: str | None = None, box: str = WHITE, font: str | None = None, at: float | str = "upper",
              upper: bool = True) -> Any:
    """Who is speaking: `title` big and `subtitle` smaller, on a slanted bar of `accent`, a copy of the bar in
    `box` set off down-left behind it. The words are white, or dark on a light accent, unless `colour` says."""
    from PIL import Image, ImageDraw

    title, subtitle = (title.upper(), subtitle.upper() if subtitle else subtitle) if upper else (title, subtitle)
    ink = colour or readable(WHITE, accent)
    for name, value in (("accent", accent), ("colour", ink), ("box", box)):
        _rgba(value, name)
    path = find_font(font)
    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    step = min(width, height) / 1080
    big, small = round(64 * step), round(34 * step)
    pad = 60 * step
    while True:
        face, under = _face(path, max(big, 8)), _face(path, max(small, 8))
        wide = max(pen.textlength(title, font=face), pen.textlength(subtitle, font=under) if subtitle else 0)
        if wide + 2 * pad <= width * 0.86 or big <= 8:
            break
        big, small = int(big * 0.92), int(small * 0.92)
    tall = (180 if subtitle else 120) * step
    across = max(wide + 2 * pad, width * 0.5)
    middle = place(at) * height
    x0, x1 = (width - across) / 2, (width + across) / 2
    y0 = min(max(middle - tall / 2, 0), height - tall)
    y1 = y0 + tall
    slant, off = 14 * step, 16 * step

    def bar(left: float, top: float, right: float, bottom: float, fill: str) -> None:
        pen.polygon([(left + slant, top), (right + slant, top), (right - slant, bottom), (left - slant, bottom)],
                    fill=_rgba(fill))

    bar(x0 - off, y0 + off, x1 - off, y1 + off, box)
    bar(x0, y0, x1, y1, accent)
    if subtitle:
        pen.text((width / 2, y0 + 70 * step), title, font=face, anchor="mm", fill=_rgba(ink))
        pen.text((width / 2, y0 + 135 * step), subtitle, font=under, anchor="mm", fill=_rgba(ink))
    else:
        pen.text((width / 2, (y0 + y1) / 2), title, font=face, anchor="mm", fill=_rgba(ink))
    return picture


#: Where an overlay goes, by name: the share of the room left over, across and down (0 the left or top edge, 1 the
#: right or bottom).
CORNERS = {"top-left": (0, 0), "top": (0.5, 0), "top-right": (1, 0), "left": (0, 0.5), "middle": (0.5, 0.5),
           "right": (1, 0.5), "bottom-left": (0, 1), "bottom": (0.5, 1), "bottom-right": (1, 1)}
#: How far an overlay in a corner or at a side sits from the edge, as a share of the picture's shorter side.
MARGIN = 0.04


def still(width: int, height: int, file: str | Path, *, at: str | dict[str, float] | Sequence[float] = "top-right",
          size: float = 0.15, opacity: float = 1.0) -> Any:
    """A picture (a logo, a mark; a PNG keeps its clear parts clear) on a clear picture the size of the video:
    `size` of its width wide, at a corner or side (`top-right`, `bottom`, `middle`, …) a margin in from the edge,
    or with its middle at `at` (x, y; shares of the width and height), kept inside the picture; `opacity` 0 to 1."""
    from PIL import Image, UnidentifiedImageError

    if not 0 < size <= 1:
        raise CaptionError(f"an overlay's size is a share of the picture's width, above 0 and up to 1, not {size}")
    if not 0 <= opacity <= 1:
        raise CaptionError(f"an overlay's opacity is 0 to 1, not {opacity}")
    try:
        with Image.open(file) as opened:
            picture = opened.convert("RGBA")
    except (OSError, UnidentifiedImageError) as error:
        raise CaptionError(f"{file}: not a picture that can be read ({getattr(error, 'strerror', None) or error})") from None
    wide = max(1, round(width * size))
    tall = max(1, round(picture.height * wide / picture.width))
    if tall > height:
        wide, tall = max(1, round(wide * height / tall)), height
    picture = picture.resize((wide, tall), Image.Resampling.LANCZOS)
    if opacity < 1:
        picture.putalpha(picture.getchannel("A").point(lambda a: round(a * opacity)))
    margin = round(min(width, height) * MARGIN)
    if isinstance(at, str):
        if at not in CORNERS:
            raise CaptionError(f"an overlay goes at {', '.join(CORNERS)}, or x/y; not {at!r}")
        across, down = CORNERS[at]
        x = margin + across * (width - wide - 2 * margin)
        y = margin + down * (height - tall - 2 * margin)
    else:
        mx, my = (at["x"], at["y"]) if isinstance(at, dict) else at
        x, y = mx * width - wide / 2, my * height - tall / 2
    x, y = min(max(x, 0), width - wide), min(max(y, 0), height - tall)
    out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    out.alpha_composite(picture, (round(x), round(y)))
    return out


def draw(caption: Caption, width: int, height: int, looks: Look) -> Any:
    """One caption, drawn on a clear picture the size of the video."""
    from PIL import Image, ImageDraw, ImageFont

    if looks.style == "card":
        return _draw_card(caption, width, height, looks)
    if looks.style == "chip":
        return _draw_chip(caption, width, height, looks)

    def font(size: int) -> Any:
        return ImageFont.truetype(looks.font, size) if looks.font else ImageFont.load_default(size)

    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    room = width * 0.9
    # The words in order, which one is being said, and rows that fit the picture: wrapped where a row would be
    # too wide, and smaller only when one word on its own still is.
    words = [w for line in caption.lines for w in line]
    said = None
    if caption.said is not None:
        said = sum(len(line) for line in caption.lines[:caption.said[0]]) + caption.said[1]
    def layout(size: int) -> tuple[list, Any, Any]:
        plain, big = font(size), font(round(size * looks.grow))
        space = pen.textlength(" ", font=plain)
        rows, row, x = [], [], 0.0
        for k, word in enumerate(words):
            face = big if k == said else plain
            wide = pen.textlength(word, font=face)
            if row and x + wide > room:
                rows.append((row, x - space))
                row, x = [], 0.0
            row.append((word, x, wide, face, k == said))
            x += wide + space
        if row:
            rows.append((row, x - space))
        return rows, plain, big

    # Smaller until every word fits across, and the whole caption in two rows (or its own lines, if more).
    most = max(2, len(caption.lines))
    size = looks.size
    while True:
        rows, plain, big = layout(size)
        widest = max((wide for placed, _ in rows for _, _, wide, _, _ in placed), default=0)
        if (widest <= room and len(rows) <= most) or size <= 8:
            break
        size = max(8, int(size * (room / widest if widest > room else 0.9)))
    looks = Look(**{**looks.__dict__, "size": size})
    tall = round(looks.size * 1.25)
    block = tall * len(rows)
    middle = (looks.at if looks.at is not None else PLACES[looks.position]) * height
    top = min(max(middle - block / 2, tall * 0.2), height - block - tall * 0.2)
    for n, (placed, wide) in enumerate(rows):
        left = (width - wide) / 2
        # Every word on one baseline, the said one standing a little taller on it.
        base = top + n * tall + tall * 0.78
        for word, x, _, face, said in placed:
            pen.text((left + x, base), word, font=face, anchor="ls",
                     fill=_rgba(looks.highlight if said else looks.colour),
                     stroke_width=looks.outline_width, stroke_fill=_rgba(looks.outline, "outline"))
    return picture


# Burning them in


def burn(video: str | Path, words: Sequence[dict[str, Any]], target: str | Path, *, style: str = "pop",
         start: float = 0.0, end: float | None = None, font: str | None = None, size: int | None = None,
         colour: str | None = None, highlight: str = YELLOW, outline: str = OUTLINE, position: str | None = None,
         max_words: int = 3, max_chars: int | None = None, uppercase: bool | None = None,
         box: str = WHITE, at: float | str | None = None, shade: float | bool | None = None,
         ass: str | Path | None = None) -> dict[str, Any]:
    """Write `target`, the video from `start` to `end` with `words` drawn on it as they are said."""
    source, out = Path(video).expanduser(), Path(target).expanduser()
    if not source.is_file():
        raise CaptionError(f"{source}: no such video")
    if out.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        raise CaptionError(f"{out.name}: captions are written as an .mp4, .mov or .m4v")
    if out.resolve() == source.resolve():
        raise CaptionError(f"{out} is the video given: write the captioned one somewhere else")
    if ass is not None and Path(ass).expanduser().resolve() in (source.resolve(), out.resolve()):
        raise CaptionError(f"{ass} is a video here: write the .ass file somewhere else")
    shown = ffmpeg.probe(source)
    if shown is None or shown.medium != "video" or not shown.width:
        raise CaptionError(f"{source} holds no picture")
    width, height = _shown_size(source, int(shown.width), int(shown.height or 0))
    first = max(0.0, start)
    last = float(shown.duration_s or 0) if end is None else min(float(shown.duration_s or end), end)
    if last <= first:
        raise CaptionError(f"nothing to caption: {first:.2f} to {last:.2f} s is empty")
    looks = look(width, height, style=style, font=font, size=size, colour=colour, highlight=highlight,
                 outline=outline, position=position, box=box, at=at, shade=shade)
    chars = max_chars or (GROUPS[style][1] if style in ("card", "chip") else 24 if height > width else 38)
    made = captions(words, style=style, start=first, end=last, max_words=max_words, max_chars=chars,
                    uppercase=style == "card" if uppercase is None else uppercase)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="captions-") as work:
        folder = Path(work)
        from PIL import Image

        clear = folder / "clear.png"
        under = shading(width, height, looks.shade) if looks.shade else None
        (under or Image.new("RGBA", (width, height), (0, 0, 0, 0))).save(clear)
        listed, reached = [], 0.0
        for n, caption in enumerate(made):
            if caption.start > reached + 0.001:
                listed.append((clear, caption.start - reached))
            picture = folder / f"c{n:05d}.png"
            drawn = draw(caption, width, height, looks)
            (Image.alpha_composite(under, drawn) if under is not None else drawn).save(picture)
            listed.append((picture, caption.end - caption.start))
            reached = caption.end
        if last - first > reached + 0.001:
            listed.append((clear, last - first - reached))
        (folder / "list.txt").write_text(
            "ffconcat version 1.0\n" + "".join(f"file '{p.name}'\nduration {d:.3f}\n" for p, d in listed)
            + f"file '{listed[-1][0].name}'\n", encoding="utf-8")
        try:
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                       "-ss", f"{first:.3f}", "-t", f"{last - first:.3f}", "-i", source,
                       "-f", "concat", "-safe", "0", "-i", folder / "list.txt",
                       "-filter_complex", "[1:v]format=rgba[c];[0:v][c]overlay=0:0:format=auto:eof_action=pass[v]",
                       "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                       "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                       "-t", f"{last - first:.3f}", out)
        except ffmpeg.FfmpegError as error:
            raise CaptionError(f"ffmpeg could not lay the captions on {source.name}: {error}") from None
    written_ass = write_ass(made, ass, width=width, height=height, looks=looks) if ass else None
    return {"video": str(source), "output": str(out), "style": style, "start": round(first, 3), "end": round(last, 3),
            "words": sum(1 for w in words if w["end"] > first and w["start"] < last), "captions": len(made),
            "size": [width, height], "font": looks.font or "Pillow's own", "font_size": looks.size,
            "ass": str(written_ass) if written_ass else None}


def _shown_size(source: Path, width: int, height: int) -> tuple[int, int]:
    """The picture's size as it is shown: turned a quarter, as a phone's video often is, it is the other way round."""
    try:
        said = ffmpeg.run(ffmpeg.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream_side_data=rotation:stream_tags=rotate", "-of", "json", source).stdout
        stream = (json.loads(said).get("streams") or [{}])[0]
    except (ffmpeg.FfmpegError, ValueError):
        return width, height
    turns = [float(d["rotation"]) for d in stream.get("side_data_list") or [] if "rotation" in d]
    if not turns and "rotate" in (stream.get("tags") or {}):
        turns = [float(stream["tags"]["rotate"])]
    return (height, width) if turns and round(abs(turns[0])) % 180 == 90 else (width, height)


def write_ass(made: Iterable[Caption], target: str | Path, *, width: int, height: int, looks: Look) -> Path:
    """The captions as an Advanced SubStation Alpha file, for an editing program."""
    def colour(value: str) -> str:
        r, g, b, a = _rgba(value)
        return f"&H{255 - a:02X}{b:02X}{g:02X}{r:02X}"

    def clock(t: float) -> str:
        cs = round(t * 100)
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"

    align = {"lower": 2, "middle": 5, "upper": 8}[looks.position]
    name = Path(looks.font).stem if looks.font else "Arial"
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
             "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
             "MarginL, MarginR, MarginV, Encoding",
             f"Style: Default,{name},{looks.size},{colour(looks.colour)},{colour(looks.highlight)},"
             f"{colour(looks.outline)},&H80000000,-1,0,0,0,100,100,0,0,1,{looks.outline_width},0,{align},40,40,"
             f"{round(height * 0.12)},1", "", "[Events]",
             "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for caption in made:
        rows = []
        for r, words in enumerate(caption.lines):
            rows.append(" ".join(
                "{\\c" + colour(looks.highlight) + "}" + w + "{\\c" + colour(looks.colour) + "}"
                if caption.said == (r, k) else w for k, w in enumerate(words)))
        said = "\\N".join(rows)
        lines.append(f"Dialogue: 0,{clock(caption.start)},{clock(caption.end)},Default,,0,0,0,,{said}")
    out = Path(target).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
