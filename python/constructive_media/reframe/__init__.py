"""Reframing: a wide video cut down to a tall one that follows the people in it.

    media reframe talk.mp4 talk-tall.mp4 --from 60 --to 120
    media reframe talk.mp4 talk-tall.mp4 --words talk.conv --follow speaker

A 16:9 picture holds three people on a sofa; a 9:16 one holds one of them. So
a window of the tall shape is moved across the wide picture the way a camera
operator would move it:

1. **Where the shots change.** The engine's own cut finder (`video.cuts`)
   marks each cut in the stretch. Across a cut the window jumps, never pans.
2. **Who is there.** A few frames a second are looked at by whatever fills
   the `faces` slot (YuNet, built in). Each face carries numbers that are
   alike for one person, so a face is the same person from frame to frame
   and from shot to shot (a track). When no face is seen, the people the
   `detection` slot finds stand in for them.
3. **Who to follow.** `follow`:
   - `speaker`: whoever is talking. With `words` (who said what when, from a
     transcript), each voice is matched to the face whose mouth moves most
     while that voice speaks, and the window follows that face while its
     voice is heard. Without `words`, the face whose mouth moves most, held
     for a moment before the window moves on, so a nod is not a turn.
   - `faces`: everyone, when they fit in the window together, else the
     largest face, held until another is clearly larger.
   - `centre`: the middle of the picture, still.
   People close enough to fit in the window together are kept together
   whatever is followed.
4. **How it moves.** Within a shot the window holds still while its subject
   stays near the middle (a dead zone), then eases toward them at no more
   than a set speed (`smooth`, seconds to settle). When the subject changes
   to someone far off, it cuts to them rather than sweeping across the room.

What is written is an MP4 of the stretch asked for, with its sound, at the
window's own size (nothing is enlarged unless `size` says so). The report
says what was looked at, who was found, which voice went with which face,
where it cut and why.
"""

from __future__ import annotations

import json
import math
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import ffmpeg
from ..settings import Settings

