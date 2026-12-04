"""A show's look, kept in a file: the captions, the name cards and the overlays every short of it shares.

    # looks/show.look
    [captions card accent:#e4572e font:fonts/Example-Black.ttf]
    [names for:3 at:0.07]
    [overlay logo.png at:top-right size:0.12 opacity:0.9]

A short uses it with one mark, `[look ../looks/show.look]`, and its marks are read as if written there, so a mark
written after it wins. A look is text in the `.conv` format holding only `[captions]`, `[names]` and `[overlay]`
marks (`LOOK_MARKS`), one to a line, with `#` comments.

A file named in a mark (a `font:` that is a file, an overlay's picture) is found from the folder of the file the
mark is written in: the look's for a look, the script's for a script. What is wrong says the file and the line.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

#: A `font:` with one of these endings, or a slash, names a file rather than a font on this machine.
FONT_FILES = (".ttf", ".otf", ".ttc", ".otc")


class LookError(ValueError):
    """A look, or a file named in a script's marks, could not be read."""


def expand(items: list[dict[str, Any]], script: Path, *, captions_font: bool = True
           ) -> tuple[list[dict[str, Any]], list[str]]:
    """A script's items with each `[look]` replaced by the look's marks, and every file named in a `font:` or an
    overlay found from the folder of the file it is written in. Also the looks read, in order. Without
    `captions_font` (another font is given for the captions), a `[captions]` font is left as written."""
    from ..conv.edit import LOOK_MARKS

    out: list[dict[str, Any]] = []
    read: list[str] = []
    for item in items:
        if item["type"] == "mark" and item["kind"] == "look":
            look = _beside(script, item["data"]["file"])
            if not look.is_file():
                raise LookError(f"{script.name}, line {item['line']}: [look {item['data']['file']}]: no such file "
                                f"(looked for {look})")
            for mark in _marks(look, LOOK_MARKS, captions_font):
                out.append(mark)
            read.append(str(look))
            continue
        if item["type"] == "mark":
            out.append({**item, "data": resolved(item["kind"], item["data"], script, item["line"], script=True,
                                                 captions_font=captions_font)})
            continue
        if item["type"] == "line" and any(s["type"] == "mark" for s in item.get("segments", ())):
            segments = [{**s, "data": resolved(s["kind"], s["data"], script, item["line"], script=True)}
                        if s["type"] == "mark"
                        else s for s in item["segments"]]
            out.append({**item, "segments": segments})
            continue
        out.append(item)
    return out, read


def _marks(look: Path, allowed: tuple[str, ...], captions_font: bool = True) -> list[dict[str, Any]]:
    """A look file's marks, its paths found from its folder."""
    from ..conv import ConvError, parse

    try:
        scene = parse(look.read_text(encoding="utf-8"), source=str(look))
    except ConvError as error:
        raise LookError(str(error)) from None
    except (OSError, UnicodeDecodeError) as error:
        raise LookError(f"{look}: {getattr(error, 'strerror', None) or error}") from None
    marks = []
    for item in scene["items"]:
        if item["type"] != "mark":
            raise LookError(f"{look.name}, line {item['line']}: a look holds marks only "
                            f"({', '.join(f'[{k}]' for k in allowed)}); lines go in the script")
        if item["kind"] not in allowed:
            raise LookError(f"{look.name}, line {item['line']}: [{item['kind']}] doesn't go in a look, which holds "
                            f"{', '.join(f'[{k}]' for k in allowed)}; put it in the script")
        marks.append({**item, "data": resolved(item["kind"], item["data"], look, item["line"],
                                               captions_font=captions_font)})
    return marks


def _beside(written_in: Path, named: str) -> Path:
    """A file named in `written_in`, found from its folder (a `~` is the home folder)."""
    path = Path(named).expanduser()
    return path if path.is_absolute() else (written_in.parent / path).resolve()


def resolved(kind: str, data: dict[str, Any], written_in: Path, line: int, *, script: bool = False,
             captions_font: bool = True) -> dict[str, Any]:
    """A mark's data with the files it names found from the folder of the file it is written in. A script's font
    file not found there is looked for from the working folder, as it was before."""
    data = dict(data)
    fonts = ("captions", "name", "names") if captions_font else ("name", "names")
    if kind in fonts and isinstance(data.get("font"), str) and _is_file_name(data["font"]):
        font = _beside(written_in, data["font"])
        if not font.is_file():
            # A script written before fonts were read from its folder may name one from the working folder.
            here = Path(data["font"]).expanduser()
            if script and here.is_file():
                font = here.resolve()
            else:
                raise LookError(f"{written_in.name}, line {line}: font:{data['font']}: no such font file "
                                f"(looked for {font})")
        data["font"] = str(font)
    if kind == "grade" and "lut" in data:
        lut = _beside(written_in, data["lut"])
        if not lut.is_file():
            raise LookError(f"{written_in.name}, line {line}: [grade lut:{data['lut']}]: no such LUT file "
                            f"(looked for {lut})")
        data["lut"] = str(lut)
    if kind == "overlay" and "file" in data:
        picture = _beside(written_in, data["file"])
        if not picture.is_file():
            raise LookError(f"{written_in.name}, line {line}: [overlay {data['file']}]: no such picture "
                            f"(looked for {picture})")
        data["file"] = str(picture)
        data["where"] = f"{written_in.name}, line {line}"
    return data


def _is_file_name(font: str) -> bool:
    return "/" in font or "\\" in font or font.startswith("~") or font.lower().endswith(FONT_FILES)
