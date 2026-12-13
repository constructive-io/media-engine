"""The current view (§10 of docs/MEDIA-NOTES.md): what is true now, worked out from the log.

1. A withdrawn note and a replaced one are dropped, and so are the copies made of them. A model or a rule can
   neither withdraw nor replace what a person said.
2. The rest are grouped by the question they answer: their kind, the camera, and what each kind is about (`KEYS`).
3. Within a group, a person beats any model or rule; between people the newer note wins; between models the
   surer one, then the newer. A note loses only where it overlaps one that ranks above it *and says something
   else*; two that agree both stand.
4. Every loss is kept as a disagreement: a model people keep overruling in one kind is something to learn from.

Times are in the subject's clock. A note with no `when` is about the whole file, from minus to plus infinity.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from .model import Note, Notes, parse_datetime

Interval = tuple[float, float]
WHOLE: Interval = (-math.inf, math.inf)

#: What each kind is about: two notes answer the same question when these are the same (and the kind and the
#: camera). `who` is the people in the note; `value.X` a field of its value; `value` with no field, the names of
#: the fields it has. A kind not here is about its `who`.
KEYS: dict[str, tuple[str, ...]] = {
    "person": ("who", "value"),
    "speaker": (),
    "object": ("value.label",),
    "scene": (),
    "words": (),
    "topic": ("value.label",),
    "tag": ("value.label",),
    "description": (),
    "date": (),
    "interest": ("value.rank",),
    "look": ("who",),
    "crop": ("value.aspect",),
    "still": ("value.use",),
    "camera": ("value.camera",),
    "moment": ("value.label",),
    "cut": ("value.at",),
    "avoid": ("who",),
    "quality": ("value.aspect",),
    "filler": (),
    "verdict": (),
    "pair": ("value.better", "value.worse"),
    "correction": ("value.what",),
    "posted": ("value.where",),
    "result": (),
    "rating": (),
    "comment": (),
    "metadata": ("value.source",),
    "permission": ("who", "value.for"),
    "private": ("value.level",),
}
DEFAULT_KEY = ("who",)

#: How sure a model, a rule or an app is when it does not say. The engine records facts: 1.
DEFAULT_SURE = 0.5


def canonical(value: Any) -> str:
    """One way of writing a JSON value, the same in every language: keys sorted, a whole number with no point."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return "null"
        return str(int(value)) if float(value).is_integer() else repr(float(value))
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonical(one) for one in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(_string(str(key)) + ":" + canonical(value[key]) for key in sorted(value)) + "}"
    raise TypeError(f"not a JSON value: {value!r}")


def _string(text: str) -> str:
    out = ['"']
    for letter in text:
        if letter == '"':
            out.append('\\"')
        elif letter == "\\":
            out.append("\\\\")
        elif ord(letter) < 0x20:
            out.append(f"\\u{ord(letter):04x}")
        else:
            out.append(letter)
    out.append('"')
    return "".join(out)


def key(note: Note) -> str:
    """The question a note answers, as a string two notes share when they answer the same one."""
    where = note.where or {}
    parts: list[Any] = [note.kind, where.get("camera")]
    for name in KEYS.get(note.kind, DEFAULT_KEY):
        if name == "who":
            parts.append(sorted(note.who))
        elif name == "value":
            parts.append(sorted(note.value))
        else:
            field_name = name.split(".", 1)[1]
            got = note.value.get(field_name)
            if note.kind == "interest" and field_name == "rank" and got is None:
                got = 1
            parts.append(got)
    if note.kind in ("rating", "moment"):  # what is said of a file and of a stretch of it are two questions
        parts.append(note.when is not None)
    if note.kind == "rating":             # and so are the stars of two places in its picture
        parts.append({name: place for name, place in where.items() if name != "camera"} or None)
    if note.kind == "comment":            # a comment is never another's answer: each stands
        parts.append(note.id)
    if note.kind == "pair":   # the same two cuts, whichever was better
        parts = parts[:2] + sorted(str(one) for one in parts[2:])
    return canonical(parts)