ASPECTS = {"9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5), "16:9": (16, 9)}
FOLLOW = ("speaker", "faces", "centre")
#: Frames looked at for faces, a second.
RATE = 6.0
#: Seconds the window takes to settle on a subject that moved.
SMOOTH_S = 0.6
#: Share of the window kept clear around the people in it.
MARGIN = 0.12
#: The window moves no faster than this many of its own widths a second.
MOST_SPEED = 0.8
#: The window holds still while its subject is within this share of its width of the middle.
DEAD_ZONE = 0.08
#: A new subject must lead this long before the window goes to them.
HOLD_S = 0.8
#: A new subject further off than this many window widths is cut to, not panned to.
CUT_TO = 0.6
#: Two faces this alike (cosine) in neighbouring looks are one person.
ALIKE = 0.35
#: Width the frames are looked at, at most.
LOOK_WIDTH = 960


class ReframeError(RuntimeError):
    """A video could not be reframed."""


@dataclass
class Seen:
    """One face, or one person, in one look: where it is in the picture's shares, and whose it is."""

    x: float
    y: float
    w: float
    h: float
    track: int = -1
    mouth: float = 0.0
    numbers: Any = field(default=None, repr=False)
    patch: Any = field(default=None, repr=False)

    @property
    def cx(self) -> float:
        return self.x + self.w / 2


def reframe(
    video: str | Path, target: str | Path, *, aspect: str = "9:16", start: float = 0.0, end: float | None = None,
    follow: str = "speaker", smooth: float = SMOOTH_S, margin: float = MARGIN, zoom: float = 1.0,
    words: str | Path | Sequence[Mapping[str, Any]] | None = None, size: tuple[int, int] | None = None,
    rate: float = RATE, finder: Any = None, detector: Any = None, settings: Settings | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Write `target`, the stretch of `video` from `start` to `end` in the `aspect` window, following people."""
    target = Path(target).expanduser()
    if target.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        raise ReframeError(f"{target.name}: the name says what kind of file is written: .mp4, .mov or .m4v")
    planned = plan(video, aspect=aspect, start=start, end=end, follow=follow, smooth=smooth, margin=margin,
                   zoom=zoom, words=words, rate=rate, finder=finder, detector=detector, settings=settings,
                   progress=progress)
    return draw(planned, target, size=size, progress=progress)


def plan(
    video: str | Path, *, aspect: str = "9:16", start: float = 0.0, end: float | None = None,
    follow: str = "speaker", smooth: float = SMOOTH_S, margin: float = MARGIN, zoom: float = 1.0,
    words: str | Path | Sequence[Mapping[str, Any]] | None = None, rate: float = RATE, finder: Any = None,
    detector: Any = None, settings: Settings | None = None, progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Where the window goes, frame by frame, without writing anything: what `reframe` then draws.

    `lefts` and `tops` hold the window's top-left corner for every frame of the stretch, at `fps`, in the
    picture's own pixels; `draw` writes them.
    """
    source = Path(video).expanduser()
    if not source.is_file():
        raise ReframeError(f"{source}: no such video")
    if aspect not in ASPECTS:
        raise ReframeError(f"the aspect is one of {', '.join(ASPECTS)}, not {aspect!r}")
    if follow not in FOLLOW:
        raise ReframeError(f"follow is one of {', '.join(FOLLOW)}, not {follow!r}")
    if zoom < 1.0 or smooth < 0 or not 0 <= margin < 0.5 or rate <= 0:
        raise ReframeError("zoom is 1 or more, smooth 0 or more, margin from 0 to 0.5, rate above 0")
    shown = ffmpeg.probe(source)
    if shown is None or shown.medium != "video" or not shown.width or not shown.height or not shown.duration_s:
        raise ReframeError(f"{source} holds no picture")
    width, height = int(shown.width), int(shown.height)
    fps = float(shown.fps) if shown.fps and 1 <= shown.fps <= 120 else 30.0
    first = max(0.0, start)
    last = float(shown.duration_s) if end is None else min(float(shown.duration_s), end)
    if last <= first:
        raise ReframeError(f"nothing to reframe: {first:.2f} to {last:.2f} s is empty")
    seconds = last - first
    window_w, window_h = _window(width, height, ASPECTS[aspect], zoom)
    said = _words(words, first, last)

    if progress:
        progress(f"finding the cuts in {seconds:.1f} s of {source.name}")
    cuts = _cuts(source, first, seconds, fps)
    looks: list[list[Seen]] = []
    if follow != "centre":
        if progress:
            progress(f"looking for people {rate:g} times a second")
        looks = _look(source, first, seconds, rate, width, height, finder, detector, settings)
        _tracks(looks)
        _mouths(looks)
    voices = _voices(looks, said, rate) if follow == "speaker" and said else {}
    wanted, subjects = _wanted(looks, follow, said, voices, rate, window_w / width, margin, cuts)
    path, moves = _path(wanted, subjects, cuts, rate, fps, seconds, width, window_w, smooth)
    ys = _ys(looks, subjects, rate, fps, seconds, height, window_h, zoom, cuts)
    tracks = {}
    for look in looks:
        for seen in look:
            if seen.track >= 0:
                tracks[seen.track] = tracks.get(seen.track, 0) + 1
    return {
        "source": source, "video": source.name, "aspect": aspect, "follow": follow,
        "start": round(first, 3), "end": round(last, 3), "first": first, "seconds": seconds, "fps": fps,
        "width": width, "height": height, "window": [window_w, window_h], "lefts": list(path), "tops": list(ys),
        "looks": len(looks), "rate": rate,
        "people": [{"track": t, "seen": round(n / max(1, len(looks)), 2)} for t, n in sorted(tracks.items())],
        "voices": {voice: tracks for voice, tracks in voices.items()},
        "cuts": [round(c, 3) for c in cuts], "moves": moves,
        "note": _note(follow, said, voices, looks),
    }


def draw(planned: Mapping[str, Any], target: str | Path, *, size: tuple[int, int] | None = None,
         progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Write `target` from a `plan`: the stretch, cropped frame by frame to the window, with its sound."""
    target = Path(target).expanduser()
    if target.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        raise ReframeError(f"{target.name}: the name says what kind of file is written: .mp4, .mov or .m4v")
    window_w, window_h = planned["window"]
    out_w, out_h = size or (window_w, window_h)
    if out_w % 2 or out_h % 2:
        raise ReframeError(f"the size is two even numbers of pixels, not {out_w}x{out_h}")
    if progress:
        progress(f"writing {target.name} at {out_w}x{out_h}")
    _write(planned["source"], target, planned["first"], planned["seconds"], planned["fps"], planned["lefts"],
           planned["tops"], window_w, window_h, out_w, out_h)
    written = ffmpeg.probe(target)
    if written is None or written.medium != "video":
        raise ReframeError(f"{target} was not written as a video")
    told = {k: v for k, v in planned.items() if k not in ("source", "first", "seconds", "fps", "width", "height",
                                                           "lefts", "tops")}
    return {**told, "output": str(target), "size": [written.width, written.height]}


def _window(width: int, height: int, ratio: tuple[int, int], zoom: float) -> tuple[int, int]:
    """The window's size in the picture's pixels: as tall as the picture allows, over `zoom`, both even."""
    aw, ah = ratio
    window_h = height / zoom
    window_w = window_h * aw / ah
    if window_w > width:
        window_w = width
        window_h = window_w * ah / aw
    return max(2, int(window_w) // 2 * 2), max(2, int(window_h) // 2 * 2)


def _words(words: Any, first: float, last: float) -> list[dict[str, Any]]:
    """Who spoke when, from a list, a JSON file or a placed `.conv`, kept to the stretch and made relative to it."""
    if words is None:
        return []
    if isinstance(words, (str, Path)):
        held = Path(words).expanduser()
        if not held.is_file():
            raise ReframeError(f"{held}: no such file of words")
        if held.suffix.lower() == ".conv":
            from ..audio.adr import placed_lines

            words = [{"start": line["start"], "end": line["end"], "speaker": line["who"]} for line in placed_lines(held)]
        else:
            try:
                words = json.loads(held.read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                raise ReframeError(f"{held} is not JSON: {error}") from None
            if isinstance(words, dict):
                words = words.get("words") or words.get("segments") or []
    kept = []
    for item in words:
        try:
            a, b, who = float(item["start"]), float(item["end"]), str(item["speaker"])
        except (KeyError, TypeError, ValueError):
            raise ReframeError("each of the words has a start, an end and a speaker") from None
        if b > first and a < last:
            kept.append({"start": max(a, first) - first, "end": min(b, last) - first, "speaker": who})
    return sorted(kept, key=lambda w: w["start"])


def _cuts(source: Path, first: float, seconds: float, fps: float) -> list[float]:
    from ..video import cuts as finder
    from ..video import pixels

    width = 256
    shown = ffmpeg.probe(source)
    height = max(2, round(width * shown.height / shown.width / 2) * 2)
    stream = (pixels.image(raw, width, height)
              for raw in ffmpeg.frames(source, fps=fps, size=(width, height), start_s=first, seconds=seconds))
    starts, _ = finder.cuts(stream, threshold=finder.DEFAULT_THRESHOLD, min_frames=max(1, round(0.5 * fps)))
    return [s / fps for s in starts]


def _look(source: Path, first: float, seconds: float, rate: float, width: int, height: int,
          finder: Any, detector: Any, settings: Settings | None) -> list[list[Seen]]:
    """The faces (or, when none, the people) in each look, as shares of the picture."""
    from PIL import Image

    from ..video import pixels

    look_w = min(width, LOOK_WIDTH)
    look_h = max(2, round(look_w * height / width / 2) * 2)
    if finder is None:
        from .. import faces

        finder = faces.finder(settings=settings)
    looks = []
    with tempfile.TemporaryDirectory(prefix="reframe-") as work:
        for index, raw in enumerate(ffmpeg.frames(source, fps=rate, size=(look_w, look_h), start_s=first,
                                                  seconds=seconds)):
            frame = pixels.image(raw, look_w, look_h)
            picture = Image.fromarray(frame)
            if hasattr(finder, "faces"):
                found = finder.faces(picture)
            else:
                held = Path(work) / f"{index}.png"
                picture.save(held)
                found = finder.find([held])[0]
            seen = [Seen(f.x, f.y, f.w, f.h, numbers=f.embedding, patch=_mouth(frame, f)) for f in found]
            if not seen:
                seen = _people(frame, picture, detector, settings, work, index)
            looks.append(seen)
    return looks


def _people(frame: Any, picture: Any, detector: Any, settings: Settings | None, work: str, index: int) -> list[Seen]:
    """The people the detection slot finds, standing in for faces when there are none; none if it cannot."""
    try:
        if detector is None:
            from .. import detection

            detector = detection.detector(settings=settings)
        held = Path(work) / f"p{index}.png"
        picture.save(held)
        found = detector.detect([held])[0]
    except Exception:  # no detector here, or it could not look: faces were the main thing
        return []
    # A person's head is about the top fifth of their box.
    return [Seen(d.cx - d.w / 2, d.cy - d.h / 2, d.w, d.h * 0.2) for d in found if d.label == "person"]


def _mouth(frame: Any, face: Any) -> Any:
    """A small grey picture of the mouth, to see it move between looks; None without the face's points."""
    import numpy as np

    points = face.landmarks
    if len(points) < 10:
        return None
    height, width = frame.shape[:2]
    lx, ly, rx, ry = points[6] * width, points[7] * height, points[8] * width, points[9] * height
    across = max(abs(rx - lx), face.w * width * 0.3)
    x0, x1 = int(min(lx, rx) - across * 0.25), int(max(lx, rx) + across * 0.25)
    y0, y1 = int((ly + ry) / 2 - across * 0.35), int((ly + ry) / 2 + across * 0.45)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    grey = frame[y0:y1, x0:x1].astype(np.float32).mean(axis=2)
    rows = np.linspace(0, grey.shape[0] - 1, 12).astype(int)
    cols = np.linspace(0, grey.shape[1] - 1, 24).astype(int)
    small = grey[np.ix_(rows, cols)]
    return (small - small.mean()) / (small.std() + 1.0)


def _tracks(looks: list[list[Seen]]) -> None:
    """Who is who: each face joined to the person it most looks like among those seen before, or a new one."""
    import numpy as np

    known: list[tuple[Any, float, float, int]] = []   # numbers, last cx, last cy, last look
    for index, look in enumerate(looks):
        taken: set[int] = set()
        for seen in sorted(look, key=lambda s: -s.w * s.h):
            best, score = -1, 0.0
            for number, (numbers, cx, cy, at) in enumerate(known):
                if number in taken:
                    continue
                near = 1.0 - min(1.0, math.hypot(seen.cx - cx, seen.y + seen.h / 2 - cy) / 0.3)
                alike = float(np.dot(seen.numbers, numbers)) if seen.numbers is not None and numbers is not None else None
                recent = index - at <= 2
                value = (alike if alike is not None else 0.0) + (0.5 * near if recent else 0.0)
                if (alike is not None and alike >= ALIKE or alike is None and recent and near > 0.4) and value > score:
                    best, score = number, value
            if best < 0:
                known.append((seen.numbers, seen.cx, seen.y + seen.h / 2, index))
                best = len(known) - 1
            else:
                numbers = known[best][0]
                if numbers is not None and seen.numbers is not None:
                    numbers = numbers * 0.8 + seen.numbers * 0.2
                    numbers = numbers / (np.linalg.norm(numbers) or 1.0)
                known[best] = (numbers, seen.cx, seen.y + seen.h / 2, index)
            seen.track = best
            taken.add(best)


def _mouths(looks: list[list[Seen]]) -> None:
    """How much each face's mouth changed since that person's last look."""
    import numpy as np

    last: dict[int, Any] = {}
    for look in looks:
        for seen in look:
            before = last.get(seen.track)
            if seen.patch is not None and before is not None:
                seen.mouth = float(np.abs(seen.patch - before).mean())
            if seen.patch is not None:
                last[seen.track] = seen.patch


def _speaking(said: Sequence[Mapping[str, Any]], at: float) -> str | None:
    for word in said:
        if word["start"] <= at < word["end"]:
            return word["speaker"]
    return None


def _voices(looks: list[list[Seen]], said: Sequence[Mapping[str, Any]], rate: float) -> dict[str, list[int]]:
    """Each voice, with the faces whose mouths move most while it speaks, more than while others do.

    A face goes to the one voice it moves most for. One person can be more than one face (seen from the front
    and in profile, the numbers differ), so a voice may have several.
    """
    totals: dict[tuple[str, int], list[float]] = {}
    others: dict[tuple[str, int], list[float]] = {}
    voices = sorted({w["speaker"] for w in said})
    for index, look in enumerate(looks):
        who = _speaking(said, index / rate)
        for seen in look:
            if seen.track < 0 or seen.patch is None:
                continue
            for voice in voices:
                (totals if voice == who else others).setdefault((voice, seen.track), []).append(seen.mouth)
    scored = []
    for (voice, track), values in totals.items():
        if len(values) < 3:
            continue
        rest = others.get((voice, track), [])
        lift = sum(values) / len(values) - (sum(rest) / len(rest) if rest else 0.0)
        scored.append((lift, voice, track))
    # First each voice its one best face, one to one; then each face left over to the voice it moves most for.
    matched: dict[str, list[int]] = {}
    used: set[int] = set()
    for lift, voice, track in sorted(scored, reverse=True):
        if lift > 0 and voice not in matched and track not in used:
            matched[voice] = [track]
            used.add(track)
    best: dict[int, tuple[float, str]] = {}
    for lift, voice, track in scored:
        if track not in used and lift > 0 and lift > best.get(track, (0.0, ""))[0]:
            best[track] = (lift, voice)
    for track, (_, voice) in sorted(best.items()):
        matched.setdefault(voice, []).append(track)
    return matched


def _wanted(looks: list[list[Seen]], follow: str, said: Sequence[Mapping[str, Any]], voices: Mapping[str, list[int]],
            rate: float, window: float, margin: float, cuts: Sequence[float]) -> tuple[list[float | None], list[int]]:
    """Where the middle of the window wants to be at each look (a share across), and who it is following."""
    wanted: list[float | None] = []
    subjects: list[int] = []
    current, leader, since = -1, -1, 0.0
    lively: dict[int, float] = {}
    for index, look in enumerate(looks):
        at = index / rate
        if any(abs(at - c) < 0.5 / rate for c in cuts):
            current, leader = -1, -1      # a new shot: whoever is there now
        if not look:
            wanted.append(None)
            subjects.append(-1)
            continue
        for seen in look:
            lively[seen.track] = lively.get(seen.track, 0.0) * 0.7 + seen.mouth * 0.3
        by_track = {s.track: s for s in look}
        sure = False   # the transcript says who it is: no waiting to be sure
        if follow == "speaker":
            voice = _speaking(said, at) if said else None
            heard = [t for t in voices.get(voice, []) if t in by_track] if voice is not None else []
            if heard:
                choice = max(heard, key=lambda t: by_track[t].w * by_track[t].h)
                sure = True
            elif said and voice is None and current in by_track:
                choice = current          # nobody is talking: stay
            else:
                choice = max(look, key=lambda s: (lively.get(s.track, 0.0), s.w * s.h)).track
        else:
            choice = max(look, key=lambda s: s.w * s.h).track
        # A new subject has to lead a moment before the window goes to them, unless nobody is followed yet.
        if current not in by_track or (sure and choice != current):
            current, leader, since = choice, choice, at
        elif choice != current:
            if choice != leader:
                leader, since = choice, at
            elif at - since >= HOLD_S:
                current = choice
        else:
            leader = current
        subject = by_track[current]
        # Everyone fits together: keep them together.
        group_left = min(s.x for s in look)
        group_right = max(s.x + s.w for s in look)
        if group_right - group_left <= window * (1 - 2 * margin):
            wanted.append((group_left + group_right) / 2)
        else:
            wanted.append(subject.cx)
        subjects.append(current)
    return wanted, subjects


def _path(wanted: Sequence[float | None], subjects: Sequence[int], cuts: Sequence[float], rate: float, fps: float,
          seconds: float, width: int, window_w: int, smooth: float) -> tuple[list[int], list[dict[str, Any]]]:
    """The window's left edge at every frame, in the picture's pixels, moved as an operator would."""
    frames = max(1, int(round(seconds * fps)))
    middle = (width - window_w) / 2
    if not wanted or all(w is None for w in wanted):
        return [int(round(middle))] * frames, []
    # Where it wants to be, held between looks and before the first one seen.
    filled = list(wanted)
    known = next(w for w in filled if w is not None)
    for i, w in enumerate(filled):
        known = w if w is not None else known
        filled[i] = known
    lefts, moves = [], []
    position = None
    cut_frames = {int(round(c * fps)) for c in cuts}
    step = 1.0 / fps
    ease = 1.0 - math.exp(-step / smooth) if smooth > 0 else 1.0
    most = MOST_SPEED * window_w * step
    last_subject = None
    shot_from = 0.0
    for frame in range(frames):
        if frame in cut_frames:
            shot_from = frame * step
        # A look from this shot: never one taken before the cut it follows.
        look = min(len(filled) - 1, max(int((frame * step) * rate), math.ceil(shot_from * rate - 1e-9)))
        goal = filled[look] * width - window_w / 2
        subject = subjects[look] if look < len(subjects) else -1
        jump = position is None or frame in cut_frames
        if not jump and subject != last_subject and subject >= 0 and last_subject is not None and last_subject >= 0 \
                and abs(goal - position) > CUT_TO * window_w:
            jump = True
            moves.append({"at": round(frame * step, 3), "how": "cut", "why": "a new subject, far off"})
        elif jump and position is not None:
            moves.append({"at": round(frame * step, 3), "how": "cut", "why": "the shot changed"})
        if jump:
            position = goal
        elif abs(goal - position) > DEAD_ZONE * window_w:
            change = (goal - position) * ease
            position += max(-most, min(most, change))
        last_subject = subject
        position = min(max(position, 0.0), width - window_w)
        lefts.append(int(round(position)))
    return lefts, moves


def _ys(looks: list[list[Seen]], subjects: Sequence[int], rate: float, fps: float, seconds: float, height: int,
        window_h: int, zoom: float, cuts: Sequence[float] = ()) -> list[int]:
    """The window's top at every frame: the middle when not zooming, else a third of the way down to the face,
    eased within a shot and set at once across a cut."""
    frames = max(1, int(round(seconds * fps)))
    middle = (height - window_h) // 2
    if zoom <= 1.0 or window_h >= height or not looks:
        return [max(0, middle)] * frames
    cut_frames = {int(round(c * fps)) for c in cuts}
    tops, top, shot_from, placed = [], float(middle), 0.0, False
    for frame in range(frames):
        fresh = frame == 0 or frame in cut_frames
        if frame in cut_frames:
            shot_from, placed = frame / fps, False
        look = min(len(looks) - 1, max(int(frame / fps * rate), math.ceil(shot_from * rate - 1e-9)))
        match = [s for s in looks[look] if s.track == subjects[look]]
        if match:
            eyes = (match[0].y + match[0].h * 0.4) * height
            goal = eyes - window_h / 3
            top = goal if not placed else top + (goal - top) * 0.1
        # Where a shot starts is where it is placed: a face found later in it is eased to, not jumped to.
        if fresh or match:
            placed = True
        top = min(max(top, 0.0), height - window_h)
        tops.append(int(round(top)))
    return tops


def _write(source: Path, target: Path, first: float, seconds: float, fps: float, lefts: Sequence[int],
           tops: Sequence[int], window_w: int, window_h: int, out_w: int, out_h: int) -> None:
    """The stretch, cropped frame by frame to the window, scaled to the size asked, with its sound."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="reframe-") as work:
        moves = Path(work) / "moves.txt"
        lines, before = [], (None, None)
        for frame, (x, y) in enumerate(zip(lefts, tops)):
            if (x, y) != before:
                lines.append(f"{frame / fps:.4f} crop@window x {x}, crop@window y {y};")
                before = (x, y)
        moves.write_text("\n".join(lines) + "\n", encoding="utf-8")
        scale = f",scale={out_w}:{out_h}:flags=lanczos" if (out_w, out_h) != (window_w, window_h) else ""
        chain = (f"[0:v]sendcmd=f='{_escaped(moves)}',crop@window=w={window_w}:h={window_h}:x={lefts[0]}:y={tops[0]}"
                 f"{scale},setsar=1[v]")
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{first:.3f}", "-i", source,
                   "-t", f"{seconds:.3f}", "-filter_complex", chain, "-map", "[v]", "-map", "0:a?",
                   "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", target)


def _escaped(path: Path) -> str:
    """A path as a filter argument takes it: its colons, backslashes and quotes escaped."""
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _note(follow: str, said: Sequence[Any], voices: Mapping[str, list[int]], looks: Sequence[Sequence[Seen]]) -> str:
    if follow == "centre":
        return "the middle of the picture, still"
    if not any(looks):
        return "nobody was found, so the window stayed in the middle"
    if follow == "speaker" and said and voices:
        return (f"each voice was matched to the face whose mouth moved most while it spoke "
                f"({len(voices)} of {len({w['speaker'] for w in said})} voices); a face not matched is followed "
                "when its mouth moves most")
    if follow == "speaker" and said:
        return ("no voice could be matched to a face, so the face whose mouth moved most was followed, held a "
                "moment before turning")
    if follow == "speaker":
        return "no words were given, so the face whose mouth moved most was followed, held a moment before turning"
    return "everyone when they fit together, else the largest face"
