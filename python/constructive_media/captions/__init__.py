"""Captions: the words said in a video, drawn on it as they are said.

    media captions talk.mp4 talk-captioned.mp4                      # transcribes it, then draws the words
    media captions talk.mp4 short.mp4 --from 61 --to 105 --style pop --upper
    media captions talk.mp4 talk-subs.mp4 --style lines --save-words talk.words.json

The words come from the transcription slot, with when each was said, and are
kept in a words file (`save_words`, `load_words`) so a recording is heard once
and captioned as often as wanted.

Two styles:

- `pop`: a few words at a time (`max_words`, 3), big, in the middle of the
  bottom third, the word being said in the highlight colour and a little
  larger: the captions of a short vertical video;
- `lines`: one or two lines of subtitles at the bottom, a sentence at a time.

Everything about the look is a setting: the font (a font file, or a name
looked for among the fonts on this machine), its size (by default from the
picture's shorter side, so it reads the same at 9:16 and 16:9), the colour, the
highlight, the outline, where on the picture (`lower`, `middle`, `upper`) and
capitals or not.

The captions are drawn as pictures (with Pillow) and laid over the video by
ffmpeg's `overlay`, which every ffmpeg has: they look the same on every
machine, whatever fonts or libraries its ffmpeg was built with. `ass` also
writes them as an Advanced SubStation file, for an editing program.
"""

from __future__ import annotations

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

STYLES = ("pop", "lines")
POSITIONS = ("lower", "middle", "upper")
WHITE = "#FFFFFF"
#: The highlight for the word being said: a warm yellow that reads on most pictures.
YELLOW = "#FFD60A"
OUTLINE = "#000000"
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
             language: str = "en") -> list[dict[str, Any]]:
    """Every word said in `recording`, with when it starts and ends, in seconds: `{"start", "end", "text"}`."""
    from ..transcription import clean
    from ..transcription import transcriber as default_transcriber

    source = Path(recording).expanduser()
    if not source.is_file():
        raise CaptionError(f"{source}: no such recording")
    listens = transcriber if transcriber is not None else default_transcriber(settings=settings)
    words = []
    for segment in clean(listens.transcribe(source, language=language)):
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
    """What to show and when, timed from `start`: for `pop` one caption a word, for `lines` one a sentence or so."""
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
        if style == "pop":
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
            if style == "pop":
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


def look(width: int, height: int, *, style: str = "pop", font: str | None = None, size: int | None = None,
         colour: str = WHITE, highlight: str = YELLOW, outline: str = OUTLINE, position: str = "lower") -> Look:
    """How the captions are drawn on a picture this size, from what was asked and good defaults."""
    if position not in POSITIONS:
        raise CaptionError(f"a position is {', '.join(POSITIONS)}, not {position!r}")
    for name, value in (("colour", colour), ("highlight", highlight), ("outline", outline)):
        _rgba(value, name)
    short = min(width, height)
    size = size or round(short * (0.075 if style == "pop" else 0.048))
    if size < 6:
        raise CaptionError(f"size is a height in pixels, 6 or more, not {size}")
    return Look(font=find_font(font), size=size, colour=colour, highlight=highlight, outline=outline,
                outline_width=max(2, round(size * (0.09 if style == "pop" else 0.07))), position=position)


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


def draw(caption: Caption, width: int, height: int, looks: Look) -> Any:
    """One caption, drawn on a clear picture the size of the video."""
    from PIL import Image, ImageDraw, ImageFont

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
    middle = {"lower": 0.80, "middle": 0.50, "upper": 0.16}[looks.position] * height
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
         colour: str = WHITE, highlight: str = YELLOW, outline: str = OUTLINE, position: str = "lower",
         max_words: int = 3, max_chars: int | None = None, uppercase: bool = False,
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
    chars = max_chars or (24 if height > width else 38)
    made = captions(words, style=style, start=first, end=last, max_words=max_words, max_chars=chars,
                    uppercase=uppercase)
    looks = look(width, height, style=style, font=font, size=size, colour=colour, highlight=highlight,
                 outline=outline, position=position)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="captions-") as work:
        folder = Path(work)
        from PIL import Image

        clear = folder / "clear.png"
        Image.new("RGBA", (width, height), (0, 0, 0, 0)).save(clear)
        listed, at = [], 0.0
        for n, caption in enumerate(made):
            if caption.start > at + 0.001:
                listed.append((clear, caption.start - at))
            picture = folder / f"c{n:05d}.png"
            draw(caption, width, height, looks).save(picture)
            listed.append((picture, caption.end - caption.start))
            at = caption.end
        if last - first > at + 0.001:
            listed.append((clear, last - first - at))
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
