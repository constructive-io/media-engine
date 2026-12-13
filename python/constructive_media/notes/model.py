"""A notes file read and checked: `media-notes/1` (docs/MEDIA-NOTES.md).

`parse` takes the JSON as loaded and gives a `Notes`, or raises `NotesError` with every problem found, each with
the JSON path it is at (`$.notes[3].when: …`). What the file says and the parser does not know (a key of a later
version, a kind of someone else's) is kept on the object as `extra`, never dropped, and `raw` is the JSON as read,
which is what a writer appends to.

The rules are those of `media-notes.schema.json` and those no schema can say: a span's start is not after its end,
a box lies inside the picture, a note's id is used once in a file, a note does not replace itself.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

SPEC = "media-notes/1"

ULID = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
HASH = re.compile(r"^[a-z][a-z0-9]*:[0-9a-f]{8,128}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
PERSON = re.compile(r"^(persona|cluster):\S+$")
BY = re.compile(r"^(person|model|rule|engine|app):\S+$")
FOR = re.compile(r"^person:\S+$")
KIND = re.compile(r"^[a-z][a-z0-9-]*$")
ASPECT = re.compile(r"^[1-9][0-9]*:[1-9][0-9]*$")
PARTIAL_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2}(T.+)?)?)?$")

#: How far a box may reach past the edge before it is wrong, for rounding.
EDGE = 1e-6

#: The kinds the spec defines (§8). Any other is kept and skipped by a reader; one of someone else's is `x-…`.
CORE_KINDS = (
    "person", "speaker", "object", "scene", "words", "topic", "tag", "description", "date",
    "interest", "look", "crop", "still", "camera",
    "moment", "cut", "avoid", "quality", "filler",
    "verdict", "pair", "correction", "posted", "result",
    "rating", "comment", "metadata",
    "permission", "private", "withdraw",
)

NOTE_KEYS = ("id", "at", "by", "for", "kind", "when", "where", "who", "value", "sign", "sure", "why", "context", "via",
             "replaces", "withdraws")
WHERE_PLACES = ("box", "point", "track", "crop")


class NotesError(ValueError):
    """A notes file that is not as the spec says, with each problem and where it is."""

    def __init__(self, problems: list[str], source: str | None = None) -> None:
        self.problems = list(problems)
        self.source = source
        head = f"{source}: " if source else ""
        if len(problems) == 1:
            super().__init__(head + problems[0])
        else:
            super().__init__(head + f"{len(problems)} problems:\n  " + "\n  ".join(problems))


Span = tuple[float, float]


@dataclass(frozen=True)
class Note:
    """One thing someone said about the file (§6). `raw` is the note as written."""

    id: str
    at: str
    by: str
    kind: str
    when: Span | None = None
    where: dict[str, Any] | None = None
    who: tuple[str, ...] = ()
    value: dict[str, Any] = field(default_factory=dict)
    sign: int | None = None
    sure: float | None = None
    why: str | None = None
    context: dict[str, Any] | None = None
    via: dict[str, Any] | None = None
    replaces: tuple[str, ...] = ()
    withdraws: tuple[str, ...] = ()
    for_: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def moment(self) -> datetime:
        return parse_datetime(self.at)

    @property
    def author(self) -> str:
        """Who it counts as: the person an app spoke for, else who said it."""
        return self.for_ if self.by.startswith("app:") and self.for_ else self.by

    @property
    def by_person(self) -> bool:
        return self.author.startswith("person:")

    def to_json(self) -> dict[str, Any]:
        if self.raw:
            return dict(self.raw)
        return note_json(self)


def note_json(note: Note) -> dict[str, Any]:
    """The note as JSON, keys in the spec's order, empty optional fields left out."""
    out: dict[str, Any] = {"id": note.id, "at": note.at, "by": note.by}
    if note.for_:
        out["for"] = note.for_
    out["kind"] = note.kind
    if note.when is not None:
        out["when"] = [note.when[0], note.when[1]]
    if note.where is not None:
        out["where"] = note.where
    if note.who:
        out["who"] = list(note.who)
    out["value"] = note.value
    for name in ("sign", "sure", "why", "context", "via"):
        if getattr(note, name) is not None:
            out[name] = getattr(note, name)
    if note.replaces:
        out["replaces"] = list(note.replaces)
    if note.withdraws:
        out["withdraws"] = list(note.withdraws)
    out.update(note.extra)
    return out


