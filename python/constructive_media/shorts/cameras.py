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
Someone talking alone at length on the tight camera is cut away to the wide and back at sentences' ends (`widened`),
as an editor cuts a long answer; the line is split there.

What is written is a script for each short, `[source take:NAME]` with each line's `camera:` and `sound:` and a `#`
note saying why, made into the short by `media shorts render` (`edit.render`), so a camera or a microphone is
changed by editing a word and making it again.
"""

from __future__ import annotations

import json
import re
import statistics
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .shoot import Recording, Shoot, ShootError, clock
from .. import scratch

#: How long the shortest camera shot is, in seconds, unless said.
SHORTEST_SHOT = 2.0
#: A line is one person talking alone when their run of lines lasts this long, in seconds, and nobody else
#: speaks within GAP of it.
ALONE, GAP = 3.0, 1.0
#: Who a line is said by when nobody can tell.
UNKNOWN = "speaker"
#: How much of a line other transcripts' lines may cover and still be added to fill a stretch nobody won.
FILL_OVER = 0.3
#: Someone talking alone on the tight camera this long, in seconds, is cut away to the wide at the next sentence's
#: end (`widened`), as an editor cuts a long answer; 0 for never.
WIDEN = 9.0
#: The least the wide is held before going back to the tight one, at the next sentence's end after it.
WIDE_FOR = 3.0
#: A camera that sees as many people as the tight one is a wider shot of them when their faces are this share of the
#: size, or smaller.
WIDER = 0.75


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
        worn = [r for r in shoot.recordings if r.sound and r.here and any(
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

    with scratch.folder("shorts-camera") as work:
        try:
            seen = _looked(camera.file, {"start": start - camera.offset, "end": max(end, start + 0.5) - camera.offset},
                           finder, Path(work))
        except Exception:   # noqa: BLE001 - a camera that cannot be looked at sees nothing
            return []
    return [faces for _, faces, _ in seen]


def recounted(shoot: Shoot, label: str, start: float, end: float, finder: Any) -> tuple[float, float]:
    """How many faces a camera sees from `start` to `end` (take time), and how tall the biggest is, as middles of a
    few looks at the recording's own size (`likeness.FULL_WIDTH` at most): once a second, for six seconds at most."""
    from . import likeness
    from . import shots as shooting

    camera = shoot.find(label)
    try:
        seen = shooting.look(camera.file, start - camera.offset, min(end - start, 6.0), finder, rate=1.0,
                             look_width=likeness.FULL_WIDTH)
    except Exception:   # noqa: BLE001 - a camera that cannot be looked at sees nothing
        return 0.0, 0.0
    if not seen:
        return 0.0, 0.0
    return (float(statistics.median(len(look) for look in seen)),
            float(statistics.median(max((f.h for f in look), default=0.0) for look in seen)))


def cameras_for(shoot: Shoot, lines: Sequence[dict[str, Any]], finder: Any, share: float,
                shortest: float = SHORTEST_SHOT, progress: Callable[[str], None] | None = None,
                grades: list[dict[str, dict[str, float]]] | None = None) -> list[tuple[str, str]]:
    """Each line's camera, and why: the best of those rolling through it, held (`hold`). Each line's cameras as
    graded (`grade`; empty with one rolling) are added to `grades`, when it is given."""
    rolling, preferred = [], []
    for k, line in enumerate(lines):
        here = [c for c in shoot.cameras if c.covers(line["start"], line["end"])]
        if not here:
            raise ShootError(f"no camera of take {shoot.name} was rolling through {clock(line['start'])}-"
                             f"{clock(line['end'])}")
        rolling.append([c.shown for c in here])
        if len(here) == 1:
            preferred.append((here[0].shown, "the one camera rolling"))
            if grades is not None:
                grades.append({})
            continue
        if progress:
            progress(f"  {clock(line['start'])}: looking at {', '.join(c.shown for c in here)}")
        graded = {c.shown: grade(looks(shoot, c, line["start"], line["end"], finder), share) for c in here}
        if grades is not None:
            grades.append(graded)
        preferred.append(prefer(lines, k, graded))
    return hold(lines, preferred, rolling, shortest)


def _ends(text: str) -> bool:
    """Whether a piece of what was said ends a sentence: its last word ends in `.`, `?` or `!`."""
    return re.search(r"[.?!][\"')\]”’]*$", text.strip()) is not None


