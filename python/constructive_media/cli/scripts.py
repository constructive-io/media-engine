"""Commands that read `.conv` scripts."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "conv", help="check .conv scripts, or print one as the scene it describes",
        description="Read each script and report everything wrong in it: the line, what is wrong and "
                    "how to mend it. With --json, print one script as the scene it describes.",
    )
    command.add_argument("scripts", nargs="+", metavar="script", help="a .conv script")
    command.add_argument("--banks", action="append", default=[], metavar="FOLDER",
                         help="where `@include NAME` finds NAME.sounds; give it again for more folders "
                              "(default: a `banks` folder beside the script, then one here)")
    command.add_argument("--json", action="store_true", help="print the scene as JSON")
    command.add_argument("--compact", action="store_true", help="with --json: on one line")
    command.set_defaults(run=run_conv)

    command = commands.add_parser(
        "write", help="have a text model write a script as a persona writes, or as several talking together",
        description="Write a .conv script about something, in the manner of a persona whose prose a library "
                    "holds (media library prose): the text model is told who they are and how they write, "
                    "shown passages of their own, and asked for the words. Name several personas, with commas "
                    "between, for a conversation. Nothing is trained and any text model will do. The same "
                    "request with the same --seed is shown the same passages. Read what comes back before it "
                    "is said: it is a draft. A persona with no prose is written from what is said about them, "
                    "and that is noted.")
    command.add_argument("who", help="a persona, or several with commas between: ada or ada,otto")
    command.add_argument("about", help="what to write about")
    command.add_argument("--notes", metavar="FILE", help="a file of what is known, to write it from")
    command.add_argument("--words", type=int, default=None, metavar="N", help="about how many words (default: 300)")
    command.add_argument("--passages", type=int, default=None, metavar="N",
                         help="how many passages of each persona the model is shown (default: 4)")
    command.add_argument("--seed", type=int, default=None, metavar="N", help="which passages are shown")
    command.add_argument("--title", metavar="TEXT", help="a title, written at the top of the script")
    command.add_argument("--out", metavar="FILE", help="where to write the script (default: print it)")
    command.add_argument("--json", action="store_true", help="print what was written, and from what, as JSON")
    command.set_defaults(run=run_write)


def run_write(arguments: argparse.Namespace) -> int:
    from pathlib import Path

    from .. import libraries, prose
    from ..text import TextError, writer

    kept, known = libraries.prose(), libraries.about()
    writers, bare = [], []
    for who in [one.strip() for one in arguments.who.split(",") if one.strip()]:
        said, has = known.get(who), kept.get(who)
        if said is None and has is None:
            print(f"media: no library added says who {who} is or how they write. See: media library list",
                  file=sys.stderr)
            return 1
        if has is None:
            bare.append(who)
        writers.append(prose.Writing(who, said.name if said else None, said.bio if said else None,
                                     has.card if has else None, has.read() if has else ()))
    try:
        notes = Path(arguments.notes).expanduser().read_text(encoding="utf-8") if arguments.notes else None
        written = prose.write(writer(), writers, arguments.about, words=arguments.words or prose.WORDS,
                              passages=prose.SHOWN if arguments.passages is None else arguments.passages,
                              notes=notes, seed=arguments.seed)
    except (prose.ProseError, TextError, OSError) as error:
        print(f"media: {error}", file=sys.stderr)
        return 1
    script = prose.as_conv(written, writers, title=arguments.title)
    if arguments.out:
        Path(arguments.out).expanduser().write_text(script, encoding="utf-8")
    if arguments.json:
        print(json.dumps({"script": arguments.out, "conv": script, "lines": len(written.lines),
                          "words": written.words, "left_out": written.left_out, "model": written.model,
                          "seed": written.seed, "without_prose": bare}, indent=2, ensure_ascii=False))
        return 0
    told = sys.stderr if not arguments.out else sys.stdout
    if not arguments.out:
        print(script, end="")
    print(f"{'wrote ' + arguments.out if arguments.out else 'written'}: {len(written.lines)} "
          f"line{'' if len(written.lines) == 1 else 's'}, {written.words} words, by {written.model}, "
          f"seed {written.seed}", file=told)
    for who in bare:
        print(f"  note: no library holds prose for {who}, so they were written from what is said about them",
              file=told)
    if written.left_out:
        print(f"  note: {written.left_out} line{'' if written.left_out == 1 else 's'} the model gave to nobody "
              "asked for were left out", file=told)
    if arguments.out:
        print(f"read it, then: media say {arguments.out}")
    return 0


def run_conv(arguments: argparse.Namespace) -> int:
    from .. import conv, libraries

    shared = libraries.banks()
    if arguments.json and len(arguments.scripts) > 1:
        print("media: --json prints one script", file=sys.stderr)
        return 2
    failed = 0
    for script in arguments.scripts:
        if not os.path.isfile(script):
            print(f"{script}: no such file\n", file=sys.stderr)
            failed += 1
            continue
        try:
            scene = conv.load(script, banks=[*conv.bank_folders(script, arguments.banks), *shared])
        except conv.ConvError as error:
            print(conv.report(error.problems, script) + "\n", file=sys.stderr)
            failed += 1
            continue
        if arguments.json:
            print(json.dumps(scene, ensure_ascii=False, indent=None if arguments.compact else 2,
                             separators=(",", ":") if arguments.compact else None))
        else:
            print(f"ok  {script}")
    if len(arguments.scripts) > 1:
        print(f"{len(arguments.scripts) - failed} ok, {failed} with problems")
    return 1 if failed else 0
