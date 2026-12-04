"""Shorts picked from a whole shoot: a take's best microphone for each line, and its best camera.

    media shorts take:panel-01 out/ --count 3

A take is several cameras and microphones of one moment, placed on one timeline by `media sync` (see `shoot`).
Picking shorts from it is picking from one recording (`shorts.pick`), once two things are settled:

**What was said, once.** Every recording with sound has its own transcript, and each hears everyone: the same
sentence is written down three times, a little differently. A line is kept from the transcript of the microphone
that heard it loudest against its own loud level (the measure `media microphones` gives lines a speaker by); a
stretch no microphone won clearly is filled from the other transcripts, microphones first, then cameras, wherever
nothing kept already covers it. Who said a line is whom a person or `media microphones` named for it; else the
wearer of the microphone that won it; else the voice `media diarize` heard. Only lines some camera saw are kept.

**Which camera shows each line.** Each camera rolling through a picked line is looked at every half second
(`shorts._looked`) and graded with the same framing grader as one recording (`shorts.framings`): how well a frame
holds the faces in it. A line one person says at length goes to the camera that frames a face tightest and best;
a line in quick back and forth, or said over someone else, to the one that holds the most people well. A camera is
held at least `shortest_shot` seconds, and is not cut to for less: no flash of a shot between two others.

What is written is a script for each short, `[source take:NAME]` with each line's `camera:` and `sound:` and a `#`
note saying why, made into the short by `media shorts render` (`edit.render`), so a camera or a microphone is
changed by editing a word and making it again.
"""

from __future__ import annotations

import json
import re
import statistics
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .shoot import Recording, Shoot, ShootError, clock

#: How long the shortest camera shot is, in seconds, unless said.
SHORTEST_SHOT = 2.0
#: A line is one person talking alone when their run of lines lasts this long, in seconds, and nobody else
#: speaks within GAP of it.
ALONE, GAP = 3.0, 1.0
#: Who a line is said by when nobody can tell.
UNKNOWN = "speaker"
#: How much of a line other transcripts' lines may cover and still be added to fill a stretch nobody won.
FILL_OVER = 0.3


# ------------------------------------------------------------------------------------------- what was said


def segments(recording: Recording) -> list[dict[str, Any]] | None:
    """A recording's transcript from the engine's database, in its own seconds: each line's start, end, text,
    who said it (a person named for it, else whose voice), and its words."""
    from .. import db

    if recording.key is None:
        return None
    cur = db.cursor()
    cur.execute(
        """SELECT s.id, s.start_s, s.end_s, s.text, coalesce(p.name, cp.name), c.label
             FROM media_video.segments s
             LEFT JOIN media.personas p ON p.id = s.persona_id
             LEFT JOIN media_video.speaker_clusters c ON c.id = s.cluster_id
             LEFT JOIN media.personas cp ON cp.id = c.persona_id
            WHERE s.asset_id = %s ORDER BY s.start_s, s.idx""",
        (str(recording.key),),
    )
    found = cur.fetchall()
    if not found:
        return None
    cur.execute(
        """SELECT w.segment_id, w.start_s, w.end_s, w.word FROM media_video.words w
             JOIN media_video.segments s ON s.id = w.segment_id
            WHERE s.asset_id = %s AND w.start_s IS NOT NULL ORDER BY w.start_s, w.idx""",
        (str(recording.key),),
    )
    words: dict[str, list[dict[str, Any]]] = {}
    for segment, a, b, word in cur.fetchall():
        if str(word).strip():
            words.setdefault(str(segment), []).append({"start": float(a), "end": float(b if b is not None else a),
                                                      "text": str(word).strip()})
    return [{"start": float(a), "end": float(b), "text": text.strip(), "named": named, "voice": voice,
             "words": words.get(str(segment), [])}
            for segment, a, b, text, named, voice in found if text and text.strip()]


