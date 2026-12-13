"""Trace: one person's path across cameras, over minutes or hours, after the fact.

Someone is picked out by one of their tracks (or a sighting in it). Every other
track of a person in the hours around it is a candidate, and the path is built
outwards from the one picked, forwards and backwards in time: at each step the
next track is the one that looks most like both the one picked and the last
one on the path, of those a person could have reached in the time between.

How cameras connect is the place's own, given as a topology:

    {
      "links": [
        {"cameras": ["front-door", "lobby"], "least_s": 0, "most_s": 120},
        {"cameras": ["lobby", "garage-door"], "least_s": 5, "most_s": 300}
      ],
      "unlinked_most_s": 600
    }

A link goes both ways. `least_s` and `most_s` bound the time from leaving one
camera to being seen on the other; a negative `least_s` lets two cameras that
see the same spot show someone at once. Two cameras with no link are allowed
within `unlinked_most_s`, or never when it is 0. With no topology, any camera
may follow any other within `unlinked_most_s` (ten minutes by default).

Looks are compared with the learned numbers (`reid`) when both tracks have
them, else with the colours. A trace is a lead, ordered in time: every step
says how alike it looked, and should be checked by a person on the stills.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .. import db
from . import WatchError, vector

#: How alike a track must look to join a trace, by the learned numbers and by the colours,
#: once each camera's own look is taken out (see `tracks_between`). Measured on a walk
#: through five cameras: the same person 0.29 to 0.52, everyone else below 0.1.
LIKE_REID = 0.25
LIKE_COLORS = 0.4
#: How far either side of the track picked a trace looks.
WITHIN = timedelta(hours=2)
UNLINKED_MOST_S = 600.0
#: Seconds between two tracks on one camera that can still be one passing; a later return is reached through other cameras.
SAME_CAMERA_MOST_S = 120.0
#: A camera's own look is taken out only once it has seen this many tracks of people.
LEAST_TO_CENTER = 10
#: A track seen in one still must look this much more alike to join a trace.
ONE_STILL_MARGIN = 0.03


@dataclass
class Track:
    number: int
    camera: str
    first: datetime
    last: datetime
    stills: int
    reid: Any = None
    colors: Any = None
    example: str = ""
    faces: int = 0


@dataclass
class Step:
    track: Track
    likeness: float
    gap_s: float | None


@dataclass
class Topology:
    links: dict[tuple[str, str], tuple[float, float]] = field(default_factory=dict)
    unlinked_most_s: float = UNLINKED_MOST_S
    same_camera_most_s: float = SAME_CAMERA_MOST_S

    @classmethod
    def read(cls, path: str | Path | None) -> Topology:
        if path is None:
            return cls()
        try:
            told = json.loads(Path(path).expanduser().read_text())
        except (OSError, ValueError) as error:
            raise WatchError(f"cannot read the topology at {path}: {error}") from error
        return cls.from_dict(told)

    @classmethod
    def from_dict(cls, told: dict[str, Any]) -> Topology:
        links = {}
        for link in told.get("links", []):
            a, b = link["cameras"]
            bounds = (float(link.get("least_s", 0)), float(link.get("most_s", UNLINKED_MOST_S)))
            links[(a, b)] = links[(b, a)] = bounds
        return cls(links, float(told.get("unlinked_most_s", UNLINKED_MOST_S)),
                   float(told.get("same_camera_most_s", SAME_CAMERA_MOST_S)))

    def reachable(self, a: str, b: str, gap_s: float) -> bool:
        """Whether someone last seen on `a` could be seen on `b` `gap_s` later."""
        if a == b:
            return 0 <= gap_s <= self.same_camera_most_s
        if (a, b) in self.links:
            least, most = self.links[(a, b)]
            return least <= gap_s <= most
        return 0 <= gap_s <= self.unlinked_most_s


def likeness(a: Track, b: Track) -> tuple[float, str]:
    """How alike two tracks look, and by which numbers."""
    import numpy as np

    if a.reid is not None and b.reid is not None:
        return float(np.dot(a.reid, b.reid)), "reid"
    if a.colors is not None and b.colors is not None:
        return float(np.dot(a.colors, b.colors)), "colors"
    return 0.0, "none"


def _alike_enough(score: float, by: str, like_reid: float, like_colors: float) -> bool:
    return score >= (like_reid if by == "reid" else like_colors if by == "colors" else 2.0)


def tracks_between(since: datetime, until: datetime) -> list[Track]:
    """Every track of a person seen between two moments, with its mean look.

    Each camera's own look (its light, its walls, its angle) is taken out first:
    the mean of every person it saw in the day around is subtracted from each
    sighting before tracks are compared. Without that, two strangers on one
    camera look more alike than one person on two. A camera that saw fewer than
    `LEAST_TO_CENTER` tracks is compared as it is: its mean would be its people.
    """
    import numpy as np

    cur = db.cursor()
    cur.execute(
        """SELECT c.slug, avg(s.reid)::text, avg(s.appearance)::text, count(DISTINCT s.track_no)
             FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
             JOIN media_watch.cameras c ON c.id = f.camera_id
            WHERE s.kind = 'person' AND f.seen_at >= %s AND f.seen_at <= %s GROUP BY c.slug""",
        (since - timedelta(hours=12), until + timedelta(hours=12)))
    means = {slug: (vector(reid), vector(colours)) for slug, reid, colours, seen in cur.fetchall()
             if seen >= LEAST_TO_CENTER}
    cur.execute(
        """SELECT s.track_no, c.slug, min(f.seen_at), max(f.seen_at), count(DISTINCT f.asset_id),
                  array_agg(s.reid::text) FILTER (WHERE s.reid IS NOT NULL),
                  array_agg(s.appearance::text) FILTER (WHERE s.appearance IS NOT NULL),
                  (array_agg(a.path ORDER BY s.w * s.h DESC))[1],
                  (SELECT count(*) FROM media_image.faces x WHERE x.asset_id = ANY(array_agg(s.asset_id)) AND x.clear)
             FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
             JOIN media_watch.cameras c ON c.id = f.camera_id JOIN media.assets a ON a.id = f.asset_id
            WHERE s.kind = 'person' AND s.track_no IS NOT NULL AND f.seen_at >= %s AND f.seen_at <= %s
            GROUP BY s.track_no, c.slug ORDER BY min(f.seen_at)""", (since, until))

    def mean(texts: Any, camera_mean: Any) -> Any:
        if not texts:
            return None
        rows = np.stack([vector(t) for t in texts])
        if camera_mean is not None:
            rows = rows - camera_mean
        rows = rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-6)
        m = rows.mean(axis=0)
        return m / (np.linalg.norm(m) or 1.0)

    return [Track(r[0], r[1], r[2], r[3], r[4], mean(r[5], means.get(r[1], (None, None))[0]),
                  mean(r[6], means.get(r[1], (None, None))[1]), r[7] or "", r[8] or 0)
            for r in cur.fetchall()]


def start_of(which: str) -> tuple[int, datetime]:
    """The track a trace starts from, and when it was seen: track:N, or a sighting's id."""
    cur = db.cursor()
    kind, _, rest = which.partition(":")
    if kind == "track" and rest.isdigit():
        cur.execute("""SELECT s.track_no, min(f.seen_at) FROM media_watch.sightings s
                         JOIN media_watch.frames f ON f.asset_id = s.asset_id
                        WHERE s.track_no = %s AND s.kind = 'person' GROUP BY 1""", (int(rest),))
    else:
        cur.execute("""SELECT s.track_no, f.seen_at FROM media_watch.sightings s
                         JOIN media_watch.frames f ON f.asset_id = s.asset_id
                        WHERE s.id::text = %s AND s.kind = 'person'""", (which,))
    row = cur.fetchone()
    if not row or row[0] is None:
        raise WatchError(f"no person's track {which!r}; a trace starts from track:N or a sighting's id "
                         "(`media watch timeline` lists them)")
    return row[0], row[1]


