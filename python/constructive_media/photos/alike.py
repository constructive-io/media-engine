"""Look-alikes: one picture kept more than once, though the files differ.

A print scanned twice, a copy made smaller, a JPEG saved from a TIFF, the
same photograph with a date written on it: no hash finds these, so they are
found by how they look, in two steps.

1. **A fingerprint.** Each photograph is made tiny (9 by 8, in grey) and each
   pixel compared with the one beside it: 64 yes-or-no answers. Copies of one
   picture give nearly the same answers, however they were resized, saved or
   lightened, and the answers are kept for each quarter turn, so a copy
   scanned on its side is found too. Fingerprints at most `NEAR` apart are
   candidates.
2. **Its edges.** Many different photographs have alike fingerprints: pages of
   text, a studio's portraits against one backdrop. So each candidate pair is
   also compared by its edges, larger (128 across), allowing a small shift for
   a different crop. The same picture lines up; a different page of text does
   not.

A pair is *sure* when its fingerprints are within `SURE_DISTANCE` and its
edges line up to `SURE_EDGES` or better; otherwise, down to `LEAST_EDGES`, it
is offered as *maybe*. A person decides every one: which copy to keep, or that
they are different photographs, which is kept and not asked again.

Keeping one copy gives it every name, date and done mark of the others, then
sets the other files aside (into a folder, or the system's trash) and takes
their photographs off record. Each file set aside is remembered by its hash
as a copy of the one kept, and every move can be put back.
"""

from __future__ import annotations

import math
import os
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import db

#: Fingerprints at most this far apart (of 64) are compared closer.
NEAR = 10
#: Sure: fingerprints this close and edges lining up this well.
SURE_DISTANCE = 6
SURE_EDGES = 0.45
#: Below this, two photographs are not the same picture.
LEAST_EDGES = 0.25
#: Edges below this on a sure pair: the copies differ a little (a caption, a crop).
DIFFER_EDGES = 0.6
_LOSSLESS = {".tif", ".tiff", ".png", ".bmp"}


class AlikeError(RuntimeError):
    """A set of look-alikes that cannot be settled as asked."""


# Fingerprints --------------------------------------------------------------------------------------


def _grey(path: Path, side: int = 512) -> Any:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = None  # a large scan is a photograph, not an attack, on one's own machine
    image = Image.open(path)
    image.draft("L", (side, side))
    image = ImageOps.exif_transpose(image).convert("L")
    image.thumbnail((side, side))
    return image


def fingerprint(path: Path) -> tuple[list[int], float]:
    """A photograph's fingerprint at each quarter turn, and its sharpness."""
    import numpy as np
    from PIL import Image, ImageFilter

    image = _grey(path)
    looks = []
    for turn in range(4):
        tiny = np.asarray(image.rotate(90 * turn, expand=True).resize((9, 8), Image.LANCZOS), dtype=np.int16)
        bits = np.packbits((tiny[:, 1:] > tiny[:, :-1]).ravel()).view(">i8")[0]
        looks.append(int(bits))
    # Sharpness at one size for every copy: a small copy made large is blurred, as it looks.
    scale = 512 / max(image.size)
    even = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    edges = np.asarray(even.filter(ImageFilter.FIND_EDGES), dtype=np.float32)[2:-2, 2:-2]
    return looks, float(edges.var())


def fingerprint_all(*, say: Callable[[str], None] = lambda line: None) -> int:
    """Fingerprint every photograph on record without one. Returns how many were."""
    cur = db.cursor()
    cur.execute("""SELECT a.id, a.path FROM media_image.photos p JOIN media.assets a ON a.id = p.asset_id
                    WHERE p.looks IS NULL ORDER BY a.path""")
    rows = cur.fetchall()
    done = 0
    for number, (asset_id, path) in enumerate(rows, 1):
        try:
            looks, sharpness = fingerprint(Path(path))
        except Exception:  # noqa: BLE001 - a file that cannot be read has no fingerprint, and is not compared
            continue
        cur.execute("UPDATE media_image.photos SET looks = %s, sharpness = %s WHERE asset_id = %s",
                    (looks, sharpness, asset_id))
        done += 1
        if number % 100 == 0:
            say(f"  fingerprinted {number} of {len(rows)}")
    return done


def _popcount(values: Any) -> Any:
    import numpy as np

    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(values)
    table = np.array([bin(n).count("1") for n in range(256)], dtype=np.uint8)
    return table[values.view(np.uint8)].reshape(*values.shape, 8).sum(-1)


