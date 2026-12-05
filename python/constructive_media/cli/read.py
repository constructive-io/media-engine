"""`media read`: the words on a picture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "read", help="read the words on a picture: a page, a slide, a frame",
        description="Read the words on each picture with a reader from the `reading` slot, and print them. The "
                    "built-in reader (onnx) runs PP-OCRv6 on this machine and says where each line is and how "
                    "sure it is; `http` asks a vision or OCR model on a server you name "
                    "(CONSTRUCTIVE_MEDIA_URL_READING and CONSTRUCTIVE_MEDIA_MODEL_READING).",
    )
    command.add_argument("pictures", nargs="+", type=Path, metavar="PICTURE", help="a picture file: PNG, JPEG, ...")
    command.add_argument("--reader", metavar="SPEC",
                         help="which reader: onnx, onnx:MODEL, http:MODEL or http:MODEL@URL (default: the "
                              "reading slot's setting, else onnx)")
    shown = command.add_mutually_exclusive_group()
    shown.add_argument("--lines", action="store_true",
                       help="print each line with where it is (left, top, width, height, as shares of the "
                            "picture) and how sure the reader is")
    shown.add_argument("--json", action="store_true", help="print each reading as JSON")
    command.set_defaults(run=run_read)


def run_read(arguments: argparse.Namespace) -> int:
    from ..reading import ReadingError, reader

    chosen = reader(arguments.reader)
    status = 0
    for picture in arguments.pictures:
        if not picture.is_file():
            raise ReadingError(f"{picture}: no such picture")
        got = chosen.read(picture)
        if got.cut_off:
            status = 1
        if arguments.json:
            print(json.dumps({"picture": str(picture), **got.as_dict()}, ensure_ascii=False))
            continue
        if len(arguments.pictures) > 1:
            print(f"== {picture}")
        if arguments.lines:
            for line in got.lines:
                where = " ".join(f"{v:.3f}" for v in line.box) if line.box else "-"
                sure = f"{line.confidence:.2f}" if line.confidence is not None else "-"
                print(f"{where}  {sure}  {line.text}")
        else:
            print(got.text)
        for note in got.notes:
            print(f"  note: {note}")
        if got.cut_off:
            print(f"  warning: {got.model} stopped where it ran out of room: it may have gone round in a loop")
    return status
