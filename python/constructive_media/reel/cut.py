"""A reel cut to music from a scout's moments, written as a script and made into a film.

`plan` lays the moments on the music's beats:

- **Where in the music.** On the first beat of a bar, at the earliest stretch near the loudest the music gets
  for the reel's length (`beats.start_for`), past a quiet opening; `music_from` says otherwise.
- **How long each shot holds.** A whole number of beats, half a second to two: two-beat holds as a rule,
  one-beat holds where the music is loud, the longest for a smooth move, and the last held to the end of a
  bar near the length asked for, so the reel ends on a beat as the music fades.
- **Which, in what order.** Only moments graded at least ENOUGH of the best (a reel short of them holds each
  longer). The best moment first and the second best last. Between them the rest in rank
  order, except that no shot follows one from the same clip, or one it looks like (`scouting.alike`), while
  another will do.
- **Where in each moment.** The stretch the hold needs, around the moment's sharpest frame, inside its shot.
  Footage made at 48 frames a second or more plays a smooth move or a lively moment at half speed.
- **The framing.** The frame is set the way `media shorts` frames a shot (`shorts.shots`): on a face big
  enough, or zoomed in to a smaller one (at most CLOSEST); with no face, on the part of the picture with the
  most in it (edges and colour), across.

The plan is written as a script (`script`), which `render` makes into the film: each shot cut, framed and
scaled in a pass of ffmpeg, the shots joined, and the music laid under them with its fades, as loud as a
phone expects. No sound of the footage is kept.
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg
from . import beats as heard
from .script import Reel, Shot, clock

#: The shortest and longest a shot holds, in seconds.
SHORTEST, LONGEST = 0.5, 2.1
#: How close the frame goes in on a small face, at most: a reel wants the room as well as the person.
CLOSEST = 1.6
#: Footage made at this rate or more can play at half speed and stay smooth.
SLOW_FROM = 48.0
#: A moment graded under this share of the best is not used, unless that leaves fewer than FEWEST.
ENOUGH, FEWEST = 0.7, 6
#: Two pictures whose shapes differ by less than this share are the same shape: nothing is cropped.
SAME_SHAPE = 0.04


class ReelError(RuntimeError):
    """A reel that cannot be planned or made."""


def holds(period: float) -> dict[str, int]:
    """How many beats a quick, an ordinary and a long hold are, at a beat `period` seconds long: whole
    numbers of beats from SHORTEST to LONGEST seconds, nearest half a second, one second and two."""
    allowed = [n for n in (1, 2, 4, 8) if SHORTEST - 0.02 <= n * period <= LONGEST]
    if not allowed:
        allowed = [max(1, round(1.0 / period))]

    def nearest(seconds: float) -> int:
        return min(allowed, key=lambda n: abs(n * period - seconds))

    return {"quick": nearest(0.5), "plain": nearest(1.0), "long": nearest(2.0)}


def order(moments: Sequence[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    """`count` moments in the order to play them: the best first, the best wide shot (`wide`: a scene with no
    face close) second to set the place, the second best last, and between them the rest by rank, none after
    one from the same clip or one it looks like while another will do."""
    from .scouting import alike

    pool = list(moments)
    if len(pool) <= 2 or count <= 2:
        return pool[:count]
    first, last = pool[0], pool[1]
    rest = pool[2:]
    middle: list[dict[str, Any]] = []
    uses = {first["file"]: 1, last["file"]: 1}
    wide = next((m for m in rest[: max(2 * count, 8)] if "wide" in m.get("shows", ()) and m["file"] != first["file"]),
                None)
    if wide is not None and count > 3 and "wide" not in first.get("shows", ()):
        middle.append(wide)
        rest.remove(wide)
        uses[wide["file"]] = uses.get(wide["file"], 0) + 1
    before = middle[-1] if middle else first
    while len(middle) < count - 2 and rest:
        def clash(m: dict[str, Any], after: dict[str, Any]) -> int:
            return (m["file"] == after["file"]) + (alike(m.get("signature"), after.get("signature")) >= ALIKE)

        # Of the better ones left, the best that does not clash with the shot before (nor, at the end of the
        # middle, the last), from a clip used least so far.
        closing = len(middle) == count - 3
        better = rest[: max(2 * count, 8)]
        best = min(better, key=lambda m: (clash(m, before) + (clash(m, last) if closing else 0),
                                          uses.get(m["file"], 0), rest.index(m)))
        middle.append(best)
        rest.remove(best)
        uses[best["file"]] = uses.get(best["file"], 0) + 1
        before = best
    return [first, *middle, last]


#: Moments as alike as this look like the same shot (`scouting.ALIKE`).
ALIKE = 0.72


def plan(found: dict[str, Any], music: str | Path, *, length: float = 30.0, aspect: str = "9:16",
         music_from: float | None = None, finder: Any = None, fps: float = 30.0,
         beats: heard.Beats | None = None, progress: Callable[[str], None] | None = None) -> Reel:
    """A reel of a scout's moments (`found`, as `scout.json` holds them) cut to `music`, about `length`
    seconds long, ending on a beat."""
    from .script import SIZES

    say = progress or (lambda line: None)
    moments = [m for m in found["moments"] if not m.get("why_not")]
    if not moments:
        raise ReelError("the scout found no moment worth using")
    # Only the good ones: a reel short of moments holds each longer rather than reach for weak ones.
    best = max(m["score"] for m in moments)
    good = [m for m in moments if m["score"] >= ENOUGH * best]
    moments = good if len(good) >= FEWEST else moments[:FEWEST]
    beats = beats or heard.find(music)
    if len(beats.times) < 4:
        raise ReelError(f"{Path(music).name} has too few beats to cut on")
    start = heard.start_for(beats, length) if music_from is None else music_from
    times = [t - start for t in beats.times if t >= start - 0.02]
    loud = [v for t, v in zip(beats.times, beats.loud) if t >= start - 0.02]
    downbeats = {round(t - start, 3) for t in beats.downbeats if t >= start - 0.02}
    if len(times) < 4:
        raise ReelError(f"the music has too few beats after {start:.1f} s")
    times[0] = 0.0
    beat = holds(beats.period)
    # How many shots: about one for each ordinary hold, the scout's best to the end of what it found.
    wanted = max(3, min(len(moments), math.ceil(length / (beat["plain"] * beats.period)) + 2))
    lined = order(moments, wanted)
    # Too few moments to fill the length at ordinary holds: each holds longer.
    sparse = len(lined) * beat["plain"] * beats.period < length
    size = SIZES[aspect]
    reel = Reel(size=size, fps=fps, music=str(Path(music).expanduser().resolve()), music_from=round(start, 3))
    placed_moments: list[dict[str, Any]] = []
    at = 0          # the beat the next shot starts on
    used = 0
    for k, m in enumerate(lined):
        last = k == len(lined) - 1
        if not last and times[min(at, len(times) - 1)] >= length - LONGEST:
            # Time for the ending: the last moment closes the reel.
            m, last = lined[-1], True
        n = _beats_for(m, beat, loud[min(at, len(loud) - 1)], k, sparse)
        if last:
            n = _ending(times, downbeats, at, length, beats.period)
        n = max(1, min(n, len(times) - 1 - at))
        if n <= 0 or at >= len(times) - 1:
            break
        seconds = times[at + n] - times[at]
        shot = _place(m, seconds, reel, finder)
        shot.note = (f"{clock(times[at])} for {seconds:.2f} s ({n} beat{'s' if n != 1 else ''}): score {m['score']:.2f}"
                     f"{'; ' + ', '.join(m['shows']) if m.get('shows') else ''}{shot.note}")
        reel.shots.append(shot)
        placed_moments.append(m)
        say(f"  {len(reel.shots)}. {Path(m['file']).name} {clock(shot.start)} for {seconds:.2f} s")
        at += n
        used += 1
        if last:
            break
    reel.advice = advice(placed_moments, aspect)
    _shorten(reel)
    reel.header = [f"# A reel of {used} shots, {reel.seconds:.1f} s, cut on the beats of {Path(music).name} "
                   f"({beats.tempo:g} beats a minute).", *([f"# {reel.advice}"] if reel.advice else []),
                   "# Change a line, then make it again: media reel render THIS.reel",
                   "# A shot: FILE IN-OUT follow:centre zoom:Z x:-1..1 y:-1..1 (or follow:fit) speed:S"]
    return reel


#: When this share of a tall reel's shots are wide scenes from wide footage, a less narrow shape is suggested.
WIDE_SHARE = 0.5


def advice(used: Sequence[dict[str, Any]], aspect: str) -> str:
    """A word on the reel's shape: when most of a 9:16 reel's shots are wide footage of a scene with no face
    close (people small in it), a 9:16 window keeps a third of each and loses the place, and 4:5 keeps more.
    The shape is never changed unasked."""
    from .scouting import BIG_FACE

    if aspect != "9:16" or not used:
        return ""
    wide = [m for m in used if m["size"][0] > m["size"][1] and m.get("face", 0.0) < BIG_FACE]
    if len(wide) < WIDE_SHARE * len(used):
        return ""
    return (f"{len(wide)} of {len(used)} shots are wide scenes with people small in them: a 9:16 frame keeps a "
            f"third of each. --aspect 4:5 keeps more of the place.")


def _shorten(reel: Reel) -> None:
    """Shots named from the folder they share (`[footage]`), so the script reads as clip names."""
    files = [Path(shot.file) for shot in reel.shots]
    if not files or not all(f.is_absolute() for f in files):
        return
    common = Path(os.path.commonpath([str(f.parent) for f in files]))
    reel.footage = str(common)
    for shot in reel.shots:
        shot.file = str(Path(shot.file).relative_to(common))


def _beats_for(m: dict[str, Any], beat: dict[str, int], loud: float, k: int, sparse: bool = False) -> int:
    """How many beats a moment holds: long for the opening, a smooth move, or when there are too few moments
    to fill the reel otherwise; quick now and then where the music is loud; else ordinary."""
    if k == 0 or sparse or "smooth move" in m.get("shows", ()):
        return beat["long"]
    if loud >= 0.85 and k % 3 == 2:
        return beat["quick"]
    return beat["plain"]


def _ending(times: Sequence[float], downbeats: set[float], at: int, length: float, period: float) -> int:
    """How many beats the last shot holds: to the first beat of a bar nearest `length`, at least a second
    and a half (the music fades under it), at most a bar and a half."""
    best, best_off = None, None
    for n in range(1, len(times) - at):
        end = times[at + n]
        held = end - times[at]
        if held > max(LONGEST, 1.5) * 2:
            break
        if held < 1.5:
            continue
        off = abs(end - length) - (0.3 if round(end, 3) in downbeats else 0.0)
        if best_off is None or off < best_off:
            best, best_off = n, off
    return best or max(1, round(1.5 / period))


def _place(m: dict[str, Any], seconds: float, reel: Reel, finder: Any) -> Shot:
    """The stretch of a moment to play for `seconds`, around its sharpest frame and inside its shot, and how
    it is framed."""
    fps = float(m.get("fps") or 0)
    slow = fps >= SLOW_FROM and any(s in m.get("shows", ()) for s in ("smooth move", "lively"))
    speed = 0.5 if slow else 1.0
    span = seconds * speed
    low, high = m.get("shot_start", m["start"]), m.get("shot_end", m["end"])
    if high - low < span:
        # A shot shorter than its hold is slowed to fill it, so the cut after it stays on the beat.
        speed = max(0.1, (high - low) / seconds)
        span = min(seconds * speed, high - low)
    centre = m.get("best", (m["start"] + m["end"]) / 2)
    start = max(low, min(centre - span / 2, high - span))
    shot = Shot(file=m["file"], start=round(start, 3), end=round(start + span, 3), speed=round(speed, 3))
    framed = frame(m, shot, reel.size, finder)
    shot.follow, shot.zoom, shot.x, shot.y = framed["follow"], framed["zoom"], framed["x"], framed["y"]
    shot.x_to, shot.y_to = framed.get("x_to"), framed.get("y_to")
    shot.note = f"; {framed['why']}" if framed.get("why") else ""
    return shot


def window(picture: tuple[int, int], size: tuple[int, int]) -> tuple[float, float]:
    """The largest window of the reel's shape in a picture, at zoom 1."""
    width, height = picture
    tall = height
    wide = min(width, tall * size[0] / size[1])
    if wide >= width:
        wide, tall = width, min(height, width * size[1] / size[0])
    return float(wide), float(tall)