def transcript(shoot: Shoot, said: Callable[[Recording], Sequence[dict[str, Any]] | None] = segments
               ) -> list[dict[str, Any]]:
    """What was said in a take, once, in take time: each line from the microphone that heard it loudest, the
    stretches no microphone won filled from the other transcripts. Each line is `{who, start, end, text, words,
    heard}`, `heard` being the recording it was written from."""
    from . import shoot as shooting

    microphones = shoot.microphones
    every: list[tuple[Recording, dict[str, Any]]] = []
    for recording in [*microphones, *(r for r in shoot.recordings if r.sound and r not in microphones)]:
        for line in said(recording) or ():
            every.append((recording, {**line, "start": line["start"] + recording.offset,
                                      "end": line["end"] + recording.offset,
                                      "words": [{**w, "start": w["start"] + recording.offset,
                                                 "end": w["end"] + recording.offset} for w in line.get("words", ())]}))
    won = _won(shoot, microphones, [(r, l) for r, l in every if r in microphones])
    kept = [(r, l) for r, l in every if (r.label, l["start"]) in won]
    if not kept and len(microphones) == 1:
        kept = [(r, l) for r, l in every if r is microphones[0]]
    for recording, line in every:                # what nobody won, from the rest: microphones first, then cameras
        if (recording, line) in kept:
            continue
        span = line["end"] - line["start"]
        covered = sum(max(0.0, min(line["end"], k["end"]) - max(line["start"], k["start"])) for _, k in kept)
        if span > 0 and covered <= FILL_OVER * span:
            kept.append((recording, line))
    out = []
    for recording, line in sorted(kept, key=lambda rl: rl[1]["start"]):
        who = line.get("named") or (recording.wearer[0] if recording.wearer and (recording.label, line["start"]) in won
                                    else None) or line.get("voice") or UNKNOWN
        out.append({"who": who, "start": round(line["start"], 3), "end": round(line["end"], 3), "text": line["text"],
                    "words": line["words"], "heard": recording.label})
    cameras = shoot.cameras
    return [line for line in out if any(c.covers(line["start"], line["end"]) for c in cameras)]


def _won(shoot: Shoot, microphones: Sequence[Recording], lines: Sequence[tuple[Recording, dict[str, Any]]]
         ) -> set[tuple[str, float]]:
    """The lines whose own microphone heard them loudest, as (its label, its start)."""
    if len(microphones) < 2 or not lines:
        return set()
    try:
        from ..takes.microphones import loudest
    except ImportError:
        return set()
    heard, kept = [], []
    for microphone in microphones:
        try:
            level = shoot.level_of(microphone)
        except Exception:   # noqa: BLE001 - a microphone that cannot be measured wins nothing
            level = None
        if level is not None and len(level):
            heard.append((level, microphone.offset))
            kept.append(microphone)
    if len(heard) < 2:
        return set()
    try:
        chosen = loudest(heard, [(line["start"], line["end"]) for _, line in lines])
    except ImportError:
        return set()
    return {(recording.label, line["start"]) for (recording, line), choice in zip(lines, chosen)
            if choice.winner is not None and kept[choice.winner] is recording}


def characters(lines: Sequence[dict[str, Any]], shoot: Shoot) -> dict[str, dict[str, str]]:
    """A character for each person who speaks, by the name they are written with: `{CHARACTER: {persona, mic,
    who}}`, `mic` being the microphone `media wear` says they wore, when one was said."""
    out: dict[str, dict[str, str]] = {}
    for line in lines:
        name = character_name(line["who"])
        if name in out:
            continue
        persona = re.sub(r"[^a-z0-9]+", "-", line["who"].casefold()).strip("-") or "speaker"
        found = {"persona": persona, "who": line["who"]}
        worn = [r for r in shoot.recordings if r.sound and any(
            re.sub(r"[^a-z0-9]+", "-", w.casefold()).strip("-") == persona for w in r.wearer)]
        if len(worn) == 1:
            found["mic"] = worn[0].shown
        out[name] = found
    return out


