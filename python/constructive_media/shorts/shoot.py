"""A short cut from a whole shoot: a take's cameras and microphones as one source.

    [source take:panel-01]
    [camera WIDE]
    HOST[start:12:04.5, end:12:09]: So what changed?
    GUEST[start:12:09.2, end:12:21, camera:TIGHT]: We stopped shipping on Fridays.

A take is several recordings of one moment that `media sync` has placed on one timeline, the clock of its
primary: `take time = a recording's own time + its offset`. In a short cut from one, a line's `start:` and `end:`
are in take time, and each line is seen through one camera and heard through one microphone, cut from each at
`take time - offset`.

**What a line is seen through.** The camera `[camera LABEL]` or the line's `camera:` names; with none (`auto`), the
take's primary when it has a picture, or else the first camera rolling then. A camera that was not rolling through
the line gives way to the one `auto` would pick, and the short says so: never silently.

**What a line is heard through**, with `[sound best]` (the default), the first of these that was recording through
it:

1. the microphone the line's character wore, by its `mic:` in `@characters`;
2. the one `media wear` says the character wore (their name or persona is the wearer's);
3. the microphone that heard the line loudest against its own loud level, the measure `media microphones` gives a
   line a speaker by (when none leads by its margin, the one ahead all the same: it is still nearer than a camera);
4. the take's board feed, or the one microphone of it that nobody wore;
5. any other microphone recording then, the one that heard the line best against its own loud level (a line too
   short to measure is measured with a little of what is around it): somebody's microphone a few feet away is
   clearer than a camera's across the room;
6. the camera's own sound, the last resort, and never silently.

**A camera's own sound** hears the room. A take with no microphone at all is heard through it as it always was. In
a take that has microphones, a line is heard through a camera only when none of them was recording then, and its
notes say so with a warning (`warning: line N: heard through the camera's own sound`), which a run takes off the
cut's score. A microphone kept only in the cloud is heard from the sound copy the engine kept of it when it was
heard (`transcription.hearings`), when that copy is of the file as it is and all of it: nothing is brought down. When
a microphone that could have been heard is not to be had (kept only in the cloud with no such copy and not fetched,
or not yet placed by `media sync`), the line is refused instead (`ShootError`), unless the take was loaded with
`camera_sound="allow"`. A line that names a camera's `sound:` itself is heard through it, with the same warning
when a microphone was recording then.

`[sound mix]` hears each line through the take's microphones mixed to follow whoever speaks (`takes.mix`), as
`media render --mix` does; `[sound LABEL]` through one recording. A line's `sound:` says the same for one line.

**Words**, to time captions by, are those of the recording a line is heard through, from the engine's transcript of
it, moved into take time; of another recording of the take when that one has none.

A label names a recording as `media take` does: its label in the take, its path, its file's name, or a pattern that
fits one recording.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: How far past its ends a recording may be asked for and still be said to cover a moment, in seconds: lengths
#: are stored rounded.
SLACK = 0.05
#: The least a microphone is turned up or down to even it with the others, in decibels: less is not heard.
EVENED = 1.0
#: How far ahead of the next a microphone must be to be heard through when none leads clearly, in decibels.
AHEAD = 1.0
#: The roles a recording that is worn, or that carries the room's sound, has in a take (`takes.ROLES`).
MICROPHONES = ("lav", "board")
#: A line shorter than this is measured with what is around it, to this length, in seconds: a microphone's level
#: over a moment too short to measure says nothing.
MEASURED_S = 0.6
#: What a line no microphone can be had for may be heard through: `refuse` (the default) when the take has a
#: microphone that is not to be had (kept only in the cloud, or not placed), `allow` to hear the camera then too.
CAMERA_SOUND = ("refuse", "allow")


class ShootError(RuntimeError):
    """A take could not be cut from as asked."""


@dataclass(frozen=True)
class Recording:
    """One recording of a take, as a short is cut from it."""

    label: str
    #: The file read: the original where it is here, else its proxy.
    file: Path
    #: Seconds added to its own time to reach take time.
    offset: float
    #: How long it is, in seconds; None when not known.
    seconds: float | None = None
    picture: bool = False
    sound: bool = False
    #: What it is to the take: camera, lav, ambient, board, screen.
    role: str = "camera"
    primary: bool = False
    #: Who wore it, by the names they go by (their name, their persona's slug), when `media wear` said.
    wearer: tuple[str, ...] = ()
    #: Other names it answers to: its path, its file's name.
    names: tuple[str, ...] = ()
    #: Its asset in the engine's database, when it has one.
    key: Any = None
    #: Whether its file is here to read. One kept only in the cloud (`cloud.in_cloud`) with no sound copy to stand
    #: in (`placed`), in a take loaded without fetching, keeps its words but is never read: no camera or microphone
    #: chosen for a line is one.
    here: bool = True

    @property
    def shown(self) -> str:
        return Path(self.label).name

    @property
    def microphone(self) -> bool:
        """Whether it is a microphone: worn, or carrying the room's sound, not a camera's own."""
        return self.sound and (self.role in MICROPHONES or bool(self.wearer))

    def covers(self, start: float, end: float) -> bool:
        """Whether it was recording from `start` to `end`, in take time."""
        if start < self.offset - SLACK:
            return False
        return self.seconds is None or end <= self.offset + self.seconds + SLACK

    def overlap(self, start: float, end: float) -> float:
        """How much of `start` to `end` it was recording, in seconds."""
        last = self.offset + self.seconds if self.seconds is not None else math.inf
        return max(0.0, min(end, last) - max(start, self.offset))


@dataclass
class Shoot:
    """A take, as a short is cut from it: its placed recordings, the primary first.

    `words(recording)` gives a recording's transcript as words, `{start, end, text}` in its own seconds, or None;
    `levels(recording)` its level, `video.loudness.RATE` values a second, or None. Both are asked once a
    recording. `unplaced` are the labels of recordings in the take that `media sync` has not placed, and
    `unplaced_microphones` those of them that are microphones. `camera_sound` is what a line no microphone can be had
    for is heard through (`CAMERA_SOUND`)."""

    name: str
    recordings: list[Recording]
    words: Callable[[Recording], Sequence[dict[str, Any]] | None] | None = None
    levels: Callable[[Recording], Any] | None = None
    unplaced: tuple[str, ...] = ()
    unplaced_microphones: tuple[str, ...] = ()
    camera_sound: str = "refuse"
    _words: dict[str, list[dict[str, Any]] | None] = field(default_factory=dict, repr=False)
    _levels: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def primary(self) -> Recording | None:
        return next((r for r in self.recordings if r.primary), None)

    @property
    def cameras(self) -> list[Recording]:
        """The recordings with a picture that are here to read."""
        return [r for r in self.recordings if r.picture and r.here]

    @property
    def microphones(self) -> list[Recording]:
        """The recordings someone wore or that carry the room's sound, here to read: those `media microphones`
        listens to."""
        return [r for r in self.recordings if r.microphone and r.here]

    @property
    def away(self) -> list[Recording]:
        """The take's microphones that are placed but not here to read: kept only in the cloud, and not fetched."""
        return [r for r in self.recordings if r.microphone and not r.here]

    def wanting(self) -> str:
        """The microphones of the take that cannot be heard, and why, in a few words; empty when there are none."""
        said = []
        if self.away:
            said.append(f"{_listed([r.shown for r in self.away])} kept only in the cloud")
        if self.unplaced_microphones:
            said.append(f"{_listed(list(self.unplaced_microphones))} not placed on its timeline "
                        f"(`media sync {self.name}` places them)")
        return "; ".join(said)

    def find(self, named: str) -> Recording:
        """The one recording `named` picks out: by its label, path, file name or stem, or a pattern that fits one."""
        every = [(r, (r.label, r.shown, Path(r.label).stem, *r.names, *(Path(n).name for n in r.names),
                      *(Path(n).stem for n in r.names))) for r in self.recordings]
        for same in (lambda a, b: a == b, lambda a, b: a.casefold() == b.casefold()):
            found = [r for r, names in every if any(same(named, n) for n in names)]
            if len(found) == 1:
                return found[0]
            if found:
                break
        else:
            # A label with a space, written on a line as one word: each `.` stands for one character.
            dotted = re.compile(".".join(re.escape(part) for part in named.split(".")), re.IGNORECASE)
            found = [r for r, names in every if any(dotted.fullmatch(n) for n in names)]
            if not found:
                try:
                    pattern = re.compile(named, re.IGNORECASE)
                except re.error:
                    pattern = re.compile(re.escape(named), re.IGNORECASE)
                found = [r for r, names in every if any(pattern.search(n) for n in names)]
        if len(found) == 1:
            return found[0]
        if found:
            raise ShootError(f"`{named}` could be any of {_listed([r.shown for r in found])} in take {self.name}; "
                             "say which")
        if any(named.casefold() in (u.casefold(), Path(u).name.casefold()) for u in self.unplaced):
            raise ShootError(f"`{named}` is in take {self.name} but has no place on its timeline yet; "
                             f"`media sync {self.name}` places it")
        raise ShootError(f"take {self.name} has no recording called or matching `{named}`; it has "
                         f"{_listed([r.shown for r in self.recordings])} (`media takes {self.name}` lists them)")

    def words_of(self, recording: Recording) -> list[dict[str, Any]] | None:
        """A recording's words, in take time; None when it has no transcript."""
        if recording.label not in self._words:
            said = self.words(recording) if self.words is not None else None
            self._words[recording.label] = ([{**w, "start": float(w["start"]) + recording.offset,
                                              "end": float(w["end"]) + recording.offset} for w in said]
                                            if said else None)
        return self._words[recording.label]

    def level_of(self, recording: Recording) -> Any:
        """A recording's level, `video.loudness.RATE` values a second in its own time; None with no sound."""
        if recording.label not in self._levels:
            if not recording.here:
                found = None
            elif self.levels is not None:
                found = self.levels(recording)
            else:
                from ..video.loudness import levels

                both = levels(recording.file) if recording.file.is_file() else None
                found = both[0] if both else None
            self._levels[recording.label] = found
        return self._levels[recording.label]

    @classmethod
    def load(cls, name: str, *, fetch: bool = True, camera_sound: str = "refuse") -> Shoot:
        """The take called `name`, from the engine's database: its placed recordings, who wore which, and each
        one's words from its transcript. A microphone whose file is kept only in the cloud (`cloud.in_cloud`) is heard
        from its sound copy when it has a whole one (`placed`); without one and without `fetch`, it is marked as not
        here: its words are used, its file is never read. `camera_sound` is as `Shoot` takes it."""
        if camera_sound not in CAMERA_SOUND:
            raise ShootError(f"camera_sound is {' or '.join(CAMERA_SOUND)}, not {camera_sound!r}")
        from .. import db, takes

        try:
            take = takes.find(name)
        except takes.TakeError as error:
            raise ShootError(str(error)) from None
        cur = db.cursor()
        cur.execute(
            """SELECT a.id, a.path, a.proxy_path, a.content_hash, p.name, p.slug
                 FROM media.take_assets ta JOIN media.assets a ON a.id = ta.asset_id
                 LEFT JOIN media.personas p ON p.id = ta.persona_id
                WHERE ta.take_id = %s""",
            (take.id,),
        )
        found = {str(asset_id): (path, proxy, content, (person, slug) if person else ())
                 for asset_id, path, proxy, content, person, slug in cur.fetchall()}
        recordings, unplaced, unplaced_microphones = [], [], []
        for member in takes.members(take.id):
            path, proxy, content, wearer = found.get(str(member.asset_id), (member.source, None, None, ()))
            if not member.placed:
                unplaced.append(member.label)
                if member.has_audio and (member.role in MICROPHONES or any(wearer)):
                    unplaced_microphones.append(member.label)
                continue
            recordings.append(placed(member, path, proxy, content, tuple(w for w in wearer if w), fetch=fetch))
        return cls(take.name, recordings, words=_transcript, unplaced=tuple(unplaced),
                   unplaced_microphones=tuple(unplaced_microphones), camera_sound=camera_sound)


