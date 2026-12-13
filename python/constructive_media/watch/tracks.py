"""Following: one person or vehicle from still to still, and alike tracks across cameras.

`follow` links the sightings of one camera still by still: a sighting joins
the track whose last box it overlaps, or is near and looks like, if that was
seen no more than `gap_s` before. Every sighting is followed again each time,
so the numbers change; a name a person gave stays on its sightings.

`group` puts tracks of people that look alike (`appearance`) into one group,
on any camera, as a lead to check. Two tracks seen at the same time on the
same camera are never one person.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .. import db
from . import vector

#: The longest a person can go unseen on one camera and still be the same track.
GAP_S = 4.0
#: How much two boxes must overlap to be one person in consecutive stills.
OVERLAP = 0.2
#: How near (in shares of the frame) and how alike two boxes must be, if they do not overlap.
NEAR = 0.15
ALIKE = 0.8
#: How alike two tracks must look to be put in one group, by the colours and by the learned numbers.
LINK = 0.92
LINK_REID = 0.85


@dataclass
class _Track:
    number: int
    camera: Any
    kind: str
    box: tuple[float, float, float, float]
    last: datetime
    first: datetime
    vectors: list[Any]


def overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Intersection over union of two boxes given as left, top, width and height."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / (a[2] * a[3] + b[2] * b[3] - inter)


def _centre_distance(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return ((a[0] + a[2] / 2 - b[0] - b[2] / 2) ** 2 + (a[1] + a[3] / 2 - b[1] - b[3] / 2) ** 2) ** 0.5


def _cosine(a: Any, b: Any) -> float:
    import numpy as np

    if a is None or b is None:
        return 0.0
    return float(np.dot(a, b))


def link(rows: list[tuple], *, gap_s: float = GAP_S, least: float = OVERLAP, near: float = NEAR,
         alike: float = ALIKE) -> tuple[dict[Any, int], list[_Track]]:
    """Tracks for sightings given as (id, camera, kind, seen_at, box, appearance), in time order.

    Returns each sighting's track number and the tracks.
    """
    tracks: list[_Track] = []
    open_tracks: dict[tuple[Any, str], list[_Track]] = defaultdict(list)
    numbers: dict[Any, int] = {}
    by_moment: dict[tuple[Any, str, datetime], list[tuple]] = defaultdict(list)
    for row in rows:
        by_moment[(row[1], row[2], row[3])].append(row)
    for (camera, kind, moment), seen in sorted(by_moment.items(), key=lambda item: item[0][2]):
        live = [t for t in open_tracks[(camera, kind)] if (moment - t.last).total_seconds() <= gap_s]
        open_tracks[(camera, kind)] = live
        pairs = []
        for i, row in enumerate(seen):
            for track in live:
                o = overlap(row[4], track.box)
                if o >= least:
                    pairs.append((2.0 + o, i, track))
                elif _centre_distance(row[4], track.box) <= near and \
                        _cosine(row[5], track.vectors[-1] if track.vectors else None) >= alike:
                    pairs.append((1.0 + _cosine(row[5], track.vectors[-1]), i, track))
        taken_rows: set[int] = set()
        taken_tracks: set[int] = set()
        for _, i, track in sorted(pairs, key=lambda p: -p[0]):
            if i in taken_rows or track.number in taken_tracks:
                continue
            taken_rows.add(i)
            taken_tracks.add(track.number)
            row = seen[i]
            track.box, track.last = row[4], moment
            if row[5] is not None:
                track.vectors.append(row[5])
            numbers[row[0]] = track.number
        for i, row in enumerate(seen):
            if i in taken_rows:
                continue
            track = _Track(len(tracks) + 1, camera, kind, row[4], moment, moment,
                           [row[5]] if row[5] is not None else [])
            tracks.append(track)
            live.append(track)
            numbers[row[0]] = track.number
    return numbers, tracks


def follow(*, gap_s: float = GAP_S) -> int:
    """Follow every person and vehicle on record, still to still, on each camera. Returns how many tracks."""
    cur = db.cursor()
    cur.execute(
        """SELECT s.id, f.camera_id, s.kind, f.seen_at, s.x, s.y, s.w, s.h, s.appearance::text
             FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
            WHERE s.kind IN ('person', 'vehicle') ORDER BY f.seen_at""")
    rows = [(r[0], r[1], r[2], r[3], (r[4], r[5], r[6], r[7]), vector(r[8])) for r in cur.fetchall()]
    numbers, tracks = link(rows, gap_s=gap_s)
    with db.transaction():
        cur = db.cursor()
        cur.execute("UPDATE media_watch.sightings SET track_no = NULL, group_no = NULL WHERE track_no IS NOT NULL")
        by_track: dict[int, list[str]] = defaultdict(list)
        for sighting, number in numbers.items():
            by_track[number].append(str(sighting))
        for number, ids in by_track.items():
            cur.execute("UPDATE media_watch.sightings SET track_no = %s WHERE id = ANY(%s::uuid[])", (number, ids))
    return len(tracks)


def group(*, link_at: float | None = None) -> list[int]:
    """Put the tracks of people that look alike into groups, across cameras. Returns the groups' sizes in tracks."""
    import numpy as np

    cur = db.cursor()
    cur.execute(
        """SELECT s.track_no, f.camera_id, min(f.seen_at), max(f.seen_at),
                  array_agg(s.appearance::text), array_agg(s.reid::text) FILTER (WHERE s.reid IS NOT NULL)
             FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
            WHERE s.kind = 'person' AND s.track_no IS NOT NULL AND s.appearance IS NOT NULL
            GROUP BY s.track_no, f.camera_id ORDER BY s.track_no""")
    rows = cur.fetchall()
    # The learned numbers when every track has them; the colours otherwise.
    learned = bool(rows) and all(row[5] for row in rows)
    tracks = []
    for number, camera, first, last, colours, reid in rows:
        vectors = reid if learned else colours
        mean = np.mean([vector(v) for v in vectors], axis=0)
        tracks.append((number, camera, first, last, mean / (np.linalg.norm(mean) or 1.0)))
    sizes = clusters(tracks, link_at if link_at is not None else LINK_REID if learned else LINK)
    with db.transaction():
        cur = db.cursor()
        cur.execute("UPDATE media_watch.sightings SET group_no = NULL WHERE group_no IS NOT NULL")
        for group_no, members in enumerate(sizes, 1):
            cur.execute("UPDATE media_watch.sightings SET group_no = %s WHERE track_no = ANY(%s::int[])",
                        (group_no, members))
    return [len(members) for members in sizes]


