"""`media fillers CLIP OUT`: ums, stutters and restarts cut out of a recording."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any


def register(commands: Any) -> None:
    from ..fillers import LEVELS

    command = commands.add_parser(
        "fillers", help="cut ums, stutters and restarts out of a recording, joins taken from the sound",
        description="Find the fillers in a recording and cut them out, leaving it natural to hear and watch. "
                    "Edges are taken from the sound, a word running into a cut rings out, and every cut is "
                    "listened to letter by letter: one that would take a word is put back. Writes the cut, "
                    "edl.json, report.md and script.txt, which a person edits and gives back with --script.",
    )
    command.add_argument("clip", help="a video or a sound file")
    command.add_argument("out", help="the folder to write the cut, the EDL, the transcripts and the report into")
    command.add_argument("--level", choices=LEVELS, default="standard", help="what counts as a filler (default: standard)")
    command.add_argument("--gap", type=float, default=None, help="seconds of pause left at a cut (default: the speaker's own)")
    command.add_argument("--crossfade", type=float, default=0.020, help="seconds of crossfade at each join (default: 0.020)")
    command.add_argument("--picture", choices=("auto", "punch", "cut", "dissolve"), default="auto",
                         help="how the picture joins: auto (a 3-frame dissolve; a cut where the camera moved), "
                              "punch (a jump becomes a punch-in on the speaker), cut, or dissolve")
    command.add_argument("--shortest-shot", type=float, default=1.0, metavar="SECONDS",
                         help="the shortest a shot may be between two joins (default: 1.0; 0 for any): a shorter "
                              "one is cut with its neighbours when nothing is said in it, else the shorter cut "
                              "beside it is put back, so a short filler stays rather than a flash in the picture")
    command.add_argument("--punch-zoom", type=float, default=1.15, help="how much closer a punch-in is (default: 1.15)")
    command.add_argument("--model", default="large-v3-turbo", help="the whisper.cpp model")
    command.add_argument("--dry-run", action="store_true", help="the EDL and the report, nothing rendered")
    command.add_argument("--apply", metavar="EDL", help="make the cuts an edited edl.json rules `cut`")
    command.add_argument("--script", metavar="FILE", help="make the cut an edited script.txt describes")
    command.add_argument("--remove", metavar="WORDS[@FROM-TO]", action="append", default=[],
                         help="also take out these words, everywhere or between two times: "
                              "--remove basically --remove \"you know@1:05-1:40\" (repeatable)")
    command.add_argument("--remove-file", metavar="FILE", help="the same, one per line (# starts a comment)")
    command.set_defaults(run=run_fillers)


def _lines(path: str | None) -> list[str]:
    if not path:
        return []
    lines = (line.split("#")[0].strip() for line in Path(path).read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line]


def run_fillers(arguments: argparse.Namespace) -> int:
    import sys

    for name in ("clip", "script", "apply", "remove_file"):  # `--apply=~/plan.json` is not expanded by the shell
        if getattr(arguments, name):
            try:
                setattr(arguments, name, str(Path(getattr(arguments, name)).expanduser()))
            except RuntimeError as error:  # `~nobody/…`
                print(f"media fillers: {error}", file=sys.stderr)
                return 1
    # Looked for before anything is heard, so a typo costs nothing.
    given = [("recording", arguments.clip), ("--script", arguments.script), ("--apply", arguments.apply),
             ("--remove-file", arguments.remove_file)]
    for what, path in given:
        if path and not Path(path).is_file():
            print(f"media fillers: {what} {path}: no such file", file=sys.stderr)
            return 1
    from ..fillers.pipeline import run

    try:
        run(arguments.clip, arguments.out, level=arguments.level, gap=arguments.gap, crossfade=arguments.crossfade,
            picture=arguments.picture, punch_zoom=arguments.punch_zoom, model=arguments.model,
            dry_run=arguments.dry_run, script_file=arguments.script, apply=arguments.apply,
            shortest_shot=arguments.shortest_shot,
            remove=arguments.remove + _lines(arguments.remove_file), say=lambda line: print(line, flush=True))
    except (RuntimeError, OSError, ValueError, KeyError, TypeError) as error:  # a plan or script not as written
        print(f"media fillers: {error}", file=sys.stderr)
        return 1
    print(f"see {arguments.out}/report.md, and edit {arguments.out}/script.txt to change what is cut")
    return 0