def placed(member: Any, path: str | None, proxy: str | None, content: str | None, wearer: tuple[str, ...] = (), *,
           fetch: bool = True, copy: Callable[..., Path | None] | None = None) -> Recording:
    """A placed member of a take (`takes.members`) as a recording to cut from: `path`, `proxy` and `content` are its
    asset's file, proxy and content hash. The original makes the sharper picture; its proxy stands in where the
    original is not here. A recording with no picture whose file is kept only in the cloud is heard from its sound
    copy when one was kept of that very file and is all of it (`hearings.standing_in`; `copy` stands in for it in
    tests): read from this disk, never brought down, at the same offset. Without one, and without `fetch`, it is
    marked as not here."""
    from ..cloud import in_cloud

    file = Path(path) if path and Path(path).is_file() else Path(proxy or member.source)
    seconds = float(member.duration_s) if member.duration_s is not None else None
    picture = member.medium == "video"
    here = True
    if in_cloud(file):
        if copy is None:
            from ..transcription.hearings import standing_in as copy
        kept = None if picture or not member.has_audio else copy(file, content, seconds)
        if kept is not None:
            file = kept
        else:
            here = fetch
    return Recording(
        label=member.label, file=file, offset=float(member.offset_s), seconds=seconds, picture=picture,
        sound=bool(member.has_audio), role=member.role, primary=bool(member.is_primary), wearer=wearer,
        names=(path,) if path else (), key=member.asset_id, here=here)


