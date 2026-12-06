"""Faces on record: found, grouped, named and suggested.

Every photograph is looked at once, and its faces stored with their numbers.
From then on nothing needs the model:

- `group` puts the clear faces nobody has named into groups that look like
  one person, so a whole group can be named at once.
- `name` says whose a face, or a group, is. Only a person does this.
- `suggest` offers every unnamed face the person whose named faces it is most
  like, for a person to confirm or turn down. A face is compared with each of
  someone's named faces, never with their average: a family collection holds
  the same person as a child and as a grandparent.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import db
from ..settings import Settings
from . import Face, FaceError, Finder, finder

#: Faces this alike or more, among the faces nobody has named, may be one person.
#: SFace's makers put the line between one person and two at 0.363; this is
#: stricter, because a wrong join in a group costs more than a missed one.
LINK = 0.5
#: A face is offered someone when it is at least this like their named faces.
SUGGEST = 0.42
#: How many of a face's nearest neighbours are looked at when grouping.
NEIGHBOURS = 20
#: What makes a face clear enough to compare: the finder's certainty, its size
#: in pixels, and how far apart its eyes are for its width (a face in profile
#: has its eyes close together, and its numbers say little about who it is).
CLEAR_SCORE = 0.8
CLEAR_PIXELS = 48
CLEAR_EYES = 0.25


def clear(face: Face, width: int) -> bool:
    """Whether a face is good enough to group and to guess at."""
    if face.score < CLEAR_SCORE or face.w * width < CLEAR_PIXELS or len(face.landmarks) < 4:
        return False
    eyes = abs(face.landmarks[2] - face.landmarks[0])
    return eyes / face.w >= CLEAR_EYES


@dataclass(frozen=True)
class Looked:
    asset_id: Any
    name: str
    faces: int
    error: str | None = None


def unlooked(match: str | None = None, *, model: str, again: bool = False) -> list[tuple[Any, str]]:
    """The photographs (id, path) not yet looked at for faces by `model`."""
    cur = db.cursor()
    cur.execute(
        """SELECT a.id, a.path FROM media.assets a
             LEFT JOIN media_image.photos p ON p.asset_id = a.id
            WHERE a.medium = 'image' AND (%s = '' OR a.path ~* %s)
              AND (%s OR p.looked_at IS NULL OR p.model IS DISTINCT FROM %s)
            ORDER BY a.path""",
        (match or "", match or "", again, model),
    )
    return cur.fetchall()


def look(
    match: str | None = None, *, again: bool = False, using: Finder | None = None,
    settings: Settings | None = None, progress: Callable[[Looked, int, int], None] | None = None,
) -> list[Looked]:
    """Find the faces in every photograph not yet looked at, and keep them.

    Each photograph is stored as it is done, so a long run that is stopped
    picks up where it was. Looking again keeps whose each face is, wherever
    the same face is found again (the boxes overlap by half or more).
    """
    from ..photos import dates

    using = using or finder(settings=settings)
    todo = unlooked(match, model=using.model, again=again)
    done = []
    for number, (asset_id, path) in enumerate(todo, 1):
        try:
            facts = dates.describe(Path(path))
            [faces] = using.find([Path(path)])
        except (FaceError, OSError) as error:
            result = Looked(asset_id, Path(path).name, 0, str(error))
        else:
            with db.transaction():
                dates.keep(asset_id, facts)
                keep(asset_id, faces, using.model, facts.width or 1)
            result = Looked(asset_id, Path(path).name, len(faces))
        done.append(result)
        if progress:
            progress(result, number, len(todo))
    return done


def keep(asset_id: Any, faces: list[Face], model: str, width: int) -> None:
    """Store a photograph's faces, in place of what `model` found in it before."""
    cur = db.cursor()
    cur.execute(
        """SELECT x, y, w, h, persona_id, named_at, not_ids, ignored FROM media_image.faces
            WHERE asset_id = %s AND model = %s""", (asset_id, model))
    before = cur.fetchall()
    cur.execute("DELETE FROM media_image.faces WHERE asset_id = %s AND model = %s", (asset_id, model))
    cur.execute("SELECT coalesce(max(idx) + 1, 0) FROM media_image.faces WHERE asset_id = %s", (asset_id,))
    start = cur.fetchone()[0]
    for number, face in enumerate(faces):
        kept = next((row for row in before if _overlap(row[:4], (face.x, face.y, face.w, face.h)) >= 0.5), None)
        cur.execute(
            """INSERT INTO media_image.faces
                 (asset_id, idx, model, x, y, w, h, score, pixels, landmarks, embedding, clear,
                  persona_id, named_at, not_ids, ignored)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (asset_id, start + number, model, face.x, face.y, face.w, face.h, face.score,
             round(face.w * width), list(face.landmarks), [float(v) for v in face.embedding],
             clear(face, width), *(kept[4:] if kept else (None, None, [], False))),
        )
    cur.execute("UPDATE media_image.photos SET looked_at = now(), model = %s, updated_at = now() "
                "WHERE asset_id = %s", (model, asset_id))


def _overlap(a: Iterable[float], b: Iterable[float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / (aw * ah + bw * bh - w * h)


def _vectors(where: str, params: tuple = ()) -> tuple[list[Any], Any]:
    """Face ids and their numbers, as a matrix, for the faces `where` picks."""
    import numpy as np

    cur = db.cursor()
    cur.execute(f"SELECT f.id, f.embedding FROM media_image.faces f WHERE f.embedding IS NOT NULL AND {where}",
                params)
    rows = cur.fetchall()
    if not rows:
        return [], np.zeros((0, 0), dtype=np.float32)
    return [row[0] for row in rows], np.asarray([row[1] for row in rows], dtype=np.float32)


def models() -> list[str]:
    cur = db.cursor()
    cur.execute("SELECT DISTINCT model FROM media_image.faces WHERE embedding IS NOT NULL ORDER BY model")
    return [row[0] for row in cur.fetchall()]


def group(model: str | None = None, *, link: float = LINK) -> list[int]:
    """Put the clear faces nobody has named into groups that look like one person.

    Faces are joined to their nearest neighbours that are at least `link`
    alike, and the groups are found by Chinese whispers: each face takes the
    group its neighbours most pull it towards, round after round, which keeps
    two people apart where a chain of near-alike faces would join them.
    Faces found by different models are never compared, so each model's are
    grouped apart. Returns the size of each group, largest first; group 1 is
    the largest.
    """
    found: list[list[Any]] = []
    for each in [model] if model else models():
        ids, vectors = _vectors("f.model = %s AND f.clear AND f.persona_id IS NULL AND NOT f.ignored", (each,))
        labels = whispers(neighbours(vectors, link)) if ids else []
        members: dict[int, list[Any]] = {}
        for face_id, label in zip(ids, labels):
            members.setdefault(label, []).append(face_id)
        found += [faces for faces in members.values() if len(faces) > 1]
    found.sort(key=len, reverse=True)
    with db.transaction():
        cur = db.cursor()
        cur.execute("UPDATE media_image.faces SET group_no = NULL WHERE group_no IS NOT NULL")
        for group_no, faces in enumerate(found, 1):
            cur.execute("UPDATE media_image.faces SET group_no = %s WHERE id = ANY(%s::uuid[])",
                        (group_no, [str(face_id) for face_id in faces]))
    return [len(faces) for faces in found]


def neighbours(vectors: Any, link: float, k: int = NEIGHBOURS, block: int = 2048) -> list[list[tuple[int, float]]]:
    """For each row, its nearest `k` other rows that are at least `link` alike."""
    import numpy as np

    count = len(vectors)
    found: list[list[tuple[int, float]]] = []
    for start in range(0, count, block):
        alike = vectors[start:start + block] @ vectors.T
        for row, sims in enumerate(alike):
            sims[start + row] = -1.0
            top = np.argpartition(-sims, min(k, count - 1) - 1)[:k] if count > k else np.arange(count)
            found.append([(int(j), float(sims[j])) for j in top if sims[j] >= link])
    return found


def whispers(edges: list[list[tuple[int, float]]], rounds: int = 20, seed: int = 7) -> list[int]:
    """Chinese whispers over a graph given as each node's weighted neighbours."""
    import random

    # Edges go both ways, whichever side found them.
    both: list[dict[int, float]] = [{} for _ in edges]
    for node, near in enumerate(edges):
        for other, weight in near:
            both[node][other] = max(both[node].get(other, 0.0), weight)
            both[other][node] = max(both[other].get(node, 0.0), weight)
    labels = list(range(len(edges)))
    order = list(range(len(edges)))
    rng = random.Random(seed)
    for _ in range(rounds):
        rng.shuffle(order)
        changed = False
        for node in order:
            if not both[node]:
                continue
            pull: dict[int, float] = {}
            for other, weight in both[node].items():
                pull[labels[other]] = pull.get(labels[other], 0.0) + weight
            best = max(pull, key=lambda label: (pull[label], -label))
            if best != labels[node]:
                labels[node], changed = best, True
        if not changed:
            break
    return labels


def suggest(model: str | None = None, *, least: float = SUGGEST) -> int:
    """Offer every unnamed clear face the person it is most like, for each model's faces apart.

    Returns how many faces were offered someone.
    """
    return sum(_suggest(each, least) for each in ([model] if model else models()))


def _suggest(model: str, least: float) -> int:
    """Offer `model`'s unnamed clear faces the person each is most like.

    A person's likeness to a face is the mean of their two named faces most
    like it (or the one, if they have one), so a single odd example does not
    carry a guess on its own.
    """
    import numpy as np

    named_ids, named = _vectors("f.model = %s AND f.persona_id IS NOT NULL", (model,))
    cur = db.cursor()
    cur.execute("SELECT id, persona_id FROM media_image.faces WHERE model = %s AND persona_id IS NOT NULL", (model,))
    whose = dict(cur.fetchall())
    people = sorted({whose[face_id] for face_id in named_ids}, key=str)
    cur.execute(
        """SELECT id, embedding, not_ids FROM media_image.faces
            WHERE model = %s AND persona_id IS NULL AND NOT ignored AND clear AND embedding IS NOT NULL""",
        (model,))
    open_faces = cur.fetchall()
    offered: list[tuple[Any, Any, float]] = []
    if people and open_faces:
        column = {person: n for n, person in enumerate(people)}
        owner = np.asarray([column[whose[face_id]] for face_id in named_ids])
        vectors = np.asarray([row[1] for row in open_faces], dtype=np.float32)
        alike = vectors @ named.T
        for row, (face_id, _, not_ids) in enumerate(open_faces):
            refused = {str(other) for other in (not_ids or [])}
            best, best_score = None, least
            for person, n in column.items():
                if str(person) in refused:
                    continue
                sims = alike[row][owner == n]
                top = np.sort(sims)[-2:]
                score = float(top.mean())
                if score >= best_score:
                    best, best_score = person, score
            if best is not None:
                offered.append((face_id, best, best_score))
    with db.transaction():
        cur = db.cursor()
        cur.execute("UPDATE media_image.faces SET suggested_id = NULL, likeness = NULL "
                    "WHERE model = %s AND suggested_id IS NOT NULL", (model,))
        for face_id, person, score in offered:
            cur.execute("UPDATE media_image.faces SET suggested_id = %s, likeness = %s WHERE id = %s",
                        (person, score, face_id))
    return len(offered)


# Naming ------------------------------------------------------------------------------------------


def _person(who: str, new: bool) -> Any:
    """The id of the person `who` names: by their id, their slug or their name."""
    import re

    from ..speakers import SpeakerError
    from ..speakers.names import person

    if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", who.strip().lower()):
        cur = db.cursor()
        cur.execute("SELECT id FROM media.personas WHERE id = %s", (who.strip(),))
        row = cur.fetchone()
        if not row:
            raise FaceError(f"there is nobody with the id {who}")
        return row[0]
    try:
        return person(who, new=new)
    except SpeakerError as error:
        raise FaceError(str(error)) from error


def name_faces(face_ids: Iterable[Any], who: str | None, *, new: bool = False, beside: bool | None = None) -> int:
    """Say that these faces are `who`'s, or with None that nobody has said whose they are; and so say their
    photographs' notes (`faces.noted`: in the engine's store, or with `beside` beside each photograph)."""
    ids = [str(face_id) for face_id in face_ids]
    named = _name_faces(ids, who, new)
    from . import noted

    noted.noted(ids, beside=beside)
    return named


def _name_faces(ids: list[str], who: str | None, new: bool) -> int:
    with db.transaction():
        persona_id = None if who is None else _person(who, new)
        cur = db.cursor()
        cur.execute(
            """UPDATE media_image.faces
                  SET persona_id = %s, named_at = CASE WHEN %s::uuid IS NULL THEN NULL ELSE now() END,
                      suggested_id = NULL, likeness = NULL, group_no = NULL, ignored = false,
                      not_ids = array_remove(not_ids, %s::uuid)
                WHERE id = ANY(%s::uuid[])""",
            (persona_id, persona_id, persona_id, ids))
        return cur.rowcount


def name_group(group_no: int, who: str, *, new: bool = False, leave_out: Iterable[Any] = (),
               beside: bool | None = None) -> int:
    """Name every face of a group, but those left out, which leave the group."""
    left = [str(face_id) for face_id in leave_out]
    cur = db.cursor()
    cur.execute("SELECT id FROM media_image.faces WHERE group_no = %s AND NOT (id = ANY(%s::uuid[]))",
                (group_no, left))
    members = [row[0] for row in cur.fetchall()]
    if not members:
        raise FaceError(f"there is no group {group_no}; run `media faces group` to group the faces again")
    with db.transaction():
        named = _name_faces([str(member) for member in members], who, new)
        db.cursor().execute("UPDATE media_image.faces SET group_no = NULL WHERE id = ANY(%s::uuid[])", (left,))
    from . import noted

    noted.noted(members, beside=beside)
    return named


def refuse(face_ids: Iterable[Any], *, beside: bool | None = None) -> int:
    """Say that each face is not who it was suggested to be; and so say their photographs' notes."""
    ids = [str(face_id) for face_id in face_ids]
    cur = db.cursor()
    cur.execute(
        """UPDATE media_image.faces
              SET not_ids = array_append(not_ids, suggested_id), suggested_id = NULL, likeness = NULL
            WHERE id = ANY(%s::uuid[]) AND suggested_id IS NOT NULL""",
        (ids,))
    refused = cur.rowcount
    from . import noted

    noted.noted(ids, beside=beside)
    return refused


def ignore(face_ids: Iterable[Any], ignored: bool = True) -> int:
    """Set faces aside as not faces, or as nobody to name; or bring them back."""
    cur = db.cursor()
    cur.execute(
        """UPDATE media_image.faces SET ignored = %s, group_no = CASE WHEN %s THEN NULL ELSE group_no END,
                  suggested_id = CASE WHEN %s THEN NULL ELSE suggested_id END
            WHERE id = ANY(%s::uuid[])""",
        (ignored, ignored, ignored, [str(face_id) for face_id in face_ids]))
    return cur.rowcount


def draw(asset_id: Any, x: float, y: float, w: float, h: float, who: str, *, new: bool = False,
         beside: bool | None = None) -> Any:
    """A face nobody's model found, drawn by a person, and whose it is; said in its photograph's notes too.
    Returns its id."""
    face_id = _draw(asset_id, x, y, w, h, who, new)
    from . import noted

    noted.noted([face_id], beside=beside)
    return face_id


def _draw(asset_id: Any, x: float, y: float, w: float, h: float, who: str, new: bool) -> Any:
    with db.transaction():
        persona_id = _person(who, new)
        cur = db.cursor()
        cur.execute("SELECT coalesce(max(idx) + 1, 0) FROM media_image.faces WHERE asset_id = %s", (asset_id,))
        idx = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h, persona_id, named_at)
               VALUES (%s, %s, 'person', %s, %s, %s, %s, %s, now()) RETURNING id""",
            (asset_id, idx, x, y, w, h, persona_id))
        return cur.fetchone()[0]


# What there is ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    id: Any
    slug: str
    name: str
    faces: int
    suggested: int
    #: A face of theirs to show: their clearest named face.
    face_id: Any


def people() -> list[Person]:
    """Everyone with a face named or suggested, most faces first."""
    cur = db.cursor()
    cur.execute(
        """SELECT p.id, p.slug, p.name,
                  (SELECT count(*) FROM media_image.faces f WHERE f.persona_id = p.id),
                  (SELECT count(*) FROM media_image.faces f WHERE f.suggested_id = p.id AND f.persona_id IS NULL),
                  (SELECT f.id FROM media_image.faces f WHERE f.persona_id = p.id
                    ORDER BY f.clear DESC, f.pixels DESC NULLS LAST LIMIT 1)
             FROM media.personas p
            WHERE EXISTS (SELECT 1 FROM media_image.faces f WHERE f.persona_id = p.id OR f.suggested_id = p.id)
            ORDER BY 4 DESC, p.name""")
    return [Person(*row) for row in cur.fetchall()]


@dataclass(frozen=True)
class Group:
    number: int
    faces: int
    #: Whose most of its faces are suggested to be, if anyone's.
    like: str | None
    face_ids: list[Any]


def groups(limit: int | None = None) -> list[Group]:
    """The groups of faces nobody has named, largest first."""
    cur = db.cursor()
    cur.execute(
        """SELECT f.group_no, count(*),
                  (SELECT p.name FROM media_image.faces g JOIN media.personas p ON p.id = g.suggested_id
                    WHERE g.group_no = f.group_no GROUP BY p.name
                   HAVING count(*) * 2 > (SELECT count(*) FROM media_image.faces h WHERE h.group_no = f.group_no)
                    LIMIT 1),
                  array_agg(f.id ORDER BY f.pixels DESC NULLS LAST)
             FROM media_image.faces f
            WHERE f.group_no IS NOT NULL AND f.persona_id IS NULL AND NOT f.ignored
            GROUP BY f.group_no ORDER BY 2 DESC, 1 LIMIT %s""",
        (limit,))
    return [Group(number, count, like, list(ids)) for number, count, like, ids in cur.fetchall()]