def _edges(image: Any, side: int = 128) -> Any:
    import numpy as np
    from PIL import Image, ImageFilter

    detail = np.asarray(image.resize((side, side), Image.LANCZOS).filter(ImageFilter.FIND_EDGES),
                        dtype=np.float32)[2:-2, 2:-2]
    return (detail - detail.mean()) / (detail.std() + 1e-6)


def edges_alike(first: Path, second: Path, turn: int) -> float:
    """How well two photographs' edges line up, 1 for the same picture, with a small shift allowed for a crop."""
    a = _edges(_grey(first))
    b = _edges(_grey(second).rotate(90 * turn, expand=True))
    best, reach = -1.0, 4
    for dy in range(-reach, reach + 1, 2):
        for dx in range(-reach, reach + 1, 2):
            aa = a[max(0, dy):a.shape[0] + min(0, dy), max(0, dx):a.shape[1] + min(0, dx)]
            bb = b[max(0, -dy):b.shape[0] + min(0, -dy), max(0, -dx):b.shape[1] + min(0, -dx)]
            best = max(best, float((aa * bb).mean()))
    return best


@dataclass(frozen=True)
class Found:
    fingerprinted: int
    pairs: int
    sure: int


def find(*, say: Callable[[str], None] = lambda line: None) -> Found:
    """Fingerprint what has none, then find every pair of photographs that look like one picture.

    Pairs a person has decided keep what they said.
    """
    import numpy as np

    made = fingerprint_all(say=say)
    cur = db.cursor()
    cur.execute("""SELECT a.id::text, a.path, p.looks FROM media_image.photos p JOIN media.assets a ON a.id = p.asset_id
                    WHERE p.looks IS NOT NULL ORDER BY a.id""")
    rows = cur.fetchall()
    if len(rows) < 2:
        return Found(made, 0, 0)
    ids = [row[0] for row in rows]
    paths = [Path(row[1]) for row in rows]
    looks = np.asarray([row[2] for row in rows], dtype=np.int64).view(np.uint64)  # n, 4
    upright = looks[:, 0]
    candidates: list[tuple[int, int, int, int]] = []
    block = 512
    for start in range(0, len(rows), block):
        part = upright[start:start + block]
        apart = np.stack([_popcount(part[:, None] ^ looks[None, :, turn]) for turn in range(4)])  # 4, k, n
        distance = apart.min(0)
        turn = apart.argmin(0)
        for i, j in zip(*np.nonzero(distance <= NEAR)):
            i += start
            if i < j:
                candidates.append((int(i), int(j), int(distance[i - start, j]), int(turn[i - start, j])))
    cur.execute("SELECT a::text, b::text FROM media_image.alike WHERE verdict IS NOT NULL")
    decided = {tuple(row) for row in cur.fetchall()}
    kept = sure = 0
    seen: set[tuple[str, str]] = set()
    for i, j, distance, turn in candidates:
        a, b = sorted((ids[i], ids[j]))
        seen.add((a, b))
        if (a, b) in decided:
            continue
        try:
            # The turn takes j's upright fingerprint to i's: turn j by it to compare.
            score = edges_alike(paths[i], paths[j], turn)
        except Exception:  # noqa: BLE001
            continue
        if score < LEAST_EDGES:
            cur.execute("DELETE FROM media_image.alike WHERE a = %s AND b = %s AND verdict IS NULL", (a, b))
            continue
        is_sure = distance <= SURE_DISTANCE and score >= SURE_EDGES
        cur.execute("""INSERT INTO media_image.alike (a, b, distance, edges, turn, sure) VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (a, b) DO UPDATE SET distance = excluded.distance, edges = excluded.edges,
                                                        turn = excluded.turn, sure = excluded.sure""",
                    (a, b, distance, round(score, 3), turn, is_sure))
        kept += 1
        sure += is_sure
    # A pair no longer alike (a file changed) is forgotten, unless a person decided it.
    cur.execute("SELECT a::text, b::text FROM media_image.alike WHERE verdict IS NULL")
    for a, b in cur.fetchall():
        if (a, b) not in seen:
            db.cursor().execute("DELETE FROM media_image.alike WHERE a = %s AND b = %s", (a, b))
    return Found(made, kept, sure)


# Sets, and the best copy in each ------------------------------------------------------------------