def claim(note: Note) -> str:
    """What a note says, so two notes on one question can be found to agree or not."""
    where = {name: place for name, place in (note.where or {}).items() if name != "camera"}
    return canonical({"sign": 1 if note.sign is None else note.sign, "value": note.value, "where": where or None,
                      "who": sorted(note.who)})


def tier(note: Note) -> int:
    """2 for a person (or an app speaking for one), 1 for a model, a rule or the engine."""
    return 2 if note.by_person else 1


def sureness(note: Note) -> float:
    if note.sure is not None:
        return note.sure
    if note.by_person or note.by.startswith("engine:"):
        return 1.0
    return DEFAULT_SURE


def rank(note: Note) -> tuple[Any, ...]:
    """Higher first: a person over a model; among people the newer; among models the surer, then the newer."""
    stamp = parse_datetime(note.at).timestamp()
    if tier(note) == 2:
        return (2, stamp, 0.0, note.id)
    return (1, sureness(note), stamp, note.id)


def interval(note: Note) -> Interval:
    return WHOLE if note.when is None else (note.when[0], note.when[1])


def overlap(a: Interval, b: Interval) -> Interval | None:
    """Where two stretches meet: a stretch, or one instant where an instant is involved, else None."""
    start, end = max(a[0], b[0]), min(a[1], b[1])
    if start < end:
        return (start, end)
    if start == end and (a[0] == a[1] or b[0] == b[1]):
        return (start, end)
    return None


def subtract(pieces: Sequence[Interval], cut: Interval) -> list[Interval]:
    """`pieces` with `cut` taken out. An instant inside `cut` goes; a stretch keeps only what has length."""
    out: list[Interval] = []
    for piece in pieces:
        met = overlap(piece, cut)
        if met is None:
            out.append(piece)
            continue
        if piece[0] == piece[1]:
            continue
        if piece[0] < met[0]:
            out.append((piece[0], met[0]))
        if met[1] < piece[1]:
            out.append((met[1], piece[1]))
    return out


@dataclass
class Standing:
    """A note that stands, over `spans` (its whole `when` unless part of it lost)."""

    note: Note
    spans: list[Interval]

    @property
    def trimmed(self) -> bool:
        return self.spans != [interval(self.note)]


@dataclass
class Disagreement:
    kind: str
    winner: Note
    loser: Note
    when: Interval


@dataclass
class View:
    standing: list[Standing] = field(default_factory=list)
    overruled: list[tuple[Note, list[str]]] = field(default_factory=list)
    withdrawn: list[Note] = field(default_factory=list)
    replaced: list[tuple[Note, str]] = field(default_factory=list)
    disagreements: list[Disagreement] = field(default_factory=list)

    def notes(self) -> list[Note]:
        return [one.note for one in self.standing]

    def to_json(self) -> dict[str, Any]:
        """The form the conformance files hold, the same from every implementation."""
        return {
            "standing": [{"id": one.note.id, "when": None if one.note.when is None and not one.trimmed
                          else [_ends(span) for span in one.spans]} for one in self.standing],
            "overruled": [{"id": note.id, "by": by} for note, by in self.overruled],
            "withdrawn": [note.id for note in self.withdrawn],
            "replaced": [{"id": note.id, "by": by} for note, by in self.replaced],
            "disagreements": [{"kind": one.kind, "winner": one.winner.id, "loser": one.loser.id,
                               "when": None if one.when == WHOLE else _ends(one.when)}
                              for one in self.disagreements],
        }


def _ends(span: Interval) -> list[float | None]:
    return [None if math.isinf(end) else end for end in span]


