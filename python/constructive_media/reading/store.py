"""Where readings are kept, so a page is read once by each reader.

In the engine's database (`media_image.readings`) when it is there, else in
the work folder, a file a reading. Either way a reading is found again by the
page's key and the reader's name, model and recipe, so a page read again by
the same reader costs nothing, and a new model, a new prompt or a changed file
is read afresh.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Protocol

from . import Reading


class Store(Protocol):
    """Readings kept, by page and reader."""

    #: Where they are kept, in a few words.
    where: str

    def get(self, page: str, reader: str, model: str, recipe: str) -> Reading | None:
        """The reading kept for this page and reader, or None."""
        ...

    def put(self, page: str, reading: Reading, recipe: str) -> None:
        """Keep a reading, in place of any kept for the same page and reader."""
        ...

    def choices(self, page: str) -> list[dict[str, Any]]:
        """What people settled on this page: each `main`, `second`, `before`, `after`, `chosen`, `by` and `at`."""
        ...

    def choose(self, page: str, told: dict[str, str], chosen: str, by: str) -> None:
        """Keep what a person settled a disagreement as (`told`: its main, second, before and after)."""
        ...

    def forget(self, page: str, told: dict[str, str]) -> None:
        """Take back what a person settled a disagreement as: it is to look at again."""
        ...


class DatabaseStore:
    """Readings in the engine's database."""

    where = "the database (media_image.readings)"

    def __init__(self) -> None:
        from .. import db

        self._db = db
        db.cursor().execute("SELECT 1 FROM media_image.readings LIMIT 0")

    def get(self, page: str, reader: str, model: str, recipe: str) -> Reading | None:
        cur = self._db.cursor()
        cur.execute("SELECT text, lines, cut_off, notes, seconds FROM media_image.readings "
                    "WHERE page = %s AND reader = %s AND model = %s AND recipe = %s",
                    (page, reader, model, recipe))
        row = cur.fetchone()
        if row is None:
            return None
        text, lines, cut_off, notes, seconds = row
        lines = json.loads(lines) if isinstance(lines, str) else lines
        return Reading.from_dict({"text": text, "lines": lines, "reader": reader, "model": model,
                                  "seconds": seconds or 0.0, "cut_off": cut_off, "notes": notes or []})

    def put(self, page: str, reading: Reading, recipe: str) -> None:
        told = reading.as_dict()
        self._db.cursor().execute(
            "INSERT INTO media_image.readings (page, reader, model, recipe, text, lines, cut_off, notes, seconds) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (page, reader, model, recipe) DO UPDATE SET text = EXCLUDED.text, lines = EXCLUDED.lines, "
            "cut_off = EXCLUDED.cut_off, notes = EXCLUDED.notes, seconds = EXCLUDED.seconds, created_at = now()",
            (page, reading.reader, reading.model, recipe, reading.text, self._db.jsonb(told["lines"]),
             reading.cut_off, list(reading.notes), reading.seconds))

    def choices(self, page: str) -> list[dict[str, Any]]:
        from ..db import DatabaseError

        try:
            cur = self._db.cursor()
            cur.execute("SELECT main, second, before, after, chosen, chosen_by, chosen_at "
                        "FROM media_image.reading_choices WHERE page = %s ORDER BY chosen_at", (page,))
            rows = cur.fetchall()
        except DatabaseError:
            return []   # a database from before choices were kept
        return [{"main": m, "second": s, "before": b, "after": a, "chosen": c, "by": by, "at": str(at)}
                for m, s, b, a, c, by, at in rows]

    def choose(self, page: str, told: dict[str, str], chosen: str, by: str) -> None:
        self._db.cursor().execute(
            "INSERT INTO media_image.reading_choices (page, main, second, before, after, chosen, chosen_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (page, main, second, before, after) "
            "DO UPDATE SET chosen = EXCLUDED.chosen, chosen_by = EXCLUDED.chosen_by, chosen_at = now()",
            (page, told["main"], told["second"], told["before"], told["after"], chosen, by))

    def forget(self, page: str, told: dict[str, str]) -> None:
        self._db.cursor().execute(
            "DELETE FROM media_image.reading_choices WHERE page = %s AND main = %s AND second = %s "
            "AND before = %s AND after = %s",
            (page, told["main"], told["second"], told["before"], told["after"]))


class FileStore:
    """Readings in a folder, a JSON file a reading."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.where = f"{self.folder} (the database has no readings table)"

    def _path(self, page: str, reader: str, model: str, recipe: str) -> Path:
        name = hashlib.sha256("\0".join((page, reader, model, recipe)).encode()).hexdigest()
        return self.folder / f"{name}.json"

    def get(self, page: str, reader: str, model: str, recipe: str) -> Reading | None:
        path = self._path(page, reader, model, recipe)
        try:
            return Reading.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None

    def put(self, page: str, reading: Reading, recipe: str) -> None:
        path = self._path(page, reading.reader, reading.model, recipe)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f".{path.name}.part")
        part.write_text(json.dumps({"page": page, "recipe": recipe, **reading.as_dict()}, ensure_ascii=False),
                        encoding="utf-8")
        part.replace(path)

    def _chosen(self, page: str) -> Path:
        return self.folder / "choices" / f"{hashlib.sha256(page.encode()).hexdigest()}.json"

    def choices(self, page: str) -> list[dict[str, Any]]:
        try:
            return list(json.loads(self._chosen(page).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return []

    def choose(self, page: str, told: dict[str, str], chosen: str, by: str) -> None:
        from datetime import datetime, timezone

        same = ("main", "second", "before", "after")
        kept = [c for c in self.choices(page) if any(c[k] != told[k] for k in same)]
        kept.append({**{k: told[k] for k in same}, "chosen": chosen, "by": by,
                     "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        path = self._chosen(page)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")

    def forget(self, page: str, told: dict[str, str]) -> None:
        kept = [c for c in self.choices(page) if any(c[k] != told[k] for k in ("main", "second", "before", "after"))]
        path = self._chosen(page)
        if path.is_file():
            path.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")


def store(work: Path, *, database: bool = True) -> Any:
    """The database's readings when it has them, else a folder in `work`."""
    if database:
        from ..db import DatabaseError

        try:
            return DatabaseStore()
        except DatabaseError:
            pass
    return FileStore(Path(work) / "readings")
