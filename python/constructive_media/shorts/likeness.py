"""Following one person by their face: `face:` on a character.

Matching each voice to the face whose mouth moves with it (`constructive_media.reframe`) fails where a microphone
hides the mouth, where two people sit close, or where the camera is handheld and far away: the listener is framed,
or a face in the audience. So a script can say which face is a character's:

    @characters
    HOST:  { persona: host, face: left }          # the one on the left, in a shot that shows them all
    GUEST: { persona: guest, face: 4:22 middle }  # the one in the middle at 4:22
    JO:    { persona: jo, face: 52.5 }            # the face seen at 52.5 s (the biggest, when there are several)
    SAM:   { persona: sam, face: faces/sam.jpg }  # the face like this still

From that one face, its numbers (the finder's embedding: 128 numbers, close for one person and apart for two) are
the character's `reference`. In each look at the lines they are followed through, the face most like it is theirs,
when it is like it by MATCH or more, or by NEAR_MATCH where they were a moment before (a face far away, or turned,
is less like itself). Those faces are given one track, SUBJECT, so `shots.plan` follows them and nobody else; where
they are out of view the whole picture is shown.

In a take, a character with no `face:` has their face found by their voice (`voiced`): of the faces in their own lines,
put together by likeness, the one whose mouth and head and hands move most while they talk. That face is the reference, and they are followed as with `face:`.

The faces are found at the recording's own size (up to FULL_WIDTH), since a face across a stage in 4K is 3-5% of
the picture's height and is missed in a smaller copy.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: The track the followed character's faces are given.
SUBJECT = 1_000_000
#: How alike a face's numbers and the (learned) reference must be, their cosine, for a look to be sure it is theirs.
MATCH = 0.5
#: Between two sure looks at most BRIDGE seconds apart (or within NEAR seconds of one), the face nearest where they
#: were going, within NEAR_SHARE of the picture's width, about as big (SIZE times, either way), and like them by
#: NEAR_MATCH: a turned head or a face far away is less like itself, and a stranger is seldom where they were.
NEAR_MATCH, BRIDGE, NEAR, NEAR_SHARE, SIZE = 0.15, 4.0, 1.5, 0.1, 1.6
#: The face most like the reference in a look, when it is this like it or more, is averaged into it, so the
#: character's face at this distance and in this light is learned (strangers seldom pass 0.4).
LEARN = 0.5
#: The widest a frame is looked at for a face.
FULL_WIDTH = 3840
#: Looks a second: a big picture is slow to look at whole.
RATE = 2.0
#: A face is someone's by their voice (`voiced`) when it moves this many times more while they talk than any other
#: face does ...
VOICED = 1.3
#: ... measured against its own while others talk too, when there are this many looks of that.
CONTRAST = 6
#: ... and when it is seen in this share of the looks while they talk, at least.
SEEN = 0.3


class LikenessError(RuntimeError):
    """A character's face could not be found where the script says it is."""


def _numbers(seen: Any) -> Any:
    return getattr(seen, "numbers", None) if getattr(seen, "numbers", None) is not None else getattr(seen, "embedding", None)


def _unit(numbers: Any) -> Any:
    import numpy as np

    v = np.asarray(numbers, dtype=float)
    return v / (np.linalg.norm(v) or 1.0)


