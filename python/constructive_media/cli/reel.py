"""media reel: short films, led by music, of the best-looking moments of a folder of footage."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "reel", help="music-led reels of the best-looking moments of a folder of footage",
        description="Scout a folder of footage for the moments that look good (sharp, well lit, colourful, a "
                    "steady camera or a smooth move, people, life), cut the best to the beats of a piece of "
                    "music, framed for a phone, and write the cut as a script that can be edited and made again. "
                    "As in `media reel make footage/ reel.mp4 --music bed.mp3 --length 30`.",
    )
    steps = command.add_subparsers(dest="step", required=True, metavar="step")

    scout = steps.add_parser("scout", help="grade every clip and rank its best moments, with a contact sheet",
                             description="Grade every clip of some folders, a few seconds at a time, and write "
                                         "the best moments, ranked, into a folder: scout.json, scout.md, "
                                         "contact.jpg (the best, as stills) and rejects.jpg (what was left out, "
                                         "and why). As in `media reel scout footage/ picks/`.")
    scout.add_argument("paths", nargs="+", metavar="path", help="footage folders or clips, then the folder to "
                       "write into, last")
    scout.add_argument("--count", type=int, default=24, help="how many moments the contact sheet shows (24)")
    scout.add_argument("--no-faces", dest="faces", action="store_false",
                       help="do not look for faces: quicker, and people are not graded")
    scout.add_argument("--json", action="store_true", help="print the whole report as JSON")
    scout.set_defaults(run=run_scout)

    make = steps.add_parser("make", help="cut a reel to music, write its script and make it",
                            description="Cut a reel of the best moments to the beats of a piece of music: the "
                                        "best first, a strong one last, similar shots kept apart, each framed "
                                        "for the reel's shape on its faces or what is in it. Writes the reel's "
                                        "script beside it (REEL.reel), then makes it. As in `media reel make "
                                        "footage/ reel.mp4 --music bed.mp3 --length 30`.")
    make.add_argument("paths", nargs="+", metavar="path", help="footage folders or clips, or a folder `media reel "
                      "scout` wrote; then the reel to write (.mp4), last")
    make.add_argument("--music", required=True, metavar="FILE", help="the music to cut to")
    make.add_argument("--length", type=float, default=30.0, metavar="SECONDS", help="about how long (30)")
    make.add_argument("--aspect", default="9:16", choices=("9:16", "1:1", "4:5", "16:9"),
                      help="the reel's shape (9:16)")
    make.add_argument("--music-from", type=float, metavar="SECONDS", help="where in the music to start (default: "
                      "the first beat of a bar where it is near its loudest)")
    make.add_argument("--no-faces", dest="faces", action="store_false",
                      help="do not look for faces, to grade people or frame on them")
    make.add_argument("--script-only", dest="made", action="store_false",
                      help="write the script and stop: make it later with `media reel render`")
    make.add_argument("--preview", action="store_true", help="also a small copy, 540 wide, as REEL.small.mp4")
    make.add_argument("--json", action="store_true", help="print the whole report as JSON")
    make.set_defaults(run=run_make)

    render = steps.add_parser("render", help="make a reel again from its script",
                              description="Make a reel from its script, after editing it: beside it with the "
                                          "same name unless an output is given. As in `media reel render "
                                          "reel.reel`.")
    render.add_argument("script", help="the reel's script (.reel)")
    render.add_argument("output", nargs="?", help="where to write it (default: SCRIPT.mp4)")
    render.add_argument("--preview", action="store_true", help="also a small copy, 540 wide, as REEL.small.mp4")
    render.add_argument("--json", action="store_true", help="print the whole report as JSON")
    render.set_defaults(run=run_render)


def _say(line: str) -> None:
    print(line, file=sys.stderr)


def run_scout(arguments: argparse.Namespace) -> int | None:
    from .. import reel

    if len(arguments.paths) < 2:
        raise reel.ScoutError("media reel scout takes footage, then the folder to write into: "
                              "`media reel scout footage/ picks/`")
    *sources, folder = arguments.paths
    told = reel.scout(sources, folder, count=arguments.count, faces=arguments.faces, progress=_say)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    good = [m for m in told["moments"] if not m["why_not"]]
    left = len(told["moments"]) - len(good)
    print(f"{len(told['clips'])} clips: {len(good)} moments worth using, {left} left out")
    for number, m in enumerate(good[:min(10, arguments.count)], start=1):
        print(f"{number:>3}. {m['score']:.2f}  {Path(m['file']).name} {m['start']:.1f}-{m['end']:.1f} s  "
              f"{', '.join(m['shows'])}")
    for note in told["notes"]:
        print(f"  {note}")
    print(f"{told['folder']}/contact.jpg shows the best; scout.md ranks them all")
    return None


def run_make(arguments: argparse.Namespace) -> int | None:
    from .. import reel

    if len(arguments.paths) < 2:
        raise reel.ReelError("media reel make takes footage (or a scout's folder), then the reel to write: "
                             "`media reel make footage/ reel.mp4 --music bed.mp3`")
    *sources, target = arguments.paths
    told = reel.make(sources, target, music=arguments.music, length=arguments.length, aspect=arguments.aspect,
                     music_from=arguments.music_from, faces=arguments.faces, made=arguments.made,
                     preview=arguments.preview, progress=_say)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    if "output" in told:
        print(f"{told['output']}: {told['seconds']:.1f} s, {told['shots']} shots")
    print(f"{told['script']}: the cut; edit it, then `media reel render {Path(told['script']).name}`")
    if told.get("advice"):
        print(f"note: {told['advice']}")
    return None


def run_render(arguments: argparse.Namespace) -> int | None:
    from .. import reel

    told = reel.remake(arguments.script, arguments.output, preview=arguments.preview, progress=_say)
    if arguments.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
        return None
    print(f"{told['output']}: {told['seconds']:.1f} s, {told['shots']} shots")
    return None
