"""What the notes of a recording say to the next cut made from it (docs/MEDIA-NOTES.md, "How the engine uses them").

A cut run (`media shorts run`) and a single pick (`media shorts`) read the notes of what they cut from before they
choose, and the script they write is changed by them before it is made:

- **Never used:** a stretch to `avoid`, a person with `permission` not given (`ok: false`, kept out wherever the
  notes say they are), and anything `private` at `never-post` (or a level this engine does not know). They are
  hidden as what is said off the record is: no pick holds them, and the editor is never shown them.
- **Weighed:** a `moment` weighs a stretch up (`sign` 1) or down (-1), by how sure it is: what a cut a person kept or
  killed carried back (`moment` `cut`), a pair's better and worse, a good opening. A pick by counting is scored by
  it; a run draws the stretches it reads more often where they are liked; a pick by the editor is ranked by it.
  A `rating` weighs the stretch it is of the same way, by its stars: five up as far as a kept cut, one down as far
  as a killed one, three not at all.
  A start or an end a `cut` hint says is bad (-1) weighs a pick that starts or ends there down.
- **Moved:** a good place to start or end (`cut` 1) near a short's start or end moves it there: to the line that
  starts (or ends) nearest it within a few seconds, or a moment earlier (later) for room.
- **Framed:** `look` and `interest` with a person frame on them while they are said to (`follow:` their character,
  by the persona the script gives them), and away from someone said to be kept out; with a place, the frame is
  set on it, or moved away from it; a `crop` for the short's shape is used as it is. In a take, `camera` says which
  camera a line is seen through, and keeps one out.
- **Who is talking:** a person's `speaker` note gives a line to the character of that persona.
- **Heard:** in a take, a line heard through a microphone whose sound is said to be bad there (`quality` of sound)
  is heard through another that was recording.

Every note that steered a cut is said in a comment at the head of its script (`# notes: …`), with its id, so the
script says why it is as it is.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..notes import clocks
from ..notes import store as notes_store
from ..notes.model import Note
from ..notes.view import view

#: How many points of a pick's count a stretch wholly liked (or disliked) by someone sure adds (or takes away).
FAVOUR = 2.0
#: How far the weight of what is liked or disliked moves a run's draw of what to read: a stretch wholly killed is
#: drawn this share as often, at the least.
DRAWN_LEAST = 0.1
#: How near the start or the end of a pick a hint must be to move it there, in seconds.
MOVE = 6.0
#: How much room before (after) a line a good start (end) a moment before (after) it may add, in seconds.
ROOM = 1.5
#: How near a bad start or end weighs a pick that starts or ends there down, in seconds.
NEAR_EDGE = 0.5
#: How much of a line a note must cover to change it.
COVERS = 0.5
#: How sure a model's `speaker` must be to give a line to someone else; a person's always is.
SPEAKER_SURE = 0.8
#: Kinds that steer a cut.
KINDS = ("avoid", "permission", "private", "moment", "rating", "cut", "look", "interest", "crop", "camera",
         "speaker", "quality", "person")


@dataclass
class Hint:
    """One note that may steer a cut, in the clock of what is cut from (a take's, or the recording's)."""

    note: Note
    start: float
    end: float
    file: str                       # the recording it was said of: a take's label, or the recording's name
    hash: str | None = None

    @property
    def sign(self) -> int:
        return -1 if self.note.sign == -1 else 1

    @property
    def sure(self) -> float:
        if self.note.sure is not None:
            return float(self.note.sure)
        return 1.0 if self.note.by_person or self.note.by.startswith("engine:") else 0.5

    @property
    def liked(self) -> float:
        """How much the note likes its stretch, from -1 to 1: a `moment` by its sign, a `rating` by its stars
        (five 1, three 0, one -1)."""
        if self.note.kind == "rating":
            stars = self.note.value.get("stars")
            whole = isinstance(stars, (int, float)) and not isinstance(stars, bool)
            return (float(stars) - 3) / 2 if whole else 0.0
        return float(self.sign)

    def overlap(self, a: float, b: float) -> float:
        return max(0.0, min(b, self.end) - max(a, self.start))

    def told(self) -> str:
        """The note in a few words, for a script's comment."""
        note = self.note
        what = note.kind
        if note.kind == "moment":
            label = note.value.get("label")
            what += f" {label}" + (f" {note.value['verdict']}" if note.value.get("verdict") else "")
        elif note.kind == "rating":
            stars = note.value.get("stars")
            stars = int(stars) if isinstance(stars, float) and stars.is_integer() else stars
            what += f" {stars} star{'s' if stars != 1 else ''}"
        elif note.kind == "cut":
            what += f" {note.value.get('at')}"
        elif note.kind in ("look", "interest", "camera", "quality"):
            what += "".join(f" {v}" for k, v in note.value.items() if k in ("aspect", "level"))
        if note.who:
            what += " " + ",".join(note.who)
        sign = {1: " +", -1: " -"}.get(note.sign or 0, "")
        when = "whole file" if math.isinf(self.start) or math.isinf(self.end) else \
            f"{clocks.clock(max(self.start, 0.0))}-{clocks.clock(self.end)}"
        return f"{what}{sign} on {self.file} {when} by {note.by} ({note.id})"