def _transcript(recording: Recording) -> list[dict[str, Any]] | None:
    """A recording's words from the engine's transcript of it, in its own seconds."""
    from .. import db

    if recording.key is None:
        return None
    cur = db.cursor()
    cur.execute(
        """SELECT w.start_s, w.end_s, w.word FROM media_video.words w
             JOIN media_video.segments s ON s.id = w.segment_id
            WHERE s.asset_id = %s AND w.start_s IS NOT NULL ORDER BY w.start_s, w.idx""",
        (str(recording.key),),
    )
    words = [{"start": float(a), "end": float(b if b is not None else a), "text": str(t).strip()}
             for a, b, t in cur.fetchall() if str(t).strip()]
    return words or None


def member(path: str | Path) -> str | None:
    """The take a file is a placed recording of, by its path in the engine's database; None when it is in none, or
    in more than one."""
    from .. import db

    cur = db.cursor()
    cur.execute(
        """SELECT DISTINCT t.name FROM media.assets a
             JOIN media.take_assets ta ON ta.asset_id = a.id JOIN media.takes t ON t.id = ta.take_id
            WHERE a.path = %s AND (ta.is_primary OR ta.offset_method IS NOT NULL)""",
        (str(Path(path).expanduser().resolve()),),
    )
    found = [name for (name,) in cur.fetchall()]
    return found[0] if len(found) == 1 else None


