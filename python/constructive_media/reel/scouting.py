"""Scouting a folder of footage for the moments worth putting in a reel.

    media reel scout footage/ picks/

Every clip is read once, eight times a second at a small size (`look`; an HDR clip brought down to ordinary
video first, `hdr`), and split where it cuts (`video.cuts`). Faces are looked for twice a second, when the
faces slot is set up, and its sound is heard half a second at a time (`sound`). Each shot is then graded half
a second at a time (`steps`), each step measured over the second and a half around it, on five things:

| Grade | Counts for | Counts against |
| --- | --- | --- |
| look | a sharp picture, exposed as well as the rest of its event | blur, darker than its event, blown highlights |
| light | colour, warm low light, neon and stage light, a light itself in the frame (a spotlight, a laser's source), the light's colour changing while the camera holds | a grey, washed-out picture |
| motion | a held camera, a smooth, steady move (a pan, a push, a gimbal walk), a sustained move one way (a ride, a turn), a face held in the frame while the world moves behind it (a selfie) | shaking, jolts (the camera's move changing sharply from frame to frame), a whip pan, a lens covered or lost |
| subject | faces, more of them, one big enough to read, looking at the lens; or, with no one in it, a scene worth looking at (light and colour, texture, detail) | a blank wall |
| energy | movement in the picture once the camera's own is taken out, counted in full while the camera holds still: someone walking through, dancing, lights sweeping | a still room |

Each folder given is an event, and sharpness, colour, detail, brightness, jolts, the camera's speed, how
the light's colour changes and how much moves are counted against the rest of that event (the share of its
steps each beats): a good shot at a dark party is darker than a poor one on a beach. Exposure and
steadiness are counted half as they are and half against the event. Some steps are left out whatever else
they have, each with why: blurred, too dark (or far darker than its event, with no light in it), blown out,
shaking, a whip pan, nothing in the picture (a floor, a wall, a pocket), pointed at the floor or the ceiling,
something over the lens, faces on their side (the phone turned), and a talk (speech kept up through a long
held shot: better as a short). Speech kept up costs any step some of its grade. Shaking and a whip pan are not
held against a face held in the frame or a sustained move: those are meant. A selfie being jostled and a
clip made at 100 frames a second or more (played at half speed) may shake twice as much.

A moment is grown from a shot's best step to the side that is better, a half second at a time, while what it
takes in is nearly as good, 1.5 to 5 seconds long; never over a step left out, nor the step after a whip pan
(the camera settling). More moments come from a long shot, never two that overlap. They are ranked by grade
with variety weighed in: a moment that looks like one already ranked above it (`alike`), or comes from a clip
already used, waits its turn. What is written in the folder:

| File | What it is |
| --- | --- |
| `scout.json` | every moment, its grades, what it shows and why it was kept or left out; `media reel make` reads it |
| `scout.md` | the ranked list, in words, and the moments left out with why |
| `contact.jpg` | the best moments as a sheet of stills, each with its rank, grade, clip, time and what it shows |
| `rejects.jpg` | a sheet of moments left out, each with why, to check that nothing good was lost |
"""

from __future__ import annotations

import bisect
import json
import math
import os
import statistics
import tempfile
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg

#: The endings of video files a folder is scouted for.
VIDEOS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm"}
#: Frames looked at a second.
RATE = 8.0
#: Faces are looked for in every this many frames (twice a second).
FACE_EVERY = 4
#: The long side of a frame faces are looked for in; the rest is measured at half that.
FACE_SIDE = 640
#: Each clip is graded a STEP at a time (seconds), each step measured over the WINDOW around it (seconds).
STEP, WINDOW = 0.5, 1.5
#: The shortest and the longest moment, in seconds; a shot shorter than the shortest gives none.
SHORTEST, LONGEST = 1.5, 5.0
#: How many moments a shot may give: one, and one more for each this many seconds of it.
MORE_EVERY = 4.0
#: How much each grade counts.
WEIGHTS = {"look": 0.22, "light": 0.22, "motion": 0.18, "subject": 0.22, "energy": 0.16}
#: How much a scene with no one in it counts as a subject, against faces (`grade`).
SCENE = 0.8
#: Below this sharpness (log10 of the Laplacian's variance, at ANALYSIS_WIDTH) a picture is blurred.
BLURRED = 1.25
#: A picture this dark (mean, 0-255) with no lit colour in it is too dark to use.
TOO_DARK = 28.0
#: Blown out: this share of the picture crushed or clipped.
BLOWN = 0.45
#: Shaking: the camera's move strays this far from its own smooth path, in frame widths a second.
SHAKY = 0.35
#: A whip pan: the camera moving this many frame widths a second, or the picture lost this share of the time.
WHIP, LOST_SHARE = 1.6, 0.3
#: Under this much detail (bits of entropy) with no face, there is nothing in the picture: a floor, a pocket.
EMPTY = 4.6
#: A move this fast and this steady (frame widths a second) is a smooth, meant move.
MOVE = (0.06, 0.9)
#: A face found less surely than this is not counted: a ceiling's pipes or a poster can pass for one.
SURE_FACE = 0.8
#: A face this tall (share of the frame's height) is big enough to read.
BIG_FACE = 0.1
#: How much a moment that looks like one ranked above it is held back, and one from a clip already used.
ALIKE_COST, SAME_CLIP_COST = 0.4, 0.04
#: Moments as alike as this look like the same shot.
ALIKE = 0.72


class ScoutError(RuntimeError):
    """A folder that holds no footage, or footage that could not be read."""