def dropped(notes: Sequence[Note]) -> tuple[dict[str, Note], dict[str, str]]:
    """Which notes are withdrawn (by id) and which replaced (id to the note that replaced it)."""
    by_id = {note.id: note for note in notes}
    withdrawn: dict[str, Note] = {}
    replaced: dict[str, str] = {}
    for note in notes:
        for target, how in [(one, "withdraws") for one in note.withdraws] + [(one, "replaces") for one in note.replaces]:
            old = by_id.get(target)
            if old is None or old.id == note.id:
                continue
            if old.by_person and not note.by_person:
                continue   # a model does not take back what a person said
            if how == "withdraws":
                withdrawn.setdefault(target, note)
            elif (parse_datetime(note.at), note.id) > (parse_datetime(old.at), old.id):
                replaced.setdefault(target, note.id)
    # Copies of a dropped note go with it.
    gone = set(withdrawn) | set(replaced)
    changed = True
    while changed:
        changed = False
        for note in notes:
            source = (note.via or {}).get("note")
            if source in gone and note.id not in gone:
                withdrawn[note.id] = by_id[source]
                gone.add(note.id)
                changed = True
    return withdrawn, replaced


def view(notes: Notes | Iterable[Note], *, when: tuple[float, float] | None = None,
         kinds: Iterable[str] | None = None) -> View:
    """The current view of a notes file (or any notes in one clock), over `when` and of `kinds` if given."""
    log = list(notes.notes if isinstance(notes, Notes) else notes)
    withdrawn, replaced = dropped(log)
    result = View()
    live: list[Note] = []
    for note in log:
        if note.id in replaced:
            result.replaced.append((note, replaced[note.id]))
        elif note.id in withdrawn:
            result.withdrawn.append(note)
        elif note.kind == "withdraw" or note.withdraws:
            continue   # a note that takes others back says nothing itself
        else:
            live.append(note)
    groups: dict[str, list[Note]] = {}
    for note in live:
        groups.setdefault(key(note), []).append(note)
    outcome: dict[str, tuple[list[Interval], list[str]]] = {}
    for group in groups.values():
        ranked = sorted(group, key=rank, reverse=True)
        above: list[tuple[Note, list[Interval]]] = []
        for note in ranked:
            pieces = [interval(note)]
            beaten_by: list[str] = []
            said = claim(note)
            for winner, spans in above:
                if claim(winner) == said:
                    continue
                for span in spans:
                    for piece in list(pieces):
                        met = overlap(piece, span)
                        if met is None:
                            continue
                        result.disagreements.append(Disagreement(note.kind, winner, note, met))
                        if winner.id not in beaten_by:
                            beaten_by.append(winner.id)
                    pieces = subtract(pieces, span)
            outcome[note.id] = (pieces, beaten_by)
            if pieces:
                above.append((note, pieces))
    for note in live:
        pieces, beaten_by = outcome[note.id]
        if pieces:
            result.standing.append(Standing(note, pieces))
        else:
            result.overruled.append((note, beaten_by))
    order = {note.id: n for n, note in enumerate(log)}
    result.disagreements.sort(key=lambda one: (order[one.loser.id], order[one.winner.id], one.when))
    return _narrowed(result, when, set(kinds) if kinds is not None else None)


def _narrowed(result: View, when: tuple[float, float] | None, kinds: set[str] | None) -> View:
    if when is None and kinds is None:
        return result

    def keep(note: Note, spans: Sequence[Interval] | None = None) -> bool:
        if kinds is not None and note.kind not in kinds:
            return False
        if when is None:
            return True
        return any(overlap(span, (when[0], when[1])) for span in (spans or [interval(note)]))

    return View(
        standing=[one for one in result.standing if keep(one.note, one.spans)],
        overruled=[(note, by) for note, by in result.overruled if keep(note)],
        withdrawn=[note for note in result.withdrawn if keep(note)],
        replaced=[(note, by) for note, by in result.replaced if keep(note)],
        disagreements=[one for one in result.disagreements
                       if (kinds is None or one.kind in kinds)
                       and (when is None or overlap(one.when, (when[0], when[1])))],
    )