#: A script's line, up to its keys: `WHO[`, the keys, `]`.
_KEYED = re.compile(r"^([A-Z][A-Z0-9_]*)\[([^\]\n]*)\]", re.M)
#: The keys of a line that are times in its recording.
_TIMES = ("start", "end", "in", "out")


def movable(text: str) -> bool:
    """Whether a short's script can be moved into the take its file is a recording of (`as_take`): one `[source FILE]`
    mark holding the file alone, and nothing that says what it is heard through (`[sound]`, `sound:`) or that names
    another file for a line (`source:`). A script that says those is left as it was written."""
    head, sep, body = text.partition("\n---\n")
    if not sep:
        return False
    marks = re.findall(r"^\[source\b[^\]\n]*\]", body, re.M)
    return (len(marks) == 1 and re.fullmatch(r"\[source [^\]\n]+\]", marks[0]) is not None
            and not marks[0].startswith("[source take:")
            and not re.search(r"^\[sound\b", body, re.M) and not re.search(r"[\[,\s](?:sound|source):", body))


def as_take(text: str, shoot: Shoot, recording: Recording) -> str | None:
    """A short's script cut from one recording's file, as the same short cut from the take it is a recording of: its
    `[source FILE]` made `[source take:NAME]`, each line's times moved into take time and seen through `recording`,
    and heard through what `sound` chooses. None when the script is not one to move (`movable`)."""
    from ..conv.written import _clock
    from .cameras import _word

    if not movable(text):
        return None
    head, sep, body = text.partition("\n---\n")
    source = re.search(r"^\[source ([^\]\n]+)\]$", body, re.M)
    label = _word(recording.label)

    def timed(said: str) -> str:
        parts = said.strip().split(":")
        try:
            seconds = sum(float(p) * 60 ** k for k, p in enumerate(reversed(parts))) + recording.offset
        except ValueError:
            raise ShootError(f"{said!r} is not a time") from None
        return f"{seconds:.2f}" if seconds < 0 else _clock(seconds)

    def keyed(found: re.Match[str]) -> str:
        keys = []
        for key in (k.strip() for k in found.group(2).split(",")):
            name, _, value = key.partition(":")
            if name.strip() in _TIMES and value:
                key = f"{name.strip()}:{timed(value)}"
            elif name.strip() == "camera":
                continue
            keys.append(key)
        return f"{found.group(1)}[{', '.join([*keys, f'camera:{label}'])}]"

    body = body[:source.start()] + f"[source take:{shoot.name}]" + body[source.end():]
    note = (f"# Cut from take {shoot.name}: {recording.shown} is a camera of it, {recording.offset:+.2f} s from take "
            "time; each line seen through it and heard through the take's microphones.")
    # The note goes after the script's opening comments, so its title stays first.
    lines = head.split("\n")
    at = next((k for k, line in enumerate(lines) if not line.startswith("#")), len(lines))
    head = "\n".join([*lines[:at], note, *lines[at:]])
    return head + sep + _KEYED.sub(keyed, body)