def character_name(who: str) -> str:
    """A person as a script's character: capitals, digits and underscores, starting with a capital."""
    name = re.sub(r"[^A-Z0-9]+", "_", who.upper()).strip("_") or "SPEAKER"
    return name if name[0].isalpha() else "S_" + name


# ------------------------------------------------------------------------------------------- which camera


def grade(looks: Sequence[Sequence[Any]], share: float) -> dict[str, float]:
    """How a camera shows a line, from the faces in the frames looked at (each a list of `faces.Face`): `tight`,
    how well a frame of the short's shape set on one face holds it, with how big that face is; `wide`, how well
    one holds everyone; `faces`, how many are seen, as a middle; `face`, the biggest face's height, as a middle."""
    from . import _grade_frame, _path

    looked = [(k * 0.5, list(faces), None) for k, faces in enumerate(looks)]
    if not looked or not any(looks):
        return {"tight": 0.0, "wide": 0.0, "faces": 0.0, "face": 0.0}
    # As the framing grader grades a stretch (`shorts.framings`): the frame's middle moved as an operator would,
    # and each frame graded by the whole faces it holds.
    graded = {how: sum(_grade_frame(faces, m - share / 2, share) for (_, faces, _), m
                       in zip(looked, _path(looked, how, share))) / len(looked) for how in ("face", "group")}
    face = statistics.median(max((f.h for f in faces), default=0.0) for faces in looks)
    return {"tight": round(graded.get("face", 0.0) + 2 * face, 3), "wide": round(graded.get("group", 0.0), 3),
            "faces": float(statistics.median(len(faces) for faces in looks)), "face": round(face, 3)}


def _same(one: str, other: str) -> bool:
    """Whether two lines may be one person's: the same name, or one whose speaker is not known."""
    return one == other or UNKNOWN in (one, other)


def alone(lines: Sequence[dict[str, Any]], k: int) -> bool:
    """Whether line `k` is part of one person talking at length: the run of their lines it is in (a transcript
    cuts an answer into pieces, some with no speaker known) lasts ALONE seconds or more, and nobody else speaks
    within GAP of that run."""
    who = lines[k]["who"]
    first = last = k
    while first > 0 and _same(lines[first - 1]["who"], who) and lines[first]["start"] - lines[first - 1]["end"] < GAP:
        first -= 1
        who = who if who != UNKNOWN else lines[first]["who"]
    while last + 1 < len(lines) and _same(lines[last + 1]["who"], who) \
            and lines[last + 1]["start"] - lines[last]["end"] < GAP:
        last += 1
        who = who if who != UNKNOWN else lines[last]["who"]
    start, end = lines[first]["start"], max(line["end"] for line in lines[first:last + 1])
    if end - start < ALONE:
        return False
    return not any(not _same(other["who"], who) and other["start"] < end + GAP and start - GAP < other["end"]
                   for other in lines)


def prefer(lines: Sequence[dict[str, Any]], k: int, graded: dict[str, dict[str, float]]) -> tuple[str, str]:
    """The camera that shows line `k` best, of those graded for it, and why."""
    line = lines[k]
    if len(graded) == 1:
        (label,) = graded
        return label, "the one camera rolling"
    if alone(lines, k):
        label = max(graded, key=lambda c: (graded[c]["tight"], graded[c]["face"]))
        g = graded[label]
        return label, (f"tight on {character_name(line['who'])} talking alone: a face {g['face']:.0%} of the "
                       "picture's height" if g["face"] else "no camera sees a face; the first")
    # The one that sees the most of the people talking, and of those, the one that frames them best.
    label = max(graded, key=lambda c: (min(graded[c]["faces"], 4), graded[c]["wide"]))
    g = graded[label]
    return label, (f"wide: the talk goes back and forth, {g['faces']:g} face{'s' if g['faces'] != 1 else ''} in frame"
                   if g["faces"] else "no camera sees a face; the first")