@dataclass
class Steer:
    """What the notes of a recording, or of a take's recordings, say to a cut of it."""

    hints: list[Hint] = field(default_factory=list)
    #: Recordings of a take by hash, and by label.
    labels: dict[str, str] = field(default_factory=dict)
    #: What steered what, by note id: a line each for the script's head.
    used: dict[str, str] = field(default_factory=dict)

    def of(self, *kinds: str) -> list[Hint]:
        return [hint for hint in self.hints if hint.note.kind in kinds]

    def __bool__(self) -> bool:
        return bool(self.hints)

    # Never used

    def avoided(self) -> list[dict[str, Any]]:
        """The stretches never to use, shaped as what is said off the record is (`shorts.off_record`). Someone not
        to be shown is kept out where the notes say they are seen or heard, and everywhere when they do not say."""
        out = []
        for hint in self.of("avoid", "permission", "private"):
            note = hint.note
            if note.kind == "permission" and note.value.get("ok") is not False:
                continue
            if note.kind == "private" and note.value.get("level") in ("house", "no-ai"):
                continue
            spans = [(hint.start, hint.end)]
            if note.who and note.kind in ("permission", "avoid") and math.isinf(hint.end - hint.start):
                found = [(h.start, h.end) for h in self.of("speaker", "person")
                         if set(h.note.who) & set(note.who) and h.sign > 0]
                spans = found or spans
            why = note.why or note.value.get("reason") or note.kind
            for start, end in spans:
                out.append({"start": start if math.isfinite(start) else -1e9,
                            "end": end if math.isfinite(end) else 1e12, "phrase": "notes",
                            "said": f"a note: {why}", "text": hint.told()})
        return out

    def kept_out(self, start: float, end: float) -> None:
        """Say, in `used`, each note that kept a stretch out of what was read from `start` to `end`."""
        for hint in self.of("avoid", "permission", "private"):
            note = hint.note
            if note.kind == "permission" and note.value.get("ok") is not False:
                continue
            if note.kind == "private" and note.value.get("level") in ("house", "no-ai"):
                continue
            if hint.overlap(start, end) > 0:
                self.used.setdefault(note.id, f"kept out: {hint.told()}")

    def fresh(self) -> Steer:
        """The same notes, with nothing said yet of what they steered: one for each cut."""
        return Steer(self.hints, self.labels)

    # Weighed

    def weight(self, start: float, end: float) -> tuple[float, list[Hint]]:
        """How liked a stretch is, from -1 to 1 a note covering it wholly: each `moment` over it by its sign and
        each `rating` by its stars, how sure, and how much of the stretch it covers; and the notes that said so."""
        length = max(end - start, 1e-6)
        total, said = 0.0, []
        for hint in self.of("moment", "rating"):
            share = hint.overlap(start, end) / length
            if share <= 0 or not hint.liked:
                continue
            total += hint.liked * hint.sure * share
            said.append(hint)
        return total, said

    def edges(self, start: float, end: float) -> tuple[float, list[Hint]]:
        """How much a pick's start and end are said to be bad places to start and end (`cut` -1 near them)."""
        total, said = 0.0, []
        for hint in self.of("cut"):
            if hint.sign > 0:
                continue
            at = hint.note.value.get("at", "any")
            near_start = at in ("in", "any") and abs(hint.start - start) <= NEAR_EDGE
            near_end = at in ("out", "any") and abs(hint.end - end) <= NEAR_EDGE
            if near_start or near_end:
                total -= hint.sure
                said.append(hint)
        return total, said

    def favour(self, spans: Sequence[tuple[float, float]]) -> tuple[float, list[str]]:
        """What the notes add to a pick's count (`shorts.score`), and why, in words."""
        return self._favour(spans, record=False)

    def picked(self, spans: Sequence[tuple[float, float]]) -> list[str]:
        """The notes that weighed the stretches a cut was picked from, kept in `used` for its script; why, in words."""
        return self._favour(spans, record=True)[1]

    def _favour(self, spans: Sequence[tuple[float, float]], *, record: bool) -> tuple[float, list[str]]:
        if not self.hints or not spans:
            return 0.0, []
        bonus, why, said = 0.0, [], []
        length = sum(b - a for a, b in spans) or 1e-6
        for a, b in spans:
            liked, hints = self.weight(a, b)
            bonus += FAVOUR * liked * (b - a) / length
            said += hints
        edge, hints = self.edges(spans[0][0], spans[-1][1])
        bonus += FAVOUR * edge / 2
        said += hints
        if said:
            why.append(f"notes {bonus:+.1f}: " + "; ".join(dict.fromkeys(h.told() for h in said))[:300])
            for hint in said if record else ():
                self.used.setdefault(hint.note.id, f"weighed the pick {bonus:+.1f}: {hint.told()}")
        return round(bonus, 3), why

    def factor(self, start: float, end: float) -> float:
        """How much more (or less) often a run draws a stretch to read: liked up to twice as often, killed down to
        DRAWN_LEAST of it."""
        liked, _ = self.weight(start, end)
        return max(DRAWN_LEAST, min(2.0, 1.0 + liked))

    # The script

    def apply(self, script: str | Path, *, shot: Any = None, picture: Callable[[str], tuple[int, int] | None] | None = None
              ) -> list[str]:
        """Change a short's script as the notes say (its start and end, its framing, its cameras and microphones, who
        says each line), and say at its head each note that steered it. What was changed, a line each."""
        path = Path(script)
        text = path.read_text(encoding="utf-8")
        written = Script(text)
        done: list[str] = []
        if self.hints:
            done += self._edges(written)
            done += self._speakers(written)
            done += self._framing(written, shot, picture)
            if shot is not None:
                done += self._cameras(written, shot)
                done += self._sound(written, shot)
        heads = [f"# notes: {said}" for said in dict.fromkeys(self.used.values())]
        if heads or done:
            path.write_text(written.text(heads), encoding="utf-8")
        return done

    def _edges(self, written: Script) -> list[str]:
        done = []
        for first, last in written.spans():
            lines = written.lines[first:last + 1]
            start, end = lines[0].start, max(line.end for line in lines)
            for hint in self.of("cut"):
                if hint.sign < 0:
                    continue
                at = hint.note.value.get("at", "any")
                t = hint.start
                if at in ("in", "any") and start - ROOM <= t < start:
                    lines[0].set("start", t)
                    done.append(f"line {lines[0].number}: starts at {clocks.clock(t)}, {start - t:.1f} s earlier")
                    self.used.setdefault(hint.note.id, f"moved a start: {hint.told()}")
                elif at in ("in", "any") and start < t <= start + MOVE:
                    later = min(range(len(lines)), key=lambda k: abs(lines[k].start - t))
                    if 0 < later and abs(lines[later].start - t) <= ROOM + 0.5 and later < len(lines) - 1:
                        for line in lines[:later]:
                            line.dropped = True
                        done.append(f"lines before {lines[later].number}: left out, to start where a note says")
                        self.used.setdefault(hint.note.id, f"moved a start later: {hint.told()}")
                if at in ("out", "any") and end < t <= end + ROOM:
                    lines[-1].set("end", t)
                    done.append(f"line {lines[-1].number}: ends at {clocks.clock(t)}, {t - end:.1f} s later")
                    self.used.setdefault(hint.note.id, f"moved an end: {hint.told()}")
                elif at in ("out", "any") and end - MOVE <= t < end:
                    earlier = min(range(len(lines)), key=lambda k: abs(lines[k].end - t))
                    if earlier < len(lines) - 1 and abs(lines[earlier].end - t) <= ROOM + 0.5 and earlier > 0:
                        for line in lines[earlier + 1:]:
                            line.dropped = True
                        done.append(f"lines after {lines[earlier].number}: left out, to end where a note says")
                        self.used.setdefault(hint.note.id, f"moved an end earlier: {hint.told()}")
        return done

    def _speakers(self, written: Script) -> list[str]:
        done = []
        by_persona = written.personas()
        for line in written.live():
            best = None
            for hint in self.of("speaker"):
                if not hint.note.who or hint.overlap(line.start, line.end) < COVERS * max(line.end - line.start, 1e-6):
                    continue
                if not hint.note.by_person and hint.sure < SPEAKER_SURE:
                    continue
                if best is None or (hint.note.by_person, hint.sure) > (best.note.by_person, best.sure):
                    best = hint
            if best is None:
                continue
            who = best.note.who[0]
            if written.persona_of(line.who) == who:
                continue
            name = by_persona.get(who) or written.add_character(who)
            done.append(f"line {line.number}: said by {name}, not {line.who}")
            line.who = name
            self.used.setdefault(best.note.id, f"who is talking: {best.told()}")
        return done

    def _framing(self, written: Script, shot: Any, picture: Callable[[str], tuple[int, int] | None] | None
                 ) -> list[str]:
        done = []
        by_persona = written.personas()
        size = written.size()
        for line in written.live():
            seen = line.get("camera") if shot is not None else None
            mine = [h for h in self.of("look", "interest", "crop")
                    if h.overlap(line.start, line.end) >= COVERS * max(line.end - line.start, 1e-6)
                    and (shot is None or seen is None or _same_file(h.file, seen, shot))]
            if not mine:
                continue
            ranked = sorted(mine, key=lambda h: (h.note.by_person, h.sure, h.note.at), reverse=True)
            follow = next((h for h in ranked if h.sign > 0 and h.note.who and h.note.who[0] in by_persona
                           and h.note.kind in ("look", "interest")), None)
            if follow is not None:
                name = by_persona[follow.note.who[0]]
                if line.follow() != f"follow:{name}":
                    line.frame(f"follow:{name}")
                    done.append(f"line {line.number}: frames {name}")
                self.used.setdefault(follow.note.id, f"framed {name}: {follow.told()}")
                continue
            away = next((h for h in ranked if h.sign < 0 and h.note.who and h.note.who[0] in by_persona), None)
            if away is not None and line.follow() == f"follow:{by_persona[away.note.who[0]]}":
                line.frame("follow:faces")
                done.append(f"line {line.number}: no longer framed on {by_persona[away.note.who[0]]}")
                self.used.setdefault(away.note.id, f"framed away: {away.told()}")
                continue
            placed = next((h for h in ranked if h.note.where and h.note.kind in ("look", "interest", "crop")), None)
            if placed is None or size is None or picture is None:
                continue
            seen_size = picture(placed.file)
            if not seen_size:
                continue
            framing = _placed(placed, seen_size, size)
            if framing:
                line.frame(framing)
                done.append(f"line {line.number}: {framing.replace(', ', ' ')}")
                self.used.setdefault(placed.note.id, f"framed by a place: {placed.told()}")
        return done

    def _cameras(self, written: Script, shot: Any) -> list[str]:
        done = []
        for line in written.live():
            seen = line.get("camera")
            hints = [h for h in self.of("camera")
                     if h.overlap(line.start, line.end) >= COVERS * max(line.end - line.start, 1e-6)]
            if not hints:
                continue
            wanted = [self.labels.get(h.note.value.get("camera", "")) for h in hints if h.sign > 0]
            unwanted = {self.labels.get(h.note.value.get("camera", "")) for h in hints if h.sign < 0}
            usable = [r for r in shot.cameras if r.covers(line.start, line.end) and r.label not in unwanted]
            choice = next((r for label in wanted for r in usable if r.label == label), None)
            if choice is None and seen is not None and _label_of(seen, shot) in unwanted:
                choice = usable[0] if usable else None
            if choice is None or _same_file(choice.label, seen or "", shot):
                continue
            from .cameras import _word

            line.set("camera", _word(choice.label))
            done.append(f"line {line.number}: seen through {choice.shown}, not {seen}")
            for hint in hints:
                self.used.setdefault(hint.note.id, f"chose the camera: {hint.told()}")
        return done

    def _sound(self, written: Script, shot: Any) -> list[str]:
        done = []
        bad = [h for h in self.of("quality") if str(h.note.value.get("aspect")) in ("sound", "noise", "wind")
               and str(h.note.value.get("level", "bad")) not in ("good", "fine")]
        for line in written.live():
            heard = line.get("sound")
            if not heard:
                continue
            label = _label_of(heard, shot)
            mine = [h for h in bad if _same_file(h.file, heard, shot)
                    and h.overlap(line.start, line.end) >= COVERS * max(line.end - line.start, 1e-6)]
            if not mine or label is None:
                continue
            flagged = {_label_of(h.file, shot) for h in bad if h.overlap(line.start, line.end) > 0}
            others = [r for r in shot.microphones if r.label != label and r.covers(line.start, line.end)]
            others.sort(key=lambda r: r.label in flagged)
            if not others:
                for hint in mine:
                    self.used.setdefault(hint.note.id, f"bad sound, and no other microphone then: {hint.told()}")
                continue
            from .cameras import _word

            line.set("sound", _word(others[0].label))
            done.append(f"line {line.number}: heard through {others[0].shown}, not {heard}")
            for hint in mine:
                self.used.setdefault(hint.note.id, f"chose another microphone: {hint.told()}")
        return done


