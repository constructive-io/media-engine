"""Fetch only what is needed: stills at the moments that matter, and clips only when something is worth it.

A recorder keeps everything; moving everything is what costs. So:

1. **Index.** The recorder's own detector (Frigate's, on its small streams) says
   when a person was on which camera. `index` asks it for those events and
   fetches single full-size pictures across each one (every `every_s` seconds,
   at most `most` an event): a few hundred kilobytes each, never a clip. A
   recorder that detects nothing still says how much moved in each stretch it
   kept; then pictures are taken across the stretches that moved.
2. **Look.** The stills are looked at by the engine's own, stronger models
   (`look`): people again, faces, how each looks, plates.
3. **Clips when it is worth it.** `interesting` names the stretches that deserve
   footage: a clear face nobody has named, someone who stayed longer than
   `linger_s`, every step of a trace, or a stretch a person asked for.
   `pull` fetches just those, with `pad_s` either side. Everything else stays on
   the recorder.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .. import db
from . import Camera, WatchError, frames, sources

#: Seconds between pictures across an event, and the most pictures from one event.
EVERY_S = 2.0
MOST = 30
#: A recorded stretch counts as having movement at or above this (Frigate's motion count).
LEAST_MOTION = 20
#: Seconds either side of an interesting stretch when its clip is fetched.
PAD_S = 5.0
#: Someone seen this long on one camera is worth a clip.
LINGER_S = 120.0


@dataclass(frozen=True)
class Indexed:
    camera: str
    events: int
    stretches: int
    stills: int
    failed: int


def moments(start: datetime, end: datetime, every_s: float, most: int) -> list[datetime]:
    """Moments from `start` to `end`, `every_s` apart, spread over the whole of it when that is more than `most`."""
    seconds = max((end - start).total_seconds(), 0.0)
    count = min(int(seconds // every_s) + 1, most)
    if count <= 1:
        return [start + timedelta(seconds=seconds / 2)]
    step = seconds / (count - 1)
    return [start + timedelta(seconds=step * n) for n in range(count)]


def index(cameras: list[Camera], since: datetime, until: datetime, into: Path, *, every_s: float = EVERY_S,
          most: int = MOST, least_motion: int = LEAST_MOTION, label: str = "person", project: str | None = None,
          say: Callable[[str], None] = lambda line: None) -> list[Indexed]:
    """Fetch full-size stills across what each camera's recorder saw between two moments, and put them on record."""
    done = []
    for camera in cameras:
        source = sources.source(camera)
        events = source.events(camera, since, until, label)
        stretches: list[tuple[datetime, datetime]] = [(e.start, e.end) for e in events]
        if not events:
            moved = [s for s in source.segments(camera, since, until) if s.motion >= least_motion]
            stretches = [(max(s.start, since), min(s.end, until)) for s in moved]
            if moved:
                say(f"  {camera.slug}: the recorder found no {label}; {len(moved)} stretches that moved instead")
        taken, failed = 0, 0
        for start, end in stretches:
            for moment in moments(start, end, every_s, most):
                target = into / frames.still_name(camera, moment)
                if target.exists():
                    continue
                try:
                    source.frame(camera, moment, target)
                except WatchError:
                    failed += 1
                    continue
                frames.register(target, camera, moment, project=project)
                taken += 1
        done.append(Indexed(camera.slug, len(events), len(stretches), taken, failed))
        say(f"{camera.slug:<14} {len(events)} events, {len(stretches)} stretches, {taken} stills"
            + (f", {failed} not there" if failed else ""))
    return done


@dataclass(frozen=True)
class Stretch:
    camera: str
    start: datetime
    end: datetime
    why: str


def interesting(since: datetime, until: datetime, *, linger_s: float | None = LINGER_S,
                unknown_faces: bool = True, traced: list[Any] | None = None) -> list[Stretch]:
    """The stretches between two moments worth fetching footage of, and why."""
    cur = db.cursor()
    found: list[Stretch] = []
    if unknown_faces:
        cur.execute(
            """SELECT c.slug, s.track_no, min(f.seen_at), max(f.seen_at)
                 FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
                 JOIN media_watch.cameras c ON c.id = f.camera_id
                WHERE s.kind = 'person' AND s.track_no IS NOT NULL AND f.seen_at >= %s AND f.seen_at < %s
                  AND EXISTS (SELECT 1 FROM media_image.faces x WHERE x.asset_id = s.asset_id AND x.clear
                                AND x.persona_id IS NULL AND NOT x.ignored
                                AND x.x >= s.x AND x.x + x.w <= s.x + s.w AND x.y >= s.y AND x.y + x.h <= s.y + s.h)
                GROUP BY c.slug, s.track_no""", (since, until))
        found += [Stretch(slug, first, last, f"a face nobody has named (track {track})")
                  for slug, track, first, last in cur.fetchall()]
    if linger_s:
        cur.execute(
            """SELECT c.slug, s.track_no, min(f.seen_at), max(f.seen_at)
                 FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
                 JOIN media_watch.cameras c ON c.id = f.camera_id
                WHERE s.kind = 'person' AND s.track_no IS NOT NULL AND f.seen_at >= %s AND f.seen_at < %s
                GROUP BY c.slug, s.track_no
               HAVING extract(epoch FROM max(f.seen_at) - min(f.seen_at)) >= %s""", (since, until, linger_s))
        found += [Stretch(slug, first, last, f"stayed {int((last - first).total_seconds())} s (track {track})")
                  for slug, track, first, last in cur.fetchall()]
    for step in traced or []:
        found.append(Stretch(step.track.camera, step.track.first, step.track.last, f"on the trace (track {step.track.number})"))
    return merged(found)


def merged(stretches: list[Stretch], join_s: float = 2 * PAD_S) -> list[Stretch]:
    """Stretches on one camera that overlap, or nearly, as one; their reasons kept."""
    out: list[Stretch] = []
    for s in sorted(stretches, key=lambda s: (s.camera, s.start)):
        last = out[-1] if out else None
        if last and last.camera == s.camera and (s.start - last.end).total_seconds() <= join_s:
            why = last.why if s.why in last.why else f"{last.why}; {s.why}"
            out[-1] = Stretch(last.camera, last.start, max(last.end, s.end), why)
        else:
            out.append(s)
    return sorted(out, key=lambda s: s.start)


def pull(stretches: list[Stretch], into: Path, *, pad_s: float = PAD_S) -> list[Path]:
    """Fetch a clip of each stretch, with `pad_s` either side, and write what was fetched and why beside them."""
    from . import camera as named

    made = []
    listed = []
    for s in stretches:
        cam = named(s.camera)
        start, end = s.start - timedelta(seconds=pad_s), s.end + timedelta(seconds=pad_s)
        target = into / "clips" / s.camera / f"{s.camera}-{start.astimezone(UTC):%Y%m%dT%H%M%SZ}-{int((end - start).total_seconds())}s.mp4"
        if not target.exists():
            sources.source(cam).clip(cam, start, end, target)
        made.append(target)
        listed.append({**asdict(s), "start": s.start.isoformat(), "end": s.end.isoformat(), "clip": str(target)})
    if listed:
        (into / "clips").mkdir(parents=True, exist_ok=True)
        log = into / "clips" / "pulled.jsonl"
        with log.open("a") as handle:
            for row in listed:
                handle.write(json.dumps(row) + "\n")
    return made
