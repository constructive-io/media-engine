"""What the engine already recognises, as notes, and back (docs/MEDIA-NOTES.md, "How existing recognition maps to
notes").

The engine's tables hold who and what it found, each in the shape its own command needed: faces in photographs
(`media_image.faces`), voices and who spoke each line (`media_video.speaker_clusters`, `segments`), things in
frames (`media_video.detections`), stretches flagged for fillers, bad sound or words said off the record
(`media_video.flags`), and choices people made (`decisions`, `clip_notes`, `exclusions`). Notes are the one shape
all of them can be said in, beside the file, with one name for each person: `persona:SLUG`, the slug of
`media.personas`, the same in photographs, recordings and videos.

Each `*_note(s)` function below turns rows (dicts, as a query gives them) into notes and touches nothing;
`export(asset_id)` reads one file's rows from the database and gives all of its notes; `named_faces(view)` reads
the other way, the faces a person named in notes, for `name_faces_from_notes` to write into the database.

Nothing here is run by `media photos`, `media shorts` or the review page yet: they are wired to it later.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from . import ulid
from .model import Note
from .store import note as make_note
from .view import View

#: How each flag the engine raises is said as a note: kind, and its value.
FLAGS: dict[str, tuple[str, dict[str, Any]]] = {
    "filler": ("filler", {}),
    "false_start": ("filler", {"flag": "false start"}),
    "repetition": ("filler", {"flag": "repetition"}),
    "long_pause": ("filler", {"flag": "long pause"}),
    "crosstalk": ("quality", {"aspect": "sound", "level": "crosstalk"}),
    "buried_audio": ("quality", {"aspect": "sound", "level": "buried"}),
    "distorted": ("quality", {"aspect": "sound", "level": "distorted"}),
    "hallucination": ("quality", {"aspect": "words", "level": "heard wrong"}),
    "off_record": ("avoid", {"reason": "off-record"}),
    "profanity": ("tag", {"label": "profanity"}),
    "mid_sentence_start": ("cut", {"at": "in"}),
    "truncated_end": ("cut", {"at": "out"}),
}

#: How long a gap between two frames an object is seen in still counts as one stretch, in seconds.
OBJECT_GAP = 2.0


def _when(value: Any) -> str:
    """A database time as a note's `at`."""
    if value is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, str):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _id(at: str) -> str:
    """A ULID made at the note's own time, so exported notes sort as they were said."""
    try:
        moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
        return ulid.new(at_ms=int(moment.timestamp() * 1000))
    except ValueError:
        return ulid.new()


def _note(by: str, kind: str, at: Any, **fields: Any) -> dict[str, Any]:
    made = make_note(by, kind, at=_when(at), **fields)
    made["id"] = _id(made["at"])
    return made


def _model(name: str | None, fallback: str) -> str:
    name = (name or fallback).strip().replace(" ", "-")
    return name if name.startswith(("model:", "rule:")) else f"model:{name}"


def person_id(slug: str) -> str:
    """The one name a person has everywhere: `persona:` and the slug of `media.personas`."""
    return slug if slug.startswith(("persona:", "cluster:")) else f"persona:{slug}"


def face_cluster(group_key: Any) -> str:
    """Faces nobody has named that look like one person: named by the first face of the group, which stays the
    same while the group grows (the group's number does not)."""
    return f"cluster:faces-{str(group_key).replace('-', '')[:12]}"


def voice_cluster(cluster_id: Any) -> str:
    return f"cluster:voice-{str(cluster_id).replace('-', '')[:12]}"


# Photographs

def face_notes(face: Mapping[str, Any], *, slugs: Mapping[Any, str], person: str = "person:me",
               group_key: Any = None) -> list[dict[str, Any]]:
    """One row of `media_image.faces` as notes: a `person` note with the face's box and id. Named by a person:
    by that person, sure. Suggested by the model: by the model, as sure as the face is alike. Ungrouped and unnamed:
    the face's group, as a cluster a later naming replaces. A person who said it is someone else: a note against
    each. A face set aside as not a face says nothing."""
    if face.get("ignored"):
        return []
    where = {"box": [float(face["x"]), float(face["y"]), float(face["w"]), float(face["h"])],
             "face": f"face:{face['id']}"}
    model = _model(face.get("model"), "faces")
    out = []
    if face.get("persona_id") in slugs:
        out.append(_note(person, "person", face.get("named_at"), who=[person_id(slugs[face["persona_id"]])],
                         where=where, value={"seen": True}))
    else:
        if face.get("suggested_id") in slugs:
            sure = face.get("likeness")
            out.append(_note(model, "person", face.get("created_at"), who=[person_id(slugs[face["suggested_id"]])],
                             where=where, value={"seen": True},
                             sure=None if sure is None else max(0.0, min(1.0, float(sure)))))
        elif group_key is not None or face.get("group_no") is not None:
            key = group_key if group_key is not None else face["id"]
            out.append(_note(model, "person", face.get("created_at"), who=[face_cluster(key)], where=where,
                             value={"seen": True}))
    for refused in face.get("not_ids") or []:
        if refused in slugs:
            out.append(_note(person, "person", face.get("named_at") or face.get("created_at"),
                             who=[person_id(slugs[refused])], where=where, value={"seen": True}, sign=-1))
    return out


