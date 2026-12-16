"""`media read`: the words on a page, a picture or a whole PDF, read by several readers and checked."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "read", help="read a picture or a PDF into Markdown, with several readers, and check what they read",
        description="Read the words on a picture or every page of a PDF. A page of a PDF with text of its own is "
                    "taken as it is. Every other page is read by each reader (the main reader, a second and any "
                    "witnesses: --reader, else CONSTRUCTIVE_MEDIA_READERS, else a model on the server the reading "
                    "slot names and the built-in reader), and each reading is kept, so reading again reads only "
                    "what is new. The readings are compared word by word, counted, looked at for loops and their "
                    "totals added up. With OUT, the text goes to OUT and the checks to OUT's .checks folder: a "
                    "report with a crop of the page for each disagreement to look at.",
    )
    command.add_argument("source", type=Path, metavar="SOURCE", help="a picture (PNG, JPEG, TIFF, ...) or a PDF")
    command.add_argument("out", type=Path, nargs="?", metavar="OUT",
                         help="where to write the text, as Markdown (default: print it)")
    command.add_argument("--reader", action="append", metavar="SPEC",
                         help="a reader, as onnx, onnx:MODEL, http:MODEL or http:MODEL@URL; given more than once, "
                              "the first is the main reader, the second checks it and the rest are witnesses")
    command.add_argument("--pages", metavar="LIST", help="only these pages, such as 1-3,7")
    command.add_argument("--dpi", type=int, default=200, help="how finely a page of a PDF is drawn to be read "
                                                              "(default %(default)s)")
    command.add_argument("--no-own-text", dest="own_text", action="store_false",
                         help="read every page of a PDF, even one with text of its own")
    command.add_argument("--redo", action="store_true", help="read every page again, whatever was kept")
    command.add_argument("--settle", action="store_true",
                         help="then serve a page on this machine to settle each disagreement to look at, one at a "
                              "time: pick a reader's words or type the page's own; each choice is kept with who "
                              "made it and put into OUT, and can be changed or taken back")
    command.add_argument("--port", type=int, default=8792, help="the settling page's port (default %(default)s)")
    shown = command.add_mutually_exclusive_group()
    shown.add_argument("--lines", action="store_true",
                       help="print each reader's lines with where each is (left, top, width, height, as shares "
                            "of the page) and how sure it is, and check nothing")
    shown.add_argument("--json", action="store_true", help="print each reading as JSON, and check nothing")
    command.set_defaults(run=run_read)


def run_read(arguments: argparse.Namespace) -> int:
    if arguments.lines or arguments.json:
        return _print_readings(arguments)
    from ..reading import ReadingError, document

    if arguments.settle and arguments.out is None:
        raise ReadingError("--settle settles what is written to OUT: name OUT")
    told = document.read(arguments.source, arguments.out, readers=arguments.reader, chosen=arguments.pages,
                         dpi=arguments.dpi, own_text=arguments.own_text, redo=arguments.redo,
                         progress=lambda line: print(line, file=sys.stderr))
    if arguments.out is None:
        print(document.markdown(told["done"]), end="")
    say = print if arguments.out is not None else (lambda line: print(line, file=sys.stderr))
    for note in told["notes"]:
        say(f"note: {note}")
    readers = ", ".join(told["readers"]) or "no reader"
    say(f"{told['pages']} pages: {told['own_text']} from the PDF's own text, {told['read']} read by {readers}")
    if told["read"] and len(told["readers"]) < 2:
        say("  each page was read by one reader only, so nothing was compared: add a second with --reader")
    say(f"  {told['differences']} disagreements, {told['to_look_at']} to look at; {told['loops']} loops; "
        f"{told['apart']} readings far from the others' count; {told['sums_wrong']} of {told['sums']} totals "
        f"do not add up; {told['unsure']} lines read unsurely")
    if told["flagged"]:
        say(f"  pages to look at: {', '.join(map(str, told['flagged']))}")
    if told["unread"]:
        say(f"  warning: no reader read pages {', '.join(map(str, told['unread']))}")
    if "report" in told:
        say(f"{told['output']}; checks in {told['report']}")
    if arguments.settle:
        from ..reading import settle
        from ..reading.store import store
        from ..settings import Settings

        settings = Settings.from_env()
        kept = store(settings.work_dir / "reading")
        by = (settings.person or "").removeprefix("person:")
        server = settle.Settler(arguments.out, kept, arguments.port, by=by)
        waiting = sum(1 for item in server.items if item["chosen"] is None)
        print(f"{waiting} to settle at {server.address}/ (Ctrl-C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.stop_listening()
    return 0


def _print_readings(arguments: argparse.Namespace) -> int:
    from ..reading import document, pages, reader
    from ..settings import Settings

    settings = Settings.from_env()
    chosen = [reader(one, settings=settings) for one in document.readers_for(arguments.reader, settings)[:1]] \
        if arguments.reader is None else [reader(one, settings=settings) for one in arguments.reader]
    status = 0
    for page in pages.pages(arguments.source, settings.work_dir / "reading" / "pages", chosen=arguments.pages,
                            dpi=arguments.dpi, own_text=arguments.own_text):
        for made in chosen:
            if page.picture is None:
                if arguments.json:
                    print(json.dumps({"page": page.number, "own_text": page.text}, ensure_ascii=False))
                else:
                    print(f"== page {page.number}: the PDF's own text\n{page.text}")
                break
            got = made.read(page.picture)
            if got.cut_off:
                status = 1
            if arguments.json:
                print(json.dumps({"page": page.number, **got.as_dict()}, ensure_ascii=False))
                continue
            print(f"== page {page.number}: {got.reader} {got.model}")
            for line in got.lines:
                where = " ".join(f"{v:.3f}" for v in line.box) if line.box else "-"
                sure = f"{line.confidence:.2f}" if line.confidence is not None else "-"
                print(f"{where}  {sure}  {line.text}")
            for note in got.notes:
                print(f"  note: {note}")
            if got.cut_off:
                print(f"  warning: {got.model} stopped where it ran out of room: it may have gone round in a loop")
    return status
