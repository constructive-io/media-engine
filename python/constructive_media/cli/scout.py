"""Scouting a folder tree for the clips worth cutting."""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from typing import Any


def register(commands: Any) -> None:
    command = commands.add_parser(
        "scout", help="hear every recording in a folder tree once, and rank the clips worth cutting from all of them",
        description="Go through every video under the folders, one at a time: hear it, or find it heard before "
                    "(`media heard`), write its script, have the editor pick candidate clips (the text model when "
                    "one is set, counting otherwise), and write each as a .conv ready for `media shorts render`, "
                    "with three stills. index.html in --out ranks every candidate from every recording, with what "
                    "to look out for: money talked of, something said off the record, footage not for posting. "
                    "Nothing is rendered. A run started again goes on where it stopped; put a file called STOP in "
                    "--out to stop it before the next recording, as does less free space than --stop-below. "
                    "Recordings kept only in the cloud are brought down one at a time, only when they fit above "
                    "--floor, and given back with --release or --evict-after.",
    )
    command.add_argument("folders", nargs="+", metavar="folder", help="a folder to scout, or one recording")
    command.add_argument("--out", required=True, metavar="FOLDER",
                         help="where candidates/, recordings/, state.json, candidates.jsonl and index.html go")
    command.add_argument("--skip", action="append", default=[], metavar="PATTERN",
                         help="a folder or file name to leave out, with * for any letters (\"Archive\"); give it "
                              "again for more. Folders the engine makes (shorts-*, edits, renders...) are left out")
    command.add_argument("--not-for-posting", action="append", default=[], metavar="PATTERN",
                         help="a pattern matched against each recording's whole path (\"*/updates/*\"): its "
                              "candidates are marked not for posting; give it again for more")
    command.add_argument("--shortest", type=float, default=25.0, help="the shortest a clip may be, in seconds (25)")
    command.add_argument("--longest", type=float, default=60.0, help="the longest, in seconds (60)")
    command.add_argument("--shortest-recording", type=float, default=60.0, metavar="SECONDS",
                         help="leave out recordings shorter than this (60)")
    command.add_argument("--seed", type=int, default=0, help="the order recordings are gone through in (0)")
    command.add_argument("--floor", type=float, default=45.0, metavar="GB",
                         help="the least free space to leave on the disk when bringing a recording down from "
                              "the cloud: one that would take it below is left out (45)")
    command.add_argument("--stop-below", type=float, default=10.0, metavar="GB",
                         help="stop before the next recording when less than this is free (10); a recording "
                              "already here costs a few megabytes")
    giving = command.add_mutually_exclusive_group()
    giving.add_argument("--release", metavar="COMMAND",
                        help="a program run with the path of each recording brought down from the cloud, once its "
                             "sound and stills are made, to give its space back (only for files that were kept "
                             "only in the cloud when the run first saw them)")
    giving.add_argument("--evict-after", action="store_true",
                        help="give the space of each recording brought down from the cloud back to the drive itself, "
                             "once its sound and stills are made, as --release would (macOS, with swift from the "
                             "developer tools; elsewhere it says so and keeps them). A file that was already on "
                             "this disk is never given back")
    command.add_argument("--glossary", metavar="FILE",
                         help="names the recogniser mishears, one a line (`heard => written`, or a name alone to "
                              "listen for), as `media transcript --glossary`: listened for, and mended in the "
                              "words, the scripts and the clip titles. A glossary that names something new is "
                              "heard anew")
    command.add_argument("--lock", metavar="FOLDER",
                         help="a lock folder other programs on the machine take with mkdir, held around each "
                              "recording's hearing and picking, so they take turns on the graphics card")
    command.add_argument("--no-model", dest="model", action="store_false", help="pick by counting, even with a "
                         "text model set")
    command.add_argument("--limit", type=int, metavar="N", help="go through no more than this many recordings")
    command.add_argument("--list", dest="listing", action="store_true",
                         help="list the recordings it would go through, their length and where they are, and stop")
    command.add_argument("--json", action="store_true", help="print what was done as JSON")
    command.set_defaults(run=run_scout)


def run_scout(arguments: argparse.Namespace) -> int | None:
    from .. import scout

    if arguments.listing:
        rows = scout.inventory(arguments.folders, arguments.skip)
        if arguments.json:
            print(json.dumps(rows, indent=2))
            return None
        for row in rows:
            seconds = row.get("seconds") or 0
            print(f"  {seconds / 60:7.1f} min  {row['size'] / (1 << 30):6.2f} GB  "
                  f"{'cloud only' if row['online_only'] else 'here      '}  {row['path']}")
        spoken = [r for r in rows if r.get("sound") and (r.get("seconds") or 0) >= arguments.shortest_recording]
        print(f"{len(rows)} videos, {len(spoken)} with sound and long enough: "
              f"{sum(r['seconds'] for r in spoken) / 3600:.1f} hours, "
              f"{sum(r['size'] for r in rows if r['online_only']) / (1 << 30):.1f} GB of it kept only in the cloud")
        return None
    import signal

    glossary = None
    if arguments.glossary:
        from ..transcription import glossary as names

        try:
            glossary = names.read(arguments.glossary)
        except names.GlossaryError as error:
            print(f"media: --glossary {error}", file=sys.stderr)
            return 2

    def stopped(number: int, frame: Any) -> None:
        raise SystemExit(128 + number)

    # Stopped from outside: the lock folder and the state are let go of on the way out, as at a STOP file.
    signal.signal(signal.SIGTERM, stopped)
    told = scout.run(arguments.folders, arguments.out, skip=arguments.skip,
                     not_for_posting=arguments.not_for_posting, shortest=arguments.shortest,
                     longest=arguments.longest, seed=arguments.seed, floor_gb=arguments.floor,
                     stop_below_gb=arguments.stop_below,
                     release=shlex.split(arguments.release) if arguments.release else None,
                     evict_after=arguments.evict_after, lock=arguments.lock, glossary=glossary,
                     model=arguments.model, limit=arguments.limit, shortest_recording=arguments.shortest_recording,
                     say=lambda line: print(line, file=sys.stderr, flush=True))
    if arguments.json:
        print(json.dumps(told, indent=2))
        return None
    print(f"{told['done']} recordings scouted, {told['candidates']} candidates, {told['skipped']} left out"
          + (f"; stopped ({told['stopped']})" if told["stopped"] else "")
          + f": {arguments.out}/index.html")
    return None