def clusters(tracks: list[tuple], link_at: float) -> list[list[int]]:
    """Groups of two or more tracks (number, camera, first, last, unit vector), largest first.

    The likeliest pairs are joined first; two groups are never joined if that
    would put two tracks seen at once on one camera in the same group.
    """
    import numpy as np

    if len(tracks) < 2:
        return []
    matrix = np.stack([t[4] for t in tracks])
    likeness = matrix @ matrix.T
    parent = list(range(len(tracks)))
    members: dict[int, list[int]] = {i: [i] for i in range(len(tracks))}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def clash(a: list[int], b: list[int]) -> bool:
        return any(tracks[i][1] == tracks[j][1] and tracks[i][2] <= tracks[j][3] and tracks[j][2] <= tracks[i][3]
                   for i in a for j in b)

    pairs = [(likeness[i, j], i, j) for i in range(len(tracks)) for j in range(i + 1, len(tracks))
             if likeness[i, j] >= link_at]
    for _, i, j in sorted(pairs, key=lambda p: -p[0]):
        a, b = root(i), root(j)
        if a == b or clash(members[a], members[b]):
            continue
        parent[b] = a
        members[a] += members.pop(b)
    groups = [sorted(tracks[i][0] for i in m) for m in members.values() if len(m) > 1]
    return sorted(groups, key=lambda g: (-len(g), g[0]))