def path(start: Track, candidates: list[Track], topology: Topology, *,
         like_reid: float = LIKE_REID, like_colors: float = LIKE_COLORS) -> list[Step]:
    """The tracks `start`'s person most likely left, in time order.

    The trace grows from the track picked. A track joins when it could have been
    reached from, or could have led to, a track already in it (by the topology
    and the time between), and it looks like them: half by its likeness to the
    track picked, half by its likeness to the best such neighbour. So a person
    is followed through a camera that saw them badly, as long as the cameras
    either side saw them well. One person is never on one camera twice at once.
    """
    chosen: list[Step] = [Step(start, 1.0, None)]

    def clash(track: Track) -> bool:
        return any(s.track.camera == track.camera and s.track.first <= track.last and track.first <= s.track.last
                   for s in chosen)

    def link(a: Track, b: Track) -> float | None:
        """The seconds from one track to the other if a person could go between them, else None."""
        if a.first <= b.first:
            gap = (b.first - a.last).total_seconds()
            return gap if topology.reachable(a.camera, b.camera, gap) else None
        gap = (a.first - b.last).total_seconds()
        return gap if topology.reachable(b.camera, a.camera, gap) else None

    waiting = list(candidates)
    while True:
        best = None
        for track in waiting:
            if clash(track):
                continue
            to_start, by = likeness(start, track)
            neighbours = [(likeness(s.track, track)[0], gap) for s in chosen
                          if (gap := link(s.track, track)) is not None]
            if not neighbours:
                continue
            to_near, gap = max(neighbours)
            score = (to_start + to_near) / 2
            if not _alike_enough(score - (ONE_STILL_MARGIN if track.stills == 1 else 0.0), by, like_reid, like_colors):
                continue
            if best is None or score > best[0]:
                best = (score, track, gap)
        if best is None:
            break
        score, track, gap = best
        chosen.append(Step(track, score, gap))
        waiting.remove(track)
    return sorted(chosen, key=lambda s: s.track.first)


def trace(which: str, *, topology: Topology | None = None, within: timedelta = WITHIN,
          like_reid: float = LIKE_REID, like_colors: float = LIKE_COLORS) -> list[Step]:
    """One person's path across cameras, from one of their tracks, in time order."""
    number, moment = start_of(which)
    every = tracks_between(moment - within, moment + within)
    start = next((t for t in every if t.number == number), None)
    if start is None:
        raise WatchError(f"track {number} has no person in it")
    return path(start, [t for t in every if t.number != number], topology or Topology(),
                like_reid=like_reid, like_colors=like_colors)