@dataclass(frozen=True)
class Notes:
    """A whole notes file: the subject, its origin if it was made, and the log."""

    subject: dict[str, Any]
    notes: tuple[Note, ...]
    origin: dict[str, Any] | None = None
    people: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def hash(self) -> str | None:
        return self.subject.get("hash")

    @property
    def name(self) -> str | None:
        return self.subject.get("name")

    @property
    def members(self) -> list[dict[str, Any]]:
        return list(self.subject.get("members") or [])

    @property
    def is_group(self) -> bool:
        return "members" in self.subject

    def note(self, note_id: str) -> Note | None:
        return next((note for note in self.notes if note.id == note_id), None)


def parse_datetime(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


# Checking

class _Check:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def add(self, path: str, message: str) -> None:
        self.problems.append(f"{path}: {message}")

    def object(self, value: Any, path: str) -> bool:
        if not isinstance(value, dict):
            self.add(path, f"should be an object, not {_what(value)}")
            return False
        return True

    def string(self, value: Any, path: str, pattern: re.Pattern[str] | None = None, said: str = "") -> bool:
        if not isinstance(value, str):
            self.add(path, f"should be a string, not {_what(value)}")
            return False
        if pattern is not None and not pattern.match(value):
            self.add(path, f"{value!r} is not {said or 'as the spec says'}")
            return False
        return True

    def number(self, value: Any, path: str, low: float | None = None, high: float | None = None) -> bool:
        if not _is_number(value):
            self.add(path, f"should be a number, not {_what(value)}")
            return False
        if low is not None and value < low or high is not None and value > high:
            bounds = f"from {_num(low)} to {_num(high)}" if low is not None and high is not None else (
                f"at least {_num(low)}" if low is not None else f"at most {_num(high)}")
            self.add(path, f"{_num(value)} should be {bounds}")
            return False
        return True

    def integer(self, value: Any, path: str, low: int | None = None, high: int | None = None) -> bool:
        if not (_is_number(value) and float(value).is_integer()):
            self.add(path, f"should be a whole number, not {_what(value)}")
            return False
        return self.number(value, path, low, high)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value: Any) -> str:
    if _is_number(value) and float(value).is_integer():
        return str(int(value))
    return repr(value)


