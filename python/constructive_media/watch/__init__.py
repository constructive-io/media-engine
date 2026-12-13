"""Watch: cameras that record a place, and who and what they saw.

Footage from fixed cameras is a pile of hours nobody will ever watch. Here it
becomes rows that answer questions:

- `sources`     where a camera's recordings come from: clips handed over as
                files, or a recorder asked for a stretch of time (`frigate`).
- `frames`      stills taken from a clip at a steady rate, each an image asset
                with its camera and the moment it shows.
- `look`        the people and vehicles in each still, each with how it looks
                (`appearance`), the plates on the vehicles (`plates`), and the
                faces, found and grouped by `faces.store` exactly as a
                photograph's are.
- `tracks`      one person or vehicle followed from still to still on a
                camera, and the tracks that look alike grouped across cameras.
- `seen`        where and when someone was seen, a timeline of a stretch of
                time, and an export of the stills and clips of an incident.

Nothing here knows anyone until a person names them. A group, a track or a
face's likeness is a lead for a person to check, never an identification.
What a place does with it (who may see it, what counts as odd, how long it is
kept) is that place's, and is not decided here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from .. import db


class WatchError(LookupError):
    """A camera, a stretch of footage or a recorder that was asked for is not there, or cannot be used."""


#: What a detector calls a person, and the vehicles followed here, by the names COCO gives them.
PEOPLE = frozenset({"person"})
VEHICLES = frozenset({"car", "truck", "bus", "motorcycle", "bicycle"})


@dataclass(frozen=True)
class Camera:
    id: Any
    slug: str
    name: str | None = None
    source: str = "files"
    source_name: str | None = None
    meta: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @property
    def called(self) -> str:
        """What its recorder calls it."""
        return self.source_name or self.slug


_COLUMNS = "id, slug, name, source, source_name, meta"


def _camera(row: Any) -> Camera:
    return Camera(row[0], row[1], row[2], row[3], row[4], dict(row[5] or {}))


def ready() -> None:
    """Fail with what to do if the schemas this needs are not deployed: media-watch, and media-image for faces."""
    cur = db.cursor()
    cur.execute("SELECT to_regclass('media_watch.frames') IS NOT NULL, to_regclass('media_image.faces') IS NOT NULL")
    watching, faces = cur.fetchone()
    missing = [name for name, there in (("media-watch", watching), ("media-image", faces)) if not there]
    if missing:
        raise WatchError(f"deploy {' and '.join(missing)} into this database first: "
                         + "; ".join(f"pgpm deploy --database NAME --yes --package {name}" for name in missing))


def cameras(slugs: list[str] | tuple[str, ...] | None = None) -> list[Camera]:
    """The cameras named, in the order named, or every camera by slug."""
    cur = db.cursor()
    cur.execute(f"SELECT {_COLUMNS} FROM media_watch.cameras ORDER BY slug")
    every = [_camera(row) for row in cur.fetchall()]
    if not slugs:
        return every
    by_slug = {camera.slug: camera for camera in every}
    missing = [slug for slug in slugs if slug not in by_slug]
    if missing:
        known = ", ".join(by_slug) or "none yet; add one with `media watch camera`"
        raise WatchError(f"no camera called {', '.join(missing)} (cameras: {known})")
    return [by_slug[slug] for slug in slugs]


def camera(slug: str) -> Camera:
    return cameras([slug])[0]


def keep_camera(slug: str, *, name: str | None = None, source: str | None = None,
                source_name: str | None = None, meta: dict[str, Any] | None = None) -> Camera:
    """Add a camera, or change what is said of one. What is not given is left as it was."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug):
        raise WatchError(f"a camera's slug is lower-case letters, digits, - and _: not {slug!r}")
    cur = db.cursor()
    cur.execute(
        f"""INSERT INTO media_watch.cameras AS c (slug, name, source, source_name, meta)
            VALUES (%s, %s, coalesce(%s, 'files'), %s, coalesce(%s, '{{}}'::jsonb))
            ON CONFLICT (slug) DO UPDATE SET
              name = coalesce(EXCLUDED.name, c.name),
              source = coalesce(%s, c.source),
              source_name = coalesce(EXCLUDED.source_name, c.source_name),
              meta = c.meta || coalesce(%s, '{{}}'::jsonb)
            RETURNING {_COLUMNS}""",
        (slug, name, source, source_name, db.jsonb(meta) if meta is not None else None,
         source, db.jsonb(meta) if meta is not None else None),
    )
    return _camera(cur.fetchone())


_AGO = re.compile(r"^-?(\d+(?:\.\d+)?)\s*(s|m|h|d)$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def when(text: str | datetime | None, *, now: datetime | None = None) -> datetime | None:
    """A moment from the command line: `now`, a time ago (`15m`, `-2h`, `3d`) or a date and time.

    A date and time with no zone is read in this machine's zone. What comes
    back always has its zone.
    """
    if text is None or isinstance(text, datetime):
        return text if text is None or text.tzinfo else text.astimezone()
    now = now or datetime.now(UTC).astimezone()
    text = text.strip()
    if text == "now":
        return now
    if match := _AGO.match(text):
        return now - timedelta(**{_UNITS[match.group(2)]: float(match.group(1))})
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as error:
        raise WatchError(f"cannot read {text!r} as a time: say now, 15m, 2h, 3d or 2026-01-31T18:00") from error
    return moment if moment.tzinfo else moment.astimezone()


def said(moment: datetime) -> str:
    """A moment as this machine's clock shows it, with its zone."""
    return moment.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def vector(text: Any) -> Any:
    """A pgvector value as numpy, whatever form the driver gives it in."""
    import numpy as np

    if text is None:
        return None
    if isinstance(text, str):
        return np.asarray([float(v) for v in text.strip("[]").split(",") if v], dtype=np.float32)
    return np.asarray(text, dtype=np.float32)


def as_vector(values: Any) -> str:
    """Numbers as pgvector's text form, for a parameter cast with ::vector."""
    return "[" + ",".join(f"{float(v):.6g}" for v in values) + "]"