def _label_of(named: str, shot: Any) -> str | None:
    if shot is None or not named:
        return None
    try:
        return shot.find(named).label
    except Exception:  # noqa: BLE001 - a name the take does not know
        return None


def _same_file(one: str, other: str, shot: Any) -> bool:
    if one == other:
        return True
    a, b = _label_of(one, shot), _label_of(other, shot)
    return a is not None and a == b


def _placed(hint: Hint, picture: tuple[int, int], size: tuple[int, int]) -> str | None:
    """A place in the picture as a line's framing: centred on it (`look` 1, `interest`, `crop`), or set to the side
    away from it when it would be in the middle of the frame (`look` -1)."""
    from .edit import _window

    width, height = picture
    where = hint.note.where or {}
    window = _window(width, height, size)
    zoom = 1.0
    if "crop" in where or (hint.note.kind == "crop" and "box" in where):
        box = (where.get("crop") or {}).get("box") or where["box"]
        zoom = max(1.0, min(window[0] / max(box[2] * width, 1.0), window[1] / max(box[3] * height, 1.0)))
        point = (box[0] + box[2] / 2, box[1] + box[3] / 2)
    elif "point" in where:
        point = tuple(where["point"])
    elif "box" in where:
        box = where["box"]
        point = (box[0] + box[2] / 2, box[1] + box[3] / 2)
    else:
        return None
    wr, hr = window[0] / zoom, window[1] / zoom

    def offset(at: float, whole: float, seen: float) -> float:
        room = (whole - seen) / 2
        return 0.0 if room <= 0 else max(-1.0, min(1.0, (at * whole - whole / 2) / room))

    x, y = offset(point[0], width, wr), offset(point[1], height, hr)
    if hint.sign < 0:
        if abs(point[0] * width - width / 2) >= wr / 2:
            return None                                   # already out of a frame in the middle
        x, y = (1.0 if point[0] < 0.5 else -1.0), 0.0
    return f"follow:centre, zoom:{zoom:.3g}, offset:{x:.3g}/{y:.3g}"


