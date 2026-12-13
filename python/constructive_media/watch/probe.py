"""Probe stills handed over one by one, as a periodic runner's inbox does: put each on record, look at it,
and say what is in it, as data a caller can decide on.

A still comes with its camera and the moment it shows (a recorder's event snapshot, a single recorded
frame, or a picture someone dropped in). It is put on record like any other still (an image asset and a
frame of its camera), looked at by the same models as `look` (people, how each looks, faces), and what
was found is handed back: every person's box and how sure, every face's box, size, whether it is clear
enough to compare, and whose it is when a person named it or the engine suggests someone. Faces and
fingerprints stay in the database; nothing is decided here. What counts as worth a closer look is the
caller's own rule.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import db
from . import camera, frames, look, when


def moment_of(value: Any) -> datetime:
    """A moment given as seconds since 1970 or as a date and time."""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), UTC)
    return when(str(value))


def probe(stills: list[dict[str, Any]], *, faces: bool = True, plates: bool = False,
          confidence: float = look.CONFIDENCE) -> dict[str, Any]:
    """Put each still ({path, camera, at, key?}) on record, look at those not yet looked at, and report them."""
    ids, keys = [], []
    for still in stills:
        asset = frames.register(Path(still["path"]).expanduser(), camera(still["camera"]),
                                moment_of(still["at"]), project=still.get("project"))
        ids.append(asset)
        keys.append(still.get("key"))
    looked = look.look(assets=ids, faces=faces, plates=plates, confidence=confidence) if ids else look.Looked()
    cur = db.cursor()
    found = []
    for asset, key in zip(ids, keys):
        cur.execute("SELECT a.path, f.width, f.height, f.seen_at FROM media_watch.frames f "
                    "JOIN media.assets a ON a.id = f.asset_id WHERE f.asset_id = %s", (asset,))
        path, width, height, seen_at = cur.fetchone()
        cur.execute("""SELECT id, x, y, w, h, score, reid IS NOT NULL FROM media_watch.sightings
                        WHERE asset_id = %s AND kind = 'person' ORDER BY score DESC NULLS LAST""", (asset,))
        people = [{"sighting": str(r[0]), "box": [r[1], r[2], r[3], r[4]], "score": r[5], "reid": r[6]}
                  for r in cur.fetchall()]
        cur.execute("""SELECT x.id, x.x, x.y, x.w, x.h, x.score, x.pixels, x.clear, p.name, q.name, x.likeness,
                              x.group_no
                         FROM media_image.faces x
                         LEFT JOIN media.personas p ON p.id = x.persona_id
                         LEFT JOIN media.personas q ON q.id = x.suggested_id
                        WHERE x.asset_id = %s AND x.embedding IS NOT NULL AND NOT x.ignored
                        ORDER BY x.w DESC""", (asset,))
        seen_faces = [{"face": str(r[0]), "box": [r[1], r[2], r[3], r[4]], "score": r[5],
                       "pixels": r[6] if r[6] is not None else round(r[3] * width), "clear": r[7],
                       "named": r[8], "suggested": r[9], "likeness": r[10], "group": r[11]}
                      for r in cur.fetchall()]
        found.append({"key": key, "asset": str(asset), "path": path, "width": width, "height": height,
                      "at": seen_at.isoformat(), "people": people, "faces": seen_faces})
    return {"stills": found, "looked": looked.stills, "notes": looked.notes, "failed": looked.failed}
