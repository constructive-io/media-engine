"""media reframe: a wide video cut down to a tall one that follows the people in it."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "reframe", help="cut a wide video down to a tall one that follows the people in it",
        description="Move a window of the tall shape across a wide video the way a camera operator would: still "
                    "while its subject stays near the middle, easing after them when they move, cutting when the "
                    "shot changes or the subject is someone far off. It follows whoever is talking (by --words, "
                    "who said what when, or by whose mouth moves), or everyone, or the middle. As in "
                    "`media reframe talk.mp4 talk-tall.mp4 --from 60 --to 120 --words talk.conv`.",
    )
    command.add_argument("video", help="a wide video")
    command.add_argument("output", help="where to write the tall one (.mp4, .mov, .m4v)")
    command.add_argument("--aspect", default="9:16", choices=("9:16", "1:1", "4:5", "16:9"),
                         help="the window's shape (default: 9:16)")
    command.add_argument("--from", dest="start", type=float, default=0.0, metavar="SECONDS",
                         help="where to start (default: the start)")
    command.add_argument("--to", dest="end", type=float, metavar="SECONDS", help="where to stop (default: the end)")
    command.add_argument("--follow", default="speaker", choices=("speaker", "faces", "centre"),
                         help="who the window follows (default: speaker)")
    command.add_argument("--words", metavar="FILE", help="who said what when: a placed .conv (media transcript "
                         "writes one) or JSON of {start, end, speaker}")
    command.add_argument("--smooth", type=float, default=0.6, metavar="SECONDS",
                         help="how long the window takes to settle on someone who moved (default: 0.6)")
    command.add_argument("--margin", type=float, default=0.12, metavar="SHARE",
                         help="room kept around people who fit together (default: 0.12)")
    command.add_argument("--zoom", type=float, default=1.0, help="closer than the whole height, as 1.3 (default: 1)")
    command.add_argument("--size", metavar="WxH", help="the size to write (default: the window's own, nothing enlarged)")
    command.add_argument("--json", action="store_true", help="print the whole report as JSON")
    command.set_defaults(run=run)


def run(arguments: argparse.Namespace) -> int:
    from .. import reframe

    size = None
    if arguments.size:
        try:
            width, height = (int(n) for n in arguments.size.lower().split("x"))
        except ValueError:
            raise reframe.ReframeError(f"--size is WIDTHxHEIGHT, as 1080x1920, not {arguments.size!r}") from None
        size = (width, height)
    told = reframe.reframe(arguments.video, arguments.output, aspect=arguments.aspect, start=arguments.start,
                           end=arguments.end, follow=arguments.follow, smooth=arguments.smooth,
                           margin=arguments.margin, zoom=arguments.zoom, words=arguments.words, size=size,
                           progress=lambda line: print(line, file=sys.stderr))
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return 0
    wide, tall = told["size"]
    cuts = sum(1 for m in told["moves"] if m["how"] == "cut")
    print(f"{told['output']}: {wide}x{tall}, {told['end'] - told['start']:.1f} s, {len(told['people'])} people "
          f"found in {told['looks']} looks, {len(told['cuts'])} shot changes, {cuts} cuts in all")
    print(f"  {told['note']}")
    for voice, tracks in told["voices"].items():
        print(f"  {voice}: person {', '.join(str(t) for t in tracks)}")
    return 0
