"""Commands about the engine itself: status, adapters, and tidying what it keeps."""

from __future__ import annotations

import argparse
import json
from typing import Any

from .. import adapters, db
from ..settings import Settings

#: What `status` counts. Each is a table one of the schema modules creates.
COUNTED = (
    ("personas", "media.personas"),
    ("assets", "media.assets"),
    ("takes", "media.takes"),
    ("voices", "media.voices"),
    ("shots", "media_video.shots"),
    ("frames", "media_video.frames"),
    ("detections", "media_video.detections"),
    ("segments", "media_video.segments"),
    ("words", "media_video.words"),
    ("speakers", "media_video.speaker_clusters"),
    ("passages", "media_video.passages"),
    ("flags", "media_video.flags"),
    ("scores", "media_video.scores"),
    ("timelines", "media_video.timelines"),
    ("decisions", "media_video.decisions"),
    ("renders", "media_audio.renders"),
)


def register(commands: Any) -> None:
    command = commands.add_parser("status", help="show where the engine keeps things and what it holds")
    command.set_defaults(run=run_status)

    command = commands.add_parser("adapters", help="list every slot and the adapters that can fill it")
    command.set_defaults(run=run_adapters)

    command = commands.add_parser(
        "tidy", help="show the space temporary folders and work caches take, and give it back",
        description="Show what the engine's temporary folders and the caches in its work folder hold. A temporary "
                    "folder is named for the process that made it; one whose process has ended is left over, as "
                    "a killed command leaves it. proxies and frames are trimmed to a cap each "
                    "(CONSTRUCTIVE_MEDIA_WORK_CAP_GB, 20 GB unless set), the least lately used first, and the "
                    "database rows that name them cleared first; everything else is kept, and the reason said. "
                    "Nothing is removed without --yes.",
    )
    command.add_argument("--yes", action="store_true",
                         help="remove what ended commands left, and trim each cache to its cap")
    command.add_argument("--json", action="store_true", help="print what was found (and given back) as JSON")
    command.set_defaults(run=run_tidy)


def run_status(_arguments: argparse.Namespace) -> None:
    settings = Settings.from_env()
    database = settings.database
    print(f"  {'database':<12} {database.name} on {database.host}:{database.port}")
    print(f"  {'work':<12} {settings.work_dir}")
    cur = db.cursor()
    cur.execute("SELECT table_schema || '.' || table_name FROM information_schema.tables "
                "WHERE table_schema IN ('media', 'media_video', 'media_audio')")
    present = {row[0] for row in cur.fetchall()}
    for label, table in COUNTED:
        if table not in present:
            print(f"  {label:<12} not deployed")
            continue
        cur.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - names come from COUNTED
        print(f"  {label:<12} {cur.fetchone()[0]}")


def run_adapters(_arguments: argparse.Namespace) -> None:
    registry = adapters.registry()
    settings = Settings.from_env()
    # A plugin's name, license and origin run longer than a built-in's: keep the columns straight.
    wide = [max([len(getattr(adapter, column)) for adapter in registry.available()] or [0])
            for column in ("name", "license", "origin")]
    for slot, fills in adapters.SLOTS.items():
        available = registry.available(slot)
        print(f"{slot}: {fills}")
        if not available:
            print("  (nothing installed)")
            continue
        try:
            chosen = registry.describe(slot, settings=settings).name
        except adapters.AdapterError:
            chosen = None
        for adapter in available:
            mark = "*" if adapter.name == chosen else " "
            print(f" {mark} {adapter.name:<{wide[0]}}  {adapter.license:<{wide[1]}}  "
                  f"{adapter.origin:<{wide[2]}}  {adapter.summary}")


def run_tidy(arguments: argparse.Namespace) -> None:
    from .. import tidy
    from ..scratch import amount

    told = tidy.tidy(yes=arguments.yes)
    if arguments.json:
        print(json.dumps(told, indent=2))
        return
    temporary = told["scratch"]
    print(f"temporary folders  {temporary['root']}")
    states = (("ended", "left by commands that have ended"), ("young", "of ended commands, changed in the last minutes"),
              ("kept", "kept to look into (CONSTRUCTIVE_MEDIA_SCRATCH_KEEP)"), ("running", "in use"))
    for state, meaning in states:
        found = [one for one in temporary["folders"] if one["state"] == state]
        if found:
            what = ", ".join(sorted({one["what"] for one in found}))
            print(f"  {amount(sum(one['bytes'] for one in found)):>9}  {len(found)} {meaning}: {what}")
    if not temporary["folders"]:
        print("  nothing")
    print(f"work folder        {told['work']['root']}")
    for cache in told["work"]["caches"]:
        cap = f"cap {amount(cache['cap'])}" if cache["cap"] is not None else ("no cap" if cache["trimmed"] else "")
        line = f"  {amount(cache['bytes']):>9}  {cache['kind']:<12} {cap:<12} {cache['note']}"
        print(line.rstrip())
        if cache["going"]:
            print(f"  {'':>9}  {'':<12} {'went' if arguments.yes else 'would go'}: {cache['going']} "
                  f"{'entry' if cache['going'] == 1 else 'entries'}, "
                  f"{amount(cache['going_bytes'])}")
        if cache["held"]:
            print(f"  {'':>9}  {'':<12} still over its cap: {cache['held']}")
    if not told["work"]["caches"]:
        print("  nothing")
    room = told["spaces"]
    cap = f"cap {amount(room['cap'])}" if room["cap"] is not None else "no cap"
    print(f"spaces             {room['root']}  ({amount(room['bytes'])}, {cap})")
    for space in room["list"]:
        why = space["kept_why"] or (("went" if arguments.yes else "would go") if space["going"] else "cache")
        print(f"  {amount(space['bytes']):>9}  {space['name']:<24} {why}")
    if not room["list"]:
        print("  nothing")
    if arguments.yes:
        print(f"gave back {amount(told['freed'])}")
    elif told["freed"]:
        print(f"{amount(told['freed'])} can be given back: media tidy --yes")
    else:
        print("nothing to give back")
