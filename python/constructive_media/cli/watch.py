"""`media watch`: cameras that record a place, and who and what they saw."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..store import path_arg


def register(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "watch", help="footage from fixed cameras: stills, the people, vehicles, plates and faces in them, and "
                      "where and when each was seen",
        description="Footage from fixed cameras made into rows that answer questions. Stills are taken from "
                    "each camera's recordings at a steady rate; the people and vehicles in them are found and "
                    "followed, plates are read, faces are found and grouped as a photograph's are, and then "
                    "anyone can be asked after: where and when they were seen, on which cameras, and an "
                    "incident's stills and clips are exported with a checksum for each file. Nothing is "
                    "identified until a person names it.")
    actions = command.add_subparsers(dest="action", required=True, metavar="action")

    action = actions.add_parser(
        "camera", help="add a camera, or change how its recordings are reached",
        description="Add a camera, or change what is said of one. --source frigate with --url (and, when the "
                    "recorder is on another machine, --via, a command given the address that prints what is "
                    "there) lets `media watch pull` fetch its recordings. What is given is kept in the "
                    "database, never in a file.")
    action.add_argument("slug")
    action.add_argument("--name", help="what people call it")
    action.add_argument("--source", choices=("files", "frigate"))
    action.add_argument("--source-name", help="what the recorder calls it, when that is not the slug")
    action.add_argument("--url", help="the recorder's API address")
    action.add_argument("--via", help="a command the address is given to, which prints what is there")
    action.set_defaults(run=run_camera)

    action = actions.add_parser("cameras", help="every camera, with its stills, sightings and faces")
    action.set_defaults(run=run_cameras)

    action = actions.add_parser(
        "pull", help="fetch a stretch of recording from each camera's recorder and take stills from it",
        description="Fetch what each camera's recorder kept between two moments (--since, --until: now, 15m, "
                    "2h, 3d or a date and time), as clips kept under --into, and take stills from them. With "
                    "--busiest N only the N recorded segments with the most movement are fetched.")
    action.add_argument("--camera", action="append", required=True, help="a camera's slug (more than once for more)")
    action.add_argument("--since", required=True)
    action.add_argument("--until", default="now")
    action.add_argument("--into", type=path_arg, required=True, help="where clips and stills are kept")
    action.add_argument("--fps", type=float, default=1.0, help="stills a second (default 1)")
    action.add_argument("--busiest", type=int, help="only this many segments, those with the most movement")
    action.add_argument("--project", help="a label for the stills' assets")
    action.set_defaults(run=run_pull)

    action = actions.add_parser(
        "index", help="fetch single full-size stills across what each camera's recorder saw, never whole clips",
        description="Ask each camera's recorder what its own detector saw (Frigate's person events) between "
                    "two moments, and fetch single full-size pictures across each event (every --every seconds, "
                    "at most --most an event). A recorder that detects nothing is asked which stretches moved "
                    "instead. Stills are kept under --into and put on record; clips stay on the recorder.")
    action.add_argument("--camera", action="append", required=True)
    action.add_argument("--since", required=True)
    action.add_argument("--until", default="now")
    action.add_argument("--into", type=path_arg, required=True)
    action.add_argument("--every", type=float, default=2.0, help="seconds between stills in an event (default 2)")
    action.add_argument("--most", type=int, default=30, help="the most stills from one event (default 30)")
    action.add_argument("--project")
    action.set_defaults(run=run_index)

    action = actions.add_parser(
        "clips", help="fetch clips only of what is worth it: unnamed faces, lingering, a trace, a stretch asked for",
        description="Name the stretches worth footage between two moments (a clear face nobody has named, "
                    "someone who stayed --linger seconds or more, every step of --trace) and fetch a clip of each "
                    "with --pad seconds either side. --dry-run only lists them.")
    action.add_argument("--since", required=True)
    action.add_argument("--until", default="now")
    action.add_argument("--into", type=path_arg, required=True)
    action.add_argument("--linger", type=float, default=120.0, help="seconds on one camera that is worth a clip (0: never)")
    action.add_argument("--no-unknown-faces", action="store_true")
    action.add_argument("--trace", help="also every step of this trace (track:N)")
    action.add_argument("--topology", type=Path)
    action.add_argument("--pad", type=float, default=5.0)
    action.add_argument("--dry-run", action="store_true")
    action.set_defaults(run=run_clips)

    action = actions.add_parser(
        "add", help="take stills from a clip on this machine, recorded by a camera from a known moment",
        description="Take stills from a clip already on this machine. --start is when the clip began.")
    action.add_argument("clip", type=path_arg)
    action.add_argument("--camera", required=True)
    action.add_argument("--start", required=True)
    action.add_argument("--into", type=path_arg, required=True, help="where the stills are kept")
    action.add_argument("--fps", type=float, default=1.0)
    action.add_argument("--project")
    action.set_defaults(run=run_add)

    action = actions.add_parser(
        "look", help="find the people, vehicles, plates and faces in stills not yet looked at, and follow them",
        description="Look at every still not yet looked at: people and vehicles with the detection model, how "
                    "each looks, the plates on vehicles near enough to read, and the faces, which are grouped "
                    "and offered to the people already named. Then every sighting is followed still to still "
                    "and alike tracks are grouped across cameras.")
    action.add_argument("--camera", action="append")
    action.add_argument("--since")
    action.add_argument("--until")
    action.add_argument("--again", action="store_true", help="look at stills already looked at")
    action.add_argument("--no-plates", action="store_true")
    action.add_argument("--no-faces", action="store_true")
    action.add_argument("--confidence", type=float, default=0.4)
    action.add_argument("--adapter", help="the detection adapter (default: the configured one)")
    action.set_defaults(run=run_look)

    action = actions.add_parser(
        "probe", help="put stills handed over one by one on record, look at them, and print what is in each (JSON)",
        description="Read a JSON list of stills ({path, camera, at, key}) from --stills (or - for stdin), put "
                    "each on record as a frame of its camera, look at the ones not looked at yet (people, how "
                    "each looks, faces), and print every still's people and faces as JSON. For a periodic "
                    "runner that decides what deserves a closer look.")
    action.add_argument("--stills", default="-", help="a JSON file of stills, or - to read them from stdin")
    action.add_argument("--no-faces", action="store_true")
    action.add_argument("--plates", action="store_true")
    action.add_argument("--confidence", type=float, default=0.4)
    action.set_defaults(run=run_probe)

    action = actions.add_parser("follow", help="follow every sighting still to still, and group alike tracks again")
    action.add_argument("--link", type=float, help="how alike two tracks must look to be grouped (0 to 1)")
    action.set_defaults(run=run_follow)

    action = actions.add_parser(
        "seen", help="where and when someone was seen: by name, track:N, group:N, faces:N, like:ID or plate:TEXT",
        description="Every visit of the one asked after: a camera, from first to last sighting.")
    action.add_argument("who")
    action.add_argument("--since")
    action.add_argument("--until")
    action.add_argument("--json", action="store_true")
    action.set_defaults(run=run_seen)

    action = actions.add_parser(
        "trace", help="one person's path across cameras, from one of their tracks, in time order",
        description="Follow one person across cameras over minutes or hours: from a track of theirs "
                    "(track:N, or a sighting's id), every track that looks like them and could have been "
                    "reached in the time between, by the place's topology (--topology, a JSON file of which "
                    "cameras connect and how long it takes between them). A lead to check on the stills, "
                    "never an identification.")
    action.add_argument("which")
    action.add_argument("--topology", type=Path, help="which cameras connect, and the time between them")
    action.add_argument("--within", type=float, default=120.0, help="minutes either side to look in (default 120)")
    action.add_argument("--like", type=float, help="how alike, by the learned numbers with each camera's own look taken out (default 0.25)")
    action.add_argument("--json", action="store_true")
    action.set_defaults(run=run_trace)

    action = actions.add_parser("timeline", help="every track in a stretch of time, on some cameras or all")
    action.add_argument("--camera", action="append")
    action.add_argument("--since")
    action.add_argument("--until")
    action.add_argument("--json", action="store_true")
    action.set_defaults(run=run_timeline)

    action = actions.add_parser("name", help="say who a track:N or a group:N is")
    action.add_argument("which")
    action.add_argument("who")
    action.add_argument("--new", action="store_true", help="add the person if nobody has that name yet")
    action.set_defaults(run=run_name)

    action = actions.add_parser(
        "export", help="an incident's stills, clips and timeline in a folder, each file with its checksum",
        description="Copy the stills of a stretch of time on some cameras, fetch a clip from each camera's "
                    "recorder, and write the timeline and a manifest with every file's SHA-256.")
    action.add_argument("--camera", action="append", required=True)
    action.add_argument("--since", required=True)
    action.add_argument("--until", required=True)
    action.add_argument("--into", type=path_arg, required=True)
    action.add_argument("--no-clips", action="store_true")
    action.set_defaults(run=run_export)

    for each in actions.choices.values():
        each.set_defaults(run=_ready_first(each.get_default("run")))


def _ready_first(run):
    """A command that first checks the database has what \x60media watch\x60 needs."""
    def checked(arguments: argparse.Namespace) -> int:
        from ..watch import ready

        ready()
        return run(arguments)
    return checked


def _ids(slugs):
    from ..watch import cameras

    return [c.id for c in cameras(slugs)] if slugs else []


def run_camera(arguments: argparse.Namespace) -> int:
    from ..watch import keep_camera

    meta = {key: value for key, value in (("url", arguments.url), ("via", arguments.via)) if value}
    if arguments.via:
        meta["via"] = arguments.via.split()
    made = keep_camera(arguments.slug, name=arguments.name, source=arguments.source,
                       source_name=arguments.source_name, meta=meta or None)
    print(f"{made.slug}: {made.name or '-'}, from {made.source}" + (f" as {made.source_name}" if made.source_name else ""))
    return 0


def run_cameras(arguments: argparse.Namespace) -> int:
    from .. import db

    cur = db.cursor()
    cur.execute(
        """SELECT c.slug, c.name, c.source, count(DISTINCT f.asset_id), min(f.seen_at), max(f.seen_at),
                  (SELECT count(*) FROM media_watch.sightings s JOIN media_watch.frames g ON g.asset_id = s.asset_id
                    WHERE g.camera_id = c.id AND s.kind = 'person'),
                  (SELECT count(*) FROM media_image.faces x JOIN media_watch.frames g ON g.asset_id = x.asset_id
                    WHERE g.camera_id = c.id AND x.embedding IS NOT NULL),
                  (SELECT count(*) FROM media_image.faces x JOIN media_watch.frames g ON g.asset_id = x.asset_id
                    WHERE g.camera_id = c.id AND x.clear)
             FROM media_watch.cameras c LEFT JOIN media_watch.frames f ON f.camera_id = c.id
            GROUP BY c.id ORDER BY c.slug""")
    for slug, name, source, stills, first, last, people, faces, clear in cur.fetchall():
        span = f"{first.astimezone():%Y-%m-%d %H:%M} to {last.astimezone():%H:%M %Z}" if first else "no stills yet"
        print(f"{slug:<14} {name or '':<22} {source:<8} {stills:>6} stills  {people:>5} people  "
              f"{faces:>4} faces ({clear} clear)  {span}")
    return 0


def run_pull(arguments: argparse.Namespace) -> int:
    from ..watch import cameras, frames, said, sources, when

    since, until = when(arguments.since), when(arguments.until)
    into = arguments.into.expanduser()
    total = 0
    for camera in cameras(arguments.camera):
        source = sources.source(camera)
        segments = source.segments(camera, since, until)
        if arguments.busiest:
            segments = sources.busiest(segments, arguments.busiest)
        else:
            segments = _joined(segments)
        made = 0
        for segment in segments:
            start, end = max(segment.start, since), min(segment.end, until)
            if (end - start).total_seconds() < 1:
                continue
            clip = into / "clips" / camera.slug / f"{camera.slug}-{start.timestamp():.0f}-{end.timestamp():.0f}.mp4"
            if not clip.exists():
                source.clip(camera, start, end, clip)
            made += len(frames.sample(clip, camera, start, into / "stills", fps=arguments.fps,
                                      project=arguments.project))
        total += made
        print(f"{camera.slug:<14} {len(segments)} stretches, {made} stills", flush=True)
    print(f"{total} stills from {said(since)} to {said(until)}")
    return 0


def _joined(segments):
    """Back-to-back segments as one stretch, so a clip is fetched once for each."""
    from ..watch.sources import Segment

    joined = []
    for segment in segments:
        if joined and (segment.start - joined[-1].end).total_seconds() <= 2:
            last = joined[-1]
            joined[-1] = Segment(last.start, segment.end, last.motion + segment.motion)
        else:
            joined.append(segment)
    return joined


def run_index(arguments: argparse.Namespace) -> int:
    from ..watch import cameras, index, when

    done = index.index(cameras(arguments.camera), when(arguments.since), when(arguments.until),
                       arguments.into.expanduser(), every_s=arguments.every, most=arguments.most,
                       project=arguments.project, say=lambda line: print(line, flush=True))
    print(f"{sum(d.stills for d in done)} stills from {sum(d.events for d in done)} events "
          f"and {sum(d.stretches for d in done)} stretches")
    return 0


def run_clips(arguments: argparse.Namespace) -> int:
    from ..watch import index, said, trace, when

    traced = None
    if arguments.trace:
        traced = trace.trace(arguments.trace, topology=trace.Topology.read(arguments.topology))
    stretches = index.interesting(when(arguments.since), when(arguments.until), linger_s=arguments.linger or None,
                                  unknown_faces=not arguments.no_unknown_faces, traced=traced)
    for s in stretches:
        print(f"{s.camera:<14} {said(s.start)} to {s.end.astimezone():%H:%M:%S}  {s.why}")
    if arguments.dry_run:
        print(f"{len(stretches)} stretches worth a clip (none fetched)")
        return 0
    made = index.pull(stretches, arguments.into.expanduser(), pad_s=arguments.pad)
    print(f"{len(made)} clips under {arguments.into}")
    return 0


def run_add(arguments: argparse.Namespace) -> int:
    from ..watch import camera, frames, when

    made = frames.sample(arguments.clip.expanduser(), camera(arguments.camera), when(arguments.start),
                         arguments.into.expanduser(), fps=arguments.fps, project=arguments.project)
    print(f"{len(made)} stills from {arguments.clip.name}")
    return 0


def run_look(arguments: argparse.Namespace) -> int:
    from ..watch import look, tracks, when

    detector = None
    if arguments.adapter:
        from ..detection import detector as chosen

        detector = chosen(arguments.adapter)
    done = look.look(_ids(arguments.camera), when(arguments.since), when(arguments.until), again=arguments.again,
                     detector=detector, plates=not arguments.no_plates, faces=not arguments.no_faces,
                     confidence=arguments.confidence,
                     progress=lambda n, total: print(f"  looked at {n} of {total}", flush=True) if n % 80 == 0 or n == total else None)
    for line in done.notes + done.failed:
        print(f"  {line}")
    count = tracks.follow()
    sizes = tracks.group()
    print(f"{done.stills} stills: {done.people} people, {done.vehicles} vehicles, {done.plates} plates read, "
          f"{done.faces} faces ({done.clear_faces} clear enough to compare); "
          f"{count} tracks, {len(sizes)} groups of alike tracks")
    return 0


def run_follow(arguments: argparse.Namespace) -> int:
    from ..watch import tracks

    count = tracks.follow()
    sizes = tracks.group(**({"link_at": arguments.link} if arguments.link else {}))
    print(f"{count} tracks, {len(sizes)} groups of alike tracks" + (f", the largest of {sizes[0]}" if sizes else ""))
    return 0


def run_seen(arguments: argparse.Namespace) -> int:
    from ..watch import seen, when

    found = seen.visits(seen.sightings_of(arguments.who, when(arguments.since), when(arguments.until)))
    if arguments.json:
        print(json.dumps([{"camera": v.camera, "from": v.first.isoformat(), "to": v.last.isoformat(),
                           "stills": v.stills, "how": sorted(v.how), "example": v.paths[0]} for v in found], indent=2))
        return 0
    for visit in found:
        print(seen.describe(visit))
    print(f"{len(found)} visits on {len({v.camera for v in found})} cameras")
    return 0


def run_timeline(arguments: argparse.Namespace) -> int:
    from dataclasses import asdict

    from ..watch import cameras, seen, when

    chosen = cameras(arguments.camera) if arguments.camera else None
    entries = seen.timeline(chosen, when(arguments.since), when(arguments.until))
    if arguments.json:
        print(json.dumps([asdict(e) for e in entries], default=str, indent=2))
        return 0
    for e in entries:
        extra = ", ".join(filter(None, [f"group {e.group}" if e.group else "", ", ".join(e.who),
                                        f"{e.faces} faces ({e.clear_faces} clear)" if e.faces else "",
                                        " ".join(e.plates)]))
        print(f"{e.first.astimezone():%Y-%m-%d %H:%M:%S} to {e.last.astimezone():%H:%M:%S %Z}  {e.camera:<12} "
              f"{e.kind:<7} track {e.track:<5} {e.stills:>4} stills  {extra}")
    print(f"{len(entries)} tracks")
    return 0


def run_trace(arguments: argparse.Namespace) -> int:
    from datetime import timedelta

    from ..watch import trace

    steps = trace.trace(arguments.which, topology=trace.Topology.read(arguments.topology),
                        within=timedelta(minutes=arguments.within),
                        **({"like_reid": arguments.like} if arguments.like else {}))
    if arguments.json:
        print(json.dumps([{"camera": s.track.camera, "track": s.track.number, "from": s.track.first.isoformat(),
                           "to": s.track.last.isoformat(), "stills": s.track.stills, "likeness": round(s.likeness, 3),
                           "gap_s": s.gap_s, "clear_faces": s.track.faces, "example": s.track.example}
                          for s in steps], indent=2))
        return 0
    for s in steps:
        print(f"{s.track.first.astimezone():%H:%M:%S} to {s.track.last.astimezone():%H:%M:%S %Z}  "
              f"{s.track.camera:<12} track {s.track.number:<5} {s.track.stills:>3} stills  "
              f"likeness {s.likeness:.2f}" + (f"  {s.track.faces} clear faces" if s.track.faces else ""))
    print(f"{len(steps)} tracks on {len({s.track.camera for s in steps})} cameras")
    return 0


def run_name(arguments: argparse.Namespace) -> int:
    from ..watch import seen

    print(f"{seen.name(arguments.which, arguments.who, new=arguments.new)} sightings named {arguments.who}")
    return 0


def run_export(arguments: argparse.Namespace) -> int:
    from ..watch import cameras, seen, when

    folder, manifest = seen.export(cameras(arguments.camera), when(arguments.since), when(arguments.until),
                                   arguments.into, clips=not arguments.no_clips)
    for note in manifest["notes"]:
        print(f"  {note}")
    print(f"{len(manifest['files'])} files in {folder}")
    return 0


def run_probe(arguments: argparse.Namespace) -> int:
    import sys

    from ..watch import probe

    text = sys.stdin.read() if arguments.stills == "-" else Path(arguments.stills).expanduser().read_text()
    stills = json.loads(text or "[]")
    done = probe.probe(stills, faces=not arguments.no_faces, plates=arguments.plates,
                       confidence=arguments.confidence)
    print(json.dumps(done, default=str))
    return 0