def _listed(names: Sequence[str], most: int = 8) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def clock(seconds: float) -> str:
    """Take time as a person reads it: `12:04.5`, or `-1:02.5` before the primary started."""
    sign, seconds = ("-", -seconds) if seconds < 0 else ("", seconds)
    minutes, rest = divmod(round(seconds, 1), 60)
    return f"{sign}{int(minutes)}:{rest:04.1f}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


# ------------------------------------------------------------------------------------------- choosing


def camera(shoot: Shoot, asked: str | None, start: float, end: float, line: int) -> tuple[Recording, str, str | None]:
    """The camera a line from `start` to `end` (take time) is seen through, why, and a note when it is not the one
    asked for."""
    if asked is not None and asked != "auto":
        wanted = shoot.find(asked)
        if not wanted.picture:
            raise ShootError(f"line {line}: `camera:{asked}` — {wanted.shown} has no picture; the cameras of take "
                             f"{shoot.name} are {_listed([c.shown for c in shoot.cameras])}")
        if wanted.covers(start, end):
            return wanted, "named", None
        chosen, why = _auto(shoot, start, end, line)
        return chosen, why, (f"line {line}: {wanted.shown} was not rolling at {clock(start)}-{clock(end)}; seen "
                             f"through {chosen.shown} ({why}) instead")
    chosen, why = _auto(shoot, start, end, line)
    return chosen, why, None