def videos(folders: Sequence[str | Path]) -> tuple[list[Path], list[str]]:
    """The video files under some folders (or files), in order, and notes on any left out: a second copy of
    a file (the same size and bytes, as a sync service's conflicted copy is) is scouted once, an empty file
    not at all, and a film the engine made (`_a_reel`: a reel or short with its script or small copy
    beside it) is not footage."""
    found: list[Path] = []
    for folder in folders:
        root = Path(folder).expanduser()
        if root.is_file():
            found.append(root)
            continue
        if not root.is_dir():
            raise ScoutError(f"{root} is not a folder or a video")
        for here, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            found += [Path(here) / f for f in sorted(files)
                      if Path(f).suffix.lower() in VIDEOS and not f.startswith(".") and not _a_reel(Path(here) / f)]
    seen: dict[tuple[int, str], Path] = {}
    kept, notes = [], []
    for path in found:
        if not path.stat().st_size:
            notes.append(f"{path.name}: an empty file, so left out")
            continue
        key = (path.stat().st_size, path.suffix.lower())
        if key in seen and _same(seen[key], path):
            notes.append(f"{path.name}: the same as {seen[key].name}, so left out")
            continue
        seen.setdefault(key, path)
        kept.append(path)
    return kept, notes


def _a_reel(path: Path) -> bool:
    """A film made from footage, not footage: a reel or a short with its script or cut list beside it (`.reel`,
    `.conv`, `.cut`), one with a small copy beside it (`--preview`), or that small copy."""
    if path.stem.endswith(".small"):
        return True
    return any((path.parent / f"{path.stem}{ending}").exists() for ending in (".reel", ".conv", ".cut", ".small.mp4"))


def _same(a: Path, b: Path) -> bool:
    """Two files of one size are one when every byte matches: the first and last megabyte first, which tells
    most apart at once."""
    with open(a, "rb") as one, open(b, "rb") as two:
        if one.read(1 << 20) != two.read(1 << 20):
            return False
        size = a.stat().st_size
        one.seek(max(0, size - (1 << 20)))
        two.seek(max(0, size - (1 << 20)))
        if one.read() != two.read():
            return False
        one.seek(0)
        two.seek(0)
        while chunk := one.read(1 << 22):
            if chunk != two.read(1 << 22):
                return False
        return True


def stream(path: str | Path) -> dict[str, Any]:
    """What a clip's video says of itself that `ffmpeg.probe` does not: its quarter turns (`turn`), the rate
    it was made at (`made`, frames a second: a phone's slow-motion clip says 120 though its frames come about
    thirty a second) and its transfer (`color_transfer`, which names HDR)."""
    try:
        told = json.loads(ffmpeg.run(ffmpeg.FFPROBE, "-v", "quiet", "-print_format", "json", "-select_streams",
                                     "v:0", "-show_streams", path).stdout)
    except (ffmpeg.FfmpegError, json.JSONDecodeError):
        return {}
    found = (told.get("streams") or [{}])[0]
    turn = found.get("tags", {}).get("rotate")
    for side in found.get("side_data_list") or []:
        if "rotation" in side:
            turn = side["rotation"]
    try:
        top, bottom = str(found.get("r_frame_rate") or "0/1").split("/")
        made = float(top) / float(bottom) if float(bottom) else 0.0
    except ValueError:
        made = 0.0
    try:
        turned = int(float(turn)) if turn is not None else 0
    except ValueError:
        turned = 0
    return {"turn": turned, "made": made, "color_transfer": found.get("color_transfer")}


def shown_size(path: str | Path, probe: Any, told: dict[str, Any] | None = None) -> tuple[int, int]:
    """The picture's size as it is shown: a phone's video stored sideways with a quarter turn is tall."""
    width, height = int(probe.width), int(probe.height)
    told = stream(path) if told is None else told
    return (height, width) if told.get("turn", 0) % 180 else (width, height)