def date_note(photo: Mapping[str, Any], *, person: str = "person:me") -> dict[str, Any] | None:
    """When a person said a photograph was taken (`media photos` with `taken_source` person), as a `date` note;
    a date read from the camera, the name or the folder is the subject's `taken`, not a note."""
    if photo.get("taken_source") != "person" or photo.get("taken_at") is None:
        return None
    taken = photo["taken_at"]
    text = taken if isinstance(taken, str) else taken.isoformat()
    cut = {"year": 4, "decade": 4, "month": 7, "day": 10}.get(photo.get("taken_precision") or "", len(text))
    value: dict[str, Any] = {"at": text[:cut], "from": "a person"}
    if photo.get("taken_precision") == "decade":
        value["precision"] = "decade"
    return _note(person, "date", photo.get("updated_at"), value=value)


def photo_taken(photo: Mapping[str, Any]) -> dict[str, Any] | None:
    """A subject's `taken` from `media_image.photos`."""
    if photo.get("taken_at") is None:
        return None
    taken = photo["taken_at"]
    text = taken if isinstance(taken, str) else taken.isoformat()
    cut = {"year": 4, "decade": 4, "month": 7, "day": 10}.get(photo.get("taken_precision") or "", len(text))
    return {"at": text[:cut], "from": photo.get("taken_source") or "file"}


# Recordings

def speaker_notes(segments: Iterable[Mapping[str, Any]], clusters: Mapping[Any, Mapping[str, Any]], *,
                  slugs: Mapping[Any, str], person: str = "person:me") -> list[dict[str, Any]]:
    """`media_video.segments` (each line, and the voice it was heard in) as `speaker` notes, one run of lines by one
    voice to a note. Who: the persona the line or its voice was named as, else the voice as a cluster. A line named
    by hand is a person's word; a voice found by its sound is the model's, as sure as the voice holds together."""
    out: list[dict[str, Any]] = []
    run: dict[str, Any] | None = None
    for segment in sorted(segments, key=lambda one: one["start_s"]):
        cluster = clusters.get(segment.get("cluster_id")) or {}
        if segment.get("persona_id") in slugs:
            who, by, sure = person_id(slugs[segment["persona_id"]]), person, None
        elif cluster.get("persona_id") in slugs:
            who, by = person_id(slugs[cluster["persona_id"]]), _model(cluster.get("model"), cluster.get("method") or "voices")
            sure = cluster.get("cohesion")
        elif cluster:
            who, by = voice_cluster(cluster["id"]), _model(cluster.get("model"), cluster.get("method") or "voices")
            sure = cluster.get("cohesion")
        else:
            continue
        start, end = float(segment["start_s"]), float(segment["end_s"])
        if run and run["who"] == [who] and run["by"] == by and start - run["when"][1] <= 1.0:
            run["when"][1] = max(run["when"][1], end)
            continue
        run = _note(by, "speaker", segment.get("created_at") or cluster.get("created_at"), who=[who],
                    when=[start, end], sure=None if sure is None else max(0.0, min(1.0, float(sure))))
        out.append(run)
    return out


def flag_notes(flags: Iterable[Mapping[str, Any]], *, person: str = "person:me") -> list[dict[str, Any]]:
    """`media_video.flags` as notes (`FLAGS`): fillers, poor sound, words said off the record, ends cut mid-thought.
    A flag a person turned down says nothing; one a person accepted is theirs to have said; one asked to be avoided
    is an `avoid` as well."""
    out = []
    for flag in flags:
        if flag.get("accepted") is False or flag["kind"] not in FLAGS:
            continue
        kind, value = FLAGS[flag["kind"]]
        value = dict(value)
        if kind == "filler" and flag.get("detail"):
            value["word"] = flag["detail"]
        by = _model(flag.get("producer"), "flags")
        start, end = float(flag["start_s"]), float(flag["end_s"])
        when = [start, start] if flag["kind"] == "mid_sentence_start" else (
            [end, end] if flag["kind"] == "truncated_end" else [start, end])
        fields: dict[str, Any] = {"when": when, "value": value, "sure": max(0.0, min(1.0, float(flag.get("severity", 0.5)))),
                                  "why": flag.get("detail") if kind != "filler" else None}
        if kind == "cut":
            fields["sign"] = -1
        at = flag.get("decided_at") if flag.get("accepted") else flag.get("created_at")
        if flag.get("accepted"):
            fields.pop("sure")
            by = person
        out.append(_note(by, kind, at, **fields))
        if flag.get("action") == "avoid" and kind != "avoid":
            out.append(_note(by, "avoid", at, when=[start, end], value={"reason": flag["kind"].replace("_", " ")}))
    return out