def hold(lines: Sequence[dict[str, Any]], preferred: Sequence[tuple[str, str]],
         rolling: Sequence[Sequence[str]], shortest: float = SHORTEST_SHOT) -> list[tuple[str, str]]:
    """Each line's camera, held: a camera is kept until it has been on `shortest` seconds, and one that would be
    on for less is not cut to, so long as the camera on was rolling through the line."""
    out: list[tuple[str, str]] = []
    on, since = None, 0.0
    for k, (label, why) in enumerate(preferred):
        line = lines[k]
        if on is not None and label != on and on in rolling[k]:
            run, n = 0.0, k
            while n < len(lines) and preferred[n][0] == label and label in rolling[n]:
                run += lines[n]["end"] - lines[n]["start"]
                n += 1
            if line["start"] - since < shortest:
                out.append((on, f"held: {on} has been on {line['start'] - since:.1f} s, under {shortest:g} s"))
                continue
            if run < shortest:
                out.append((on, f"held: {label} would be on {run:.1f} s, under {shortest:g} s"))
                continue
        if label != on:
            on, since = label, line["start"]
        out.append((label, why))
    return out


def looks(shoot: Shoot, camera: Recording, start: float, end: float, finder: Any) -> list[list[Any]]:
    """The faces a camera saw every half second from `start` to `end` (take time)."""
    from . import _looked

    with tempfile.TemporaryDirectory(prefix="shorts-camera-") as work:
        try:
            seen = _looked(camera.file, {"start": start - camera.offset, "end": max(end, start + 0.5) - camera.offset},
                           finder, Path(work))
        except Exception:   # noqa: BLE001 - a camera that cannot be looked at sees nothing
            return []
    return [faces for _, faces, _ in seen]


def cameras_for(shoot: Shoot, lines: Sequence[dict[str, Any]], finder: Any, share: float,
                shortest: float = SHORTEST_SHOT, progress: Callable[[str], None] | None = None
                ) -> list[tuple[str, str]]:
    """Each line's camera, and why: the best of those rolling through it, held (`hold`)."""
    rolling, preferred = [], []
    for k, line in enumerate(lines):
        here = [c for c in shoot.cameras if c.covers(line["start"], line["end"])]
        if not here:
            raise ShootError(f"no camera of take {shoot.name} was rolling through {clock(line['start'])}-"
                             f"{clock(line['end'])}")
        rolling.append([c.shown for c in here])
        if len(here) == 1:
            preferred.append((here[0].shown, "the one camera rolling"))
            continue
        if progress:
            progress(f"  {clock(line['start'])}: looking at {', '.join(c.shown for c in here)}")
        graded = {c.shown: grade(looks(shoot, c, line["start"], line["end"], finder), share) for c in here}
        preferred.append(prefer(lines, k, graded))
    return hold(lines, preferred, rolling, shortest)


# ------------------------------------------------------------------------------------------- the shorts