def sentences_of(line: dict[str, Any], heard: Sequence[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """A line in its sentences, `{start, end, text}` each: split after each word that ends one (`.`, `?`, `!`),
    in the middle of the pause before the next, timed by the words heard (`edit.timed`; else by their letters)."""
    from .edit import timed

    words = line["text"].split()
    if len(words) < 2:
        return [{"start": line["start"], "end": line["end"], "text": line["text"]}]
    said = timed(words, line["start"], line["end"], heard)
    out, first, start = [], 0, line["start"]
    for k, word in enumerate(words[:-1]):
        if not _ends(word):
            continue
        at = round((said[k][1] + said[k + 1][0]) / 2, 3)
        if not start < at < line["end"]:
            continue
        out.append({"start": start, "end": at, "text": " ".join(words[first:k + 1])})
        first, start = k + 1, at
    out.append({"start": start, "end": line["end"], "text": " ".join(words[first:])})
    return out


def _wide(grades: Sequence[dict[str, dict[str, float]]], run: Sequence[int], tight: str,
          recount: Callable[[str], tuple[float, float]] | None = None) -> str | None:
    """The wide camera for a run of lines held on `tight`: of those rolling through all of it, one that sees more
    people than `tight` does, or as many with their faces clearly smaller (WIDER), a wider shot of the same people;
    the one that sees the most, and of those the widest. A camera that seems to see fewer is counted again with
    `recount` (its faces, and its biggest face's height, looked for at the recording's own size: in a wide shot of a
    stage the faces are too small to find in the small copy a camera is graded on). None when there is none."""
    rolling = [g for g in (grades[k] for k in run) if g]
    if len(rolling) != len(run) or not rolling or any(tight not in g for g in rolling):
        return None
    shared = set.intersection(*(set(g) for g in rolling)) - {tight}

    def middle(label: str, what: str) -> float:
        return float(statistics.median(g[label][what] for g in rolling))

    many, big = middle(tight, "faces"), middle(tight, "face")
    seen: dict[str, tuple[float, float]] = {}
    for camera in shared:
        seen[camera] = (middle(camera, "faces"), middle(camera, "face"))
        if seen[camera][0] < many and recount is not None:
            seen[camera] = recount(camera)
    wider = [c for c, (faces, face) in seen.items() if faces > many or (faces >= many > 0 and face <= WIDER * big)]
    if not wider:
        return None
    return max(wider, key=lambda c: (min(seen[c][0], 4), -seen[c][1]))


def widened(lines: Sequence[dict[str, Any]], seen: Sequence[tuple[str, str]],
            grades: Sequence[dict[str, dict[str, float]]], heard: Sequence[dict[str, Any]] | None, *,
            after: float = WIDEN, shortest: float = SHORTEST_SHOT, wide_for: float = WIDE_FOR,
            recount: Callable[[str, float, float], tuple[float, float]] | None = None
            ) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Someone talking alone at length on the tight camera, cut away to the wide and back, as an editor cuts a long
    answer: after `after` seconds on the tight one, at the end of a sentence, to the camera that sees the most people
    (`_wide`), held at least `wide_for` (and `shortest`) seconds, then back at the end of the next sentence. A line is
    split where its camera changes, each part its own line with its own times. Never a shot under `shortest`. The lines
    and their cameras, as `seen` gives them. `recount(camera, start, end)` counts a camera's faces again at the
    recording's own size (`_wide`)."""
    if after <= 0:
        return list(lines), list(seen)
    out_lines: list[dict[str, Any]] = []
    out_seen: list[tuple[str, str]] = []
    k = 0
    while k < len(lines):
        label, who = seen[k][0], lines[k]["who"]
        last = k
        while last + 1 < len(lines) and seen[last + 1][0] == label and _same(lines[last + 1]["who"], who) \
                and lines[last + 1]["start"] - lines[last]["end"] < GAP:
            last += 1
        run = list(range(k, last + 1))
        start, end = lines[k]["start"], max(lines[n]["end"] for n in run)
        long_enough = alone(lines, k) and end - start >= after + max(wide_for, shortest)
        wide = _wide(grades, run, label, (lambda c: recount(c, start, end)) if recount else None) \
            if long_enough and len(grades) == len(lines) else None
        if wide is None:
            out_lines += [lines[n] for n in run]
            out_seen += [seen[n] for n in run]
            k = last + 1
            continue
        # Each sentence of the run, and the camera it is seen through.
        parts = [(n, piece) for n in run for piece in sentences_of(lines[n], heard)]
        on, since, chosen = label, start, []
        for n, (_, piece) in enumerate(parts):
            at = piece["start"]
            # A cut only where a sentence has ended: a transcript's line often ends at a comma.
            if n == 0 or not _ends(parts[n - 1][1]["text"]):
                chosen.append(None)
            elif on == label and at - since >= after and end - at >= max(wide_for, shortest):
                chosen.append((wide, f"wide: cut away from {label} after {at - since:.0f} s of "
                                     f"{character_name(who)} talking alone, at a sentence's end"))
                on, since = wide, at
            elif on == wide and at - since >= max(wide_for, shortest) and end - at >= shortest:
                on, since = label, at
                chosen.append((label, f"back to {label} after the wide, at a sentence's end"))
            else:
                chosen.append(None)
        # Each line, in parts where its camera changes.
        why_of = {n: seen[n] for n in run}
        current = seen[k]
        for n in run:
            mine = [(piece, c) for (m, piece), c in zip(parts, chosen) if m == n]
            pieces: list[tuple[dict[str, Any], tuple[str, str]]] = []
            for piece, c in mine:
                if c is not None:
                    current = c
                elif not pieces and n != k:
                    current = why_of[n] if current[0] == label else (current[0], "the wide, held until a sentence ends")
                if pieces and pieces[-1][1][0] == current[0]:
                    pieces[-1] = ({**pieces[-1][0], "end": piece["end"],
                                   "text": pieces[-1][0]["text"] + " " + piece["text"]}, pieces[-1][1])
                else:
                    pieces.append((dict(piece), current))
            for piece, c in pieces:
                out_lines.append({**lines[n], "start": piece["start"], "end": piece["end"], "text": piece["text"]})
                out_seen.append(c)
        k = last + 1
    return out_lines, out_seen


# ------------------------------------------------------------------------------------------- the shorts


def write(target: Path, *, take: str, chosen: dict[str, Any], cast: dict[str, dict[str, str]],
          seen: Sequence[tuple[str, str]], heard: Sequence[tuple[str, str]], aspect: str, size: tuple[int, int],
          loud: float, captions: bool, note: str = "", font: str | Path | None = None, marks: Sequence[str] = (),
          look: str | Path | None = None, notes: Sequence[str] = ()) -> Path:
    """A short's script: `[source take:NAME]`, each line with its `camera:` and `sound:`, and a note above each
    saying why, for `media shorts render`. `marks`, `look` and `notes` are as `edit.write` takes them."""
    from .edit import head_captions

    from ..conv.written import _MARKUP

    said = {character_name(line["who"]) for line in chosen["lines"]}
    out = [f"# {chosen['title']}: a short cut from take {take} by `media shorts`."]
    if note:
        out.append(f"# {note}")
    out += [f"# {told}" for told in chosen.get("told") or ()]
    out += [f"# {told}" for told in notes]
    out += [f"# Edit it and make it again: media shorts render {target.name} {target.with_suffix('.mp4').name}",
            "@characters"]
    for name in sorted(said):
        character = cast.get(name, {"persona": name.lower()})
        mic = f", mic: {_quoted(character['mic'])}" if character.get("mic") else ""
        out.append(f"{name}: {{ persona: {character['persona']}{mic} }}")
    out += ["---", f"[source take:{take}]", f"[output {aspect} size:{size[0]}x{size[1]} loud:{loud:g}]", *marks,
            *head_captions(target, captions, font, look), "[frame follow:faces]"]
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
         spans: str | None = None, start: float | None = None, end: float | None = None,
         widen: float = WIDEN, opening: bool = True, look: str | Path | None = None,
         grade: bool = True, render: bool = True) -> dict[str, Any]:
    """Make `count` shorts from take `take` into `folder`, and say what was made: picked from what was said, once
    (`transcript`, kept as script.conv), each line seen through the camera that shows it best and heard through its
    speaker's microphone. `shoot` is the take, read from the engine's database unless given; `said` gives each
    recording's transcript. `editor`, `spans`, `start`, `end` and `opening` are as `shorts.make` takes them: a text
    model that chooses each short's sentences, shorts chosen by number, the stretch to pick from, in take time, and
    the opening pass. A take's slides are not read for the editor: which camera shows them is not known.
    `widen` is how long someone talking alone is held on the tight camera before a cut to the wide (`widened`; 0 for
    never). `look` and `grade` are as `shorts.make` takes them: a camera shot flat is written with `[grade log]`,
    or with `[grade log camera:LABEL]` when others of the take's are not. Without `render`, each short's script is
    written and no video is made."""
    from . import (ASPECTS, ShortsError, _finder, _index, _overlapping, _shown_size, _spans_told, checked_titles,
                   graded_marks, off_record, sentences, within)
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
    # What the notes of the take's recordings say: stretches never to use, and how liked each is (`steer`).
    from . import steer as steering

    noted = steering.for_take(shot, settings=settings)
    secret += noted.avoided()
    lines, heard_words = within(lines, heard_words, start, end)
    left_out: list[dict[str, Any]] = []
    picks, how = editing.choose(lines, count, shortest=shortest, longest=longest, heard=heard_words or None,
                                left_out=left_out, by=editor, spans=spans, name=character_name, progress=progress,
                                secret=secret, opening=opening, favour=noted.favour if noted else None)
    for note in how["notes"]:
        if progress:
            progress(note)
    if not picks:
        raise ShortsError(f"no stretch of whole sentences that a camera saw lasts {shortest:g} to {longest:g} s in "
                          f"take {take}" + (" and holds nothing said off the record" if left_out else ""))
    checked_titles(picks, how["notes"], progress)
    if look is not None and not Path(look).expanduser().is_file():
        raise ShortsError(f"{look}: no such look file")
    measured: dict[str, tuple[list[str], list[str]]] = {}      # each camera's grade, measured once for the run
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
            # Each span its own cameras, held within it: a `[cut]` between spans is a cut anyway. Someone talking
            # alone at length on the tight camera is cut away to the wide and back (`widened`), the lines split there.
            seen = []
            for span in chosen.get("spans") or [chosen]:
                grades: list[dict[str, dict[str, float]]] = []
                mine = cameras_for(shot, span["lines"], finder, share, shortest_shot, progress, grades)
                span["lines"], mine = widened(span["lines"], mine, grades, heard_words or None, after=widen,
                                              shortest=shortest_shot, recount=lambda c, a, b: recounted(shot, c, a, b,
                                                                                                         finder))
                seen += mine
            if chosen.get("spans"):
                chosen["lines"] = [line for span in chosen["spans"] for line in span["lines"]]
            heard, warned = [], []
            people = {character_name(n["who"]): {"persona": n["persona"], **({"mic": n["mic"]} if n.get("mic") else {})}
                      for n in cast.values()}
            for k, line in enumerate(chosen["lines"]):
                camera = shot.find(seen[k][0])
                recording, why, told = shooting.sound(shot, "best", line["start"], line["end"], k + 1,
                                                      character_name(line["who"]), people, camera)
                heard.append((recording.shown if recording else camera.shown, why))
                # A camera's own sound in a take with microphones is said at the head of the script, and again by
                # the render's notes.
                warned += [t.replace(f"line {k + 1}:", f"line {k + 1} of the short:", 1) for t in told
                           if t.startswith("warning")]
        except ShootError as error:
            raise ShortsError(str(error)) from None
        note = f"picked for: {'; '.join(chosen['why'][:4])}"
        marks: list[str] = []
        graded: list[str] = []
        if grade:
            # Each camera of this short looked at for a flat picture once in the run, where it shows the short.
            used = list(dict.fromkeys(c for c, _ in seen))
            for label in used:
                if label not in measured:
                    camera = shot.find(label)
                    moments = [(line["start"] + line["end"]) / 2 - camera.offset
                               for line, (c, _) in zip(chosen["lines"], seen) if c == label][:3]
                    measured[label] = graded_marks({label: (camera.file, moments)}, progress)
            known = [label for label in used if measured[label][0]]
            graded = [n for label in used for n in measured[label][1]]
            if known and len(known) == len(used):
                marks = ["[grade log]"]
            else:
                marks = [f"[grade log camera:{_word(label)}]" for label in known]
        written = write(out / f"{name}.conv", take=take, chosen=chosen, cast=cast, seen=seen, heard=heard,
                        aspect=aspect, size=size, loud=loud, captions=captions, note=note, font=font, marks=marks,
                        look=look, notes=graded + warned)
        if noted:
            steer = noted.fresh()
            steer.kept_out(lines[0]["start"], lines[-1]["end"])
            steer.picked(steering.spans_of(chosen))
            steer.apply(written, shot=shot, picture=steering.sizes(shot=shot))
        target = out / f"{name}.mp4"
        still = out / f"{name}.jpg"
        told = {"notes": [], "heard": []}
        if render:
            try:
                told = edit.render(written, target, finder=finder, captions=captions, settings=settings, shoot=shot)
            except edit.EditError as error:
                raise ShortsError(f"{written.name}: {error}") from None
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss",
                       f"{min(1.0, (chosen['end'] - chosen['start']) / 2):.3f}", "-i", target, "-frames:v", "1",
                       "-q:v", "3", still)
        cameras = sorted({c for c, _ in seen})
        made.append({"file": str(target) if render else None, "still": str(still) if render else None,
                     "title": chosen["title"], "start": chosen["start"],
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
