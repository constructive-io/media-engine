"""Look at stills: the people and vehicles in each, how they look, their plates, and the faces.

Each still is looked at once by the `detection` slot. Every person and vehicle
it finds becomes a sighting, with its box and its appearance (the
`appearance` slot). A vehicle big enough is cut out and read by the `reading`
slot, and what reads like a number plate becomes a sighting of its own.

Faces are not found here: the stills are image assets, so `faces.store` finds,
groups and suggests them exactly as it does a photograph's, and each still's
moment is written as when its photograph was taken.
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import adapters, db
from ..settings import Settings
from . import PEOPLE, VEHICLES, WatchError, as_vector

#: How sure the detector must be of a person or a vehicle.
CONFIDENCE = 0.4
#: A vehicle is read for a plate only when its box is at least this many pixels across.
PLATE_PIXELS = 160
#: What a number plate reads as, once spaces, dots and dashes are taken out:
#: letters and digits, with at least one of each, from four to eight long.
PLATE = re.compile(r"^(?=.*\d)(?=.*[A-Z])[A-Z0-9]{4,8}$")
BATCH = 8


@dataclass
class Looked:
    stills: int = 0
    people: int = 0
    vehicles: int = 0
    plates: int = 0
    faces: int = 0
    clear_faces: int = 0
    failed: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def unlooked(cameras: Sequence[Any] = (), since: datetime | None = None, until: datetime | None = None,
             *, model: str, again: bool = False, assets: Sequence[Any] | None = None) -> list[tuple[Any, str]]:
    """The stills (asset id, path) not yet looked at by `model`, in time order."""
    cur = db.cursor()
    cur.execute(
        """SELECT f.asset_id, a.path FROM media_watch.frames f JOIN media.assets a ON a.id = f.asset_id
            WHERE (cardinality(%s::uuid[]) = 0 OR f.camera_id = ANY(%s::uuid[]))
              AND (%s::timestamptz IS NULL OR f.seen_at >= %s::timestamptz)
              AND (%s::timestamptz IS NULL OR f.seen_at < %s::timestamptz)
              AND (%s OR f.looked_at IS NULL OR f.model IS DISTINCT FROM %s)
              AND (%s::uuid[] IS NULL OR f.asset_id = ANY(%s::uuid[]))
            ORDER BY f.seen_at""",
        (list(map(str, cameras)), list(map(str, cameras)), since, since, until, until, again, model,
         None if assets is None else list(map(str, assets)), None if assets is None else list(map(str, assets))),
    )
    return cur.fetchall()


def plate_text(text: str) -> str | None:
    """What a line read off a vehicle says, if it reads like a number plate."""
    cleaned = re.sub(r"[^A-Z0-9]", "", text.upper())
    return cleaned if PLATE.match(cleaned) else None


def look(cameras: Sequence[Any] = (), since: datetime | None = None, until: datetime | None = None, *,
         again: bool = False, detector: Any = None, describer: Any = None, reid: Any = None, reader: Any = None,
         plates: bool = True, faces: bool = True, confidence: float = CONFIDENCE,
         settings: Settings | None = None, assets: Sequence[Any] | None = None,
         progress: Callable[[int, int], None] | None = None) -> Looked:
    """Look at every still not yet looked at, of the cameras given (by id) or all, and keep what is seen."""
    from PIL import Image

    from ..detection import detector as chosen_detector

    settings = settings or Settings.from_env()
    detector = detector or chosen_detector(settings=settings)
    describer = describer or adapters.get("appearance", "colors", settings=settings)
    result = Looked()
    if reid is None:
        # The learned describer, unless the settings name another or none (CONSTRUCTIVE_MEDIA_ADAPTER_APPEARANCE).
        chosen = settings.adapter("appearance") or "clip"
        if chosen not in ("colors", "none"):
            try:
                reid = adapters.get("appearance", chosen, settings=settings)
            except Exception as error:  # noqa: BLE001 - no learned model costs following, not the run
                result.notes.append(f"no learned appearance model: {error}")
    if plates and reader is None:
        try:
            from ..reading import reader as chosen_reader

            reader = chosen_reader()
        except Exception as error:  # noqa: BLE001 - a missing reader costs plates, not the run
            result.notes.append(f"plates are not read: {error}")
            reader = None
    todo = unlooked(cameras, since, until, model=detector.model, again=again, assets=assets)
    for begin in range(0, len(todo), BATCH):
        batch = todo[begin:begin + BATCH]
        try:
            found = detector.detect([Path(path) for _, path in batch], confidence)
        except Exception as error:  # noqa: BLE001
            result.failed.append(f"{len(batch)} stills: {error}")
            continue
        for (asset_id, path), detections in zip(batch, found):
            try:
                with Image.open(path) as opened:
                    image = opened.convert("RGB")
            except OSError as error:
                result.failed.append(f"{Path(path).name}: {error}")
                continue
            rows = []
            for d in detections:
                kind = "person" if d.label in PEOPLE else "vehicle" if d.label in VEHICLES else None
                if kind is None or d.w <= 0 or d.h <= 0:
                    continue
                x, y = max(d.cx - d.w / 2, 0.0), max(d.cy - d.h / 2, 0.0)
                w, h = min(d.w, 1.0 - x), min(d.h, 1.0 - y)
                rows.append((kind, d.label, x, y, w, h, d.confidence))
            numbers = describer.describe(image, [row[2:6] for row in rows]) if rows else []
            learned: list[Any] = [None] * len(rows)
            people = [i for i, row in enumerate(rows) if row[0] == "person"]
            if reid is not None and people:
                try:
                    for i, v in zip(people, reid.describe(image, [rows[i][2:6] for i in people])):
                        learned[i] = v
                except Exception as error:  # noqa: BLE001
                    result.notes.append(f"the learned appearance model failed: {error}")
                    reid = None
            plate_rows = _plates(image, rows, reader) if reader is not None else []
            with db.transaction():
                cur = db.cursor()
                cur.execute("DELETE FROM media_watch.sightings WHERE asset_id = %s AND model IN (%s, %s)",
                            (asset_id, detector.model, _reading_model(reader)))
                for row, vector, other in zip(rows, numbers, learned):
                    cur.execute(
                        """INSERT INTO media_watch.sightings
                             (asset_id, kind, label, x, y, w, h, score, model, appearance, appearance_model,
                              reid, reid_model)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s,%s::vector,%s)""",
                        (asset_id, *row, detector.model, as_vector(vector), describer.model,
                         as_vector(other) if other is not None else None,
                         reid.model if other is not None else None))
                for text, x, y, w, h, score in plate_rows:
                    cur.execute(
                        """INSERT INTO media_watch.sightings (asset_id, kind, label, x, y, w, h, score, model)
                           VALUES (%s,'plate',%s,%s,%s,%s,%s,%s,%s)""",
                        (asset_id, text, x, y, w, h, score, _reading_model(reader)))
                cur.execute("UPDATE media_watch.frames SET looked_at = now(), model = %s WHERE asset_id = %s",
                            (detector.model, asset_id))
            result.stills += 1
            result.people += sum(row[0] == "person" for row in rows)
            result.vehicles += sum(row[0] == "vehicle" for row in rows)
            result.plates += len(plate_rows)
        if progress:
            progress(min(begin + BATCH, len(todo)), len(todo))
    if faces and todo:
        _faces(todo, result, settings)
    return result


def _reading_model(reader: Any) -> str:
    if reader is None:
        return "reading:none"
    return f"reading:{getattr(reader, 'name', 'reader')}:{getattr(reader, 'model', '')}"


def _plates(image: Any, rows: list[tuple], reader: Any) -> list[tuple]:
    """The plates read off the vehicles in one still: text and box (as shares of the still) and how sure."""
    width, height = image.size
    found = []
    for kind, _, x, y, w, h, _ in rows:
        if kind != "vehicle" or w * width < PLATE_PIXELS:
            continue
        box = (round(x * width), round(y * height), round((x + w) * width), round((y + h) * height))
        crop = image.crop(box)
        if crop.size[0] < 640:
            scale = 640 / crop.size[0]
            crop = crop.resize((640, max(1, round(crop.size[1] * scale))))
        with tempfile.NamedTemporaryFile(suffix=".png") as handle:
            crop.save(handle.name)
            try:
                reading = reader.read(Path(handle.name))
            except Exception:  # noqa: BLE001, S112 - one unreadable vehicle is not the run's
                continue
        for line in reading.lines:
            text = plate_text(line.text)
            if not text:
                continue
            lx, ly, lw, lh = line.box or (0.0, 0.0, 1.0, 1.0)
            found.append((text, x + lx * w, y + ly * h, max(lw * w, 1e-6), max(lh * h, 1e-6),
                          line.confidence))
    return found


def _faces(todo: list[tuple[Any, str]], result: Looked, settings: Settings) -> None:
    """Find the faces in the stills just looked at, as photographs' are, and say when each was taken."""
    from ..faces import finder as face_finder
    from ..faces import store

    try:
        using = face_finder(settings=settings)
        ids = [str(asset_id) for asset_id, _ in todo]
        cur = db.cursor()
        cur.execute(
            """SELECT a.id, a.path FROM media.assets a LEFT JOIN media_image.photos p ON p.asset_id = a.id
                WHERE a.id = ANY(%s::uuid[]) AND (p.looked_at IS NULL OR p.model IS DISTINCT FROM %s)""",
            (ids, using.model))
        waiting = cur.fetchall()
        for asset_id, path in waiting:
            looked = store.look("^" + re.escape(path) + "$", using=using, settings=settings)
            for item in looked:
                if item.error:
                    result.failed.append(f"{item.name}: {item.error}")
        cur.execute(
            """UPDATE media_image.photos p SET taken_at = f.seen_at::timestamp, taken_precision = 'time',
                      taken_source = 'camera', updated_at = now()
                 FROM media_watch.frames f WHERE f.asset_id = p.asset_id AND p.asset_id = ANY(%s::uuid[])
                  AND p.taken_source IS DISTINCT FROM 'person'""", (ids,))
        cur.execute(
            """SELECT count(*), count(*) FILTER (WHERE clear) FROM media_image.faces
                WHERE asset_id = ANY(%s::uuid[]) AND embedding IS NOT NULL""", (ids,))
        result.faces, result.clear_faces = cur.fetchone()
        if store.models():
            store.group()
            store.suggest()
    except WatchError:
        raise
    except Exception as error:  # noqa: BLE001 - no face finder costs faces, not the run
        result.notes.append(f"faces were not looked for: {error}")