def _auto(shoot: Shoot, start: float, end: float, line: int) -> tuple[Recording, str]:
    primary = shoot.primary
    if primary is not None and primary.picture and primary.here and primary.covers(start, end):
        return primary, "the primary"
    rolling = [c for c in shoot.cameras if c.covers(start, end)]
    if rolling:
        return rolling[0], "the camera rolling then"
    near = sorted(((c.overlap(start, end), c.shown) for c in shoot.cameras if c.overlap(start, end) > 0), reverse=True)
    raise ShootError(f"line {line} ({clock(start)}-{clock(end)}): no camera of take {shoot.name} was rolling through "
                     "all of it" + (f" ({', '.join(f'{n} for {s:.1f} s of it' for s, n in near[:3])}); trim it with "
                                    "`in:` and `out:`, or split it" if near else ""))


def _wore(recording: Recording, character: str, persona: str | None) -> bool:
    """Whether `media wear` said the character wore it: their name or persona is the wearer's name or slug."""
    theirs = {_slug(w) for w in recording.wearer}
    return bool(theirs) and bool({_slug(character), _slug(persona or "")} & theirs)


def sound(shoot: Shoot, asked: str, start: float, end: float, line: int, who: str, characters: dict[str, Any],
          picture: Recording) -> tuple[Recording | None, str, list[str]]:
    """The recording a line from `start` to `end` (take time) is heard through, why, and notes on what was asked for
    and could not be had. `asked` is `best`, `mix` (heard as `best` here: the mix is made when the short is) or a
    recording's label. None with nothing that has sound. A camera's own sound in a take that has microphones is a
    warning in the notes, or refused (`ShootError`) when one of them is not to be had (`Shoot.camera_sound`)."""
    notes: list[str] = []
    if asked not in ("best", "mix"):
        wanted = shoot.find(asked)
        if not wanted.sound:
            raise ShootError(f"line {line}: `sound:{asked}` — {wanted.shown} has no sound")
        if wanted.covers(start, end):
            if not wanted.microphone and (any(r.microphone for r in shoot.recordings) or shoot.unplaced_microphones):
                # Named, so heard as asked; in a take with microphones, said all the same, so it is never missed.
                here = [r.shown for r in shoot.microphones if r.covers(start, end)]
                away = [r.shown for r in shoot.away if r.covers(start, end)]
                notes.append(f"warning: line {line}: heard through the camera's own sound ({wanted.shown}, named), "
                             + (f"though {_listed(here or away)} was recording then"
                                + ("" if here else " (kept only in the cloud)") if here or away else
                                f"though take {shoot.name} has microphones (none heard then)"))
            return wanted, "named", notes
        notes.append(f"line {line}: {wanted.shown} was not recording at {clock(start)}-{clock(end)}")
    character = characters.get(who) or {}
    mic = character.get("mic")
    if mic:
        wanted = shoot.find(str(mic))
        if not wanted.sound:
            raise ShootError(f"{who}'s `mic:{mic}` — {wanted.shown} has no sound")
        if wanted.covers(start, end) and wanted.here:
            return wanted, f"{who}'s mic:", notes
        notes.append(f"line {line}: {who}'s mic {wanted.shown} was not " + (
            f"recording at {clock(start)}-{clock(end)}" if wanted.here else "here to read (kept only in the cloud)"))
    persona = character.get("persona") or character.get("voice") or character.get("speaker")
    worn = [r for r in shoot.recordings if r.sound and r.here and _wore(r, who, persona) and r.covers(start, end)]
    if len(worn) == 1:
        return worn[0], f"worn by {who}", notes
    microphones = [r for r in shoot.microphones if r.covers(start, end)]
    loudest = _loudest(shoot, microphones, start, end)
    if loudest is not None:
        recording, lead, sure = loudest
        return recording, (f"heard it loudest, by {lead:.0f} dB" if sure else
                           f"heard it loudest, but by only {lead:.0f} dB: who said it is not clear"), notes
    # A board feed, or a microphone nobody wore (a feed by another name), carries everyone; one somebody else wore
    # does not.
    board = [r for r in microphones if r.role == "board"]
    unworn = [r for r in microphones if not r.wearer]
    if board or len(unworn) == 1:
        return (board or unworn)[0], "the board feed" if board else "the take's one unworn microphone", notes
    if microphones:
        # Somebody's microphone a few feet away is clearer than a camera's across the room.
        nearest, why = _nearest(shoot, microphones, start, end)
        return nearest, why, notes
    # No microphone of the take that is here was recording through the line: the camera's own sound, the last resort.
    away = [r for r in shoot.away if r.covers(start, end)]
    if (away or shoot.unplaced_microphones) and shoot.camera_sound != "allow":
        missing = _listed([r.shown for r in away]) + " kept only in the cloud" if away else \
            _listed(list(shoot.unplaced_microphones)) + " not placed on its timeline"
        raise ShootError(f"line {line} ({clock(start)}-{clock(end)}) of take {shoot.name} would be heard through the "
                         f"camera's own sound, and its microphone {missing}: bring it down (`fetch_cloud = true` in a "
                         f"run's plan), place it (`media sync {shoot.name}`), or allow the camera's sound "
                         "(`camera_sound = \"allow\"`)")
    has_microphones = any(r.microphone for r in shoot.recordings) or bool(shoot.unplaced_microphones)
    if picture.sound:
        if has_microphones:
            why = (f"{_listed([r.shown for r in away])} kept only in the cloud" if away else
                   f"{_listed(list(shoot.unplaced_microphones))} not placed" if shoot.unplaced_microphones else
                   "none was recording then")
            notes.append(f"warning: line {line}: heard through the camera's own sound ({picture.shown}): no microphone "
                         f"of take {shoot.name} could be heard at {clock(start)}-{clock(end)} ({why})")
        return picture, "the camera's own sound", notes
    rest = [r for r in shoot.recordings if r.sound and r.here and r.covers(start, end)]
    if rest:
        return rest[0], "the one recording with sound then", notes
    notes.append(f"line {line}: nothing of take {shoot.name} was recording sound at {clock(start)}-{clock(end)}")
    return None, "silence", notes


