"""Scouting a folder of footage for the moments worth putting in a reel.

    media reel scout footage/ picks/

Every clip is read once, eight times a second at a small size (`look`), and split where it cuts
(`video.cuts`). Faces are looked for twice a second, when the faces slot is set up. Each shot is then looked
at three seconds at a time, half a second apart, and each stretch is graded on five things:

| Grade | Counts for | Counts against |
| --- | --- | --- |
| look | a sharp picture, exposed so that most of it is neither black nor white | blur, a dark room, blown highlights |
| light | colour, warm low light (golden hour, lamps), neon and stage light | a grey, washed-out picture |
| motion | a held camera, a smooth, steady move (a pan, a push, a gimbal walk), a sustained move one way (a ride, a turn), a face held in the frame while the world moves behind it (a selfie) | shaking, a whip pan, a lens covered or lost |
| subject | faces, more of them, and one big enough to read; or, with no one in it, a scene worth looking at (light and colour, texture, detail) | a blank wall |
| energy | movement in the picture once the camera's own is taken out: dancing, a crowd | a still room |

Sharpness, colour and energy are counted against the rest of the folder (a share of the stretches it beats),
so one camera's footage is not marked down for being another's. Light, exposure and steadiness are counted
as they are. Some stretches are left out whatever else they have, each with why: blurred, dark, blown out,
shaking, a whip pan, or nothing in the picture to look at (a floor, a wall, the inside of a pocket).
Shaking and a whip pan are not held against a face held in the frame or a sustained move: those are meant.

The best stretch of each shot is kept, and more of a long one, never two that overlap. They are ranked by
grade with variety weighed in: a moment that looks like one already ranked above it (`alike`), or comes
from a clip already used, waits its turn. What is written in the folder:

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
#: A moment's length, and how far apart they are tried, in seconds.
MOMENT, STRIDE = 3.0, 0.5
#: The shortest shot worth a moment.
SHORTEST = 1.0
#: How many moments a shot may give: one, and one more for each this many seconds of it.
MORE_EVERY = 8.0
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
    """A film the engine made, not footage: a reel or a short with its script beside it (`.reel`, `.conv`),
    one with a small copy beside it (`--preview`), or that small copy."""
    if path.stem.endswith(".small"):
        return True
    return any((path.parent / f"{path.stem}{ending}").exists() for ending in (".reel", ".conv", ".small.mp4"))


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


def shown_size(path: str | Path, probe: Any) -> tuple[int, int]:
    """The picture's size as it is shown: a phone's video stored sideways with a quarter turn is tall."""
    width, height = int(probe.width), int(probe.height)
    try:
        told = json.loads(ffmpeg.run(ffmpeg.FFPROBE, "-v", "quiet", "-print_format", "json", "-select_streams",
                                     "v:0", "-show_streams", path).stdout)
        stream = (told.get("streams") or [{}])[0]
        turn = stream.get("tags", {}).get("rotate")
        for side in stream.get("side_data_list") or []:
            if "rotation" in side:
                turn = side["rotation"]
        if turn is not None and int(float(turn)) % 180:
            return height, width
    except (ffmpeg.FfmpegError, ValueError, json.JSONDecodeError):
        pass
    return width, height


def read(path: str | Path, *, finder: Any = None, rate: float = RATE) -> dict[str, Any]:
    """One clip looked at: its size and rate, where it cuts, and a sample for each frame looked at (what
    `look.still` and `look.step` measure, and the faces seen, twice a second)."""
    from PIL import Image

    from ..video import cuts as cutter
    from ..video import pixels
    from . import look

    probe = ffmpeg.probe(path)
    if probe is None or probe.medium != "video" or not probe.width or not probe.height:
        raise ScoutError(f"{Path(path).name} is not a video that can be read")
    width, height = shown_size(path, probe)
    scale = FACE_SIDE / max(width, height)
    big = (max(2, round(width * scale / 4) * 4), max(2, round(height * scale / 4) * 4))
    samples: list[dict[str, Any]] = []
    before: list[Any] = [None]

    def frames() -> Iterator[Any]:
        for index, raw in enumerate(ffmpeg.frames(path, fps=rate, size=big, hardware=True)):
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
    return {"file": str(Path(path).expanduser().resolve()), "size": [width, height], "fps": probe.fps or 0.0,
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
    """The faces in a frame as [middle x, middle y, height], shares of the frame."""
    found = faces_of(finder, picture)
    return [[round(float(f.x + f.w / 2), 4), round(float(f.y + f.h / 2), 4), round(float(f.h), 4)]
            for f in found if f.score >= SURE_FACE]


def stretches(clip: dict[str, Any], rate: float = RATE) -> list[dict[str, Any]]:
    """Every MOMENT-long stretch of each shot of a clip, STRIDE apart, measured (`measure`)."""
    samples = clip["samples"]
    if not samples:
        return []
    end = len(samples) / rate
    edges = [0.0, *[c for c in clip["cuts"] if 0 < c < end], end]
    out = []
    for shot, (a, b) in enumerate(zip(edges, edges[1:])):
        if b - a < SHORTEST:
            continue
        span = min(MOMENT, b - a)
        start = a
        while start + span <= b + 1e-6:
            first, last = round(start * rate), min(len(samples), round((start + span) * rate))
            measured = measure(samples[first:last], rate, tall=clip["size"][1] / clip["size"][0])
            measured.update({"shot": shot, "start": round(start, 3), "end": round(start + span, 3),
                             "shot_start": round(a, 3), "shot_end": round(b, 3)})
            out.append(measured)
            start += STRIDE
    return out


def measure(samples: Sequence[dict[str, Any]], rate: float = RATE, *, tall: float = 9 / 16) -> dict[str, Any]:
    """What a run of samples shows, as single numbers: the middle of each still measure, how the camera
    moved (its speed and how far it strayed from a smooth path, in frame widths a second, and the share of
    frames where the move was lost), and the faces. `tall` is the picture's height over its width, so that an
    up-and-down move is counted in frame widths too."""
    def middle(key: str) -> float:
        return float(statistics.median(s[key] for s in samples))

    vx = [s["dx"] * rate for s in samples[1:]]
    vy = [s["dy"] * rate * tall for s in samples[1:]]
    smooth_x, smooth_y = _smooth(vx), _smooth(vy)
    shake = math.sqrt(statistics.fmean([(a - b) ** 2 + (c - d) ** 2
                                        for a, b, c, d in zip(vx, smooth_x, vy, smooth_y)])) if vx else 0.0
    speed = statistics.median(math.hypot(a, b) for a, b in zip(smooth_x, smooth_y)) if vx else 0.0
    lost = statistics.fmean(1.0 if s["sure"] < LOST_SURE else 0.0 for s in samples[1:]) if vx else 0.0
    looked = [s["faces"] for s in samples if "faces" in s]
    counts = [len([f for f in faces if f[2] >= SMALLEST_FACE]) for faces in looked]
    biggest = [max((f[2] for f in faces), default=0.0) for faces in looked]
    middles = [f[0] for faces in looked for f in faces if f[2] >= SMALLEST_FACE]
    # A face held in the frame: the biggest, big enough, in most looks, and how far it wanders.
    held = [max(faces, key=lambda f: f[2]) for faces in looked if faces and max(f[2] for f in faces) >= HELD_FACE]
    wander = (math.hypot(statistics.pstdev([f[0] for f in held]), statistics.pstdev([f[1] for f in held]))
              if len(held) > 1 else 1.0)
    # How much of the camera's move keeps one direction (1: a pan, a push, a turn; near 0: back and forth).
    pace = statistics.fmean(math.hypot(a, b) for a, b in zip(vx, vy)) if vx else 0.0
    aim = math.hypot(statistics.fmean(vx), statistics.fmean(vy)) / pace if vx and pace > 1e-9 else 0.0
    columns = [statistics.fmean(c) for c in zip(*(s["columns"] for s in samples))] if samples[0].get("columns") else []
    best = max(range(len(samples)), key=lambda k: samples[k]["sharp"] - (2.0 if samples[k]["sure"] < LOST_SURE else 0.0)
               - abs(k - len(samples) / 2) / (len(samples) * 4))
    return {
        "bright": round(middle("bright"), 2), "dark": round(middle("dark"), 4), "clipped": round(middle("clipped"), 4),
        "sharp": round(middle("sharp"), 4), "colour": round(middle("colour"), 3), "warm": round(middle("warm"), 4),
        "neon": round(middle("neon"), 4), "detail": round(middle("detail"), 3),
        "change": round(middle("change"), 4), "shake": round(shake, 4), "speed": round(speed, 4),
        "lost": round(lost, 3), "looked": bool(looked), "pace": round(pace, 4), "aim": round(aim, 3),
        "held": round(len(held) / len(looked), 3) if looked else 0.0, "wander": round(wander, 4),
        "faces": float(statistics.median(counts)) if counts else 0.0,
        "face": round(float(statistics.median(biggest)), 4) if biggest else 0.0,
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
HELD_FACE, HELD_SHARE, HELD_WANDER = 0.15, 0.8, 0.18
#: A move this fast (frame widths a second) that keeps one direction this much is sustained and meant: a pan
#: with someone, a ride, a turn: not a whip pan unless faster than WHIP twice over, or the picture is lost
#: half the time.
SUSTAINED, SUSTAINED_AIM = 0.1, 0.75


def _smooth(values: Sequence[float], reach: int = 3) -> list[float]:
    """Each value as the mean of those within `reach` of it: the path a steady hand would have taken."""
    out = []
    for k in range(len(values)):
        near = values[max(0, k - reach): k + reach + 1]
        out.append(sum(near) / len(near))
    return out


def grade(stretch: dict[str, Any], against: dict[str, Sequence[float]]) -> dict[str, Any]:
    """A stretch's grades (each 0 to 1), its overall grade, what it shows and, when it is left out, why.
    `against` holds every stretch's sharpness, colour and energy in the folder, sorted, to count these by."""
    def share(key: str) -> float:
        values = against.get(key) or []
        return bisect.bisect_left(values, stretch[key]) / len(values) if values else 0.5

    shows: list[str] = []
    why: list[str] = []
    sharp = min(max((stretch["sharp"] - BLURRED) / 1.0, 0.0), 1.0)
    focus = 0.5 * sharp + 0.5 * share("sharp")
    bright = stretch["bright"]
    exposure = 1.0 if 60 <= bright <= 190 else max(0.0, (bright - 25) / 35 if bright < 60 else (240 - bright) / 50)
    if bright < 60 and stretch["neon"] > 0:
        exposure = max(exposure, min(1.0, stretch["neon"] * 12))
    exposure = max(0.0, exposure - max(0.0, stretch["clipped"] - 0.08) * 1.5)
    look_grade = 0.55 * focus + 0.45 * exposure
    lit = min(1.0, stretch["warm"] * 3.0 + stretch["neon"] * 8.0)
    light = 0.6 * share("colour") + 0.4 * lit
    if stretch["warm"] >= 0.12:
        shows.append("golden light" if bright >= 95 else "warm light")
    if stretch["neon"] >= 0.08:
        shows.append("neon")
    if stretch["colour"] >= 45 and not shows:
        shows.append("colourful")
    steady = min(max(1.0 - stretch["shake"] / SHAKY, 0.0), 1.0)
    moving = MOVE[0] <= stretch["speed"] <= MOVE[1] and stretch["shake"] < SHAKY * 0.5
    # Meant motion: a face held in the frame while the world moves behind it, or a sustained move one way.
    held = stretch.get("held", 0.0) >= HELD_SHARE and stretch.get("wander", 1.0) <= HELD_WANDER
    sustained = (stretch.get("pace", 0.0) >= SUSTAINED and stretch.get("aim", 0.0) >= SUSTAINED_AIM
                 and stretch["speed"] < 2 * WHIP and stretch["lost"] < 0.5)
    # The camera itself moving, as against the picture changing because what is in it moves.
    camera = stretch["speed"] >= 0.3 or stretch["shake"] >= SHAKY * 0.5
    motion = steady * (1.0 - stretch["lost"]) * 0.8 + (0.2 if moving else 0.1 * steady)
    if moving:
        shows.append("smooth move")
    elif held and not steady >= 0.75:
        shows.append("moving with a face")
    elif sustained and not steady >= 0.75:
        shows.append("sustained move")
    elif steady >= 0.75 and stretch["speed"] < MOVE[0]:
        shows.append("steady")
    if held or sustained:
        motion = max(motion, 0.7)
    elif not camera:
        # A held camera on something that moves: the lost frames are the subject's, not the camera's.
        motion = max(motion, 0.8 * steady)
    faces = stretch["faces"]
    # Something to look at with no one in it: light and colour, texture, detail (decks, ceilings, water).
    scene = 0.5 * light + 0.25 * share("detail") + 0.25 * share("sharp")
    if stretch["looked"]:
        people = min(1.0, (0.15 if faces >= 1 else 0.0) + 0.15 * faces + (0.3 if stretch["face"] >= BIG_FACE else 0.0))
        if faces >= 1:
            many = max(1, round(faces))
            shows.append(f"{many} face{'s' if many != 1 else ''}" if many < 4 else "a crowd")
        if stretch["face"] >= BIG_FACE:
            shows.append("a face close")
    else:
        people = 0.5
    subject = max(people, SCENE * scene)
    if stretch["face"] < BIG_FACE and (faces < 1 or faces >= 4) and share("detail") >= 0.4:
        shows.append("wide")
    energy = share("change")
    if energy >= 0.8 and faces >= 1:
        shows.append("lively")
    # What leaves a stretch out, whatever else it has.
    if stretch["sharp"] < BLURRED:
        why.append("blurred")
    if bright < TOO_DARK and stretch["neon"] < 0.02:
        why.append("too dark")
    if stretch["clipped"] >= BLOWN:
        why.append("blown out")
    if stretch["shake"] >= SHAKY and not (held or sustained):
        why.append("shaking")
    if (stretch["speed"] >= 2 * WHIP or (stretch["speed"] >= WHIP and not (held or sustained))
            or (stretch["lost"] >= LOST_SHARE and camera and not (held or sustained))):
        why.append("whip pan or lost picture")
    if stretch["detail"] < EMPTY and faces < 1:
        why.append("nothing in it (a floor, a wall, a pocket)")
    grades = {"look": look_grade, "light": light, "motion": motion, "subject": subject, "energy": energy}
    total = sum(WEIGHTS[k] * v for k, v in grades.items())
    if why:
        total *= 0.3
    return {"grades": {k: round(v, 3) for k, v in grades.items()}, "score": round(total, 4), "shows": shows,
            "why_not": why}


