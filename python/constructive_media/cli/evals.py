"""`media eval`: run a slot's evals on material whose answer is known and write the scores down."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .. import spaces


def register(commands: Any) -> None:
    command = commands.add_parser(
        "eval", help="check how well an adapter does its slot's work, on lines, pages or pictures whose answer is known",
        description="Run every eval of a slot, the engine's and any a plugin adds, on made-up lines said in a "
                    "voice, once each with no second try. Each eval says how many lines passed against its bar. "
                    "The run is added to a record with the adapter's and the model's names, so two adapters "
                    "can be compared on the same lines. A reader is checked on pages whose words are known, and a "
                    "detector on pictures whose things are known (--pictures). Exits 1 when the slot is below a bar.",
    )
    command.add_argument("slot", help="the slot to check: speech, transcription, reading or detection, or one a "
                                      "plugin brings an eval for")
    command.add_argument("--voice", metavar="PERSONA", help="whose voice says the lines (speech and transcription)")
    command.add_argument("--pages", metavar="FOLDER", help="with reading: pictures of pages, each with a .txt of its "
                                                          "words beside it (default: made-up pages)")
    command.add_argument("--pictures", metavar="FOLDER",
                         help="with detection: pictures, each with a .txt beside it of what is in it, one thing a "
                              "line as `name cx cy w h`, the box as shares of the picture")
    command.add_argument("--find", metavar="NAMES",
                         help="with detection: things to look for by name, with commas between, for a detector "
                              "that takes names (default: every name marked in the pictures)")
    command.add_argument("--confidence", type=float, metavar="SHARE",
                         help="with detection: how sure the detector must be of a box for it to count (default 0.35)")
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
    if arguments.slot == "detection":
        return _run_detection(arguments)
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


def _run_detection(arguments: argparse.Namespace) -> int:
    from .. import evals

    if not arguments.pictures:
        print("media: eval detection looks at pictures whose things are known: name their folder with --pictures",
              file=sys.stderr)
        return 2
    confidence = evals.DETECTION_CONFIDENCE if arguments.confidence is None else arguments.confidence
    if not 0 <= confidence <= 1:
        print(f"media: --confidence is a share from 0 to 1, not {confidence}", file=sys.stderr)
        return 2
    try:
        from ..detection.words import names

        told = evals.run_pictures("detection", pictures=arguments.pictures, adapter=arguments.adapter,
                                  find=names(arguments.find) or None, confidence=confidence, record=arguments.record,
                                  tell=None if arguments.json else print)
    except evals.EvalError as error:
        print(f"media: {error}", file=sys.stderr)
        return 2
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False, default=str))
        return 0 if told["passed"] else 1
    if told["looked_for"]:
        print(f"looked for: {', '.join(told['looked_for'])}")
    print(f"{told['found']} of {told['there']} things found ({told['found_share']:.0%}); "
          f"{told['made_up']} boxes made up ({told['made_up_share']:.0%} of what it gave); "
          f"{told['seconds_a_picture'] * 1000:.0f} ms a picture")
    shown = list(told["names"].items())
    for name, one in shown[:12]:
        print(f"  {name}: {one['found']} of {one['there']} found, {one['made_up']} made up")
    if len(shown) > 12:
        print(f"  and {len(shown) - 12} more names: --json has them all")
    print(f"the run is written to {told['record']}")
    return 0 if told["passed"] else 1
