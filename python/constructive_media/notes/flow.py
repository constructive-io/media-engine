"""Notes on an output, carried back to what it was made from (§9.2 of docs/MEDIA-NOTES.md).

`flow_back(note, output)` gives, for each source in `output.origin.from`, the notes to add to that source's notes
file: in its clock and its frame, marked `via` the output and the note. Some change kind on the way (`FLOWS`);
a note about the picture goes only to sources of the picture, one about the sound only to sources of the sound,
and one source used for both gets one copy. A note that withdraws or replaces notes already carried back takes
their copies back too, given what each source holds (`held`).

Pure: nothing is read or written here. `store.add` writes the result.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import clocks, ulid
from .model import Note, Notes, note_json

#: Kinds carried back as they are, mapped into the source's clock and frame.
SAME = ("avoid", "camera", "crop", "cut", "filler", "interest", "look", "moment", "object", "permission", "person",
        "quality", "rating", "scene", "speaker", "still", "topic")
#: Kinds that change on the way back: see `_converted`.
CONVERTED = ("verdict", "pair", "correction")
#: The roles of a source notes flow back to; music, captions, overlays and references are left alone.
ROLES = ("picture", "sound")
#: Kinds about the picture alone, and about the sound alone.
PICTURE = ("camera", "crop", "interest", "look", "object", "scene", "still")
SOUND = ("filler",)
#: A pair says less than a verdict: what it carries back is this sure, at most.
PAIR_SURE = 0.5


@dataclass
class Flowed:
    """The notes for one source."""

    source: dict[str, Any]
    notes: list[dict[str, Any]]

    @property
    def hash(self) -> str | None:
        return self.source.get("hash")

    def to_json(self) -> dict[str, Any]:
        source = {name: self.source[name] for name in ("hash", "name", "role") if name in self.source}
        return {"source": source, "notes": self.notes}


def _sound_or_picture(note: Note) -> str | None:
    """'picture' or 'sound' for a note about only one of them; None for one about both."""
    if note.kind in PICTURE:
        return "picture"
    if note.kind in SOUND:
        return "sound"
    if note.kind == "quality":
        return "sound" if str(note.value.get("aspect")) in ("sound", "noise", "wind") else "picture"
    if note.kind == "person":
        seen, heard = note.value.get("seen"), note.value.get("heard")
        if heard and not seen:
            return "sound"
        if seen and not heard:
            return "picture"
    return None


def _copy(note: Note, *, kind: str | None = None, when: Any = "same", where: Any = "same",
          who: Sequence[str] | None = None, value: dict[str, Any] | None = None, sign: Any = "same",
          sure: Any = "same") -> dict[str, Any]:
    """The note as it will be written on a source, before `when`, `where` and `via` are set."""
    out: dict[str, Any] = {"at": note.at, "by": note.by}
    if note.for_:
        out["for"] = note.for_
    out["kind"] = kind or note.kind
    out["_when"] = note.when if when == "same" else when
    out["_where"] = note.where if where == "same" else where
    chosen_who = list(note.who) if who is None else list(who)
    if chosen_who:
        out["who"] = chosen_who
    out["value"] = dict(note.value if value is None else value)
    chosen_sign = note.sign if sign == "same" else sign
    if chosen_sign is not None:
        out["sign"] = chosen_sign
    chosen_sure = note.sure if sure == "same" else sure
    if chosen_sure is not None:
        out["sure"] = chosen_sure
    if note.why is not None:
        out["why"] = note.why
    if note.context is not None:
        out["context"] = note.context
    return out


def _framing(note: Note, value: Any, sign: int) -> dict[str, Any] | None:
    """A correction's `was` or `should` for the frame, as a look note: `follow:PERSON` or a place."""
    if isinstance(value, str) and value.startswith("follow:"):
        return _copy(note, kind="look", who=[value[len("follow:"):]], where=None, value={}, sign=sign)
    if isinstance(value, dict) and any(name in value for name in ("box", "point", "track", "crop")):
        return _copy(note, kind="look", who=[], where=value, value={}, sign=sign)
    return None


def _converted(note: Note, output: Notes) -> list[dict[str, Any]]:
    """What a verdict, a pair or a correction becomes on a source, still in the output's clock and frame."""
    value = note.value
    if note.kind == "verdict":
        said = value.get("value")
        if said not in ("keep", "kill"):
            return []   # a maybe says nothing about the footage
        carried = {"label": "cut", "verdict": said}
        for name in ("stars", "reasons"):
            if name in value:
                carried[name] = value[name]
        return [_copy(note, kind="moment", value=carried, sign=1 if said == "keep" else -1, where=None)]
    if note.kind == "pair":
        if output.hash and output.hash == value.get("better"):
            sign = 1
        elif output.hash and output.hash == value.get("worse"):
            sign = -1
        else:
            return []
        sure = PAIR_SURE * (note.sure if note.sure is not None else 1.0)
        return [_copy(note, kind="moment", value={"label": "pair", "better": value.get("better"),
                                                  "worse": value.get("worse")}, sign=sign, sure=sure, where=None)]
    if note.kind == "correction":
        what = value.get("what")
        if what == "frame":
            made = [_framing(note, value.get("should"), 1), _framing(note, value.get("was"), -1)]
            return [one for one in made if one is not None]
        if what == "camera":
            made = []
            for name, sign in (("should", 1), ("was", -1)):
                camera = value.get(name)
                if isinstance(camera, str) and camera:
                    made.append(_copy(note, kind="camera", value={"camera": camera}, sign=sign, where=None, who=[]))
            return made
        if what == "span":
            return _span_correction(note)
    return []


