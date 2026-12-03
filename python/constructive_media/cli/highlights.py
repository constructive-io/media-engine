"""`media highlights`: the moments of a recording worth cutting out on their own."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def register(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "highlights", help="find the moments of a recording worth cutting out on their own",
        description="Write a recording down word by word with who said each, measure where people laugh, what is "
                    "loud and what is asked and answered, and have the text model pick the moments that would hold "
                    "up cut out alone: a hook in the first seconds, a claim, a story, a joke that lands. Each comes "
                    "with its times, a title, the hook, why, a score and the mood, as in "
                    "`media highlights talk.mp4 --count 5 --brief \"the strongest claims about testing\"`.",
    )
    command.add_argument("recording", help="a video or a recording")
    command.add_argument("--count", type=int, default=5, help="how many moments (default: 5)")
    command.add_argument("--shortest", type=float, default=20.0, metavar="SECONDS",
                         help="the shortest a moment may be (default: 20)")
    command.add_argument("--longest", type=float, default=60.0, metavar="SECONDS",
                         help="the longest a moment may be (default: 60)")
    command.add_argument("--brief", metavar="TEXT", help="what to look for above all, in words")
    command.add_argument("--words", metavar="FILE", help="its words, as kept with --save-words, so it is not "
                         "written down again")
    command.add_argument("--save-words", metavar="FILE", help="keep its words here, for next time")
    command.add_argument("--out", metavar="FILE", help="also write the whole result here, as JSON")
    command.add_argument("--json", action="store_true", help="print the whole result as JSON")
    command.set_defaults(run=run)


def run(arguments: argparse.Namespace) -> int:
    from .. import highlights

    recording = Path(arguments.recording)
    if not recording.is_file():
        raise highlights.HighlightError(f"{recording}: no such recording")
    words = highlights.load_words(arguments.words) if arguments.words else None
    if words is None and arguments.save_words:
        words = highlights.transcribe_words(recording)
        highlights.save_words(words, arguments.save_words)
    told = highlights.find(recording, count=arguments.count, shortest=arguments.shortest, longest=arguments.longest,
                           brief=arguments.brief, words=words, progress=lambda line: print(line, file=sys.stderr))
    if arguments.out:
        Path(arguments.out).expanduser().write_text(json.dumps(told, indent=2, ensure_ascii=False), encoding="utf-8")
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return 0
    if not told["highlights"]:
        print(f"{recording.name}: nothing stood out to {told['model']}")
        return 0
    for n, moment in enumerate(told["highlights"], start=1):
        print(f"{n}. {_clock(moment['start'])}-{_clock(moment['end'])} ({moment['end'] - moment['start']:.0f} s)  "
              f"{moment['title']}  [{moment['score']:.1f}, {moment['sentiment']}]")
        print(f"   hook: {moment['hook']}")
        print(f"   why:  {moment['why']}")
    if told["characters"]:
        print("who:")
        for who, said in told["characters"].items():
            print(f"   {who}: {said}")
    return 0


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"