@dataclass
class Copy:
    id: str
    path: str
    width: int | None
    height: int | None
    bytes: int
    date: str | None
    date_source: str | None
    named: int
    sharpness: float
    sorted: bool
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)

    @property
    def pixels(self) -> int:
        return (self.width or 0) * (self.height or 0)


@dataclass
class Set:
    number: int
    copies: list[Copy]
    best: str
    sure: bool
    differ: bool
    #: Each copy's quarter turns from the first copy, for showing them the same way up.
    edges: float


def sets(*, sure_only: bool = False) -> list[Set]:
    """Every group of photographs that look like one picture, with nothing decided, and the best copy of each."""
    from .dates import label

    cur = db.cursor()
    cur.execute("""SELECT l.a::text, l.b::text, l.sure, l.edges FROM media_image.alike l
                    WHERE l.verdict IS NULL ORDER BY l.a, l.b""")
    pairs = cur.fetchall()
    parent: dict[str, str] = {}

    def root(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b, _, _ in pairs:
        parent[root(a)] = root(b)
    groups: dict[str, list[str]] = {}
    for member in list(parent):
        groups.setdefault(root(member), []).append(member)
    facts = _facts([member for members in groups.values() for member in members])
    found = []
    for members in groups.values():
        inner = [pair for pair in pairs if pair[0] in members]
        is_sure = all(pair[2] for pair in inner)
        if sure_only and not is_sure:
            continue
        copies = [facts[member] for member in members if member in facts]
        if len(copies) < 2:
            continue
        for copy in copies:
            copy.date = label(*copy.date) if isinstance(copy.date, tuple) and copy.date[0] else None
        best = choose(copies)
        least = min(pair[3] for pair in inner)
        found.append(Set(0, sorted(copies, key=lambda c: -c.score), best, is_sure, least < DIFFER_EDGES, least))
    found.sort(key=lambda s: (not s.sure, -s.edges))
    for number, each in enumerate(found, 1):
        each.number = number
    return found


def _facts(ids: list[str]) -> dict[str, Copy]:
    if not ids:
        return {}
    cur = db.cursor()
    cur.execute("""SELECT a.id::text, a.path, p.width, p.height, p.taken_at, p.taken_precision, p.taken_source,
                          (SELECT count(*) FROM media_image.faces f WHERE f.asset_id = a.id AND f.persona_id IS NOT NULL),
                          coalesce(p.sharpness, 0), p.sorted_into IS NOT NULL
                     FROM media.assets a JOIN media_image.photos p ON p.asset_id = a.id
                    WHERE a.id::text = ANY(%s)""", (ids,))
    found = {}
    for asset_id, path, width, height, at, precision, source, named, sharpness, is_sorted in cur.fetchall():
        try:
            size = os.path.getsize(path)
        except OSError:
            continue  # a file not there is not a copy to choose
        # A file's own date is not when it was taken: shown as none.
        when = (at, precision) if source != "file" else (None, None)
        found[asset_id] = Copy(asset_id, path, width, height, size, when, source, named, sharpness, is_sorted)
    return found


def choose(copies: list[Copy]) -> str:
    """The best copy: the most pixels, the least squeezed, lossless, sharpest, dated by a camera, most named.

    Each copy gets a score and the reasons it stands out, for a person to see why.
    """
    most_pixels = max(copy.pixels for copy in copies) or 1
    for copy in copies:
        bpp = copy.bytes / max(copy.pixels, 1)
        lossless = Path(copy.path).suffix.lower() in _LOSSLESS
        copy.score = (2.0 * math.log2(max(copy.pixels, 1) / most_pixels + 1e-9)
                      + 0.6 * math.log2(min(bpp, 6) + 0.05)
                      + (0.8 if lossless else 0)
                      + 0.4 * math.log2(copy.sharpness + 1) / 10
                      + (0.6 if copy.date_source == "camera" else 0)
                      + 0.3 * min(copy.named, 5))
        copy.reasons = []
    if len({copy.pixels for copy in copies}) > 1:
        max(copies, key=lambda c: c.pixels).reasons.append("largest")
    if len({round(copy.bytes / max(copy.pixels, 1), 2) for copy in copies}) > 1:
        max(copies, key=lambda c: c.bytes / max(c.pixels, 1)).reasons.append("least compressed")
    if len({round(copy.sharpness) for copy in copies}) > 1:
        max(copies, key=lambda c: c.sharpness).reasons.append("sharpest")
    for copy in copies:
        if Path(copy.path).suffix.lower() in _LOSSLESS:
            copy.reasons.append(Path(copy.path).suffix.lower().lstrip(".").upper())
        if copy.date_source == "camera":
            copy.reasons.append("camera date")
        if copy.sorted:
            copy.reasons.append("sorted")
    if len({copy.named for copy in copies}) > 1:
        max(copies, key=lambda c: c.named).reasons.append("most named")
    return max(copies, key=lambda c: c.score).id


# Deciding -----------------------------------------------------------------------------------------


def different(photos: Iterable[Any]) -> int:
    """Say these photographs are different pictures: every pair among them, not asked again."""
    ids = [str(photo) for photo in photos]
    cur = db.cursor()
    cur.execute("""UPDATE media_image.alike SET verdict = 'different'
                    WHERE a::text = ANY(%s) AND b::text = ANY(%s) AND verdict IS NULL""", (ids, ids))
    return cur.rowcount


@dataclass(frozen=True)
class Kept:
    batch: Any
    kept: str
    dropped: int
    files: int
    names: int
    failed: list[tuple[str, str]]


def keep(keeper: Any, others: Iterable[Any], *, aside: Path | None = None, trash: bool = False) -> Kept:
    """Keep one copy: give it the others' names, dates and done marks, set their files aside and take them off record.

    The files go into `aside` (in a folder for the year of the copy kept, if
    it is sorted) or, with `trash`, into the system's trash. A copy whose file
    cannot be moved is left as it was.
    """
    from ..ingest import quick_hash
    from . import sorting

    keeper = str(keeper)
    others = [str(other) for other in others if str(other) != keeper]
    if not trash and aside is None:
        raise AlikeError("say where the other copies go: a folder, or the trash")
    folder = trash_folder() if trash else Path(aside).expanduser().resolve()
    mode = "trash" if trash else "drop"
    batch = uuid.uuid4()
    dropped = files = names = 0
    failed: list[tuple[str, str]] = []
    cur = db.cursor()
    cur.execute("SELECT sorted_into FROM media_image.photos WHERE asset_id::text = %s", (keeper,))
    keeper_sorted = (cur.fetchone() or [None])[0]
    place = None
    for other in others:
        cur.execute("SELECT sorted_into FROM media_image.photos WHERE asset_id::text = %s", (other,))
        other_sorted = (cur.fetchone() or [None])[0]
        cur.execute("""SELECT a.path, coalesce(array_agg(c.path) FILTER (WHERE c.path IS NOT NULL), '{}')
                         FROM media.assets a LEFT JOIN media_image.copies c ON c.asset_id = a.id AND c.path <> a.path
                        WHERE a.id::text = %s GROUP BY a.path""", (other,))
        row = cur.fetchone()
        if not row:
            continue
        sources = [Path(row[0])] + [Path(path) for path in row[1] if Path(path).exists()]
        hashes = []
        moved: list[tuple[Path, Path]] = []
        try:
            for source in sources:
                hashes.append((sorting.sha256(source), quick_hash(source)))
                target = _free(folder / source.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                sorting._move(source, target)
                moved.append((source, target))
        except OSError as error:
            for source, target in reversed(moved):
                sorting._move(target, source)
            failed.append((str(sources[0]), str(error)))
            continue
        with db.transaction():
            unit = db.cursor()
            names += _merge(keeper, other)
            for (digest, quick), (source, target) in zip(hashes, moved):
                unit.execute("INSERT INTO media_image.moves (batch, asset_id, mode, from_path, to_path, done_at) "
                             "VALUES (%s, %s, %s, %s, %s, clock_timestamp())",
                             (batch, keeper, mode, str(source), str(target)))
                unit.execute("""INSERT INTO media_image.merged (sha256, quick_hash, keeper) VALUES (%s, %s, %s)
                                ON CONFLICT (sha256) DO UPDATE SET keeper = excluded.keeper""", (digest, quick, keeper))
            unit.execute("DELETE FROM media.assets WHERE id::text = %s", (other,))
        dropped += 1
        files += len(moved)
        place = place or other_sorted
    if place and not keeper_sorted:
        # The copy kept takes the place of a sorted copy set aside, so the sorted folder loses nothing.
        steps = sorting.plan(Path(place), [keeper])
        sorting.apply([step for step in steps if step.mode == "sort"], Path(place))
    return Kept(batch, keeper, dropped, files, names, failed)


def _merge(keeper: str, other: str) -> int:
    """Give the copy kept what was said of another copy: names, a better date, done. Returns names given."""
    import numpy as np

    from ..faces import store

    cur = db.cursor()
    cur.execute("""SELECT f.model, f.embedding, f.persona_id FROM media_image.faces f
                    WHERE f.asset_id::text = %s AND f.persona_id IS NOT NULL AND f.embedding IS NOT NULL""", (other,))
    named = 0
    for model, embedding, persona in cur.fetchall():
        cur.execute("""SELECT id, embedding FROM media_image.faces WHERE asset_id::text = %s AND model = %s
                        AND persona_id IS NULL AND NOT ignored AND embedding IS NOT NULL""", (keeper, model))
        open_faces = cur.fetchall()
        if not open_faces:
            continue
        likeness = np.asarray([face[1] for face in open_faces], np.float32) @ np.asarray(embedding, np.float32)
        best = int(likeness.argmax())
        if likeness[best] >= 0.5:
            named += store.name_faces([open_faces[best][0]], str(persona))
    rank = {"person": 5, "camera": 4, "filename": 3, "folder": 2, "file": 1, None: 0}
    cur.execute("""SELECT taken_at, taken_precision, taken_source, done_at FROM media_image.photos
                    WHERE asset_id::text = ANY(%s) ORDER BY asset_id::text = %s DESC""", ([keeper, other], keeper))
    (at, precision, source, done), (o_at, o_precision, o_source, o_done) = cur.fetchall()
    if rank[o_source] > rank[source]:
        cur.execute("""UPDATE media_image.photos SET taken_at = %s, taken_precision = %s, taken_source = %s,
                              updated_at = now() WHERE asset_id::text = %s""", (o_at, o_precision, o_source, keeper))
    if o_done and not done:
        cur.execute("UPDATE media_image.photos SET done_at = %s WHERE asset_id::text = %s", (o_done, keeper))
    return named


def _free(target: Path) -> Path:
    candidate, number = target, 1
    while candidate.exists():
        number += 1
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
    return candidate


def trash_folder() -> Path:
    """The system's trash: on a Mac, the person's own."""
    folder = Path.home() / ".Trash"
    if not folder.is_dir():
        raise AlikeError("there is no trash folder here to move files into; set them aside in a folder instead")
    return folder


# Emptying a folder of copies ------------------------------------------------------------------------


@dataclass(frozen=True)
class Emptied:
    batch: Any
    trashed: int
    kept: list[tuple[str, str]]


def empty(folder: Path, *, apply: bool = False) -> Emptied:
    """Move to the trash every file in a folder of copies that is a copy of a photograph still kept.

    A file is a copy of one kept when its whole hash is that of a photograph
    on record whose own file is elsewhere and there, or of a file set aside
    for one kept. Anything else is left, and said why. Without `apply`,
    nothing moves.
    """
    from . import sorting

    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise AlikeError(f"there is no folder {folder}")
    bin_ = trash_folder()
    cur = db.cursor()
    batch = uuid.uuid4()
    trashed = 0
    kept: list[tuple[str, str]] = []
    for file in sorted(path for path in folder.rglob("*") if path.is_file() and not path.name.startswith(".")):
        digest = sorting.sha256(file)
        cur.execute("""SELECT a.path FROM media_image.copies c JOIN media.assets a ON a.id = c.asset_id
                        WHERE c.sha256 = %s AND a.path <> %s
                       UNION ALL
                       SELECT a.path FROM media_image.merged m JOIN media.assets a ON a.id = m.keeper
                        WHERE m.sha256 = %s""", (digest, str(file), digest))
        homes = [Path(row[0]) for row in cur.fetchall()]
        if not any(home.exists() and folder not in home.parents for home in homes):
            kept.append((str(file), "not a copy of a photograph kept elsewhere"))
            continue
        if not apply:
            trashed += 1
            continue
        target = _free(bin_ / file.name)
        try:
            sorting._move(file, target)
        except OSError as error:
            kept.append((str(file), str(error)))
            continue
        with db.transaction():
            unit = db.cursor()
            unit.execute("INSERT INTO media_image.moves (batch, mode, from_path, to_path, done_at) "
                         "VALUES (%s, 'trash', %s, %s, clock_timestamp())", (batch, str(file), str(target)))
            unit.execute("DELETE FROM media_image.copies WHERE path = %s", (str(file),))
        trashed += 1
    if apply:
        for sub in sorted((path for path in folder.rglob("*") if path.is_dir()), reverse=True):
            sorting._tidy(sub)
    return Emptied(batch, trashed, kept)
