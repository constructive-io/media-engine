"""When a photograph was taken, and how that is known.

Looked for in this order, and the first that answers is kept:

1. **camera**    the moment the camera wrote into the file (EXIF), to the second
2. **filename**  a date in the file's name, as phones write it: IMG_20050612_143000
3. **folder**    a date in the name of a folder it is in: "1987-12 Christmas", "Summer 1992", "1980s"
4. **file**      the day the file itself was last changed, which is often only the
                 day it was copied, so it is the last resort

A camera whose clock was never set says 2000-01-01, or the 1980s, about
everything it took; a scanner says the day of the scan. So a camera's or a
file name's date that a folder contradicts (the folder names a year, and the
date is more than a year away from it) is passed over for the folder's.

A date a person gives (`media photos date`) is kept over all of these, and
never worked out again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import db

#: Before this, a camera's date is a clock that was never set: there were no
#: digital cameras to speak of.
EARLIEST_CAMERA = 1990

MONTHS = {name: n for n, names in enumerate((
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",), ("jun", "june"),
    ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"),
    ("nov", "november"), ("dec", "december")), 1) for name in names}

_DATE = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_. ]?(0[1-9]|1[0-2])[-_. ]?(0[1-9]|[12]\d|3[01])"
                   r"(?:[-_. T]?([01]\d|2[0-3])[-_.:h ]?([0-5]\d)[-_.:m ]?([0-5]\d))?(?!\d)")
_MONTH = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_. ](0[1-9]|1[0-2])(?!\d)")
_WORD_MONTH = re.compile(r"\b([a-z]{3,9})\.?[-_ ,]+((?:19|20)\d\d)\b|\b((?:19|20)\d\d)[-_ ,]+([a-z]{3,9})\b")
_YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
_CIRCA = re.compile(r"\b(?:circa|ca|c)\.?[-_ ]*((?:19|20)\d\d)(?!\d)")
_DECADE = re.compile(r"(?<![\d'])(?:((?:19|20)\d)0|'?([2-9])0)'?s\b")


@dataclass(frozen=True)
class When:
    at: datetime
    precision: str
    source: str

    def label(self) -> str:
        """The date as finely as it is known: 2005-06-12 14:30, 2005-06-12, 2005-06, 2005, 1980s."""
        return label(self.at, self.precision)


def label(at: datetime | None, precision: str | None) -> str:
    if at is None:
        return "undated"
    return {
        "time": f"{at:%Y-%m-%d %H:%M}", "day": f"{at:%Y-%m-%d}", "month": f"{at:%Y-%m}",
        "year": f"{at:%Y}", "decade": f"{at.year // 10 * 10}s",
    }[precision or "day"]


@dataclass(frozen=True)
class Facts:
    """What a photograph's file says of it."""

    width: int | None
    height: int | None
    camera: str | None
    when: When | None


def describe(path: Path) -> Facts:
    """Read a photograph's size the right way up, its camera and when it was taken."""
    width = height = None
    camera = taken = None
    try:
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size
            exif = image.getexif()
            if exif.get(0x0112) in (5, 6, 7, 8):  # turned a quarter: the picture is taller than it is stored
                width, height = height, width
            make, model = (str(exif.get(tag) or "").strip(" \x00") for tag in (0x010F, 0x0110))
            camera = (model if model.lower().startswith(make.lower().split(" ")[0]) else f"{make} {model}").strip()
            inner = exif.get_ifd(0x8769)
            for raw in (inner.get(0x9003), inner.get(0x9004), exif.get(0x0132)):
                taken = taken or camera_time(raw)
    except Exception:  # noqa: BLE001 - a file Pillow cannot read still has a name and a folder
        pass
    return Facts(width, height, camera or None, choose(path, taken))