def _what(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return f"the number {_num(value)}"
    if isinstance(value, str):
        return f"the string {value!r}"
    if isinstance(value, list):
        return "a list"
    return "an object"


def _span(check: _Check, value: Any, path: str) -> Span | None:
    if not (isinstance(value, list) and len(value) == 2):
        check.add(path, f"should be [start, end] in seconds, not {_what(value)}")
        return None
    if not (check.number(value[0], f"{path}[0]") and check.number(value[1], f"{path}[1]")):
        return None
    if value[0] > value[1]:
        check.add(path, f"starts at {_num(value[0])}, after it ends at {_num(value[1])}")
        return None
    return float(value[0]), float(value[1])


def _box(check: _Check, value: Any, path: str) -> bool:
    if not (isinstance(value, list) and len(value) == 4):
        check.add(path, f"should be [x, y, w, h] in fractions of the picture, not {_what(value)}")
        return False
    if not all([check.number(part, f"{path}[{n}]", 0, 1) for n, part in enumerate(value)]):
        return False
    x, y, w, h = value
    if w <= 0 or h <= 0:
        check.add(path, "has no width or no height")
        return False
    if x + w > 1 + EDGE or y + h > 1 + EDGE:
        check.add(path, "reaches past the edge of the picture")
        return False
    return True


def _point(check: _Check, value: Any, path: str) -> bool:
    if not (isinstance(value, list) and len(value) == 2):
        check.add(path, f"should be [x, y] in fractions of the picture, not {_what(value)}")
        return False
    return all([check.number(part, f"{path}[{n}]", 0, 1) for n, part in enumerate(value)])


def _where(check: _Check, value: Any, path: str) -> None:
    if not check.object(value, path):
        return
    places = [name for name in WHERE_PLACES if name in value]
    if not places and "face" not in value:
        check.add(path, "should say one place: box, point, track, crop or face")
    elif len(places) > 1:
        check.add(path, f"says more than one place ({', '.join(places)}); a note has one")
    if "box" in value:
        _box(check, value["box"], f"{path}.box")
    if "point" in value:
        _point(check, value["point"], f"{path}.point")
    if "track" in value:
        track = value["track"]
        if not (isinstance(track, list) and track):
            check.add(f"{path}.track", "should be a list of {t, box}, at least one")
        else:
            last = None
            for n, key in enumerate(track):
                at = f"{path}.track[{n}]"
                if not check.object(key, at):
                    continue
                if "t" not in key or "box" not in key:
                    check.add(at, "needs t and box")
                    continue
                if check.number(key["t"], f"{at}.t"):
                    if last is not None and key["t"] < last:
                        check.add(f"{at}.t", "goes back in time; keys are in order")
                    last = key["t"]
                _box(check, key["box"], f"{at}.box")
    if "face" in value:
        check.string(value["face"], f"{path}.face")
    if "crop" in value and check.object(value["crop"], f"{path}.crop"):
        crop = value["crop"]
        check.string(crop.get("aspect"), f"{path}.crop.aspect", ASPECT, "an aspect such as 9:16")
        _box(check, crop.get("box"), f"{path}.crop.box")
    if "camera" in value:
        check.string(value["camera"], f"{path}.camera", HASH, "a hash such as qh1:…")


def _ids(check: _Check, value: Any, path: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        check.add(path, f"should be a list of note ids, not {_what(value)}")
        return ()
    for n, one in enumerate(value):
        check.string(one, f"{path}[{n}]", ULID, "a note id (a ULID)")
    return tuple(one for one in value if isinstance(one, str))


def _value_rules(check: _Check, raw: dict[str, Any], path: str) -> None:
    """What each core kind's value must hold (§8)."""
    kind = raw.get("kind")
    value = raw.get("value", {})
    if not isinstance(value, dict):
        return
    v = f"{path}.value"

    def need(name: str) -> bool:
        if name not in value:
            check.add(v, f"a {kind} note needs value.{name}")
            return False
        return True

    def need_note(name: str) -> None:
        if name not in raw:
            check.add(path, f"a {kind} note needs {name}")

    who = raw.get("who")
    if kind == "person":
        if not who:
            check.add(path, "a person note needs who")
        for name in ("seen", "heard"):
            if name in value and not isinstance(value[name], bool):
                check.add(f"{v}.{name}", "should be true or false")
    elif kind == "speaker":
        if not who:
            check.add(path, "a speaker note needs who")
        need_note("when")
    elif kind in ("object", "topic", "tag", "moment"):
        if need("label") and not (isinstance(value["label"], str) and value["label"]):
            check.add(f"{v}.label", "should be a word or a few")
        if "count" in value:
            check.integer(value["count"], f"{v}.count", 0)
    elif kind == "scene":
        if "label" not in value and "place" not in value:
            check.add(v, "a scene note needs value.label or value.place")
    elif kind == "words":
        if need("file"):
            check.string(value["file"], f"{v}.file")
    elif kind == "description":
        if need("text"):
            check.string(value["text"], f"{v}.text")
    elif kind == "date":
        if need("at"):
            check.string(value["at"], f"{v}.at", PARTIAL_DATE, "a date such as 1987, 1987-12 or 1987-12-25")
    elif kind == "interest":
        if "rank" in value:
            check.integer(value["rank"], f"{v}.rank", 1)
    elif kind == "look":
        if "where" not in raw and not who:
            check.add(path, "a look note needs where or who")
    elif kind == "crop":
        if need("aspect"):
            check.string(value["aspect"], f"{v}.aspect", ASPECT, "an aspect such as 9:16")
        where = raw.get("where")
        if not (isinstance(where, dict) and "box" in where):
            check.add(path, "a crop note needs where.box")
    elif kind == "still":
        need_note("when")
        if "use" in value:
            check.string(value["use"], f"{v}.use")
    elif kind == "camera":
        if need("camera"):
            check.string(value["camera"], f"{v}.camera", HASH, "a camera's hash such as qh1:…")
    elif kind == "cut":
        need_note("when")
        if need("at") and value["at"] not in ("in", "out", "any"):
            check.add(f"{v}.at", f"should be in, out or any, not {_what(value['at'])}")
    elif kind == "avoid":
        if "reason" in value:
            check.string(value["reason"], f"{v}.reason")
    elif kind == "quality":
        if need("aspect"):
            check.string(value["aspect"], f"{v}.aspect")
        if need("level"):
            check.string(value["level"], f"{v}.level")
    elif kind == "filler":
        if "word" in value:
            check.string(value["word"], f"{v}.word")
    elif kind == "verdict":
        if need("value") and value["value"] not in ("keep", "maybe", "kill"):
            check.add(f"{v}.value", f"should be keep, maybe or kill, not {_what(value['value'])}")
        if "stars" in value:
            check.integer(value["stars"], f"{v}.stars", 1, 5)
        if "reasons" in value and not (isinstance(value["reasons"], list)
                                       and all(isinstance(one, str) for one in value["reasons"])):
            check.add(f"{v}.reasons", "should be a list of words")
    elif kind == "rating":
        if need("stars"):
            check.integer(value["stars"], f"{v}.stars", 1, 5)
    elif kind == "comment":
        if need("text") and not (isinstance(value["text"], str) and value["text"].strip(" \t\r\n")):
            check.add(f"{v}.text", "should be a few words")
    elif kind == "metadata":
        if need("source") and not (isinstance(value["source"], str) and value["source"]):
            check.add(f"{v}.source", "should name where it was read from: exif, container, …")
        if need("fields") and not isinstance(value["fields"], dict):
            check.add(f"{v}.fields", "should be an object of what was read")
    elif kind == "pair":
        for name in ("better", "worse"):
            if need(name):
                check.string(value[name], f"{v}.{name}", HASH, "a cut's hash such as qh1:…")
        if value.get("better") is not None and value.get("better") == value.get("worse"):
            check.add(v, "better and worse are the same cut")
    elif kind == "correction":
        if need("what") and not (isinstance(value["what"], str) and value["what"]):
            check.add(f"{v}.what", "should name what was wrong: frame, camera, span, caption, …")
    elif kind == "posted":
        if need("where"):
            check.string(value["where"], f"{v}.where")
    elif kind == "permission":
        if not who:
            check.add(path, "a permission note needs who")
        if need("ok") and not (isinstance(value["ok"], bool) or value["ok"] == "ask"):
            check.add(f"{v}.ok", f"should be true, false or \"ask\", not {_what(value['ok'])}")
        if "for" in value and value["for"] not in ("public", "private"):
            check.add(f"{v}.for", f"should be public or private, not {_what(value['for'])}")
    elif kind == "private":
        if need("level") and not (isinstance(value["level"], str) and value["level"]):
            check.add(f"{v}.level", "should be house, no-ai, never-post or a level of your own")
    elif kind == "withdraw":
        if not raw.get("withdraws"):
            check.add(path, "a withdraw note needs withdraws")


def _note(check: _Check, raw: Any, path: str) -> Note | None:
    if not check.object(raw, path):
        return None
    before = len(check.problems)
    for name in ("id", "at", "by", "kind"):
        if name not in raw:
            check.add(path, f"needs {name}")
    if "id" in raw:
        check.string(raw["id"], f"{path}.id", ULID, "a ULID (26 letters and digits)")
    if "at" in raw and check.string(raw["at"], f"{path}.at", DATETIME, "a time such as 2026-01-02T09:30:00Z"):
        try:
            parse_datetime(raw["at"])
        except ValueError:
            check.add(f"{path}.at", f"{raw['at']!r} is not a real time")
    if "by" in raw:
        check.string(raw["by"], f"{path}.by", BY, "person:…, model:…, rule:…, engine:… or app:…")
    if "for" in raw:
        check.string(raw["for"], f"{path}.for", FOR, "person:…")
    if "kind" in raw:
        check.string(raw["kind"], f"{path}.kind", KIND, "a kind: lower case letters, digits and dashes")
    when = _span(check, raw["when"], f"{path}.when") if "when" in raw else None
    if "where" in raw:
        _where(check, raw["where"], f"{path}.where")
    who: tuple[str, ...] = ()
    if "who" in raw:
        if isinstance(raw["who"], list):
            for n, one in enumerate(raw["who"]):
                check.string(one, f"{path}.who[{n}]", PERSON, "a person: persona:… or cluster:…")
            who = tuple(one for one in raw["who"] if isinstance(one, str))
        else:
            check.add(f"{path}.who", f"should be a list of people, not {_what(raw['who'])}")
    if "value" in raw:
        check.object(raw["value"], f"{path}.value")
    if "sign" in raw and (raw["sign"] not in (-1, 1) or isinstance(raw["sign"], bool)):
        check.add(f"{path}.sign", f"should be 1 or -1, not {_what(raw['sign'])}")
    if "sure" in raw:
        check.number(raw["sure"], f"{path}.sure", 0, 1)
    if "why" in raw:
        check.string(raw["why"], f"{path}.why")
    if "context" in raw:
        check.object(raw["context"], f"{path}.context")
    if "via" in raw and check.object(raw["via"], f"{path}.via"):
        via = raw["via"]
        for name in ("from", "note"):
            if name not in via:
                check.add(f"{path}.via", f"needs {name}")
        if "from" in via:
            check.string(via["from"], f"{path}.via.from", HASH, "the hash of the file it was copied from")
        if "note" in via:
            check.string(via["note"], f"{path}.via.note", ULID, "a note id (a ULID)")
    replaces = _ids(check, raw["replaces"], f"{path}.replaces") if "replaces" in raw else ()
    withdraws = _ids(check, raw["withdraws"], f"{path}.withdraws") if "withdraws" in raw else ()
    if raw.get("id") in replaces or raw.get("id") in withdraws:
        check.add(path, "replaces or withdraws itself")
    _value_rules(check, raw, path)
    if len(check.problems) > before:
        return None
    return Note(
        id=raw["id"], at=raw["at"], by=raw["by"], kind=raw["kind"], when=when, where=raw.get("where"), who=who,
        value=raw.get("value", {}), sign=raw.get("sign"), sure=None if "sure" not in raw else float(raw["sure"]),
        why=raw.get("why"), context=raw.get("context"), via=raw.get("via"), replaces=replaces, withdraws=withdraws,
        for_=raw.get("for"), extra={key: value for key, value in raw.items() if key not in NOTE_KEYS}, raw=raw,
    )


def _subject(check: _Check, value: Any, path: str) -> None:
    if not check.object(value, path):
        return
    if "kind" not in value:
        check.add(path, "needs kind: video, audio, photo, take, album or other")
    else:
        check.string(value["kind"], f"{path}.kind", KIND, "a kind such as video, audio, photo, take or album")
    if not any(name in value for name in ("hash", "dropbox_hash", "name")):
        check.add(path, "needs hash, or dropbox_hash or name while the hash is not known")
    if "name" in value:
        check.string(value["name"], f"{path}.name")
    if "bytes" in value:
        check.integer(value["bytes"], f"{path}.bytes", 0)
    if "hash" in value:
        check.string(value["hash"], f"{path}.hash", HASH, "a hash such as qh1:…")
    for name in ("sha256", "dropbox_hash"):
        if name in value:
            check.string(value[name], f"{path}.{name}", HEX64, "64 hexadecimal digits")
    if "seconds" in value:
        check.number(value["seconds"], f"{path}.seconds", 0)
    if "size" in value:
        size = value["size"]
        if not (isinstance(size, list) and len(size) == 2):
            check.add(f"{path}.size", "should be [width, height] in pixels")
        else:
            check.integer(size[0], f"{path}.size[0]", 1)
            check.integer(size[1], f"{path}.size[1]", 1)
    if "rate" in value and check.number(value["rate"], f"{path}.rate") and value["rate"] <= 0:
        check.add(f"{path}.rate", "should be more than 0")
    if "taken" in value and check.object(value["taken"], f"{path}.taken"):
        if "at" not in value["taken"]:
            check.add(f"{path}.taken", "needs at")
        else:
            check.string(value["taken"]["at"], f"{path}.taken.at")
    if "first_seen" in value:
        check.string(value["first_seen"], f"{path}.first_seen", DATETIME, "a time such as 2026-01-02T09:30:00Z")
    if "members" in value:
        members = value["members"]
        if not isinstance(members, list):
            check.add(f"{path}.members", "should be a list")
            return
        for n, member in enumerate(members):
            at = f"{path}.members[{n}]"
            if not check.object(member, at):
                continue
            if "hash" not in member and "name" not in member:
                check.add(at, "needs hash or name")
            if "hash" in member:
                check.string(member["hash"], f"{at}.hash", HASH, "a hash such as qh1:…")
            if "name" in member:
                check.string(member["name"], f"{at}.name")
            if "offset" in member:
                check.number(member["offset"], f"{at}.offset")
            if "person" in member:
                check.string(member["person"], f"{at}.person", PERSON, "a person: persona:…")


def _origin(check: _Check, value: Any, path: str) -> None:
    if not check.object(value, path):
        return
    if "made_by" not in value:
        check.add(path, "needs made_by: the command a person would run")
    elif not (isinstance(value["made_by"], str) and value["made_by"]):
        check.add(f"{path}.made_by", "should be the command a person would run")
    if "at" in value:
        check.string(value["at"], f"{path}.at", DATETIME, "a time such as 2026-01-02T09:30:00Z")
    if "recipe" in value:
        check.object(value["recipe"], f"{path}.recipe")
    if "from" not in value:
        check.add(path, "needs from: what it was made from")
        return
    sources = value["from"]
    if not isinstance(sources, list):
        check.add(f"{path}.from", "should be a list")
        return
    for n, source in enumerate(sources):
        at = f"{path}.from[{n}]"
        if not check.object(source, at):
            continue
        if "hash" not in source and "name" not in source:
            check.add(at, "needs hash or name")
        if "hash" in source:
            check.string(source["hash"], f"{at}.hash", HASH, "a hash such as qh1:…")
        for name in ("name", "path", "role"):
            if name in source:
                check.string(source[name], f"{at}.{name}")
        if "spans" in source:
            if not isinstance(source["spans"], list):
                check.add(f"{at}.spans", "should be a list of {src, out}")
            else:
                for m, span in enumerate(source["spans"]):
                    sp = f"{at}.spans[{m}]"
                    if not check.object(span, sp):
                        continue
                    for name in ("src", "out"):
                        if name not in span:
                            check.add(sp, f"needs {name}")
                        else:
                            _span(check, span[name], f"{sp}.{name}")
        if "frame" in source:
            frame = source["frame"]
            if isinstance(frame, list) and frame and isinstance(frame[0], dict):
                last = None
                for m, key in enumerate(frame):
                    kp = f"{at}.frame[{m}]"
                    if not check.object(key, kp):
                        continue
                    if "out" not in key or "box" not in key:
                        check.add(kp, "needs out and box")
                        continue
                    if check.number(key["out"], f"{kp}.out"):
                        if last is not None and key["out"] < last:
                            check.add(f"{kp}.out", "goes back in time; keys are in order")
                        last = key["out"]
                    _box(check, key["box"], f"{kp}.box")
            else:
                _box(check, frame, f"{at}.frame")


def parse(data: Any, *, source: str | None = None) -> Notes:
    """A notes file from its JSON, checked; `NotesError` names every problem and where it is."""
    check = _Check()
    if not check.object(data, "$"):
        raise NotesError(check.problems, source)
    spec = data.get("spec")
    if spec != SPEC:
        if isinstance(spec, str) and spec.startswith("media-notes/"):
            check.add("$.spec", f"{spec!r} is a version this reader does not know; it reads {SPEC}")
        else:
            check.add("$.spec", f"should be {SPEC!r}" + ("" if spec is None else f", not {_what(spec)}"))
        raise NotesError(check.problems, source)
    if "subject" not in data:
        check.add("$", "needs subject")
    else:
        _subject(check, data["subject"], "$.subject")
    if "origin" in data:
        _origin(check, data["origin"], "$.origin")
    people: dict[str, str] = {}
    if "people" in data and check.object(data["people"], "$.people"):
        for key, name in data["people"].items():
            if not PERSON.match(key):
                check.add(f"$.people[{key!r}]", "should be keyed by persona:… or cluster:…")
            elif not isinstance(name, str):
                check.add(f"$.people[{key!r}]", f"should be a name, not {_what(name)}")
            else:
                people[key] = name
    notes: list[Note] = []
    if "notes" not in data:
        check.add("$", "needs notes (a list, empty at first)")
    elif not isinstance(data["notes"], list):
        check.add("$.notes", "should be a list")
    else:
        seen: dict[str, int] = {}
        for n, raw in enumerate(data["notes"]):
            note = _note(check, raw, f"$.notes[{n}]")
            if note is None:
                continue
            if note.id in seen:
                check.add(f"$.notes[{n}].id", f"{note.id} is used already, by $.notes[{seen[note.id]}]")
                continue
            seen[note.id] = n
            notes.append(note)
    if check.problems:
        raise NotesError(check.problems, source)
    known = ("spec", "subject", "origin", "people", "notes")
    return Notes(subject=data["subject"], notes=tuple(notes), origin=data.get("origin"), people=people,
                 extra={key: value for key, value in data.items() if key not in known}, raw=data)


def check_note(raw: dict[str, Any]) -> Note:
    """One note on its own, checked as it would be in a file."""
    check = _Check()
    note = _note(check, raw, "$")
    if check.problems or note is None:
        raise NotesError(check.problems)
    return note


def warnings(notes: Notes) -> list[str]:
    """What is allowed and still worth saying: a kind nobody defined, a group with no members."""
    said = []
    for n, note in enumerate(notes.notes):
        if note.kind not in CORE_KINDS and not note.kind.startswith("x-"):
            said.append(f"$.notes[{n}].kind: {note.kind!r} is not a core kind; one of your own is written x-OWNER-NAME")
    return said