def _measured(start: float, end: float) -> tuple[float, float]:
    """The stretch a line's level is measured over: the line, widened about its middle to `MEASURED_S`."""
    if end - start >= MEASURED_S:
        return start, end
    middle = (start + end) / 2
    return middle - MEASURED_S / 2, middle + MEASURED_S / 2


def _heard(shoot: Shoot, microphones: Sequence[Recording]) -> tuple[list[tuple[Any, float]], list[Recording]]:
    """The levels of the microphones that can be measured, with their offsets, and those microphones."""
    heard, kept = [], []
    for microphone in microphones:
        try:
            level = shoot.level_of(microphone)
        except Exception:   # noqa: BLE001 - one that cannot be measured takes no part
            level = None
        if level is not None and len(level):
            heard.append((level, microphone.offset))
            kept.append(microphone)
    return heard, kept


def _loudest(shoot: Shoot, microphones: Sequence[Recording], start: float, end: float
             ) -> tuple[Recording, float, bool] | None:
    """The microphone that heard a stretch loudest against its own loud level (`takes.microphones.loudest`), by
    how much, and whether by enough to say whose line it is; None without two to compare, or numpy. One that led
    by less still sounds better than a camera across the room."""
    if len(microphones) < 2:
        return None
    try:
        from ..takes.microphones import loudest
    except ImportError:
        return None
    heard, kept = _heard(shoot, microphones)
    if len(heard) < 2:
        return None
    span = _measured(start, end)
    try:
        (choice,) = loudest(heard, [span])
        if choice.winner is not None:
            return kept[choice.winner], float(choice.lead_db or 0.0), True
        (choice,) = loudest(heard, [span], margin_db=AHEAD)
    except ImportError:
        return None
    if choice.winner is None:
        return None
    return kept[choice.winner], float(choice.lead_db or 0.0), False