def camera_time(raw: Any) -> datetime | None:
    """An EXIF date (`2005:06:12 14:30:00`), or None for an empty or unset one."""
    if not raw:
        return None
    try:
        at = datetime.strptime(str(raw).strip(" \x00")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    return at if at.year >= EARLIEST_CAMERA else None


def choose(path: Path, taken: datetime | None) -> When | None:
    """The date to keep, from the camera's, the file name, its folders and the file."""
    folder = from_folders(path)
    for found in (When(taken, "time", "camera") if taken else None, from_name(path.stem)):
        if found and not (folder and abs(found.at.year - folder.at.year) > (9 if folder.precision == "decade" else 1)):
            return found
    if folder:
        return folder
    try:
        return When(datetime.fromtimestamp(path.stat().st_mtime).replace(microsecond=0), "day", "file")
    except OSError:
        return None


def from_name(text: str, source: str = "filename") -> When | None:
    """A date written in a name, as finely as it is written."""
    lowered = text.lower()
    if match := _DATE.search(lowered):
        year, month, day, hour, minute, second = match.groups()
        try:
            if hour:
                return When(datetime(int(year), int(month), int(day), int(hour), int(minute), int(second)),
                            "time", source)
            return When(datetime(int(year), int(month), int(day)), "day", source)
        except ValueError:
            pass
    if source == "filename":
        # A camera's own numbering (DSC01987) is not a year: a file name names a full date, or a year or
        # decade said in words ("circa 1954", "1950s").
        if match := _CIRCA.search(lowered):
            return When(datetime(int(match[1]), 1, 1), "year", source)
        if match := _DECADE.search(lowered):
            return When(datetime(int(match[1]) * 10 if match[1] else 1900 + int(match[2]) * 10, 1, 1), "decade",
                        source)
        return None
    if match := _MONTH.search(lowered):
        return When(datetime(int(match[1]), int(match[2]), 1), "month", source)
    for match in _WORD_MONTH.finditer(lowered):
        word, year = (match[1], match[2]) if match[1] else (match[4], match[3])
        if word in MONTHS:
            return When(datetime(int(year), MONTHS[word], 1), "month", source)
    if match := _DECADE.search(lowered):
        decade = int(match[1]) * 10 if match[1] else 1900 + int(match[2]) * 10
        return When(datetime(decade, 1, 1), "decade", source)
    if match := _YEAR.search(lowered):
        return When(datetime(int(match[1]), 1, 1), "year", source)
    return None


def from_folders(path: Path, depth: int = 4) -> When | None:
    """The date in the nearest folder that names one, within `depth` folders of the file."""
    for folder in list(path.parents)[:depth]:
        if found := from_name(folder.name, "folder"):
            return found
    return None


def keep(asset_id: Any, facts: Facts) -> None:
    """Store what a file says of its photograph. A date a person gave is left as it is."""
    when = facts.when
    db.cursor().execute(
        """INSERT INTO media_image.photos AS p (asset_id, width, height, camera, taken_at, taken_precision, taken_source)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (asset_id) DO UPDATE SET
             width = EXCLUDED.width, height = EXCLUDED.height, camera = EXCLUDED.camera, updated_at = now(),
             taken_at = CASE WHEN p.taken_source = 'person' THEN p.taken_at ELSE EXCLUDED.taken_at END,
             taken_precision = CASE WHEN p.taken_source = 'person' THEN p.taken_precision
                                    ELSE EXCLUDED.taken_precision END,
             taken_source = CASE WHEN p.taken_source = 'person' THEN 'person' ELSE EXCLUDED.taken_source END""",
        (asset_id, facts.width, facts.height, facts.camera,
         when.at if when else None, when.precision if when else None, when.source if when else None),
    )


def parse(text: str) -> When:
    """A date as a person writes it: 1987, 1987-12, 1987-12-25, 1987-12-25 18:30, 1980s, or Dec 1987."""
    text = text.strip()
    if re.fullmatch(r"(?:19|20)\d\d-\d\d-\d\d[ T]\d\d:\d\d", text):
        try:
            return When(datetime.strptime(text.replace("T", " "), "%Y-%m-%d %H:%M"), "time", "person")
        except ValueError:
            pass
    found = from_name(text, "person")
    if not found:
        raise ValueError(f"{text!r} is not a date: write 1987, 1987-12, 1987-12-25, Dec 1987 or 1980s")
    return found


def set_by_person(asset_ids: list[Any], when: When | None) -> int:
    """Say when photographs were taken, or with None take back what a person said."""
    cur = db.cursor()
    if when is None:
        # What the files say is read again in its place.
        cur.execute("""UPDATE media_image.photos SET taken_at = NULL, taken_precision = NULL, taken_source = NULL,
                              updated_at = now()
                        WHERE asset_id = ANY(%s::uuid[]) AND taken_source = 'person'
                    RETURNING asset_id, (SELECT path FROM media.assets a WHERE a.id = asset_id)""",
                    ([str(a) for a in asset_ids],))
        cleared = cur.fetchall()
        for asset_id, path in cleared:
            keep(asset_id, describe(Path(path)))
        return len(cleared)
    else:
        cur.execute("""UPDATE media_image.photos SET taken_at = %s, taken_precision = %s, taken_source = 'person',
                              updated_at = now()
                        WHERE asset_id = ANY(%s::uuid[])""",
                    (when.at, when.precision, [str(a) for a in asset_ids]))
    return cur.rowcount


def date_all(match: str | None = None) -> list[tuple[str, When | None]]:
    """Read every photograph's date again (a date a person gave is kept). Returns each name and its date."""
    cur = db.cursor()
    cur.execute("SELECT id, path FROM media.assets WHERE medium = 'image' AND (%s = '' OR path ~* %s) ORDER BY path",
                (match or "", match or ""))
    found = []
    for asset_id, path in cur.fetchall():
        keep(asset_id, describe(Path(path)))
        cur.execute("SELECT taken_at, taken_precision, taken_source FROM media_image.photos WHERE asset_id = %s",
                    (asset_id,))
        at, precision, source = cur.fetchone()
        found.append((Path(path).name, When(at, precision, source) if at else None))
    return found
