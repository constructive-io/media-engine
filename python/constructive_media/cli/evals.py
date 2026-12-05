"""`media eval`: run a slot's evals on made-up material and write the scores down."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .. import spaces


def register(commands: Any) -> None:
    command = commands.add_parser(
        "eval", help="check how well an adapter does its slot's work, on lines whose words are known",
        description="Run every eval of a slot, the engine's and any a plugin adds, on made-up lines said in a "
                    "voice, once each with no second try. Each eval says how many lines passed against its bar. "
                    "The run is added to a record with the adapter's and the model's names, so two adapters "
                    "can be compared on the same lines. Exits 1 when the slot is below a bar.",
    )
    command.add_argument("slot", help="the slot to check: speech, transcription or reading, or one a plugin brings an "
                                      "eval for")
    command.add_argument("--voice", metavar="PERSONA", help="whose voice says the lines (speech and transcription)")
    command.add_argument("--pages", metavar="FOLDER", help="with reading: pictures of pages, each with a .txt of its "
                                                          "words beside it (default: made-up pages)")
    command.add_argument("--emotion", help="the voice's emotion (default: neutral)")
    command.add_argument("--adapter", metavar="NAME", help="which of the slot's adapters to check (default: the configured "
                                                          "one); for reading, a reader as onnx or http:MODEL@URL")
    command.add_argument("--lines", metavar="FILE", help="a text file of lines to say, one a line, instead of the engine's")
    command.add_argument("--seed", type=int, help="the seed the first line is said with")
    command.add_argument("--out", metavar="FOLDER", help="where the takes are left (default: evals/<slot>-<adapter> in the engine's home)")
    command.add_argument("--record", metavar="FILE", help="the record runs are added to (default: evals.jsonl in the engine's home)")
    command.add_argument("--json", action="store_true", help="print the whole run as JSON")
    command.set_defaults(run=run_eval)


def run_eval(arguments: argparse.Namespace) -> int:
    from .. import evals
    from ..speakers.names import slug

    if arguments.slot == "reading":
        return _run_reading(arguments)
    if not arguments.voice:
        print(f"media: eval {arguments.slot} says made-up lines in a voice: name it with --voice", file=sys.stderr)
        return 2
    lines = None
    if arguments.lines:
        if not os.path.isfile(arguments.lines):
            print(f"media: {arguments.lines}: no such file", file=sys.stderr)
            return 2
        with open(arguments.lines, encoding="utf-8") as file:
            lines = [line.strip() for line in file if line.strip() and not line.lstrip().startswith("#")]
    if arguments.out:
        folder = arguments.out
    else:  # beside the record, not in whatever folder the command was run from
        from ..settings import Settings

        folder = spaces.out(Settings.from_env().home / "evals" / f"{arguments.slot}-{arguments.adapter or 'default'}")
    try:
        told = evals.run(arguments.slot, persona=slug(arguments.voice), emotion=arguments.emotion,
                         adapter=arguments.adapter, lines=lines, seed=arguments.seed, folder=folder,
                         record=arguments.record, tell=None if arguments.json else print)
    except evals.EvalError as error:
        print(f"media: {error}", file=sys.stderr)
        return 2
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
    else:
        for one in told["lines"]:
            if not one["ok"]:
                print(f"  [{one['line']:02d}] {one['reason']}: heard `{one['heard']}`")
        print(f"the takes are in {told['folder']}; the run is written to {told['record']}")
    return 0 if told["passed"] else 1


def _run_reading(arguments: argparse.Namespace) -> int:
    from .. import evals
    from ..settings import Settings

    folder = arguments.out or spaces.out(Settings.from_env().home / "evals" / f"reading-{arguments.adapter or 'default'}".replace(
        "/", "-").replace(":", "-"))
    try:
        told = evals.run_pages("reading", folder=folder, pages=arguments.pages, adapter=arguments.adapter,
                               record=arguments.record, tell=None if arguments.json else print)
    except evals.EvalError as error:
        print(f"media: {error}", file=sys.stderr)
        return 2
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False, default=str))
    else:
        for one in told["lines"]:
            if not one["ok"]:
                print(f"  [page {one['page']:02d}] {one['reason']}: read `{' '.join(one['read'].split())[:160]}`")
        print(f"{told['word_error']:.1%} of the words read wrong on average; the run is written to {told['record']}")
    return 0 if told["passed"] else 1