def seated(faces: Sequence[Any], seat: str | None) -> Any:
    """The face in a seat, left to right (`left`, `middle`, `right`), or the biggest without one."""
    faces = [f for f in faces if _numbers(f) is not None]
    if not faces:
        return None
    if seat is None:
        return max(faces, key=lambda f: f.w * f.h)
    ordered = sorted(faces, key=lambda f: f.x + f.w / 2)
    return ordered[{"left": 0, "right": -1}.get(seat, len(ordered) // 2)]


def faces_in(finder: Any, picture: Any) -> list[Any]:
    """The faces a finder sees in one picture, with their numbers."""
    if hasattr(finder, "faces"):
        return list(finder.faces(picture))
    import tempfile

    with tempfile.TemporaryDirectory(prefix="likeness-") as work:
        held = Path(work) / "frame.png"
        picture.save(held)
        return list(finder.find([held])[0])


def frame_at(source: str | Path, at: float, width: int = FULL_WIDTH) -> Any:
    """One frame of a recording, at its own size up to `width` wide, as a Pillow picture."""
    from PIL import Image

    from ..video import pixels
    from . import _shown_size

    shown = ffmpeg.probe(source)
    if shown is None or not shown.width:
        raise LikenessError(f"{source}: no picture to find a face in")
    w, h = _shown_size(Path(source), shown)
    look_w = min(int(w), width)
    look_h = max(2, round(look_w * int(h) / int(w) / 2) * 2)
    for raw in ffmpeg.frames(source, fps=1, size=(look_w, look_h), start_s=max(at, 0.0), seconds=1.0):
        return Image.fromarray(pixels.image(raw, look_w, look_h))
    raise LikenessError(f"{source}: no frame at {at:g} s")


def reference(face: dict[str, Any], *, finder: Any, recording: str | Path | None = None, script: Path | None = None,
              looks: Sequence[Sequence[Any]] = ()) -> Any:
    """A character's face as numbers, from their `face:`: the face at a moment of `recording` (in a seat, or the
    biggest), in a still found from `script`'s folder, or in a seat of the shots in `looks` that show the most
    people. Raises LikenessError when there is no such face."""
    import numpy as np

    if "file" in face:
        from ..faces import upright
        from .looks import _beside

        still = _beside(script, face["file"]) if script is not None else Path(face["file"])
        if not still.is_file():
            raise LikenessError(f"face: {face['file']}: no such still (looked for {still})")
        found = seated(faces_in(finder, upright(still)), None)
        if found is None:
            raise LikenessError(f"face: {face['file']}: no face found in it")
        return _unit(_numbers(found))
    if "at" in face:
        if recording is None:
            raise LikenessError(f"face: {face['at']:g}: no recording to look at")
        found = seated(faces_in(finder, frame_at(recording, float(face["at"]))), face.get("seat"))
        if found is None:
            raise LikenessError(f"face: {face['at']:g}: no face seen at {face['at']:g} s of {Path(recording).name}")
        return _unit(_numbers(found))
    # A seat alone: the looks with the most people in them, the face in that seat in each, as one.
    crowded = [look for look in looks if len([s for s in look if _numbers(s) is not None]) >= 2]
    most = max((len(look) for look in crowded), default=0)
    picked = [seated(look, face["seat"]) for look in crowded if len(look) == most]
    picked = [_unit(_numbers(s)) for s in picked if s is not None]
    if not picked:
        raise LikenessError(f"face: {face['seat']}: no shot shows two or more people to find the {face['seat']} one in")
    return _unit(np.mean(picked, axis=0))


def learn(ref: Any, looks: Sequence[Sequence[Any]]) -> Any:
    """The reference with the faces surely theirs averaged into it: in each look, the face most like it, when it is
    like it by LEARN or more."""
    import numpy as np

    ref = _unit(ref)
    sure = []
    for look in looks:
        alike = [(float(np.dot(_unit(_numbers(f)), ref)), f) for f in look if _numbers(f) is not None]
        top = max(alike, key=lambda pair: pair[0], default=None)
        if top is not None and top[0] >= LEARN:
            sure.append(_unit(_numbers(top[1])))
    return _unit(ref + np.mean(sure, axis=0)) if sure else ref


def mark(looks: Sequence[Sequence[Any]], ref: Any, rate: float) -> int:
    """The character's face in each look, given the track SUBJECT (and no other face that track). A look is sure of
    them where its face most like `ref` is like it by MATCH. Between two sure looks at most BRIDGE seconds apart, or
    within NEAR seconds of one, their face is the one nearest where they were going (in a straight line from one
    sure look to the next), when it is near enough, about as big and like them by NEAR_MATCH. How many looks they
    were seen in."""
    import numpy as np

    ref = _unit(ref)
    alike: list[list[tuple[float, Any]]] = []
    for look in looks:
        mine = []
        for face in look:
            if getattr(face, "track", -1) == SUBJECT:
                face.track = -1
            if _numbers(face) is not None:
                mine.append((float(np.dot(_unit(_numbers(face)), ref)), face))
        alike.append(mine)

    def place(face: Any) -> tuple[float, float, float]:
        return face.x + face.w / 2, face.y + face.h / 2, face.h

    sure: dict[int, tuple[float, float, float]] = {}
    for k, mine in enumerate(alike):
        top = max(mine, key=lambda pair: pair[0], default=None)
        if top is not None and top[0] >= MATCH:
            top[1].track = SUBJECT
            sure[k] = place(top[1])
    known = sorted(sure)
    for k, mine in enumerate(alike):
        if k in sure:
            continue
        before = max((j for j in known if j < k), default=None)
        after = min((j for j in known if j > k), default=None)
        if before is not None and after is not None and (after - before) / rate <= BRIDGE:
            share = (k - before) / (after - before)
            expected = tuple(a + (b - a) * share for a, b in zip(sure[before], sure[after]))
        elif before is not None and (k - before) / rate <= NEAR:
            expected = sure[before]
        elif after is not None and (after - k) / rate <= NEAR:
            expected = sure[after]
        else:
            continue
        near = [(math.hypot(x - expected[0], (y - expected[1]) * 0.56), face)
                for score, face in mine for x, y, h in [place(face)]
                if score >= NEAR_MATCH and 1 / SIZE <= h / expected[2] <= SIZE]
        best = min(near, key=lambda pair: pair[0], default=None)
        if best is not None and best[0] <= NEAR_SHARE:
            best[1].track = SUBJECT
    return sum(1 for look in looks if any(getattr(f, "track", -1) == SUBJECT for f in look))


def voiced(theirs: Sequence[Sequence[Any]], others: Sequence[Sequence[Any]] = ()) -> tuple[Any, str] | None:
    """A character's face found by their voice, when no `face:` says which it is: the faces in `theirs` (looks while
    they talk) and `others` (while someone else does) are put together by likeness, one person's looks as one, and
    the one that moves most while they talk is theirs: their mouth, and their head and hands (a microphone can hide a
    mouth, and a mouth seen twice a second is a rough measure; someone talking also moves as they talk). Each is
    measured as the middle of its looks against the middle of everyone's, and, with enough looks while others talk
    (CONTRAST), against the face's own while they do, so one who moves all the time is not taken for the one talking.
    Theirs when it moves clearly the most (VOICED times the next). Its numbers, and in a few words why; None when no
    face is clearly theirs."""
    import numpy as np

    groups: list[dict[str, Any]] = []
    for side, looks in (("theirs", theirs), ("others", others)):
        for n, look in enumerate(looks):
            for face in look:
                numbers = _numbers(face)
                if numbers is None:
                    continue
                unit = _unit(numbers)
                alike = [(float(np.dot(unit, _unit(g["sum"]))), g) for g in groups]
                top = max(alike, key=lambda pair: pair[0], default=None)
                if top is not None and top[0] >= MATCH:
                    group = top[1]
                    group["sum"] = group["sum"] + unit
                else:
                    group = {"sum": unit, "theirs": [], "others": [], "seen": set()}
                    groups.append(group)
                group[side].append(face)
                if side == "theirs":
                    group["seen"].add(n)
    seen = [g for g in groups if len(g["seen"]) >= max(SEEN * len(theirs), 3)]
    if not seen:
        return None
    measures = {"mouth": lambda f: getattr(f, "mouth", None) if getattr(f, "patch", None) is not None else None,
                "head and hands": lambda f: getattr(f, "stir", None)}
    scores = {id(g): 1.0 for g in seen}
    used = []
    for what, measure in measures.items():
        talk = {}
        for group in seen:
            values = [v for v in map(measure, group["theirs"]) if v is not None]
            if len(values) >= 3:
                talk[id(group)] = float(statistics.median(values))
        if len(talk) != len(seen) or not any(talk.values()):
            continue
        middle = float(statistics.median(talk.values())) or 1e-9
        used.append(what)
        for group in seen:
            scores[id(group)] *= max(talk[id(group)], 1e-9) / middle
            quiet = [v for v in map(measure, group["others"]) if v is not None]
            if len(others) >= CONTRAST and len(quiet) >= 3:
                scores[id(group)] *= max(talk[id(group)], 1e-9) / max(float(statistics.median(quiet)), 1e-9)
    if not used:
        return None
    ranked = sorted(seen, key=lambda g: -scores[id(g)])
    if len(ranked) > 1 and scores[id(ranked[0])] < VOICED * scores[id(ranked[1])]:
        return None
    best = ranked[0]
    return _unit(best["sum"]), (f"the face whose {' and '.join(used)} moved most while they talked, seen in "
                                f"{len(best['seen'])} of {len(theirs)} looks")