def write(target: Path, *, take: str, chosen: dict[str, Any], cast: dict[str, dict[str, str]],
          seen: Sequence[tuple[str, str]], heard: Sequence[tuple[str, str]], aspect: str, size: tuple[int, int],
          loud: float, captions: bool, note: str = "", font: str | Path | None = None) -> Path:
    """A short's script: `[source take:NAME]`, each line with its `camera:` and `sound:`, and a note above each
    saying why, for `media shorts render`."""
    from ..conv.written import _MARKUP

    said = {character_name(line["who"]) for line in chosen["lines"]}
    out = [f"# {chosen['title']}: a short cut from take {take} by `media shorts`."]
    if note:
        out.append(f"# {note}")
    out += [f"# {told}" for told in chosen.get("told") or ()]
    out += [f"# Edit it and make it again: media shorts render {target.name} {target.with_suffix('.mp4').name}",
            "@characters"]
    for name in sorted(said):
        character = cast.get(name, {"persona": name.lower()})
        mic = f", mic: {_quoted(character['mic'])}" if character.get("mic") else ""
        out.append(f"{name}: {{ persona: {character['persona']}{mic} }}")
    out += ["---", f"[source take:{take}]", f"[output {aspect} size:{size[0]}x{size[1]} loud:{loud:g}]",
            ("[captions pop" + (f' font:"{Path(font).expanduser().resolve()}"' if font else "") + "]") if captions
            else "[captions off]", "[frame follow:faces]"]
    # A short stitched from spans (`editor`): the spans in the order chosen, `[cut]` between them.
    spans = chosen.get("spans") or [chosen]
    starts = {sum(len(span["lines"]) for span in spans[:k]): k for k in range(len(spans))} if len(spans) > 1 else {}
    for k, (line, (camera, camera_why), (sound, sound_why)) in enumerate(zip(chosen["lines"], seen, heard)):
        if k in starts:
            span = spans[starts[k]]
            out += ["[cut]"] if starts[k] else []
            out.append(f"# span {starts[k] + 1} of {len(spans)}: {_time(span['start'])}-{_time(span['end'])}"
                       + (f", sentences {span['first']}-{span['last']}" if "first" in span else ""))
        words = re.sub(r"\s+", " ", line["text"].translate(_MARKUP)).strip()
        out.append(f"# {camera}: {camera_why}; heard through {sound}: {sound_why}")
        out.append(f"{character_name(line['who'])}[start:{_time(line['start'])}, end:{_time(line['end'])}, "
                   f"camera:{_word(camera)}, sound:{_word(sound)}]: {words}")
    text = "\n".join(out) + "\n"
    if target.is_file() and target.read_text(encoding="utf-8") != text:
        target.replace(target.with_name(target.stem + ".before.conv"))
    target.write_text(text, encoding="utf-8")
    return target


def _quoted(label: str) -> str:
    """A label as a character's `mic:` holds it: `[`, `]` and `%` escaped, quoted when it has a space or a comma."""
    from ..conv.plugins import name_in_source

    label = name_in_source(label)
    return f'"{label}"' if re.search(r"[\s,\"']", label) else label


def _word(label: str) -> str:
    """A label as a line's `camera:` or `sound:` holds it, one word: `[`, `]` and `%` escaped, and a space or a
    comma written as `.`, a pattern that fits it (a line's keys are not quoted)."""
    from ..conv.plugins import name_in_source

    return re.sub(r"[\s,\"']+", ".", name_in_source(label))


def _time(seconds: float) -> str:
    """Take time as a script holds it: `m:ss.ss`, or seconds with a minus before the primary started."""
    from ..conv.written import _clock

    return f"{seconds:.2f}" if seconds < 0 else _clock(seconds)


def script(target: Path, take: str, lines: Sequence[dict[str, Any]], cast: dict[str, dict[str, str]]) -> Path:
    """The take's script: what was said, once, each line with the recording it was written from, to read, correct
    and pick from again (`media shorts take:NAME out/ --script`)."""
    out = [f"# What was said in take {take}, once: each line from the microphone that heard it loudest.",
           "@characters"]
    for name, character in sorted(cast.items()):
        mic = f", mic: {_quoted(character['mic'])}" if character.get("mic") else ""
        out.append(f"{name}: {{ persona: {character['persona']}{mic} }}")
    out += ["---", f"[source take:{take}]"]
    from ..conv.written import _MARKUP

    for line in lines:
        words = re.sub(r"\s+", " ", line["text"].translate(_MARKUP)).strip()
        out.append(f"{character_name(line['who'])}[start:{_time(line['start'])}, end:{_time(line['end'])}, "
                   f"sound:{_word(line['heard'])}]: {words}")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    return target