def moments(stretched: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The best stretches of each shot that do not overlap: the best, and one more for each MORE_EVERY seconds
    of the shot, each at least two thirds as good as the best."""
    by_shot: dict[int, list[dict[str, Any]]] = {}
    for s in stretched:
        by_shot.setdefault(s["shot"], []).append(s)
    out = []
    for shot in by_shot.values():
        ranked = sorted(shot, key=lambda s: -s["score"])
        most = 1 + int((shot[0]["shot_end"] - shot[0]["shot_start"]) // MORE_EVERY)
        kept: list[dict[str, Any]] = []
        for s in ranked:
            if len(kept) >= most:
                break
            if kept and s["score"] < ranked[0]["score"] * 2 / 3:
                break
            if all(s["end"] <= k["start"] or s["start"] >= k["end"] for k in kept):
                kept.append(s)
        out += kept
    return out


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
    clips = []
    for number, path in enumerate(files, start=1):
        say(f"[{number}/{len(files)}] {path.name}")
        try:
            clips.append(read(path, finder=finder))
        except (ScoutError, ffmpeg.FfmpegError) as error:
            notes.append(f"{path.name}: {error}")
    found = scored(clips)
    ranked = rank(found)
    told = {"folders": [str(Path(f).expanduser()) for f in folders], "faces": finder is not None,
            "clips": [{"file": c["file"], "size": c["size"], "fps": c["fps"], "seconds": c["seconds"],
                       "cuts": c["cuts"]} for c in clips],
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
    """Every clip's stretches graded against the whole folder's, and the moments kept from each shot."""
    every: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for clip in clips:
        for s in stretches(clip):
            every.append((clip, s))
    against = {key: sorted(s[key] for _, s in every) for key in ("sharp", "colour", "change", "detail")}
    found = []
    for clip, s in every:
        s.update(grade(s, against))
        s.update({"file": clip["file"], "size": clip["size"], "fps": clip["fps"]})
    by_clip: dict[str, list[dict[str, Any]]] = {}
    for clip, s in every:
        by_clip.setdefault(clip["file"], []).append(s)
    for stretched in by_clip.values():
        found += moments(stretched)
    return found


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
             "The best first, with variety weighed in. Grades are 0 to 1: look (sharp, exposed), light (colour, "
             "warm or neon), motion (steady, a smooth move, or moving with a face), subject (faces, or a scene "
             "worth looking at with no one in it), energy (movement in the picture).",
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