def frame(m: dict[str, Any], shot: Shot, size: tuple[int, int], finder: Any) -> dict[str, Any]:
    """How a shot is framed for the reel's shape: on the face it can make out (`faces_in`, `follow`), and
    otherwise across on what there is most to look at (`across`). A picture already of the reel's shape is
    shown whole."""
    picture = (int(m["size"][0]), int(m["size"][1]))
    held = window(picture, size)
    if abs(picture[0] / picture[1] - size[0] / size[1]) <= SAME_SHAPE * size[0] / size[1]:
        return {"follow": "centre", "zoom": 1.0, "x": 0.0, "y": 0.0, "why": ""}
    if finder is not None:
        try:
            seen = faces_in(m["file"], shot.start, shot.end - shot.start, picture, finder)
        except (ffmpeg.FfmpegError, OSError):
            seen = []
        followed = follow(seen, shot.end - shot.start)
        if followed is not None:
            return placed(followed, picture, held)
    return {"follow": "centre", "zoom": 1.0, "x": across(m, picture, held), "y": 0.0, "why": "framed on what is in it"}


#: Frames looked at a second for faces, when framing a shot.
LOOKS = 4.0


def faces_in(file: str | Path, start: float, seconds: float, picture: tuple[int, int],
             finder: Any) -> list[tuple[float, list[tuple[float, float, float]]]]:
    """The faces in a stretch, LOOKS times a second: for each look, its time from `start` and each face's
    middle and height, as shares of the picture, and its numbers (the finder's embedding) when it gives them."""
    from PIL import Image

    from ..video import pixels
    from .scouting import FACE_SIDE, SMALLEST_FACE, SURE_FACE, faces_of

    scale = FACE_SIDE / max(picture)
    size = (max(2, round(picture[0] * scale / 2) * 2), max(2, round(picture[1] * scale / 2) * 2))
    out = []
    for k, raw in enumerate(ffmpeg.frames(file, fps=LOOKS, size=size, start_s=start, seconds=seconds,
                                          hardware=True)):
        found = faces_of(finder, Image.fromarray(pixels.image(raw, *size)))
        out.append((k / LOOKS, [(float(f.x + f.w / 2), float(f.y + f.h / 2), float(f.h), getattr(f, "embedding", None))
                                for f in found if f.score >= SURE_FACE and f.h >= SMALLEST_FACE]))
    return out


