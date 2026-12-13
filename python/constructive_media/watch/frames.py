"""Stills from a camera's clip, each an image asset with its camera and moment.

A clip is sampled at a steady rate (one still a second by default). Each still
is written as a JPEG named for its camera and moment, kept where the caller
says (never in a repository), and put on record twice: as an image asset, so
that faces are found in it as in any photograph, and as a frame of its camera.
"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .. import db, ffmpeg
from . import Camera, WatchError


def still_name(camera: Camera, moment: datetime) -> str:
    """Where a still goes under the stills folder: by camera and day, named for its moment in UTC."""
    stamp = moment.astimezone(UTC)
    return f"{camera.slug}/{stamp:%Y-%m-%d}/{camera.slug}-{stamp:%Y%m%dT%H%M%S}{stamp.microsecond // 1000:03d}Z.jpg"


def sample(clip: Path, camera: Camera, start: datetime, into: Path, *, fps: float = 1.0,
           project: str | None = None) -> list[Any]:
    """Take stills from a clip that began at `start`, keep them under `into`, and put them on record.

    Returns the asset ids of the stills, in time order.
    """
    if fps <= 0:
        raise WatchError("stills are taken at a rate above nothing a second")
    work = Path(tempfile.mkdtemp(prefix="watch-"))
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", clip,
                   "-vf", f"fps={fps:.6f}", "-q:v", "3", work / "%06d.jpg")
        made = sorted(work.glob("*.jpg"))
        ids = []
        for number, file in enumerate(made):
            # The fps filter's first frame is the picture at the start, the next 1/fps later, and so on.
            moment = start + timedelta(seconds=number / fps)
            target = into / still_name(camera, moment)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(file), target)
            ids.append(register(target, camera, moment, project=project))
        return ids
    finally:
        shutil.rmtree(work, ignore_errors=True)


def register(path: Path, camera: Camera, moment: datetime, *, project: str | None = None) -> Any:
    """Put one still on record as an image asset and a frame of its camera. Returns its asset id."""
    from PIL import Image

    path = Path(path).resolve()
    with Image.open(path) as image:
        width, height = image.size
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    # Two stills of an empty room can be the same bytes; each is still a moment of its own.
    content = f"watch:{camera.slug}:{moment.timestamp():.3f}:{digest}"
    cur = db.cursor()
    cur.execute("SELECT id FROM media.assets WHERE path = %s", (str(path),))
    row = cur.fetchone()
    if row is None:
        cur.execute(
            """INSERT INTO media.assets (medium, path, content_hash, width, height, project, meta)
               VALUES ('image', %s, %s, %s, %s, %s, %s)
               ON CONFLICT (content_hash) DO UPDATE SET path = EXCLUDED.path
               RETURNING id""",
            (str(path), content, width, height, project, db.jsonb({"camera": camera.slug})),
        )
        row = cur.fetchone()
    cur.execute(
        """INSERT INTO media_watch.frames (asset_id, camera_id, seen_at, width, height)
           VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        (row[0], camera.id, moment, width, height),
    )
    return row[0]