def picture_size(file: str | Path) -> tuple[int, int] | None:
    """A recording's picture as shown, in pixels; None when it has none."""
    from .. import ffmpeg
    from . import _shown_size

    try:
        found = ffmpeg.probe(Path(file))
    except Exception:  # noqa: BLE001
        return None
    if found is None or not found.width:
        return None
    return _shown_size(Path(file), found)


def sizes(recording: str | Path | None = None, shot: Any = None) -> Callable[[str], tuple[int, int] | None]:
    """The size of the picture of a recording a note was said of, by its name (a take's, by its label)."""
    seen: dict[str, tuple[int, int] | None] = {}

    def size(named: str) -> tuple[int, int] | None:
        if named not in seen:
            if shot is not None:
                try:
                    seen[named] = picture_size(shot.find(named).file)
                except Exception:  # noqa: BLE001
                    seen[named] = None
            else:
                seen[named] = picture_size(recording) if recording is not None else None
        return seen[named]
    return size


def spans_of(chosen: dict[str, Any]) -> list[tuple[float, float]]:
    return [(float(s["start"]), float(s["end"])) for s in (chosen.get("spans") or [chosen])]


# Reading the notes


def _hints(path: Path, offset: float, label: str, settings: Any = None) -> tuple[list[Hint], str | None]:
    try:
        found = notes_store.gather(path, settings=settings)
    except Exception:  # noqa: BLE001 - notes that do not read steer nothing; `media notes check` says why
        return [], None
    if not found.notes:
        return [], found.hash
    out = []
    for standing in view(found.notes, kinds=list(KINDS)).standing:
        for a, b in standing.spans:
            out.append(Hint(standing.note, a + offset, b + offset, label, found.hash))
    return out, found.hash