def _span_correction(note: Note) -> list[dict[str, Any]]:
    """"Start later": `was` and `should` are [start, end] in the output's clock; each end that moved becomes a cut
    hint: + where it should be, - where it was. Times are carried later, past the spans if need be."""
    was, should = note.value.get("was"), note.value.get("should")
    if not (isinstance(was, list) and isinstance(should, list) and len(was) == 2 and len(should) == 2):
        return []
    made = []
    for end, at in ((0, "in"), (1, "out")):
        if was[end] is None or should[end] is None or was[end] == should[end]:
            continue
        for t, sign in ((should[end], 1), (was[end], -1)):
            one = _copy(note, kind="cut", value={"at": at}, sign=sign, where=None, who=[])
            one["_instant"] = float(t)
            made.append(one)
    return made


def _for_role(made: dict[str, Any], note: Note, role: str) -> bool:
    only = _sound_or_picture(note) if made["kind"] == note.kind else (
        "picture" if made["kind"] in ("look", "camera") else None)
    return only is None or only == role


def _finish(made: dict[str, Any], output: Notes, note: Note, source: dict[str, Any],
            new_id: Callable[[], str]) -> list[dict[str, Any]]:
    """Place one carried note in the source's clock and frame: one note for each stretch it falls on."""
    role = source.get("role")
    where = made.pop("_where", None)
    when = made.pop("_when", None)
    instant = made.pop("_instant", None)
    if instant is not None:
        mapped = clocks.time_to_src(instant, source)
        stretches: list[Any] = [None] if mapped is None else [(mapped, mapped)]
    else:
        got = clocks.out_to_src(when, source)
        stretches = [None] if got is None else got
    out = []
    for stretch in stretches:
        one = {"id": "", **made}
        if stretch is not None:
            one["when"] = [stretch[0], stretch[1]]
        if where is not None:
            if role != "picture":
                if made["kind"] in ("look", "crop"):
                    continue   # a place in the picture means nothing to a sound
            else:
                at = clocks.middle(when) if instant is None else instant
                carried = clocks.where_to_src(where, source, at)
                if carried is None and made["kind"] in ("look", "crop"):
                    continue
                if carried is not None:
                    one["where"] = carried
        one["via"] = {"from": output.hash or "", "note": note.id,
                      "mapped": "origin.spans" if stretch is not None or instant is not None else "origin"}
        ordered = {name: one[name] for name in ("id", "at", "by", "for", "kind", "when", "where", "who", "value",
                                                "sign", "sure", "why", "context", "via") if name in one}
        ordered["id"] = new_id()
        out.append(ordered)
    return out


def flow_back(note: Note | dict[str, Any], output: Notes, *, held: Mapping[str, Sequence[Note]] | None = None,
              new_id: Callable[[], str] = ulid.new) -> list[Flowed]:
    """The notes `note`, said of `output`, adds to each of its sources. `held` is what each source's notes file
    holds already, by the source's hash, to find the copies a withdraw or a replace takes back."""
    if isinstance(note, dict):
        from .model import check_note

        note = check_note(note)
    if output.origin is None or not output.hash:
        return []
    held = held or {}
    taken_back = list(note.withdraws) + list(note.replaces)
    result: list[Flowed] = []
    seen: dict[str, Flowed] = {}
    for source in output.origin.get("from") or []:
        role = source.get("role")
        if role not in ROLES:
            continue
        name = source.get("hash") or source.get("name") or ""
        made: list[dict[str, Any]] = []
        if note.kind in SAME and not note.withdraws:
            made = [_copy(note)]
        elif note.kind in CONVERTED and not note.withdraws:
            made = _converted(note, output)
        made = [one for one in made if _for_role(one, note, role)]
        placed: list[dict[str, Any]] = []
        for one in made:
            placed.extend(_finish(one, output, note, source, new_id))
        old_copies = [copy.id for copy in held.get(source.get("hash") or "", ())
                      if copy.via and copy.via.get("from") == output.hash and copy.via.get("note") in taken_back]
        if old_copies and placed and note.replaces:
            for one in placed:
                one["replaces"] = list(old_copies)
        elif old_copies:
            placed.append({"id": new_id(), "at": note.at, "by": note.by, **({"for": note.for_} if note.for_ else {}),
                           "kind": "withdraw", "value": {}, "withdraws": list(old_copies),
                           "via": {"from": output.hash, "note": note.id, "mapped": "origin"}})
        if not placed:
            continue
        if name in seen:
            # One source used for picture and sound: one copy of what is about both.
            have = {_same(one) for one in seen[name].notes}
            seen[name].notes.extend(one for one in placed if _same(one) not in have)
            continue
        flowed = Flowed(source, placed)
        seen[name] = flowed
        result.append(flowed)
    return result


def _same(note: dict[str, Any]) -> str:
    from .view import canonical

    return canonical({key: value for key, value in note.items() if key != "id"})


def as_notes(flowed: Flowed) -> list[Note]:
    from .model import check_note

    return [check_note(one) for one in flowed.notes]


__all__ = ["Flowed", "flow_back", "as_notes", "note_json"]