def loaded(take: str, shoot: Shoot | None = None) -> Shoot:
    """Take `take`, given or read from the engine's database, with a camera placed on its timeline."""
    from . import ShortsError

    try:
        shot = shoot if shoot is not None else Shoot.load(take)
    except ShootError as error:
        raise ShortsError(str(error)) from None
    if not shot.cameras:
        raise ShortsError(f"take {take} has no camera placed on its timeline; `media takes {take}` shows it")
    return shot


def spoken(shot: Shoot, script_file: str | Path | None = None,
           said: Callable[[Recording], Sequence[dict[str, Any]] | None] = segments
           ) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]], list[dict[str, Any]], list[dict[str, Any]]]:
    """What was said in a take, once (`transcript`); its characters (`characters`); the lines to pick from, from
    `script_file` when one is given (the take's script, corrected by hand) or else from what was said; and the
    words heard, in take time."""
    from . import lines_of

    said_once = transcript(shot, said)
    cast = characters(said_once, shot)
    lines = lines_of(script_file) if script_file is not None else \
        [{k: line[k] for k in ("who", "start", "end", "text")} for line in said_once]
    heard_words = sorted((w for line in said_once for w in line["words"]), key=lambda w: w["start"])
    return said_once, cast, lines, heard_words


def make(take: str, folder: str | Path, *, script_file: str | Path | None = None, count: int = 3,
         aspect: str = "9:16", shortest: float = 25.0, longest: float = 60.0, captions: bool = True,
         font: str | Path | None = None, loud: float = -14.0, finder: Any = None, shortest_shot: float = SHORTEST_SHOT,
         settings: Any = None, progress: Callable[[str], None] | None = None, shoot: Shoot | None = None,
         said: Callable[[Recording], Sequence[dict[str, Any]] | None] = segments, editor: Any = None,
         spans: str | None = None, start: float | None = None, end: float | None = None) -> dict[str, Any]:
    """Make `count` shorts from take `take` into `folder`, and say what was made: picked from what was said, once
    (`transcript`, kept as script.conv), each line seen through the camera that shows it best and heard through its
    speaker's microphone. `shoot` is the take, read from the engine's database unless given; `said` gives each
    recording's transcript. `editor`, `spans`, `start` and `end` are as `shorts.make` takes them: a text model
    that chooses each short's sentences, shorts chosen by number, and the stretch to pick from, in take time."""
    from . import (ASPECTS, ShortsError, _finder, _index, _overlapping, _shown_size, _spans_told, off_record,
                   sentences, within)
    from . import edit, editor as editing
    from . import shoot as shooting
    from .. import ffmpeg

    out = Path(folder).expanduser()
    if aspect not in ASPECTS or aspect == "original":
        raise ShortsError(f"a short from a take is made at {', '.join(a for a in ASPECTS if a != 'original')}, "
                          f"not {aspect}")
    if count <= 0 or shortest <= 0 or longest < shortest:
        raise ShortsError("count is above 0, and the longest is no shorter than the shortest")
    shot = loaded(take, shoot)
    out.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(f"reading what was said in take {take}, once: each line from the microphone that heard it loudest")
    said_once, cast, lines, heard_words = spoken(shot, script_file, said)
    kept = script_file if script_file is not None else script(out / "script.conv", take, said_once, cast)
    # What was said off the record is found in the whole take: what flags it may be said before the stretch.
    secret = off_record(sentences(lines, heard_words or None))
    lines, heard_words = within(lines, heard_words, start, end)
    left_out: list[dict[str, Any]] = []
    picks, how = editing.choose(lines, count, shortest=shortest, longest=longest, heard=heard_words or None,
                                left_out=left_out, by=editor, spans=spans, name=character_name, progress=progress,
                                secret=secret)
    for note in how["notes"]:
        if progress:
            progress(note)
    if not picks:
        raise ShortsError(f"no stretch of whole sentences that a camera saw lasts {shortest:g} to {longest:g} s in "
                          f"take {take}" + (" and holds nothing said off the record" if left_out else ""))
    size = ASPECTS[aspect]
    finder = finder if finder is not None else _finder(settings)
    first = shot.cameras[0]
    probed = ffmpeg.probe(first.file) if first.file.is_file() else None
    width, height = _shown_size(first.file, probed) if probed is not None and probed.width else (1920, 1080)
    share = edit._window(width, height, size)[0] / width
    by_name = {name: character for name, character in cast.items()}
    made = []
    for number, chosen in enumerate(picks, start=1):
        name = f"short-{number:02d}-" + (re.sub(r"[^a-z0-9]+", "-", chosen["title"].lower()).strip("-")[:40] or "clip")
        if progress:
            progress(f"{name}: {clock(chosen['start'])}-{clock(chosen['end'])}, {', '.join(chosen['why'][:3])}")
        for line in chosen["lines"]:
            line["who"] = by_name.get(character_name(line["who"]), {}).get("who", line["who"])
        try:
            # Each span its own cameras, held within it: a `[cut]` between spans is a cut anyway.
            seen = [c for span in (chosen.get("spans") or [chosen])
                    for c in cameras_for(shot, span["lines"], finder, share, shortest_shot, progress)]
            heard = []
            people = {character_name(n["who"]): {"persona": n["persona"], **({"mic": n["mic"]} if n.get("mic") else {})}
                      for n in cast.values()}
            for k, line in enumerate(chosen["lines"]):
                camera = shot.find(seen[k][0])
                recording, why, _ = shooting.sound(shot, "best", line["start"], line["end"], 0,
                                                   character_name(line["who"]), people, camera)
                heard.append((recording.shown if recording else camera.shown, why))
        except ShootError as error:
            raise ShortsError(str(error)) from None
        note = f"picked for: {'; '.join(chosen['why'][:4])}"
        written = write(out / f"{name}.conv", take=take, chosen=chosen, cast=cast, seen=seen, heard=heard,
                        aspect=aspect, size=size, loud=loud, captions=captions, note=note, font=font)
        target = out / f"{name}.mp4"
        try:
            told = edit.render(written, target, finder=finder, captions=captions, settings=settings, shoot=shot)
        except edit.EditError as error:
            raise ShortsError(f"{written.name}: {error}") from None
        still = out / f"{name}.jpg"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss",
                   f"{min(1.0, (chosen['end'] - chosen['start']) / 2):.3f}", "-i", target, "-frames:v", "1", "-q:v", "3",
                   still)
        cameras = sorted({c for c, _ in seen})
        made.append({"file": str(target), "still": str(still), "title": chosen["title"], "start": chosen["start"],
                     "end": chosen["end"], "seconds": chosen.get("seconds", round(chosen["end"] - chosen["start"], 2)),
                     **_spans_told(chosen),
                     "score": chosen["score"], "why": chosen["why"], "speakers": chosen["speakers"],
                     "framed": f"from {', '.join(cameras)}, a camera for each line", "framings": [],
                     "lines": [{"who": character_name(line["who"]), "start": line["start"], "camera": c,
                                "camera_why": cw, "sound": h, "sound_why": hw}
                               for line, (c, cw), (h, hw) in zip(chosen["lines"], seen, heard)],
                     "heard": told.get("heard", []), "notes": told["notes"], "script": str(written),
                     "text": " ".join(line["text"] for line in chosen["lines"])})
    told = {"take": take, "video": f"take:{take}", "script": str(kept), "folder": str(out), "aspect": aspect,
            "size": list(size), "picked_by": how["picked_by"],
            "editor": {k: v for k, v in how.items() if k != "picked_by"},
            "edges": "sentences, by the words heard" if heard_words else "sentences, each line's time spread over its letters",
            "shorts": made, "off_record": _overlapping(secret, lines), "left_out": left_out}
    (out / "shorts.json").write_text(json.dumps(told, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "index.md").write_text(_index(told), encoding="utf-8")
    return told