def for_file(recording: str | Path, *, settings: Any = None) -> Steer:
    """What the notes of one recording say, in its own clock."""
    path = Path(recording)
    hints, found = _hints(path, 0.0, path.name, settings)
    return Steer(hints, {found: path.name} if found else {})


def for_take(shot: Any, *, settings: Any = None) -> Steer:
    """What the notes of a take's recordings say, each in the take's clock."""
    steer = Steer()
    for recording in shot.recordings:
        hints, found = _hints(Path(recording.file), float(recording.offset or 0.0), recording.label, settings)
        steer.hints += hints
        if found:
            steer.labels[found] = recording.label
    return steer


# A short's script, line by line


_LINE = re.compile(r"^(?P<who>[A-Za-z][A-Za-z0-9_]*)\[(?P<keys>[^\]\n]*)\]:(?P<rest>.*)$")
_CHARACTER = re.compile(r"^(?P<name>[A-Za-z][A-Za-z0-9_]*):\s*\{(?P<body>[^}\n]*)\}\s*$")
_FRAMING = ("follow", "zoom", "offset", "ease")


class Line:
    def __init__(self, number: int, match: re.Match[str]) -> None:
        self.number = number
        self.who = match.group("who")
        self.rest = match.group("rest")
        self.keys: list[list[str]] = []
        for part in _split(match.group("keys")):
            key, _, value = part.partition(":")
            self.keys.append([key.strip(), value.strip()])
        self.dropped = False

    def get(self, key: str) -> str | None:
        return next((value for name, value in self.keys if name == key), None)

    def set(self, key: str, value: Any) -> None:
        from ..conv.written import _clock

        text = _clock(value) if isinstance(value, float) else str(value)
        for pair in self.keys:
            if pair[0] == key:
                pair[1] = text
                return
        self.keys.append([key, text])

    def frame(self, framing: str) -> None:
        self.keys = [pair for pair in self.keys if pair[0] not in _FRAMING]
        for part in _split(framing):
            key, _, value = part.partition(":")
            self.keys.append([key.strip(), value.strip()])

    def follow(self) -> str | None:
        found = self.get("follow")
        return f"follow:{found}" if found else None

    @property
    def start(self) -> float:
        return clocks.seconds(self.get("in") or self.get("start") or "0")

    @property
    def end(self) -> float:
        return clocks.seconds(self.get("out") or self.get("end") or "0")

    def text(self) -> str:
        return f"{self.who}[{', '.join(f'{k}:{v}' for k, v in self.keys)}]:{self.rest}"