#: A shot is framed on a face seen in at least this share of its looks.
PRESENT = 0.4
#: A face this far (across and down, shares of the picture) from where the followed one was a quarter of a
#: second before is someone else.
JUMP = 0.15


def follow(looks: Sequence[tuple[float, Sequence[tuple[Any, ...]]]],
           seconds: float) -> dict[str, float] | None:
    """The face a shot follows, from its looks: where its middle is across at the shot's start and end (the
    straight line nearest where it was seen, so the frame moves with a camera that moves), how high its
    middle is, and how tall it is, all shares of the picture. The face followed is the biggest at first, and
    from look to look the one nearest where it was. A face is `(x, y, height)`, or with its numbers after them;
    two faces whose numbers both are known and differ (`same`) are two people however near. None when no face
    is seen in PRESENT of the looks."""
    seen = [(t, faces) for t, faces in looks if faces]
    if not looks or len(seen) < PRESENT * len(looks):
        return None
    # Each look's biggest face is tried as the one to follow: followed back and forth from there, from look to
    # look the face nearest where it was, a look where none is near (it is hidden, or that was someone else)
    # skipped. The one followed through the most looks is kept, the bigger when two tie.
    def followed(k: int) -> list[tuple[float, float, float, float]]:
        start = max(seen[k][1], key=lambda f: f[2])
        path = [(seen[k][0], *start)]
        for run in (seen[k + 1:], seen[:k][::-1]):
            where = start
            for t, faces in run:
                near = min(faces, key=lambda f: abs(f[0] - where[0]) + abs(f[1] - where[1]))
                if abs(near[0] - where[0]) + abs(near[1] - where[1]) <= JUMP and same(near, start):
                    where = near
                    path.append((t, *where))
        return path

    path = max((followed(k) for k in range(len(seen))),
               key=lambda p: (len(p), sorted(f[3] for f in p)[len(p) // 2]))
    if len(path) < PRESENT * len(looks):
        return None
    path.sort()
    times = [p[0] for p in path]
    x, x_to = _line(times, [p[1] for p in path], seconds)
    y, y_to = _line(times, [p[2] for p in path], seconds)
    heights = sorted(p[3] for p in path)
    return {"x": x, "x_to": x_to, "y": y, "y_to": y_to, "h": heights[len(heights) // 2]}


#: Two faces' numbers (unit vectors) closer than this are not one person's.
SAME_FACE = 0.25


def same(a: Sequence[Any], b: Sequence[Any]) -> bool:
    """Whether two faces can be one person's: yes unless both carry numbers and those differ."""
    va, vb = (a[3] if len(a) > 3 else None), (b[3] if len(b) > 3 else None)
    if va is None or vb is None:
        return True
    return sum(float(x) * float(y) for x, y in zip(va, vb)) >= SAME_FACE


def _line(times: Sequence[float], values: Sequence[float], seconds: float) -> tuple[float, float]:
    """Where the straight line nearest some values over time is at 0 and at `seconds`; their middle, held,
    when it hardly moves."""
    mean_t, mean_v = sum(times) / len(times), sum(values) / len(values)
    spread = sum((t - mean_t) ** 2 for t in times)
    slope = sum((t - mean_t) * (v - mean_v) for t, v in zip(times, values)) / spread if spread > 0 else 0.0
    begin, end = mean_v - slope * mean_t, mean_v + slope * (seconds - mean_t)
    if abs(end - begin) < 0.03:
        begin = end = sorted(values)[len(values) // 2]
    return begin, end


def placed(face: dict[str, float], picture: tuple[int, int], held: tuple[float, float]) -> dict[str, Any]:
    """A followed face as a framing: the frame zoomed in until a small face is AIM of its height (as `media
    shorts` does, but no closer than CLOSEST), its middle across on the face's, and the face a third of the
    way down."""
    from ..shorts import shots

    width, height = picture
    tall = face["h"] * height / held[1]
    zoom = 1.0
    if tall < shots.SMALL:
        zoom = min(CLOSEST, shots.AIM / max(tall, 1e-6), shots.most_zoom(held))
    wide, high = held[0] / zoom, held[1] / zoom

    def room(at: float, side: float, seen: float) -> float:
        spare = (side - seen) / 2
        return 0.0 if spare < 1 else round(min(max((at * side - side / 2) / spare, -1.0), 1.0), 2)

    told = {"follow": "centre", "zoom": round(zoom, 2), "x": room(face["x"], width, wide),
            "y": room(face["y"] + shots.RAISE * high / height, height, high),
            "why": "framed on a face" if zoom == 1 else f"zoomed {zoom:.1f}x to a face"}
    x_to = room(face.get("x_to", face["x"]), width, wide)
    y_to = room(face.get("y_to", face["y"]) + shots.RAISE * high / height, height, high)
    if abs(x_to - told["x"]) >= 0.05 or abs(y_to - told["y"]) >= 0.05:
        told.update({"x_to": x_to, "y_to": y_to})
        told["why"] += ", moving with it"
    return told


def across(m: dict[str, Any], picture: tuple[int, int], held: tuple[float, float]) -> float:
    """Where across the picture (-1 to 1) a window `held` wide takes in the most: of edges and colour, and of
    faces when the scout saw any, leaning a little to the middle."""
    columns = m.get("columns") or []
    width = picture[0]
    share = held[0] / width
    if not columns or share >= 0.999:
        return 0.0
    count = len(columns)
    best, best_x = -1.0, 0.5
    for k in range(41):
        middle = share / 2 + (1 - share) * k / 40
        left, right = (middle - share / 2) * count, (middle + share / 2) * count
        inside = sum(c * max(0.0, min(right, j + 1) - max(left, j)) for j, c in enumerate(columns))
        worth = inside * (1.0 - 0.25 * abs(middle - 0.5))
        if m.get("face_x") is not None and abs(m["face_x"] - middle) < share / 2:
            worth *= 1.5
        if worth > best:
            best, best_x = worth, middle
    spare = (1 - share) / 2
    return round(max(-1.0, min(1.0, (best_x - 0.5) / spare)), 2) if spare > 0 else 0.0


def render(reel: Reel, target: str | Path, *, beside: str | Path | None = None, preview: bool = False,
           progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Make a reel's film at `target`: each shot cut and framed, the shots joined, the music under them."""
    say = progress or (lambda line: None)
    target = Path(target).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    music = None
    if reel.music:
        music = Path(reel.music).expanduser()
        if not music.is_absolute():
            music = Path(beside or ".") / music     # the music is named from the script's folder
    if music is not None and not music.exists():
        raise ReelError(f"the music {music} is not there")
    sources = {reel.where(shot.file, beside).resolve() for shot in reel.shots} | ({music.resolve()} if music else set())
    for written in (target, target.with_name(target.stem + ".small.mp4")):
        if written.resolve() in sources:
            raise ReelError(f"{written} is one of the reel's own clips or its music: write the reel somewhere else")
    work = Path(tempfile.mkdtemp(prefix="reel-"))
    try:
        parts = []
        # Each shot ends on the frame nearest where its beat falls, so the cuts stay on the beat.
        ends = []
        total = 0.0
        for shot in reel.shots:
            total += shot.seconds
            ends.append(round(total * reel.fps))
        starts = [0, *ends[:-1]]
        for number, (shot, first, last) in enumerate(zip(reel.shots, starts, ends), start=1):
            frames = last - first
            if frames <= 0:
                continue
            source = reel.where(shot.file, beside)
            if not source.exists():
                raise ReelError(f"shot {number}: {source} is not there")
            part = work / f"{number:03d}.mp4"
            say(f"  shot {number}/{len(reel.shots)}: {source.name} {clock(shot.start)}")
            _shot(source, shot, reel, frames, part)
            parts.append(part)
        if not parts:
            raise ReelError("the reel has no shot long enough to show")
        listed = work / "parts.txt"
        listed.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
        seconds = ends[-1] / reel.fps
        args: list[str | Path] = ["-f", "concat", "-safe", "0", "-i", listed]
        if music is not None:
            fade_out = min(reel.fade_out, seconds / 2)
            args += ["-ss", f"{reel.music_from:.3f}", "-i", music, "-filter_complex",
                     f"[1:a]loudnorm=I={reel.loud:g}:TP=-1.0:LRA=11,aresample=48000,"
                     f"afade=t=in:st=0:d={reel.fade_in:.3f},"
                     f"afade=t=out:st={max(0.0, seconds - fade_out):.3f}:d={fade_out:.3f}[a]",
                     "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        else:
            args += ["-map", "0:v"]
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args, *WHOLE, "-r", f"{reel.fps:g}",
                   "-t", f"{seconds:.3f}", "-movflags", "+faststart", target)
        made = {"output": str(target), "seconds": round(seconds, 3), "shots": len(parts),
                "size": list(reel.size)}
        if preview:
            small = target.with_name(target.stem + ".small.mp4")
            ffmpeg.encode("-i", target, "-vf", "scale=540:-2", "-c:v", "{vcodec}", "-b:v", "2M", "-c:a", "copy",
                          "-movflags", "+faststart", small)
            made["preview"] = str(small)
        return made
    finally:
        shutil.rmtree(work, ignore_errors=True)


#: How a shot is encoded before the shots are joined (near lossless), and the reel once they are. Every shot
#: is written as ordinary video (BT.709), whatever its clip was: shots from a phone's HDR clips and a camera's
#: joined as they come do not play as one film.
PART = ("-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709")
WHOLE = ("-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709")


def _shot(source: Path, shot: Shot, reel: Reel, frames: int, target: Path) -> None:
    """One shot, cut, framed, scaled and timed to `frames` frames of the reel."""
    from .scouting import shown_size

    probe = ffmpeg.probe(source)
    if probe is None or not probe.width:
        raise ReelError(f"{source.name} is not a video that can be read")
    picture = shown_size(source, probe)
    width, height = reel.size
    speed = f"setpts=(PTS-STARTPTS)/{shot.speed:g}," if shot.speed != 1 else "setpts=PTS-STARTPTS,"
    # A shot that runs out before its beat (its clip ends) holds its last frame, so the next cut stays on the beat.
    timed = f"{speed}fps={reel.fps:g},tpad=stop_mode=clone:stop=-1"
    if shot.follow == "fit":
        graph = (f"[0:v]{timed},split=2[a][b];"
                 f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
                 f"boxblur=24:2[blur];[b]scale={width}:{height}:force_original_aspect_ratio=decrease[whole];"
                 f"[blur][whole]overlay=(W-w)/2:(H-h)/2,{SDR}[out]")
    else:
        wide, tall = window(picture, reel.size)
        wide, tall = wide / shot.zoom, tall / shot.zoom
        left = (picture[0] - wide) / 2 * (1 + shot.x)
        top = (picture[1] - tall) / 2 * (1 + shot.y)
        # The frame slides from x, y to x_to, y_to over the shot, at an even pace.
        across = _slide(left, (picture[0] - wide) / 2 * (1 + shot.x_to) if shot.x_to is not None else left, shot.seconds)
        down = _slide(top, (picture[1] - tall) / 2 * (1 + shot.y_to) if shot.y_to is not None else top, shot.seconds)
        crop = f"crop={_even(wide)}:{_even(tall)}:{across}:{down}"
        graph = f"[0:v]{timed},{crop},scale={width}:{height}:flags=lanczos,{SDR}[out]"
    span = (frames / reel.fps) * shot.speed
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{shot.start:.3f}",
               "-t", f"{span + 1.0:.3f}", "-i", source, "-filter_complex", graph, "-map", "[out]", "-an",
               "-frames:v", str(frames), *PART, "-r", f"{reel.fps:g}", target)


def _slide(first: float, last: float, seconds: float) -> str:
    """A crop's edge as ffmpeg reads it: still at `first`, or sliding to `last` over `seconds`."""
    if abs(last - first) < 1:
        return str(int(first))
    return f"'{first:.1f}+({last - first:.1f})*min(t/{max(seconds, 0.01):.3f}\\,1)'"


#: The end of every shot's filters: square pixels, and BT.709's matrix whatever the clip's.
SDR = "scale=out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p"


def _even(value: float) -> int:
    return max(2, int(value) // 2 * 2)