def _nearest(shoot: Shoot, microphones: Sequence[Recording], start: float, end: float) -> tuple[Recording, str]:
    """Of microphones none of which heard a line clearly loudest, the one that heard it best against its own loud
    level, one that recorded nothing never; the first, when they cannot be measured. And why, in a few words."""
    if len(microphones) == 1:
        return microphones[0], "the one microphone recording then"
    try:
        from ..takes.microphones import SILENT, loud_level, loudest
    except ImportError:
        return microphones[0], "a microphone recording then (its level could not be measured)"
    heard, kept = _heard(shoot, microphones)
    try:
        live = [(h, k) for h, k in zip(heard, kept) if loud_level(h[0]) >= SILENT]
    except ImportError:
        return microphones[0], "a microphone recording then (its level could not be measured)"
    if len(live) == 1:
        return live[0][1], "the one microphone that recorded anything then"
    if not live:
        return microphones[0], "a microphone recording then (none could be measured)"
    try:
        (choice,) = loudest([h for h, _ in live], [_measured(start, end)], margin_db=0.0, floor_db=-math.inf)
    except ImportError:
        return microphones[0], "a microphone recording then (its level could not be measured)"
    if choice.winner is None:
        return live[0][1], "a microphone recording then (the line is too short to measure)"
    return live[choice.winner][1], "the nearest microphone: none heard it clearly loudest"


def words(shoot: Shoot, heard: Recording | None, start: float, end: float) -> list[dict[str, Any]] | None:
    """The words to time a line by, in take time: those of the recording it is heard through, else of another that
    has words then (its microphones first, then its cameras)."""
    tried = [heard] if heard is not None else []
    tried += [r for r in [*shoot.microphones, *shoot.recordings] if r not in tried]
    for recording in tried:
        if not recording.sound and not recording.picture:
            continue
        said = shoot.words_of(recording)
        if said and any(start <= (w["start"] + w["end"]) / 2 <= end for w in said):
            return said
    return None


def mixer(shoot: Shoot) -> Any:
    """The take's microphones, ready to be mixed to follow whoever speaks (`takes.mix.Mixer`)."""
    from ..takes.microphones import Microphone
    from ..takes.mix import Mixer

    worn = [Microphone(r.key if r.key is not None else r.label, r.shown, str(r.file), r.offset, None,
                       r.wearer[0] if r.wearer else None) for r in shoot.microphones]
    return Mixer(None, microphones=worn,
                 lengths={(r.key if r.key is not None else r.label): r.seconds for r in shoot.microphones})


def evened(shoot: Shoot, used: Sequence[Recording]) -> dict[str, float]:
    """How many decibels each recording a short is heard through is turned up or down, so that people heard through
    microphones set to different levels sound alike: each toward the middle of their loud levels, by at most
    `takes.mix.EVEN_DB`. Empty with one recording, or without numpy."""
    distinct = {r.label: r for r in used}
    if len(distinct) < 2:
        return {}
    try:
        from statistics import median

        from ..takes.microphones import SILENT, loud_level
        from ..takes.mix import EVEN_DB
    except ImportError:
        return {}
    loud = {}
    for label, recording in distinct.items():
        try:
            level = shoot.level_of(recording)
        except Exception:   # noqa: BLE001 - one that cannot be measured is left as it is
            level = None
        if level is not None and len(level) and loud_level(level) >= SILENT:
            loud[label] = loud_level(level)
    if len(loud) < 2:
        return {}
    middle = median(loud.values())
    gains = {label: round(min(max(20 * math.log10(middle / value), -EVEN_DB), EVEN_DB), 1)
             for label, value in loud.items()}
    # A decibel or less is not heard: those are left as they are.
    return {label: gain for label, gain in gains.items() if abs(gain) >= EVENED}