def _split(keys: str) -> list[str]:
    """`start:1, end:2, offset:-1/0->1/0` as its parts (a comma inside quotes is kept)."""
    out, current, quoted = [], "", False
    for char in keys:
        if char == '"':
            quoted = not quoted
        if char == "," and not quoted:
            out.append(current.strip())
            current = ""
            continue
        current += char
    if current.strip():
        out.append(current.strip())
    return out


class Script:
    """A short's script, as lines to change: its characters, its lines with their keys, the rest as written."""

    def __init__(self, text: str) -> None:
        self.rows: list[Any] = []
        self.lines: list[Line] = []
        self.characters: dict[str, str] = {}
        self.added: list[str] = []
        head = True
        for number, row in enumerate(text.splitlines(), start=1):
            if row.strip() == "---":
                head = False
            match = _LINE.match(row) if not head else None
            if match and not row.startswith("#"):
                line = Line(number, match)
                self.lines.append(line)
                self.rows.append(line)
                continue
            if head and (found := _CHARACTER.match(row)):
                persona = re.search(r"persona:\s*\"?([^,}\"]+)", found.group("body"))
                if persona:
                    self.characters[found.group("name")] = persona.group(1).strip()
            self.rows.append(row)

    def live(self) -> list[Line]:
        return [line for line in self.lines if not line.dropped]

    def spans(self) -> list[tuple[int, int]]:
        """The short's spans (lines between `[cut]` marks) as (first, last) indexes into `lines`."""
        out, first, k = [], None, 0
        for row in self.rows:
            if isinstance(row, Line):
                first = k if first is None else first
                k += 1
            elif isinstance(row, str) and re.match(r"^\[cut\b", row.strip()) and first is not None:
                out.append((first, k - 1))
                first = None
        if first is not None:
            out.append((first, k - 1))
        return out

    def personas(self) -> dict[str, str]:
        """Each character by the person they are, `persona:SLUG`."""
        out: dict[str, str] = {}
        for name, slug in self.characters.items():
            out.setdefault(slug if slug.startswith(("persona:", "cluster:")) else f"persona:{slug}", name)
        return out

    def persona_of(self, name: str) -> str | None:
        slug = self.characters.get(name)
        return None if slug is None else (slug if slug.startswith(("persona:", "cluster:")) else f"persona:{slug}")

    def add_character(self, who: str) -> str:
        slug = who.split(":", 1)[1] if who.startswith("persona:") else who.replace(":", "-")
        name = re.sub(r"[^A-Z0-9_]", "_", slug.upper()) or "SOMEONE"
        if not name[0].isalpha():
            name = "P_" + name
        self.characters[name] = slug
        self.added.append(f"{name}: {{ persona: {slug} }}")
        return name

    def size(self) -> tuple[int, int] | None:
        for row in self.rows:
            if isinstance(row, str) and (found := re.match(r"^\[output\b[^\]]*\bsize:(\d+)x(\d+)", row.strip())):
                return int(found.group(1)), int(found.group(2))
        for row in self.rows:
            if isinstance(row, str) and (found := re.match(r"^\[output\s+(\d+):(\d+)", row.strip())):
                from .edit import SIZES

                return SIZES.get(f"{found.group(1)}:{found.group(2)}")
        return None

    def text(self, heads: Sequence[str] = ()) -> str:
        out: list[str] = list(heads)
        for row in self.rows:
            if isinstance(row, Line):
                if not row.dropped:
                    out.append(row.text())
                continue
            if row.strip() == "@characters" and self.added:
                out.append(row)
                out += self.added
                continue
            out.append(row)
        # A script that dropped every line of a span keeps its `[cut]` marks tidy: none twice, none at an end.
        tidy: list[str] = []
        for row in out:
            if re.match(r"^\[cut\b", row.strip()) and (not tidy or re.match(r"^\[cut\b", tidy[-1].strip())
                                                         or tidy[-1].strip() == "---"):
                continue
            tidy.append(row)
        while tidy and re.match(r"^\[cut\b", tidy[-1].strip()):
            tidy.pop()
        return "\n".join(tidy) + "\n"