def object_notes(detections: Sequence[Mapping[str, Any]], *, gap: float = OBJECT_GAP) -> list[dict[str, Any]]:
    """`media_video.detections` (one row a thing a frame, with `t_s` the frame's time) summed up as `object` notes:
    one a thing (a track, or a class) a stretch it stays in view, with how many were seen at once, the box of its
    surest sighting and how sure the model was on the whole. A notes file holds the summary; every box stays in
    the database."""
    groups: dict[tuple[str, Any, str], list[Mapping[str, Any]]] = {}
    for one in detections:
        groups.setdefault((one["class_name"], one.get("track_id"), one.get("model") or "objects"), []).append(one)
    out = []
    for (label, track, model), rows in sorted(groups.items(), key=lambda item: (item[0][0], str(item[0][1]))):
        rows = sorted(rows, key=lambda row: row["t_s"])
        stretch: list[Mapping[str, Any]] = []
        for row in rows + [None]:
            if row is not None and (not stretch or row["t_s"] - stretch[-1]["t_s"] <= gap):
                stretch.append(row)
                continue
            if stretch:
                best = max(stretch, key=lambda one: one["confidence"])
                per_frame: dict[float, int] = {}
                for one in stretch:
                    per_frame[one["t_s"]] = per_frame.get(one["t_s"], 0) + 1
                box = [best["cx"] - best["w"] / 2, best["cy"] - best["h"] / 2, best["w"], best["h"]]
                box = [round(max(0.0, min(1.0, part)), 6) for part in box]
                box[2] = round(min(box[2], 1 - box[0]), 6)
                box[3] = round(min(box[3], 1 - box[1]), 6)
                value: dict[str, Any] = {"label": label, "count": max(per_frame.values())}
                if track is not None:
                    value["track"] = track
                sure = sum(one["confidence"] for one in stretch) / len(stretch)
                out.append(_note(_model(model, "objects"), "object", best.get("created_at"),
                                 when=[float(stretch[0]["t_s"]), float(stretch[-1]["t_s"])],
                                 where={"box": box} if box[2] > 0 and box[3] > 0 else None, value=value,
                                 sure=round(max(0.0, min(1.0, sure)), 4)))
            stretch = [row] if row is not None else []
    return out


def decision_notes(decisions: Iterable[Mapping[str, Any]], shots: Mapping[Any, Mapping[str, Any]], *,
                   person: str = "person:me") -> dict[Any, list[dict[str, Any]]]:
    """`media_video.decisions` on shots as `moment` notes on each shot's file, by asset: a shot kept or not, and a
    shot preferred to another (the pair's weaker word, as a cut's pair is). What a model decided is the model's."""
    out: dict[Any, list[dict[str, Any]]] = {}

    def put(shot_id: Any, sign: int, label: str, decision: Mapping[str, Any], sure: float | None) -> None:
        shot = shots.get(shot_id)
        if not shot:
            return
        by = person if decision.get("source_of", "human") == "human" else _model(decision.get("actor"), "ranker")
        out.setdefault(shot["asset_id"], []).append(_note(
            by, "moment", decision.get("decided_at"), when=[float(shot["start_s"]), float(shot["end_s"])],
            value={"label": label}, sign=sign, sure=sure, why=decision.get("context")))

    for decision in decisions:
        if decision["kind"] == "shot_keep" and decision.get("keep") is not None:
            put(decision.get("chosen_shot"), 1 if decision["keep"] else -1, "kept", decision, None)
        elif decision["kind"] == "shot_pref":
            put(decision.get("chosen_shot"), 1, "preferred", decision, 0.5)
            put(decision.get("rejected_shot"), -1, "preferred", decision, 0.5)
    return out


def member(take_asset: Mapping[str, Any], *, hash_: str, name: str | None, slugs: Mapping[Any, str]) -> dict[str, Any]:
    """A row of `media.take_assets` as a group member: its offset is the take's (seconds added to its own time to
    reach the take's), and whose microphone it is, when that is known."""
    out: dict[str, Any] = {"hash": hash_}
    if name:
        out["name"] = name
    out["role"] = take_asset.get("role") or "camera"
    out["offset"] = float(take_asset.get("offset_s") or 0.0)
    if take_asset.get("persona_id") in slugs:
        out["person"] = person_id(slugs[take_asset["persona_id"]])
    return out


# From the database