def read(path: str | Path, *, finder: Any = None, rate: float = RATE) -> dict[str, Any]:
    """One clip looked at: its size and rates, where it cuts, and a sample for each frame looked at (what
    `look.still` and `look.step` measure, the faces seen, twice a second, and what its sound says of each
    half second, `sound.heard`). An HDR clip is looked at brought down to ordinary video (`hdr`), as the reel
    shows it."""
    from PIL import Image

    from ..video import cuts as cutter
    from ..video import pixels
    from . import hdr, look, sound

    probe = ffmpeg.probe(path)
    if probe is None or probe.medium != "video" or not probe.width or not probe.height:
        raise ScoutError(f"{Path(path).name} is not a video that can be read")
    told = stream(path)
    width, height = shown_size(path, probe, told)
    kind = hdr.KINDS.get(str(told.get("color_transfer") or ""))
    scale = FACE_SIDE / max(width, height)
    big = (max(2, round(width * scale / 4) * 4), max(2, round(height * scale / 4) * 4))
    samples: list[dict[str, Any]] = []
    before: list[Any] = [None]

    def frames() -> Iterator[Any]:
        for index, raw in enumerate(ffmpeg.frames(path, fps=rate, size=big, hardware=True, filters=hdr.filters(kind))):
            frame = pixels.image(raw, *big)
            small = look.shrink(frame, big[0] // 2)
            grey = pixels.luma(small)
            seen = look.still(small)
            sample: dict[str, Any] = {"t": round(index / rate, 3), **{k: round(v, 4) if isinstance(v, float) else v
                                                                     for k, v in vars(seen).items()}}
            moved = look.step(before[0], grey) if before[0] is not None else None
            sample.update({"dx": moved.dx if moved else 0.0, "dy": moved.dy if moved else 0.0,
                           "sure": moved.sure if moved else 1.0, "change": moved.change if moved else 0.0})
            if finder is not None and index % FACE_EVERY == 0:
                sample["faces"] = _faces(finder, Image.fromarray(frame))
            samples.append(sample)
            before[0] = grey
            yield small

    starts, count = cutter.cuts(frames(), threshold=cutter.DEFAULT_THRESHOLD,
                                min_frames=max(1, round(cutter.MIN_SHOT_S * rate)))
    # Looked at eight times a second, a quick pan changes the picture as much as a cut does. A cut is where
    # the picture could not be followed from the frame before as well.
    starts = [s for s in starts if s < len(samples) and samples[s]["sure"] < LOST_SURE]
    seconds = count / rate
    heard = sound.heard(path, seconds) if probe.has_audio else []
    for sample in samples:
        if heard:
            sample.update(heard[min(len(heard) - 1, int(sample["t"] / sound.STEP))])
    return {"file": str(Path(path).expanduser().resolve()), "size": [width, height], "fps": probe.fps or 0.0,
            "made": round(max(told.get("made") or 0.0, probe.fps or 0.0), 3), "hdr": kind,
            "seconds": round(probe.duration_s or seconds, 3), "cuts": [round(s / rate, 3) for s in starts],
            "samples": samples}


def faces_of(finder: Any, picture: Any) -> list[Any]:
    """The faces a finder sees in a Pillow picture: by its `faces` when it has one, else by the slot's own
    `find` on the picture written to a file. None found when it cannot be looked at."""
    try:
        if hasattr(finder, "faces"):
            return list(finder.faces(picture))
        with tempfile.TemporaryDirectory(prefix="reel-faces-") as work:
            held = Path(work) / "frame.png"
            picture.save(held)
            return list(finder.find([held])[0])
    except Exception:   # noqa: BLE001 - a frame that cannot be looked at has no one in it
        return []


def _faces(finder: Any, picture: Any) -> list[list[float]]:
    """The faces in a frame as [middle x, middle y, height, toward, roll]: shares of the frame, how squarely
    it faces the lens (`toward`), and how far it leans over, in degrees (`roll`)."""
    found = faces_of(finder, picture)
    width, height = picture.size
    return [[round(float(f.x + f.w / 2), 4), round(float(f.y + f.h / 2), 4), round(float(f.h), 4),
             *(round(v, 3) for v in facing(getattr(f, "landmarks", ()), width / height))]
            for f in found if f.score >= SURE_FACE]


def facing(points: Sequence[float], wide: float = 1.0) -> tuple[float, float]:
    """How squarely a face looks at the lens (1 straight on, 0 in profile) and how far it is turned over (its
    eyes' line, in degrees from level), from its five landmarks (eyes, nose, mouth's corners, as shares of a
    picture `wide` times as wide as it is tall). A face with no landmarks counts as half turned and level."""
    if len(points) < 6:
        return 0.5, 0.0
    lx, ly, rx, ry, nx, ny = points[:6]
    across, down = (rx - lx) * wide, ry - ly
    apart = math.hypot(across, down)
    if apart <= 1e-6:
        return 0.0, 0.0
    # The nose's distance from the eyes' middle, along the line between them, against their distance apart.
    off = abs((nx - (lx + rx) / 2) * wide * across + (ny - (ly + ry) / 2) * down) / apart / apart
    return max(0.0, 1.0 - off / TURNED_AWAY), math.degrees(math.atan2(down, across))


#: A nose this far from the eyes' middle (a share of the eyes' distance apart) is a face turned away.
TURNED_AWAY = 0.35


def slowed(clip: dict[str, Any]) -> float:
    """The speed a clip's moments play at: half for a clip made at SLOW_MADE frames a second or more (a phone's
    slow motion), whose shaking hand then plays as a smooth float; else as made."""
    return 0.5 if float(clip.get("made") or 0.0) >= SLOW_MADE else 1.0


def steps(clip: dict[str, Any], rate: float = RATE) -> list[dict[str, Any]]:
    """Every STEP of each shot of a clip, measured (`measure`) over the WINDOW around it, inside the shot.
    A shot shorter than SHORTEST has none."""
    samples = clip["samples"]
    if not samples:
        return []
    end = len(samples) / rate
    edges = [0.0, *[c for c in clip["cuts"] if 0 < c < end], end]
    speed = slowed(clip)
    out = []
    for shot, (a, b) in enumerate(zip(edges, edges[1:])):
        if b - a < SHORTEST - 1e-6:
            continue
        inside = samples[round(a * rate): round(b * rate)]
        around = float(statistics.median(s["bright"] for s in inside)) if inside else 0.0
        start = a
        while start + STEP <= b + 1e-6:
            lo = max(a, min(start + STEP / 2 - WINDOW / 2, b - WINDOW))
            first, last = round(lo * rate), min(len(samples), round((lo + WINDOW) * rate))
            measured = measure(samples[first:last], rate, tall=clip["size"][1] / clip["size"][0], around=around,
                               speed=speed)
            measured.update({"shot": shot, "start": round(start, 3), "end": round(start + STEP, 3),
                             "shot_start": round(a, 3), "shot_end": round(b, 3), "slow": speed < 1.0})
            out.append(measured)
            start += STEP
    # A talk: speech kept up around a step (TALK_AROUND seconds either side, in its shot) with the camera held.
    for s in out:
        near = [o for o in out if o["shot"] == s["shot"] and abs(o["start"] - s["start"]) <= TALK_AROUND]
        s["talky"] = round(statistics.fmean(o["talk"] * min(1.0, 2.0 * o["still"]) for o in near), 3)
    return out


#: How far either side of a step (seconds) speech is counted to tell a talk from a word or a laugh.
TALK_AROUND = 10.0


def measure(samples: Sequence[dict[str, Any]], rate: float = RATE, *, tall: float = 9 / 16, around: float | None = None,
            speed: float = 1.0) -> dict[str, Any]:
    """What a run of samples shows, as single numbers: the middle of each still measure; how the camera moved
    (its speed, how far it strayed from a smooth path, how sharply its move changed from frame to frame, all in
    frame widths a second as the reel plays it at `speed`, the share of frames where the move was lost, and
    the share where it held still); the faces, and how squarely they look at the lens; how the light's colour
    changes while the camera holds; a light in the frame; something over the lens (darker than `around`, the
    shot's middle brightness); and someone talking, from the sound. `tall` is the
    picture's height over its width, so that an up-and-down move is counted in frame widths too."""
    from . import sound

    def middle(key: str, default: float = 0.0) -> float:
        values = [s[key] for s in samples if key in s]
        return float(statistics.median(values)) if values else default

    vx = [s["dx"] * rate * speed for s in samples[1:]]
    vy = [s["dy"] * rate * speed * tall for s in samples[1:]]
    found = [s["sure"] >= LOST_SURE for s in samples[1:]]
    smooth_x, smooth_y = _smooth(vx), _smooth(vy)
    shake = math.sqrt(statistics.fmean([(a - b) ** 2 + (c - d) ** 2
                                        for a, b, c, d in zip(vx, smooth_x, vy, smooth_y)])) if vx else 0.0
    camera_speed = statistics.median(math.hypot(a, b) for a, b in zip(smooth_x, smooth_y)) if vx else 0.0
    lost = statistics.fmean(0.0 if f else 1.0 for f in found) if vx else 0.0
    # Jerk: how sharply the camera's move changes from one frame to the next, where both were found.
    jolts = [math.hypot(vx[k] - vx[k - 1], vy[k] - vy[k - 1]) for k in range(1, len(vx)) if found[k] and found[k - 1]]
    jerk = statistics.fmean(jolts) if jolts else (1.0 if vx else 0.0)
    held_still = [f and math.hypot(a, b) < STILL for a, b, f in zip(vx, vy, found)]
    still = statistics.fmean(1.0 if h else 0.0 for h in held_still) if vx else 1.0
    # The light's colour changing while the camera holds still: its tint's change, a second.
    tints = [abs(samples[k + 1].get("rg", 0.0) - samples[k].get("rg", 0.0)) + abs(samples[k + 1].get("yb", 0.0)
             - samples[k].get("yb", 0.0)) for k in range(len(samples) - 1) if held_still[k]]
    recolour = float(statistics.median(tints)) * rate * speed if len(tints) >= max(2, len(vx) // 3) else 0.0
    source = statistics.fmean(1.0 if SOURCE[0] <= s.get("hot", 0.0) <= SOURCE[1] and s["bright"] < SOURCE_ROOM else 0.0
                              for s in samples)
    looked = [s["faces"] for s in samples if "faces" in s]
    counts = [len([f for f in faces if f[2] >= SMALLEST_FACE]) for faces in looked]
    biggest = [max(faces, key=lambda f: f[2]) if faces else None for faces in looked]
    middles = [f[0] for faces in looked for f in faces if f[2] >= SMALLEST_FACE]
    # How squarely the biggest face looks at the lens, in the looks where one is big enough to read.
    toward = [f[3] for f in biggest if f is not None and f[2] >= SMALLEST_FACE and len(f) > 3]
    sideways = [abs(f[4]) >= SIDEWAYS for f in biggest if f is not None and f[2] >= HELD_FACE and len(f) > 4]
    # A face held in the frame: the biggest, big enough, in most looks, and how far it wanders.
    held = [f for f in biggest if f is not None and f[2] >= HELD_FACE]
    wander = (math.hypot(statistics.pstdev([f[0] for f in held]), statistics.pstdev([f[1] for f in held]))
              if len(held) > 1 else 1.0)
    # How much of the camera's move keeps one direction (1: a pan, a push, a turn; near 0: back and forth).
    pace = statistics.fmean(math.hypot(a, b) for a, b in zip(vx, vy)) if vx else 0.0
    aim = math.hypot(statistics.fmean(vx), statistics.fmean(vy)) / pace if vx and pace > 1e-9 else 0.0
    # Something over the lens: much of the picture blank, and darker than the shot is.
    blocked = statistics.fmean(1.0 if s.get("blank", 0.0) >= BLANK and (around is None or s["bright"] <= DROP * around)
                               else 0.0 for s in samples)
    talk = sound.speech(middle("band"), middle("gaps"), middle("near")) if "near" in samples[0] else 0.0
    columns = [statistics.fmean(c) for c in zip(*(s["columns"] for s in samples))] if samples[0].get("columns") else []
    best = max(range(len(samples)), key=lambda k: samples[k]["sharp"] - (2.0 if samples[k]["sure"] < LOST_SURE else 0.0)
               - abs(k - len(samples) / 2) / (len(samples) * 4))
    return {
        "bright": round(middle("bright"), 2), "dark": round(middle("dark"), 4), "clipped": round(middle("clipped"), 4),
        "sharp": round(middle("sharp"), 4), "colour": round(middle("colour"), 3), "warm": round(middle("warm"), 4),
        "neon": round(middle("neon"), 4), "detail": round(middle("detail"), 3),
        "change": round(middle("change"), 4), "shake": round(shake, 4), "speed": round(camera_speed, 4),
        "jerk": round(jerk, 4), "still": round(still, 3), "recolour": round(recolour, 3), "source": round(source, 3),
        "blocked": round(blocked, 3), "talk": round(talk, 3),
        "toward": round(statistics.fmean(toward), 3) if toward else 0.0,
        "sideways": round(statistics.fmean(1.0 if s else 0.0 for s in sideways), 3) if sideways else 0.0,
        "lost": round(lost, 3), "looked": bool(looked), "pace": round(pace, 4), "aim": round(aim, 3),
        "held": round(len(held) / len(looked), 3) if looked else 0.0, "wander": round(wander, 4),
        "faces": float(statistics.median(counts)) if counts else 0.0,
        "face": round(float(statistics.median(f[2] if f else 0.0 for f in biggest)), 4) if biggest else 0.0,
        "face_x": round(statistics.fmean(middles), 4) if middles else None,
        "columns": [round(c, 4) for c in columns],
        "best": samples[best]["t"], "signature": samples[best].get("signature"),
    }


#: A move found less surely than this was lost (`look.LOST`).
LOST_SURE = 0.06
#: A face shorter than this share of the frame's height is a speck in a crowd: not counted as someone there.
SMALLEST_FACE = 0.035
#: A face this tall, seen in HELD_SHARE of the looks and wandering no more than HELD_WANDER (shares of the
#: frame), is held in the frame: a selfie, or a camera moving with someone. Its background may fly by.
HELD_FACE, HELD_SHARE, HELD_WANDER = 0.15, 0.7, 0.2
#: A move this fast (frame widths a second) that keeps one direction this much is sustained and meant: a pan
#: with someone, a ride, a turn: not a whip pan unless faster than WHIP twice over, or the picture is lost
#: half the time.
SUSTAINED, SUSTAINED_AIM = 0.1, 0.75
#: The camera is holding still while it moves less than this (frame widths a second).
STILL = 0.06
#: A light in the frame: this share of the picture at the top of a channel (`look.HOT`), from a spotlight's
#: point to a wall of beams, in a room darker than SOURCE_ROOM (0-255): a lamp in daylight is not a show.
SOURCE, SOURCE_ROOM = (0.002, 0.2), 120.0
#: Something over the lens: this share of the picture blank (`look.still`) and no brighter than DROP of the
#: shot's middle.
BLANK, DROP = 0.5, 0.8
#: A face leaning this far over (degrees) is on its side: the phone was turned.
SIDEWAYS = 55.0
#: A clip made at this many frames a second or more plays at half speed (`slowed`).
SLOW_MADE = 100.0


def _smooth(values: Sequence[float], reach: int = 3) -> list[float]:
    """Each value as the mean of those within `reach` of it: the path a steady hand would have taken."""
    out = []
    for k in range(len(values)):
        near = values[max(0, k - reach): k + reach + 1]
        out.append(sum(near) / len(near))
    return out


def grade(stretch: dict[str, Any], against: dict[str, Sequence[float]]) -> dict[str, Any]:
    """A stretch's grades (each 0 to 1), its overall grade, what it shows and, when it is left out, why.
    `against` holds every step's measures in the stretch's event (its folder), sorted, to count these by: a
    good shot at a dark party is darker than a poor one on a beach."""
    def share(key: str) -> float:
        # The share of the event it beats, ties counted half: a value most of the event shares is middling.
        values = against.get(key) or []
        if not values:
            return 0.5
        value = stretch.get(key, 0.0)
        return (bisect.bisect_left(values, value) + bisect.bisect_right(values, value)) / (2 * len(values))

    def typical(key: str) -> float | None:
        values = against.get(key) or []
        return float(values[len(values) // 2]) if values else None

    shows: list[str] = []
    why: list[str] = []
    sharp = min(max((stretch["sharp"] - BLURRED) / 1.0, 0.0), 1.0)
    focus = 0.5 * sharp + 0.5 * share("sharp")
    bright = stretch["bright"]
    exposure = 1.0 if 60 <= bright <= 190 else max(0.0, (bright - 25) / 35 if bright < 60 else (240 - bright) / 50)
    if bright < 60 and stretch["neon"] > 0:
        exposure = max(exposure, min(1.0, stretch["neon"] * 12))
    exposure = max(0.0, exposure - max(0.0, stretch["clipped"] - 0.08) * 1.5)
    # As bright as most of its event is exposed well for it; much darker is not.
    exposure = 0.6 * exposure + 0.4 * min(1.0, 2.0 * share("bright"))
    look_grade = 0.55 * focus + 0.45 * exposure
    lit = min(1.0, stretch["warm"] * 3.0 + stretch["neon"] * 8.0)
    source = stretch.get("source", 0.0)
    still = stretch.get("still", 1.0)
    # The light's colour changing on its own: counted only while the camera holds still.
    recolour = share("recolour") * still if stretch.get("recolour", 0.0) >= RECOLOUR else 0.0
    light = 0.45 * share("colour") + 0.25 * lit + 0.15 * min(1.0, 1.5 * source) + 0.15 * recolour
    if stretch["warm"] >= 0.12:
        shows.append("golden light" if bright >= 95 else "warm light")
    if stretch["neon"] >= 0.08:
        shows.append("neon")
    if stretch["colour"] >= 45 and not shows:
        shows.append("colourful")
    if source >= 0.5:
        shows.append("a light in the frame")
    if recolour >= 0.6:
        shows.append("colour changing")
    steady = min(max(1.0 - stretch["shake"] / SHAKY, 0.0), 1.0)
    # Jerk against the rest of the event: a jolting hand counts against a shot; a moving subject does not.
    calm = 1.0 - share("jerk")
    moving = MOVE[0] <= stretch["speed"] <= MOVE[1] and stretch["shake"] < SHAKY * 0.5
    # Meant motion: a face held in the frame while the world moves behind it, or a sustained move one way.
    held = stretch.get("held", 0.0) >= HELD_SHARE and stretch.get("wander", 1.0) <= HELD_WANDER
    sustained = (stretch.get("pace", 0.0) >= SUSTAINED and stretch.get("aim", 0.0) >= SUSTAINED_AIM
                 and stretch["speed"] < 2 * WHIP and stretch["lost"] < 0.5)
    # The camera itself moving, as against the picture changing because what is in it moves.
    camera = stretch["speed"] >= 0.3 or stretch["shake"] >= SHAKY * 0.5
    motion = (0.5 * steady + 0.5 * calm) * (1.0 - stretch["lost"]) * 0.8 + (0.2 if moving else 0.1 * steady)
    if moving:
        shows.append("smooth move")
    elif held and not steady >= 0.75:
        shows.append("moving with a face")
    elif sustained and not steady >= 0.75:
        shows.append("sustained move")
    elif steady >= 0.75 and stretch["speed"] < MOVE[0]:
        shows.append("steady")
    if held:
        motion = max(motion, 0.7)
    elif not camera:
        # A held camera on something that moves: the lost frames are the subject's, not the camera's.
        motion = max(motion, 0.8 * steady)
    faces = stretch["faces"]
    toward = stretch.get("toward", 0.0)
    # Something to look at with no one in it: light and colour, texture, detail (decks, ceilings, water).
    scene = light * (0.5 + 0.25 * share("detail") + 0.25 * share("sharp"))
    if stretch["looked"]:
        people = min(1.0, (0.15 if faces >= 1 else 0.0) + 0.15 * faces + (0.3 if stretch["face"] >= BIG_FACE else 0.0)
                     + (0.25 * toward if faces >= 1 else 0.0))
        if faces >= 1:
            many = max(1, round(faces))
            shows.append(f"{many} face{'s' if many != 1 else ''}" if many < 4 else "a crowd")
        if stretch["face"] >= BIG_FACE:
            shows.append("a face close")
        if faces >= 1 and toward >= FACING:
            shows.append("facing the lens")
    else:
        people = 0.5
    subject = max(people, SCENE * scene)
    if stretch["face"] < BIG_FACE and (faces < 1 or faces >= 4) and share("detail") >= 0.4:
        shows.append("wide")
    # What moves in the picture, counted in full only while the camera holds still: with the camera moving,
    # what is left once its move is taken out is as much the move's blur as anyone's dancing.
    lively = share("change")
    energy = lively * (0.4 + 0.6 * still)
    if still >= THROUGH[0] and lively >= THROUGH[1]:
        shows.append("moving in a still frame")
        energy = max(energy, 0.9)
    elif lively >= 0.8 and faces >= 1:
        shows.append("lively")
    # What leaves a stretch out, whatever else it has.
    if stretch["sharp"] < BLURRED:
        why.append("blurred")
    usual = typical("bright")
    lights = stretch["neon"] >= 0.02 or source >= 0.3
    if (bright < TOO_DARK or (usual is not None and bright < DARK_FOR_EVENT * usual)) and not lights:
        why.append("too dark")
    if stretch["clipped"] >= BLOWN:
        why.append("blown out")
    # A selfie being jostled (a big face in most looks) and slow motion (`slowed`: little blur in each frame,
    # and played at half speed) are let shake twice as much before they are left out.
    selfie = stretch["face"] >= HELD_FACE and stretch.get("held", 0.0) >= 0.5
    allowed = SHAKY * (2.0 if selfie or stretch.get("slow", False) else 1.0)
    if stretch["shake"] >= allowed and not (held or sustained):
        why.append("shaking")
    if (stretch["speed"] >= 2 * WHIP or (stretch["speed"] >= WHIP and not (held or sustained))
            or (stretch["lost"] >= LOST_SHARE and camera and not (held or sustained))):
        why.append("whip pan or lost picture")
    if stretch["detail"] < EMPTY and faces < 1:
        why.append("nothing in it (a floor, a wall, a pocket)")
    elif faces < 1 and share("sharp") < AIMLESS and share("detail") < AIMLESS and not lights:
        why.append("pointed at the floor or the ceiling")
    if stretch.get("blocked", 0.0) >= BLOCKED:
        why.append("something over the lens")
    if stretch.get("sideways", 0.0) >= 0.5:
        why.append("the phone turned (faces on their side)")
    talky = stretch.get("talky", 0.0)
    if talky >= TALK and stretch.get("shot_end", 0.0) - stretch.get("shot_start", 0.0) >= TALK_SHOT:
        why.append("someone talking (a short, not a reel)")
    elif talky >= TALK / 2:
        shows.append("talking")
    grades = {"look": look_grade, "light": light, "motion": motion, "subject": subject, "energy": energy}
    # Speech kept up counts against a stretch, whatever it looks like: a reel is for the music.
    total = sum(WEIGHTS[k] * v for k, v in grades.items()) * (1.0 - TALK_COST * talky)
    if why:
        total *= 0.3
    return {"grades": {k: round(v, 3) for k, v in grades.items()}, "score": round(total, 4), "shows": shows,
            "why_not": why}


#: A tint changing less than this a second (`look.still`'s `rg` and `yb`, 0-255) is the same light.
RECOLOUR = 6.0
#: A face turned to the lens this squarely (`facing`) is facing it.
FACING = 0.6
#: Something moving in a still frame (someone walking through, lights sweeping): the camera held still this
#: share of the time, and more moving in the picture than this share of the event.
THROUGH = (0.7, 0.75)
#: Darker than this share of its event's usual brightness, with no lit colour or light in it, is too dark.
DARK_FOR_EVENT = 0.5
#: No face, and less sharp and less detailed than this share of the event: the floor, the ceiling.
AIMLESS = 0.12
#: Something is over the lens for this share of a stretch.
BLOCKED = 0.5
#: A talk: speech kept up this much (`steps`' `talky`, 0 to 1) in a shot at least TALK_SHOT seconds long is
#: left out; any speech kept up costs a stretch this share of its grade at most.
TALK, TALK_SHOT, TALK_COST = 0.6, 20.0, 0.35


def moments(stepped: Sequence[dict[str, Any]], clip: dict[str, Any] | None = None,
            rate: float = RATE) -> list[dict[str, Any]]:
    """The moments of a clip's graded steps: in each shot, from its best step, grown a step at a time to the
    side that is better while the step added is at least GROW of the best, SHORTEST to LONGEST long; then the
    best of what is left, one more for each MORE_EVERY seconds of the shot, each at least two thirds as good.
    A moment never takes in a left-out step, nor the step after a whip pan (the camera settling). Each run of
    left-out steps is given too, as one moment left out with its reasons."""
    by_shot: dict[int, list[dict[str, Any]]] = {}
    for s in stepped:
        by_shot.setdefault(s["shot"], []).append(s)
    out = []
    for shot in by_shot.values():
        shot.sort(key=lambda s: s["start"])
        whipped = [any(w.startswith("whip") for w in s["why_not"]) for s in shot]
        usable = [not s["why_not"] and not (k and whipped[k - 1]) for k, s in enumerate(shot)]
        taken = [False] * len(shot)
        most = 1 + int((shot[0]["shot_end"] - shot[0]["shot_start"]) // MORE_EVERY)
        kept: list[dict[str, Any]] = []

        def free(k: int) -> bool:
            return 0 <= k < len(shot) and usable[k] and not taken[k]

        while len(kept) < most:
            left = [k for k in range(len(shot)) if free(k)]
            if not left:
                break
            peak = max(left, key=lambda k: shot[k]["score"])
            if kept and shot[peak]["score"] < kept[0]["score"] * 2 / 3:
                break
            lo = hi = peak
            while (hi - lo + 1) * STEP < LONGEST - 1e-6:
                sides = [k for k in (lo - 1, hi + 1) if free(k)]
                if not sides:
                    break
                k = max(sides, key=lambda k: shot[k]["score"])
                if shot[k]["score"] < GROW * shot[peak]["score"] and (hi - lo + 1) * STEP >= SHORTEST - 1e-6:
                    break
                lo, hi = min(lo, k), max(hi, k)
            for k in range(lo, hi + 1):
                taken[k] = True
            if (hi - lo + 1) * STEP >= SHORTEST - 1e-6:
                kept.append(_joined(shot[lo: hi + 1], clip, rate))
        out += kept
        # Each run of left-out steps, as one moment left out.
        k = 0
        while k < len(shot):
            if not shot[k]["why_not"]:
                k += 1
                continue
            end = k
            while end + 1 < len(shot) and shot[end + 1]["why_not"]:
                end += 1
            out.append(_joined(shot[k: end + 1], clip, rate, left_out=True))
            k = end + 1
    return out


#: A moment grows over steps graded at least this share of its best.
GROW = 0.85


def _joined(run: Sequence[dict[str, Any]], clip: dict[str, Any] | None, rate: float,
            left_out: bool = False) -> dict[str, Any]:
    """Some steps of a shot as one moment: measured over all of them (where the clip's samples are at hand),
    its score their mean, its grades their means, what it shows what most of them show, and, for steps left
    out, the reasons a third of them or more share."""
    start, end = run[0]["start"], run[-1]["end"]
    joined = dict(max(run, key=lambda s: s["score"]))
    if clip is not None and clip.get("samples"):
        samples = clip["samples"][round(start * rate): max(round(start * rate) + 2, round(end * rate))]
        if len(samples) >= 2:
            joined.update(measure(samples, rate, tall=clip["size"][1] / clip["size"][0], speed=slowed(clip)))
    joined.update({"start": start, "end": end, "peak": max(run, key=lambda s: s["score"])["start"],
                   "score": round(statistics.fmean(s["score"] for s in run), 4),
                   "grades": {k: round(statistics.fmean(s["grades"][k] for s in run), 3) for k in run[0]["grades"]}})
    counted: dict[str, int] = {}
    for s in run:
        for tag in s["shows"]:
            counted[tag] = counted.get(tag, 0) + 1
    joined["shows"] = [tag for tag, n in counted.items() if n * 2 >= len(run)]
    if left_out:
        reasons: dict[str, int] = {}
        for s in run:
            for why in s["why_not"]:
                reasons[why] = reasons.get(why, 0) + 1
        joined["why_not"] = [why for why, n in sorted(reasons.items(), key=lambda r: -r[1]) if n * 3 >= len(run)]
    else:
        joined["why_not"] = []
    return joined


def rank(found: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Moments in the order to use them: by grade, with variety weighed in. Each next is the one whose grade,
    less ALIKE_COST for how much it looks like the most alike already ranked and SAME_CLIP_COST for each one
    already ranked from its clip, is highest. Those left out (`why_not`) come last, by grade."""
    good = [m for m in found if not m["why_not"]]
    bad = sorted((m for m in found if m["why_not"]), key=lambda m: -m["score"])
    ranked: list[dict[str, Any]] = []
    used: dict[str, int] = {}
    left = sorted(good, key=lambda m: -m["score"])
    # How alike each one left is to the most alike already ranked, brought up to date as each is ranked.
    near = {id(m): 0.0 for m in left}
    while left:
        def worth(m: dict[str, Any]) -> float:
            return m["score"] - ALIKE_COST * max(0.0, near[id(m)] - 0.5) - SAME_CLIP_COST * used.get(m["file"], 0)

        best = max(left, key=worth)
        best["rank_worth"] = round(worth(best), 4)
        ranked.append(best)
        used[best["file"]] = used.get(best["file"], 0) + 1
        left.remove(best)
        for m in left:
            near[id(m)] = max(near[id(m)], alike(m["signature"], best["signature"]))
    return ranked + bad


def alike(a: Any, b: Any) -> float:
    """How alike two moments' signatures (`look.still`) are: 1 the same picture, about 0.5 or less two
    different ones."""
    if a is None or b is None:
        return 0.0
    return float(sum(float(x) * float(y) for x, y in zip(a, b)))


def scout(folders: Sequence[str | Path], out: str | Path, *, count: int = 24, faces: bool = True,
          settings: Any = None, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Scout footage for moments: read each clip, grade its stretches, keep the best of each shot, rank them
    and write `scout.json`, `scout.md`, `contact.jpg` (the best `count`) and `rejects.jpg` into `out`."""
    say = progress or (lambda line: None)
    files, notes = videos(folders)
    if not files:
        raise ScoutError(f"no video files in {', '.join(str(f) for f in folders)}")
    folder = Path(out).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    finder = _finder(settings) if faces else None
    if faces and finder is None:
        notes.append("faces were not looked for: the faces slot is not set up (media setup faces)")
    roots = [Path(f).expanduser().resolve() for f in folders]
    clips = []
    for number, path in enumerate(files, start=1):
        say(f"[{number}/{len(files)}] {path.name}")
        try:
            clip = read(path, finder=finder)
        except (ScoutError, ffmpeg.FfmpegError) as error:
            notes.append(f"{path.name}: {error}")
            continue
        # Each folder given is an event: its clips are graded against each other.
        clip["event"] = next((str(r) for r in roots if r == path.resolve() or r in path.resolve().parents), str(path))
        clips.append(clip)
    hdr = [Path(c["file"]).name for c in clips if c.get("hdr")]
    if hdr:
        notes.append(f"{len(hdr)} HDR clip{'s' if len(hdr) != 1 else ''} ({', '.join(hdr[:3])}{'…' if len(hdr) > 3 else ''}) "
                     f"brought down to ordinary video as they were read, and will be in the reel")
    found = scored(clips)
    ranked = rank(found)
    told = {"folders": [str(Path(f).expanduser()) for f in folders], "faces": finder is not None,
            "clips": [{"file": c["file"], "size": c["size"], "fps": c["fps"], "made": c.get("made"),
                       "hdr": c.get("hdr"), "seconds": c["seconds"], "cuts": c["cuts"]} for c in clips],
            "moments": [_kept(m) for m in ranked], "notes": notes}
    (folder / "scout.json").write_text(json.dumps(told, indent=1), encoding="utf-8")
    from . import sheet

    good = [m for m in told["moments"] if not m["why_not"]]
    bad = [m for m in told["moments"] if m["why_not"]]
    if good:
        sheet.contact(good[:count], folder / "contact.jpg", title="best moments")
    if bad:
        sheet.contact(_spread(bad, 12), folder / "rejects.jpg", title="left out", rejects=True)
    (folder / "scout.md").write_text(written(told, count), encoding="utf-8")
    told["folder"] = str(folder)
    return told


def scored(clips: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every clip's steps graded against the rest of its event's (`event`: the folder it was found in), and
    the moments made of them (`moments`), with those left out."""
    every: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for clip in clips:
        for s in steps(clip):
            every.append((clip, s))
    events: dict[Any, dict[str, list[float]]] = {}
    for clip, s in every:
        held = events.setdefault(clip.get("event"), {key: [] for key in AGAINST})
        for key in AGAINST:
            held[key].append(s.get(key, 0.0))
    for held in events.values():
        for values in held.values():
            values.sort()
    for clip, s in every:
        s.update(grade(s, events[clip.get("event")]))
    by_clip: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    for clip, s in every:
        by_clip.setdefault(clip["file"], (clip, []))[1].append(s)
    found = []
    for clip, stepped in by_clip.values():
        for m in moments(stepped, clip):
            m.update({"file": clip["file"], "size": clip["size"], "fps": clip["fps"], "made": clip.get("made", clip["fps"]),
                      "hdr": clip.get("hdr")})
            found.append(m)
    return found


#: What each step is counted against the rest of its event by.
AGAINST = ("sharp", "colour", "change", "detail", "bright", "jerk", "speed", "recolour")


def _kept(m: dict[str, Any]) -> dict[str, Any]:
    """A moment as `scout.json` keeps it."""
    kept = {k: v for k, v in m.items() if k != "signature"}
    sig = m.get("signature")
    kept["signature"] = [round(float(v), 4) for v in sig] if sig is not None else None
    return kept


def _spread(items: Sequence[dict[str, Any]], most: int) -> list[dict[str, Any]]:
    """Up to `most` of some moments, one for each reason first, then the rest in turn: a fair sample."""
    by_why: dict[str, list[dict[str, Any]]] = {}
    for m in items:
        by_why.setdefault(m["why_not"][0], []).append(m)
    out: list[dict[str, Any]] = []
    while len(out) < most and any(by_why.values()):
        for group in by_why.values():
            if group and len(out) < most:
                out.append(group.pop(0))
    return out


def clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


def written(told: dict[str, Any], count: int) -> str:
    """`scout.md`: the ranked moments and the ones left out, in words."""
    good = [m for m in told["moments"] if not m["why_not"]]
    bad = [m for m in told["moments"] if m["why_not"]]
    lines = [f"# Scouted: {len(told['clips'])} clips, {len(good)} moments worth using, {len(bad)} left out", "",
             "The best first, with variety weighed in. Grades are 0 to 1, each against the rest of the event: look "
             "(sharp, exposed), light (colour, warm or neon, a light in the frame, its colour changing), motion "
             "(steady, a smooth move, or moving with a face; no jolts), subject (faces, looking at the lens, or a "
             "scene worth looking at with no one in it), energy (movement in the picture while the camera holds).",
             "", "| # | Clip | Time | Score | Shows | look / light / motion / subject / energy |", "| --- | --- | --- | --- | --- | --- |"]
    for number, m in enumerate(good[:max(count, 40)], start=1):
        g = m["grades"]
        lines.append(f"| {number} | {Path(m['file']).name} | {clock(m['start'])}-{clock(m['end'])} | {m['score']:.2f} | "
                     f"{', '.join(m['shows']) or '-'} | {g['look']:.2f} / {g['light']:.2f} / {g['motion']:.2f} / "
                     f"{g['subject']:.2f} / {g['energy']:.2f} |")
    if len(good) > max(count, 40):
        lines.append(f"\n…and {len(good) - max(count, 40)} more in scout.json.")
    if bad:
        lines += ["", "## Left out", "", "| Clip | Time | Why |", "| --- | --- | --- |"]
        lines += [f"| {Path(m['file']).name} | {clock(m['start'])}-{clock(m['end'])} | {', '.join(m['why_not'])} |"
                  for m in bad]
    if told["notes"]:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in told["notes"]]
    return "\n".join(lines) + "\n"


def _finder(settings: Any) -> Any:
    try:
        from .. import faces

        found = faces.finder(settings=settings)
        if hasattr(found, "_load"):
            found._load()   # fetched and opened now, so a finder that cannot run is known before the first clip
        return found
    except Exception:   # noqa: BLE001 - without faces, people are not graded
        return None


def load(path: str | Path) -> dict[str, Any]:
    """A scout's findings: `scout.json`, or the folder it is in."""
    where = Path(path).expanduser()
    if where.is_dir():
        where = where / "scout.json"
    try:
        return json.loads(where.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ScoutError(f"cannot read the scout's findings in {where}: {error}") from error


def is_scouted(path: str | Path) -> bool:
    where = Path(path).expanduser()
    return (where.is_dir() and (where / "scout.json").is_file()) or (where.is_file() and where.name.endswith(".json"))
