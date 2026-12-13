"""Where and when: someone's visits, a stretch of time as a timeline, and an incident's export.

`seen` answers "where was this one seen" for anything that picks sightings out:

    a name                 everyone a person has named so, by their sightings or their faces
    track:12               one track on one camera
    group:3                the tracks that look alike across cameras
    faces:7                a group of faces nobody has named yet (`media faces people`)
    like:<sighting id>     whoever looks most like one sighting, on any camera
    plate:7ABC123          a number plate, as it was read

and gives back visits: one camera, from first to last sighting, with no gap
longer than `gap_s` between.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import db
from . import Camera, WatchError, said

#: Two sightings on one camera this far apart or more are two visits.
GAP_S = 90.0
#: How alike a sighting must look to the one asked about, for `like:`.
LIKE = 0.9


@dataclass(frozen=True)
class Seen:
    seen_at: datetime
    camera: str
    asset_id: Any
    path: str
    how: str


@dataclass
class Visit:
    camera: str
    first: datetime
    last: datetime
    stills: int = 0
    paths: list[str] = field(default_factory=list, repr=False)
    how: set[str] = field(default_factory=set)

    @property
    def seconds(self) -> float:
        return (self.last - self.first).total_seconds()


_FRAME = """FROM media_watch.frames f JOIN media_watch.cameras c ON c.id = f.camera_id
            JOIN media.assets a ON a.id = f.asset_id"""
_WINDOW = """AND (%s::timestamptz IS NULL OR f.seen_at >= %s::timestamptz)
             AND (%s::timestamptz IS NULL OR f.seen_at < %s::timestamptz)"""


def sightings_of(who: str, since: datetime | None = None, until: datetime | None = None) -> list[Seen]:
    """Every still the one asked about is in, in time order."""
    window = (since, since, until, until)
    cur = db.cursor()
    kind, _, rest = who.partition(":")
    if rest and kind in ("track", "group", "faces"):
        if not rest.isdigit():
            raise WatchError(f"{kind}: is followed by a number, not {rest!r}")
        if kind == "faces":
            cur.execute(f"""SELECT DISTINCT f.seen_at, c.slug, f.asset_id, a.path, 'face' {_FRAME}
                              JOIN media_image.faces x ON x.asset_id = f.asset_id
                             WHERE x.group_no = %s {_WINDOW} ORDER BY 1""", (int(rest), *window))
        else:
            cur.execute(f"""SELECT DISTINCT f.seen_at, c.slug, f.asset_id, a.path, s.kind {_FRAME}
                              JOIN media_watch.sightings s ON s.asset_id = f.asset_id
                             WHERE s.{kind}_no = %s {_WINDOW} ORDER BY 1""", (int(rest), *window))
    elif rest and kind == "like":
        cur.execute(f"""SELECT f.seen_at, c.slug, f.asset_id, a.path, s.kind {_FRAME}
                          JOIN media_watch.sightings s ON s.asset_id = f.asset_id
                          JOIN media_watch.sightings o ON o.id = %s::uuid
                         WHERE s.appearance IS NOT NULL AND s.appearance_model = o.appearance_model
                           AND 1 - (s.appearance <=> o.appearance) >= %s {_WINDOW} ORDER BY 1""",
                    (rest, LIKE, *window))
    elif rest and kind == "plate":
        cur.execute(f"""SELECT DISTINCT f.seen_at, c.slug, f.asset_id, a.path, 'plate' {_FRAME}
                          JOIN media_watch.sightings s ON s.asset_id = f.asset_id
                         WHERE s.kind = 'plate' AND s.label = %s {_WINDOW} ORDER BY 1""",
                    (rest.upper().replace(" ", "").replace("-", ""), *window))
    else:
        cur.execute("SELECT id FROM media.personas WHERE lower(name) = lower(%s) OR slug = lower(%s)", (who, who))
        found = [str(row[0]) for row in cur.fetchall()]
        if not found:
            raise WatchError(f"nobody is named {who!r}; name a track with `media watch name` or faces with "
                             "`media faces name`, or ask for track:N, group:N, faces:N, like:ID or plate:TEXT")
        cur.execute(f"""SELECT f.seen_at, c.slug, f.asset_id, a.path, 'named' {_FRAME}
                          JOIN media_watch.sightings s ON s.asset_id = f.asset_id
                         WHERE s.persona_id = ANY(%s::uuid[]) {_WINDOW}
                        UNION
                        SELECT f.seen_at, c.slug, f.asset_id, a.path, 'face' {_FRAME}
                          JOIN media_image.faces x ON x.asset_id = f.asset_id
                         WHERE x.persona_id = ANY(%s::uuid[]) {_WINDOW} ORDER BY 1""",
                    (found, *window, found, *window))
    return [Seen(*row) for row in cur.fetchall()]


def visits(seen: list[Seen], gap_s: float = GAP_S) -> list[Visit]:
    """Sightings put together into visits: one camera, no gap longer than `gap_s`."""
    made: list[Visit] = []
    last_on: dict[str, Visit] = {}
    for one in sorted(seen, key=lambda s: s.seen_at):
        visit = last_on.get(one.camera)
        if visit is None or (one.seen_at - visit.last).total_seconds() > gap_s:
            visit = Visit(one.camera, one.seen_at, one.seen_at)
            made.append(visit)
            last_on[one.camera] = visit
        if one.path not in visit.paths:
            visit.stills += 1
            visit.paths.append(one.path)
        visit.last = one.seen_at
        visit.how.add(one.how)
    return made


@dataclass
class Entry:
    """One track in a timeline."""

    camera: str
    kind: str
    track: int | None
    group: int | None
    first: datetime
    last: datetime
    stills: int
    faces: int
    clear_faces: int
    who: list[str]
    plates: list[str]


def timeline(cameras: list[Camera] | None = None, since: datetime | None = None,
             until: datetime | None = None) -> list[Entry]:
    """Every track in a stretch of time, on the cameras given or all, in the order they began."""
    ids = [str(c.id) for c in cameras or []]
    cur = db.cursor()
    cur.execute(
        f"""WITH chosen AS (
              SELECT f.asset_id, f.seen_at, c.slug {_FRAME}
               WHERE (cardinality(%s::uuid[]) = 0 OR f.camera_id = ANY(%s::uuid[])) {_WINDOW})
            SELECT ch.slug, s.kind, s.track_no, max(s.group_no), min(ch.seen_at), max(ch.seen_at),
                   count(DISTINCT s.asset_id),
                   (SELECT count(*) FROM media_image.faces x WHERE x.asset_id = ANY(array_agg(s.asset_id))
                      AND x.x >= min(s.x) AND x.x + x.w <= max(s.x + s.w)),
                   (SELECT count(*) FROM media_image.faces x WHERE x.asset_id = ANY(array_agg(s.asset_id))
                      AND x.clear AND x.x >= min(s.x) AND x.x + x.w <= max(s.x + s.w)),
                   array_remove(array_agg(DISTINCT p.name), NULL)
              FROM chosen ch JOIN media_watch.sightings s ON s.asset_id = ch.asset_id
              LEFT JOIN media.personas p ON p.id = s.persona_id
             WHERE s.kind IN ('person', 'vehicle')
             GROUP BY ch.slug, s.kind, s.track_no
             ORDER BY min(ch.seen_at)""",
        (ids, ids, since, since, until, until))
    entries = [Entry(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], list(r[9] or []), []) for r in cur.fetchall()]
    cur.execute(
        f"""SELECT c.slug, f.seen_at, s.label {_FRAME} JOIN media_watch.sightings s ON s.asset_id = f.asset_id
             WHERE s.kind = 'plate' AND (cardinality(%s::uuid[]) = 0 OR f.camera_id = ANY(%s::uuid[])) {_WINDOW}""",
        (ids, ids, since, since, until, until))
    for slug, moment, label in cur.fetchall():
        for entry in entries:
            if entry.kind == "vehicle" and entry.camera == slug and entry.first <= moment <= entry.last \
                    and label not in entry.plates:
                entry.plates.append(label)
    return entries


def name(which: str, who: str, *, new: bool = False) -> int:
    """Say who a track or a group of tracks is. Returns how many sightings were named."""
    from ..speakers import SpeakerError
    from ..speakers.names import person

    kind, _, rest = which.partition(":")
    if kind not in ("track", "group") or not rest.isdigit():
        raise WatchError(f"name a track:N or a group:N, not {which!r}")
    try:
        persona = person(who, new=new)  # the one way a person is found or added, shared with voices and faces
    except SpeakerError as error:
        raise WatchError(str(error)) from error
    cur = db.cursor()
    cur.execute(f"UPDATE media_watch.sightings SET persona_id = %s, named_at = now() WHERE {kind}_no = %s",
                (persona, int(rest)))
    return cur.rowcount


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def export(cameras: list[Camera], since: datetime, until: datetime, into: Path, *,
           clips: bool = True, stills: bool = True) -> tuple[Path, dict[str, Any]]:
    """The stills, clips and timeline of a stretch of time on some cameras, in a folder of their own.

    `manifest.json` lists every file with its SHA-256, so what was handed over
    can be shown later to be what was exported.
    """
    from . import sources

    if until <= since:
        raise WatchError("an export ends after it begins")
    folder = Path(into).expanduser() / (
        f"incident-{since.astimezone(UTC):%Y%m%dT%H%M%SZ}-{until.astimezone(UTC):%Y%m%dT%H%M%SZ}")
    folder.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    cur = db.cursor()
    if stills:
        for camera in cameras:
            cur.execute(f"""SELECT a.path {_FRAME} WHERE f.camera_id = %s {_WINDOW} ORDER BY f.seen_at""",
                        (camera.id, since, since, until, until))
            for (path,) in cur.fetchall():
                target = folder / "stills" / camera.slug / Path(path).name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
    if clips:
        for camera in cameras:
            try:
                sources.source(camera).clip(camera, since, until, folder / "clips" / f"{camera.slug}.mp4")
            except WatchError as error:
                notes.append(str(error))
    entries = timeline(cameras, since, until)
    (folder / "timeline.json").write_text(json.dumps([asdict(e) for e in entries], default=str, indent=2) + "\n")
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.name != "manifest.json")
    manifest = {
        "from": since.isoformat(), "to": until.isoformat(),
        "cameras": [c.slug for c in cameras],
        "made_at": datetime.now(UTC).astimezone().isoformat(),
        "files": [{"path": str(p.relative_to(folder)), "bytes": p.stat().st_size, "sha256": _sha256(p)} for p in files],
        "notes": notes,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return folder, manifest


def describe(visit: Visit) -> str:
    return (f"{visit.camera:<14} {said(visit.first)}  to {visit.last.astimezone():%H:%M:%S}  "
            f"{visit.stills:>4} stills  ({', '.join(sorted(visit.how))})")
