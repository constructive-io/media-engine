"""Outlines: a picture told apart pixel by pixel, drawn as the shapes it holds.

A grid of labels is too much to keep and nothing a map or a scene can use.
Here it is made coarse (one label for each square of `cell` pixels, the one
most of them have), the edge of each name's ground is walked into rings, the
stair steps the squares leave are straightened, and what is too small to be
anything is left out. What comes back is GeoJSON: a polygon, with its holes,
for each patch of each name.

Places are shares of the picture, across and down from its top left corner,
or longitude and latitude when the picture's corners are given as `bbox`
(west, south, east, north), as they are for a picture taken from above.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from . import NOTHING, SegmentationError

Ring = list[tuple[float, float]]

#: Metres to a degree of latitude, near enough for the area of a city block.
DEGREE_M = 111_320.0


def coarse(labels: Any, cell: int) -> Any:
    """`labels` with one label for each square of `cell` pixels: the one most of its pixels have."""
    import numpy as np

    if cell < 1:
        raise SegmentationError(f"a cell is a square of 1 pixel or more a side, not {cell}")
    tall, wide = labels.shape
    rows, columns = math.ceil(tall / cell), math.ceil(wide / cell)
    padded = np.full((rows * cell, columns * cell), NOTHING - 1, dtype=np.int64)
    padded[:tall, :wide] = labels
    blocks = padded.reshape(rows, cell, columns, cell).transpose(0, 2, 1, 3).reshape(rows, columns, cell * cell)
    most = np.full((rows, columns), NOTHING, dtype=np.int64)
    count = np.zeros((rows, columns), dtype=np.int64)
    for label in np.unique(labels):
        votes = (blocks == label).sum(axis=-1)
        most[votes > count] = label
        count = np.maximum(count, votes)
    return most


def settled(grid: Any, passes: int = 1) -> Any:
    """`grid` with each square given the label most of it and the eight around it have, so lone squares go."""
    import numpy as np

    for _ in range(passes):
        edged = np.pad(grid, 1, mode="edge")
        tall, wide = grid.shape
        around = np.stack([edged[down:down + tall, across:across + wide] for down in range(3) for across in range(3)])
        most, count = grid.copy(), np.zeros(grid.shape, dtype=np.int64)
        for label in np.unique(grid):
            votes = (around == label).sum(axis=0) * 2 + (grid == label)   # a tie stays as it was
            most[votes > count] = label
            count = np.maximum(count, votes)
        grid = most
    return grid


def rings(mask: Any) -> list[Ring]:
    """The edge of the squares that are set in `mask`, walked into closed rings of corner points `(across, down)`.

    The set squares are kept on the right of the way walked, so a ring round a patch and a ring round a hole in
    it turn opposite ways. Squares that touch only at a corner are walked apart.
    """
    tall, wide = mask.shape
    leaving: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def is_set(row: int, column: int) -> bool:
        return 0 <= row < tall and 0 <= column < wide and bool(mask[row, column])

    for row in range(tall):
        for column in range(wide):
            if not mask[row, column]:
                continue
            for (down, across), start, end in (
                ((-1, 0), (column, row), (column + 1, row)),
                ((0, 1), (column + 1, row), (column + 1, row + 1)),
                ((1, 0), (column + 1, row + 1), (column, row + 1)),
                ((0, -1), (column, row + 1), (column, row)),
            ):
                if not is_set(row + down, column + across):
                    leaving.setdefault(start, []).append(end)
    walked: list[Ring] = []
    while leaving:
        first = next(iter(leaving))
        ring, at, heading = [first], first, None
        while True:
            ends = leaving[at]
            if len(ends) > 1 and heading is not None:
                turn = (-heading[1], heading[0])   # towards the set squares
                ends.sort(key=lambda end: (end[0] - at[0], end[1] - at[1]) != turn)
            end = ends.pop(0)
            if not ends:
                del leaving[at]
            heading, at = (end[0] - at[0], end[1] - at[1]), end
            if at == first:
                break
            ring.append(at)
        walked.extend([(float(x), float(y)) for x, y in loop] for loop in _loops(ring))
    return walked


def _loops(ring: list[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """A ring that comes back to a corner it has been at, as the rings it is made of, none touching itself.

    A hole that touches the outside of its patch at one corner is walked in one go with the outside.
    """
    loops, way, seen = [], [], {}
    for point in ring:
        if point in seen:
            start = seen[point]
            loops.append(way[start:])
            for gone in way[start + 1:]:
                del seen[gone]
            del way[start + 1:]
        else:
            seen[point] = len(way)
            way.append(point)
    return [way, *loops]


def area(ring: Sequence[tuple[float, float]]) -> float:
    """The ground a ring holds, signed by the way it turns."""
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], ring[0]])) / 2.0


def inside(point: tuple[float, float], ring: Sequence[tuple[float, float]]) -> bool:
    """Whether a point is within a ring."""
    x, y = point
    within = False
    for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], ring[0]]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            within = not within
    return within


def straightened(ring: Ring, slack: float) -> Ring:
    """A ring with the points left out that lie within `slack` of the line between the ones kept."""
    if len(ring) < 5 or slack <= 0:
        return ring
    far = max(range(len(ring)), key=lambda at: math.dist(ring[0], ring[at]))
    return _line(ring[:far + 1], slack)[:-1] + _line([*ring[far:], ring[0]], slack)[:-1]


def _line(points: Ring, slack: float) -> Ring:
    keep = [0, len(points) - 1]
    spans = [(0, len(points) - 1)]
    while spans:
        first, last = spans.pop()
        (x0, y0), (x1, y1) = points[first], points[last]
        length = math.hypot(x1 - x0, y1 - y0) or 1.0
        worst, at = 0.0, None
        for between in range(first + 1, last):
            x, y = points[between]
            off = abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / length
            if off > worst:
                worst, at = off, between
        if at is not None and worst > slack:
            keep.append(at)
            spans += [(first, at), (at, last)]
    return [points[at] for at in sorted(keep)]


def patches(grid: Any, label: int, smallest: float = 4.0, slack: float = 0.75) -> list[list[Ring]]:
    """Each patch of one label in `grid` as its ring and the rings of its holes, in squares of the grid.

    A patch or a hole of fewer than `smallest` squares is left out.
    """
    walked = rings(grid == label)
    # In a picture, where down is more, a ring with the set squares on its right holds a ground counted above zero.
    outers = sorted((ring for ring in walked if area(ring) >= smallest), key=area)
    found: list[list[Ring]] = [[ring] for ring in outers]
    for hole in (ring for ring in walked if area(ring) <= -smallest):
        middle = _within(hole)
        for patch in found:   # smallest first: a hole belongs to the tightest ring round it
            if inside(middle, patch[0]):
                patch.append(hole)
                break
    kept = []
    for patch in found:
        outer, *holes = (straightened(ring, slack) for ring in patch)
        if len(outer) >= 3:
            kept.append([outer, *(hole for hole in holes if len(hole) >= 3)])
    return kept


def _within(hole: Ring) -> tuple[float, float]:
    """A point just outside a hole's first edge: within the patch the hole is in."""
    (x0, y0), (x1, y1) = hole[0], hole[1]
    # The set squares are on the right of the way walked.
    return (x0 + x1) / 2 - (y1 - y0) * 0.5, (y0 + y1) / 2 + (x1 - x0) * 0.5


