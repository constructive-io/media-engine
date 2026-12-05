"""Commands for spaces: a folder for each piece of work, kept track of by the engine (`spaces`)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "space", help="make or reuse a folder for a piece of work, and print where it is",
        description="Make a space, a folder in the work folder for one piece of work (spaces/YYYY-MM-DD_NAME), or "
                    "reuse the newest of that name, and print only its path: cd \"$(media space NAME)\". Its "
                    "space.json says what it is, who made it and what wrote into it. With "
                    "CONSTRUCTIVE_MEDIA_SPACE=NAME, render, export, pull, audition, ab and eval given no --out "
                    "write there. Spaces are cache: `media tidy` lets the least lately used go past their cap, never "
                    "one kept (--keep, or holding review verdicts or any file the engine did not write as it is) "
                    "and never one adopted.",
    )
    command.add_argument("name", nargs="?", help="the space's name, such as harbour-shorts")
    command.add_argument("--note", metavar="TEXT", help="say what the space is for")
    kept = command.add_mutually_exclusive_group()
    kept.add_argument("--keep", action="store_true", help="never let it go")
    kept.add_argument("--unkeep", action="store_true", help="let it go again when it is past its cap")
    command.add_argument("--adopt", metavar="PATH",
                         help="take a folder that is already somewhere as a space, where it is, named NAME (or by "
                              "its folder): it is listed and written into, and never moved or removed")
    command.set_defaults(run=run_space)

    command = commands.add_parser(
        "spaces", help="list the spaces, the most lately used first: what is being worked on",
        description="List every space: its name, size, when it was last used, what made it, whether it is kept "
                    "and why, and its note. The most lately used first.",
    )
    command.add_argument("--json", action="store_true", help="print them as JSON")
    command.set_defaults(run=run_spaces)


def run_space(arguments: argparse.Namespace) -> int:
    from .. import spaces

    argv = getattr(arguments, "argv", sys.argv[1:])
    if arguments.adopt:
        space = spaces.adopt(arguments.adopt, arguments.name, note=arguments.note, argv=argv)
    elif not arguments.name:
        print("media: a space has a name: media space NAME", file=sys.stderr)
        return 2
    else:
        keep = True if arguments.keep else False if arguments.unkeep else None
        space = spaces.make(arguments.name, note=arguments.note, keep=keep, argv=argv)
    print(space.where)
    return 0


def _ago(seconds: float) -> str:
    if seconds <= 0:
        return "never"
    gone = time.time() - seconds
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if gone >= size:
            return f"{int(gone // size)}{unit} ago"
    return "just now"


def run_spaces(arguments: argparse.Namespace) -> None:
    from .. import spaces
    from ..scratch import amount, size

    found = spaces.every()
    if arguments.json:
        print(json.dumps([{**space.as_dict(), "bytes": size(space.where)} for space in found], indent=2))
        return
    if not found:
        print(f"no spaces yet in {spaces.root()}: media space NAME makes one")
        return
    for space in found:
        made = space.record.get("made_by") or {}
        by = made.get("agent") or (made.get("command") or "").split(" ")[1:2]
        by = by if isinstance(by, str) else (" ".join(by) or "?")
        why = spaces.kept_why(space)
        print(f"{_ago(space.used):>9}  {amount(size(space.where)):>9}  {space.name:<28} "
              f"{'kept' if why else 'cache':<5}  {by}")
        details = [f"note: {space.record['note']}"] if space.record.get("note") else []
        if why and why != "kept":
            details.append(f"kept: {why}")
        if space.adopted:
            details.append(f"at {space.where}")
        for line in details:
            print(f"{'':>9}  {'':>9}  {line}")