def _rows(cur: Any, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    names = [column[0] for column in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def personas(cur: Any) -> tuple[dict[Any, str], dict[str, str]]:
    """Every persona's slug by id, and the `people` map a notes file carries (persona:SLUG to name)."""
    rows = _rows(cur, "SELECT id, slug, name FROM media.personas")
    return {row["id"]: row["slug"] for row in rows}, {person_id(row["slug"]): row["name"] for row in rows}


def _table(cur: Any, name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) IS NOT NULL", (name,))
    return bool(cur.fetchone()[0])


def export(asset_id: Any, *, person: str = "person:me") -> dict[str, Any]:
    """Everything the database knows of one file's people and things, as notes: `{"notes": […], "people": {…}}`.
    Tables a schema module did not deploy are passed over."""
    from .. import db

    cur = db.cursor()
    slugs, people = personas(cur)
    notes: list[dict[str, Any]] = []
    if _table(cur, "media_image.faces"):
        faces = _rows(cur, "SELECT * FROM media_image.faces WHERE asset_id = %s ORDER BY idx", (asset_id,))
        if faces:
            numbers = sorted({face["group_no"] for face in faces if face.get("group_no") is not None})
            groups = {row["group_no"]: row["first"] for row in _rows(
                cur, """SELECT group_no, min(id::text) AS first FROM media_image.faces
                         WHERE group_no = ANY(%s::int[]) GROUP BY group_no""", (numbers,))} if numbers else {}
            for face in faces:
                notes.extend(face_notes(face, slugs=slugs, person=person, group_key=groups.get(face.get("group_no"))))
        photo = _rows(cur, "SELECT * FROM media_image.photos WHERE asset_id = %s", (asset_id,))
        if photo and (said := date_note(photo[0], person=person)):
            notes.append(said)
    if _table(cur, "media_video.segments"):
        clusters = {row["id"]: row for row in _rows(
            cur, "SELECT * FROM media_video.speaker_clusters WHERE asset_id = %s", (asset_id,))}
        segments = _rows(cur, "SELECT * FROM media_video.segments WHERE asset_id = %s ORDER BY idx", (asset_id,))
        notes.extend(speaker_notes(segments, clusters, slugs=slugs, person=person))
    if _table(cur, "media_video.flags"):
        notes.extend(flag_notes(_rows(cur, "SELECT * FROM media_video.flags WHERE asset_id = %s ORDER BY start_s",
                                      (asset_id,)), person=person))
    if _table(cur, "media_video.detections"):
        notes.extend(object_notes(_rows(
            cur, """SELECT d.*, f.t_s FROM media_video.detections d
                      JOIN media_video.frames f ON f.id = d.frame_id
                      JOIN media_video.shots s ON s.id = f.shot_id
                     WHERE s.asset_id = %s""", (asset_id,))))
    if _table(cur, "media_video.decisions"):
        shots = {row["id"]: row for row in _rows(
            cur, "SELECT id, asset_id, start_s, end_s FROM media_video.shots WHERE asset_id = %s", (asset_id,))}
        if shots:
            decisions = _rows(cur, """SELECT * FROM media_video.decisions
                                       WHERE chosen_shot = ANY(%s) OR rejected_shot = ANY(%s)""",
                              (list(shots), list(shots)))
            notes.extend(decision_notes(decisions, shots, person=person).get(asset_id, []))
    used = {who for one in notes for who in one.get("who", [])}
    return {"notes": notes, "people": {key: name for key, name in people.items() if key in used}}


# Back into the database

def named_faces(current: View) -> list[tuple[str, str, Note]]:
    """The faces people named in notes and stand now: (face id, persona slug, the note), from `person` notes by a
    person with `where.face` and one persona in `who`."""
    out = []
    for one in current.standing:
        note = one.note
        if note.kind != "person" or not note.by_person or note.sign == -1 or len(note.who) != 1:
            continue
        face = (note.where or {}).get("face", "")
        if face.startswith("face:") and note.who[0].startswith("persona:"):
            out.append((face[len("face:"):], note.who[0][len("persona:"):], note))
    return out


def name_faces_from_notes(current: View) -> tuple[int, list[str]]:
    """Write what people said in notes into `media_image.faces`: each named face given its persona, as `media faces
    name` does. A persona the database does not have is said, not made. How many faces changed, and what was not."""
    from .. import db

    cur = db.cursor()
    slugs = {slug: persona for persona, slug in personas(cur)[0].items()}
    changed, unknown = 0, []
    for face_id, slug, note in named_faces(current):
        if slug not in slugs:
            unknown.append(f"persona:{slug} is not in media.personas")
            continue
        cur.execute("""UPDATE media_image.faces SET persona_id = %s, named_at = %s
                        WHERE id::text = %s AND persona_id IS DISTINCT FROM %s""",
                    (slugs[slug], note.at, face_id, slugs[slug]))
        changed += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    return changed, unknown