def geojson(labels: Any, names: Sequence[str], *, cell: int = 8, smallest: float = 4.0, slack: float = 0.75,
            settle: int = 1, bbox: Sequence[float] | None = None) -> dict[str, Any]:
    """A picture's labels as a GeoJSON FeatureCollection: a polygon for each patch of each name.

    `labels` is `tall x wide`, each pixel a place in `names` or `NOTHING`. Each feature carries its `name` and
    the `share` of the picture it covers, and with `bbox` its `area_m2`.
    """
    tall, wide = labels.shape
    if bbox is not None:
        if len(bbox) != 4 or not bbox[0] < bbox[2] or not bbox[1] < bbox[3]:
            raise SegmentationError("the picture's corners are west, south, east, north, in degrees, as "
                                    "-122.419,37.7783,-122.4162,37.7805")
        west, south, east, north = bbox
        metres = (east - west) * DEGREE_M * math.cos(math.radians((south + north) / 2)) * (north - south) * DEGREE_M

    def shared(point: tuple[float, float]) -> tuple[float, float]:
        return min(point[0] * cell / wide, 1.0), min(point[1] * cell / tall, 1.0)

    def placed(point: tuple[float, float]) -> list[float]:
        across, down = shared(point)
        if bbox is None:
            return [round(across, 5), round(down, 5)]
        return [round(west + across * (east - west), 7), round(north - down * (north - south), 7)]

    grid = settled(coarse(labels, cell), settle)
    features = []
    for label, name in enumerate(names):
        for number, patch in enumerate(patches(grid, label, smallest, slack), start=1):
            # Measured as drawn: a cell at the far edges may be only partly in the picture.
            share = sum(area([shared(point) for point in ring]) for ring in patch)
            drawn = []
            for ring in patch:
                points = [placed(point) for point in ring]
                # A patch is walked with the clock; on a map GeoJSON has it turn against, and its holes with.
                if bbox is not None:
                    points.reverse()
                drawn.append([*points, points[0]])
            properties: dict[str, Any] = {"name": name, "share": round(share, 5)}
            if bbox is not None:
                properties["area_m2"] = round(share * metres, 1)
            features.append({
                "type": "Feature", "id": f"{name.replace(' ', '-')}.{number}", "properties": properties,
                "geometry": {"type": "Polygon", "coordinates": drawn},
            })
    collection: dict[str, Any] = {"type": "FeatureCollection", "features": features}
    if bbox is not None:
        collection["bbox"] = [float(value) for value in bbox]
    return collection
