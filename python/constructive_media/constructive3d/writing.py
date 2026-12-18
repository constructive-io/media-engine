"""A Constructive3D scene written from a prompt, by the engine's own text model: retrieval for 3D.

    media scene "a glowing orb climbs a spiral staircase while the camera circles" stairs.c3d
    media draw stairs.c3d out/ --frames 0-149 --video

The model is never asked to remember Constructive3D. Before it writes, the engine puts in front of it:

- the rules that most often go wrong (the current object, the camera, sizes, set-or-turned animation);
- the scenes from the library most like the prompt, whole, as worked examples: found by the
  embedding slot when there is one, else by the words they share. The library is the scenes beside
  this file, and any `.c3d` file in the folders the `library` setting names, so it grows with the
  scenes worth keeping. A scene's opening comment says what it is; that is what it is found by.

Then it checks what was written, and hands every problem back to be fixed, until the scene is clean or
the attempts run out:

1. `curve` lines are written out as points (below);
2. `constructive-3d check` names every mistake by its line;
3. `constructive-3d eval` works out a few of its frames, and the engine works out how much of the scene
   the camera sees on each: a scene the camera does not see is sent back like a mistake.

A curve with many points is long to write by hand. A model writes one line:

    curve NAME line X1 Y1 Z1 X2 Y2 Z2 POINTS [ease in|out|inout]
    curve NAME circle CX CY CZ R POINTS [from DEG to DEG]          (in the floor's plane, x and z)
    curve NAME helix CX CY CZ R HEIGHT TURNS POINTS                (up from CY, about the vertical)

and the engine writes the points, between `begin draw` and `end`, named NAME and not drawn, with the line
above as a comment. The scene it saves is plain Constructive3D, which `constructive-3d` and `media draw` take as it is.

What it needs: the `text` slot (a chat-completions server; a small local model will do), and the
`constructive-3d` program. The `embedding` slot is used when there is one.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..settings import Settings
from .. import scratch

LIBRARY = Path(__file__).with_name("library")
STAGE = Path(__file__).with_name("stage.c3d")
#: How often a long answer is said to be still coming, in seconds.
EVERY_S = 10.0
#: How much of the scene the camera must see on its last frame (things may wait out of sight before then).
SEEN = 0.5

RULES = """\
- One command a line, words split by spaces. A comment is a whole line starting with #. Names have no spaces.
- Most commands act on the CURRENT object: add, begin draw ... end and curve make the new thing current.
  Name a thing straight after making it (name NAME), then set it. select NAME goes back to something by name.
- Things to add: add cube, add sphere R, add grid NX NZ SPACING (a floor of points), add light, add geo (an empty
  thing to look at or to parent).
- The camera already exists and is called Cam0. Set it up with: select Cam0, then position X Y Z,
  camera lookat X Y Z, up 0 1 0, fovy DEG (30 to 45 looks natural), zfar 3000. Never add a camera called Cam0.
- y is up. A cube is 10 units from its corner at the origin to (10, 10, 10). A sphere's radius is 10 unless given
  (add sphere 4). translate X Y Z moves BY; position X Y Z puts AT; scale X Y Z; rotate DEG X Y Z.
- Light it: at least one add light with diffuse 1 1 1 1, light directional and light intensity 3, turned to shine
  down and across with rotate (a directional light shines along its own -z: rotate -40 1 0 0 tips it down, then
  rotate DEG 0 1 0 turns it round). A light without light directional is a point that fades fast with distance.
  Give objects an ambient colour so their shadowed sides are not black. view bgcolor R G B for behind.
- Colours are four numbers 0 to 1: diffuse R G B A, ambient R G B A, specular R G B A, emission R G B A.
- Motion is set up once and acts every frame:
  - path OBJ CURVE moves OBJ along CURVE's points, ONE POINT A FRAME, round again at the end. To play a curve once
    from frame START and hold its last point: path OBJ CURVE 0 0 0 "clamp($F - START, 0, POINTS - 1)" ($F is the
    frame).
  - lookat OBJ TARGET turns OBJ (or the camera Cam0) to face TARGET every frame.
  - ref REF PARAM TARGET PARAM 1 SCALE OFFSET makes TARGET's PARAM = SCALE * REF's PARAM + OFFSET every frame.
    PARAMs: tx ty tz (where), diffr diffg diffb (colour 0 to 1).
  - at FRAME COMMAND runs a command on that frame.
- Do not write a version line, include, import or load: the scene is one file that stands alone.
"""

MUSIC = """This scene will be moved by music. These channels exist, one value a frame, already loaded by name: loudness,
bass, mid, treble, onset (high where a new sound starts), each 0 to 1, and travel (loudness added up, for turning).
Use them with register: register OBJ PARAM CHANNEL 1 SCALE OFFSET sets PARAM = SCALE * channel + OFFSET each frame
(tx ty tz, diffr diffg diffb, shine); for rx ry rz it turns OBJ by how much the channel changed, so register OBJ ry
travel 1 90 0 keeps it turning while there is sound.
"""
CHANNELS = ("loudness", "bass", "mid", "treble", "onset", "travel")

CURVES = """\
Curves: one line makes a curve of many points (the engine writes them out):
  curve NAME line X1 Y1 Z1 X2 Y2 Z2 POINTS [ease in|out|inout]
  curve NAME circle CX CY CZ R POINTS [from DEG to DEG]       (flat, in x and z, at height CY)
  curve NAME helix CX CY CZ R HEIGHT TURNS POINTS             (rising HEIGHT from CY about the vertical)
Use POINTS = the frames something should take to travel it, since a path moves one point a frame.
"""


class SceneWriteError(RuntimeError):
    """A scene could not be written from the prompt."""


@dataclass(frozen=True)
class Example:
    """A scene in the library: where it is, what it says it is, and all of it."""

    path: Path
    about: str
    text: str


def library(folders: Sequence[Path] = ()) -> list[Example]:
    """Every scene the library holds: the engine's own, then any in `folders`."""
    found = [STAGE, *sorted(LIBRARY.glob("*.c3d"))]
    for folder in folders:
        found += sorted(Path(folder).expanduser().glob("*.c3d"))
    examples = []
    for path in found:
        text = path.read_text(encoding="utf-8")
        about = " ".join(line.lstrip("# ").strip() for line in _opening(text))
        examples.append(Example(path, about or path.stem.replace("-", " "), text))
    return examples


def _opening(text: str) -> list[str]:
    """The comment a scene opens with."""
    head = []
    for line in (line for line in text.splitlines() if line.strip()):
        if not line.lstrip().startswith("#"):
            break
        head.append(line)
    return head


def closest(prompt: str, examples: Sequence[Example], count: int, *, embedder: Any = None) -> list[Example]:
    """The `count` examples most like the prompt: by embedding when there is an embedder, else by shared words."""
    if not examples or count <= 0:
        return []
    if embedder is not None:
        try:
            vectors = embedder.embed([e.about for e in examples])
            asked = embedder.embed([prompt], asking=True)[0]
            scored = [(_cosine(asked, v), e) for v, e in zip(vectors, examples)]
            return [e for _, e in sorted(scored, key=lambda s: -s[0])[:count]]
        except Exception:  # an embedding server that is not there: words will do
            pass
    words = set(_words(prompt))
    scored = [(len(words & set(_words(e.about))), e) for e in examples]
    return [e for _, e in sorted(scored, key=lambda s: -s[0])[:count]]


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 3]


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / size if size else 0.0


def expand(text: str) -> str:
    """The scene with each `curve` line written out as points, the line kept above them as a comment."""
    out = []
    for number, line in enumerate(text.splitlines(), start=1):
        words = line.split()
        if words[:1] != ["curve"]:
            out.append(line)
            continue
        try:
            name, points = words[1], _curve(words[2:])
        except (IndexError, ValueError) as error:
            raise SceneWriteError(f"line {number}: {line.strip()}: {error}") from None
        out += [f"# {line.strip()}", "begin draw", *(f"{x:.3f} {y:.3f} {z:.3f}" for x, y, z in points), "end",
                f"name {name}", "diffuse 0 0 0 0"]
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def _curve(words: Sequence[str]) -> list[tuple[float, float, float]]:
    shape, rest = words[0], list(words[1:])
    if shape == "line":
        x1, y1, z1, x2, y2, z2 = (float(v) for v in rest[:6])
        count = _count(rest[6])
        ease = rest[8] if len(rest) > 8 and rest[7] == "ease" else None
        if ease not in (None, "in", "out", "inout"):
            raise ValueError("ease is in, out or inout")
        points = []
        for k in range(count):
            u = k / (count - 1)
            u = (u * u if ease == "in" else 1 - (1 - u) ** 2 if ease == "out"
                 else u * u * (3 - 2 * u) if ease == "inout" else u)
            points.append((x1 + (x2 - x1) * u, y1 + (y2 - y1) * u, z1 + (z2 - z1) * u))
        return points
    if shape == "circle":
        cx, cy, cz, r = (float(v) for v in rest[:4])
        count = _count(rest[4])
        start, end = 0.0, 360.0 * (count - 1) / count
        if len(rest) >= 9 and rest[5] == "from" and rest[7] == "to":
            start, end = float(rest[6]), float(rest[8])
        return [(cx + r * math.cos(math.radians(start + (end - start) * k / (count - 1))), cy,
                 cz + r * math.sin(math.radians(start + (end - start) * k / (count - 1)))) for k in range(count)]
    if shape == "helix":
        cx, cy, cz, r, height, turns = (float(v) for v in rest[:6])
        count = _count(rest[6])
        return [(cx + r * math.cos(2 * math.pi * turns * k / (count - 1)), cy + height * k / (count - 1),
                 cz + r * math.sin(2 * math.pi * turns * k / (count - 1))) for k in range(count)]
    raise ValueError(f"a curve is a line, circle or helix, not {shape!r}")


def _count(word: str) -> int:
    count = int(word)
    if not 2 <= count <= 10_000:
        raise ValueError("a curve has from 2 to 10000 points")
    return count


def seen(snapshots: Sequence[dict[str, Any]], *, aspect: float) -> list[float]:
    """For each evaluated frame, the share of its drawn objects the camera sees, each by where it stands."""
    shares = []
    for snapshot in snapshots:
        objects = snapshot.get("objects") or []
        camera = next((o["camera"] for o in objects if o.get("kind") == "camera" and o.get("camera")), None)
        stood = [o["worldMatrix"][12:15] for o in objects if o.get("kind") == "geo" and o.get("visible", True)
                 and (o.get("geometry") is not None or o.get("proceduralGeometry") is not None)]
        if camera is None or not stood:
            shares.append(0.0)
            continue
        shares.append(sum(_in_view(where, camera, aspect) for where in stood) / len(stood))
    return shares


def _in_view(point: Sequence[float], camera: dict[str, Any], aspect: float) -> bool:
    ahead, top = camera["direction"], camera["up"]
    side = [ahead[1] * top[2] - ahead[2] * top[1], ahead[2] * top[0] - ahead[0] * top[2],
            ahead[0] * top[1] - ahead[1] * top[0]]
    rel = [p - e for p, e in zip(point, camera["position"])]
    depth = sum(r * a for r, a in zip(rel, ahead))
    if not float(camera.get("znear", 0.01)) < depth < float(camera.get("zfar", 1000.0)):
        return False
    half = math.tan(math.radians(float(camera.get("fovy", 45))) / 2)
    across = sum(r * s for r, s in zip(rel, side)) / (depth * half * aspect)
    upward = sum(r * t for r, t in zip(rel, top)) / (depth * half)
    return abs(across) <= 1.0 and abs(upward) <= 1.0


def write(
    prompt: str, target: str | Path, *, frames: int = 150, fps: int = 30, aspect: float = 16 / 9, attempts: int = 4,
    examples: int = 3, writer: Any = None, embedder: Any = None, program: str | Path | None = None,
    folders: Sequence[Path] = (), music: bool = False, settings: Settings | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Write a Constructive3D scene for `prompt` at `target`, checked by Constructive3D, and say how it went."""
    from .. import text
    from . import Constructive3D, _Failed

    if not prompt.strip():
        raise SceneWriteError("say what the scene is to be")
    if frames <= 0 or attempts <= 0:
        raise SceneWriteError("frames and attempts are numbers above 0")
    settings = settings or Settings.from_env()
    target = Path(target).expanduser()
    try:
        does = Constructive3D(settings=settings)
        found = does.binary(str(program) if program else does.render_options()["binary"])
    except _Failed as failed:
        raise SceneWriteError(str(failed)) from None
    writer = writer if writer is not None else text.writer(settings=settings)
    if embedder is None:
        try:
            embedder = text.embedder(settings=settings)
        except Exception:
            embedder = None
    chosen = closest(prompt, library(folders), examples, embedder=embedder)
    brief = _brief(prompt, chosen, frames, fps, music)
    told: dict[str, Any] = {"prompt": prompt, "scene": str(target), "frames": frames, "writer": writer.name,
                            "model": writer.model, "examples": [e.path.name for e in chosen], "attempts": []}
    asked, scene = brief, None
    for attempt in range(1, attempts + 1):
        began = time.perf_counter()
        if progress:
            progress(f"attempt {attempt}: asking {writer.model}")
        # As a conversation, which allows a long answer whatever a setting made for short ones says. A model
        # that thinks first can be quiet for a minute or more, so a clock beside it says it is still going.
        pieces: list[str] = []
        stop = threading.Event()

        def going(attempt: int = attempt, began: float = began) -> None:
            while not stop.wait(EVERY_S):
                written = sum(len(p) for p in pieces)
                progress(f"attempt {attempt}: {round(time.perf_counter() - began)} s, "
                         + (f"{written} characters written" if written else "the model is thinking"))

        clock = threading.Thread(target=going, daemon=True) if progress else None
        if clock:
            clock.start()
        try:
            for piece in text.reply(writer, [{"role": "user", "content": asked}], limit=16000):
                pieces.append(piece)
        finally:
            stop.set()
        written = _scene_in("".join(pieces))
        problems: list[str] = []
        shares: list[float] = []
        try:
            scene = expand(written)
        except SceneWriteError as error:
            problems = [str(error)]
            scene = None
        if scene is not None:
            problems, shares = _looked(found, scene, frames, fps, aspect, music, settings=settings)
        told["attempts"].append({"attempt": attempt, "seconds": round(time.perf_counter() - began, 1),
                                 "problems": problems, "seen": [round(s, 2) for s in shares]})
        if progress:
            progress(f"attempt {attempt}: " + (f"{len(problems)} problem(s): {problems[0]}" if problems else "clean"))
        if scene is not None and not problems:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(scene, encoding="utf-8")
            told["status"] = "done"
            return told
        asked = (brief + "\n\nYour last scene was:\n```c3d\n" + written.strip() + "\n```\n\nIt has these "
                 "problems; write the whole scene again with them fixed:\n- " + "\n- ".join(problems))
    told["status"] = "failed"
    last = scene if scene is not None else written
    if last.strip():
        kept = target.with_suffix(".unchecked.c3d")
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(last, encoding="utf-8")
        told["kept"] = str(kept)
    return told


def _brief(prompt: str, chosen: Sequence[Example], frames: int, fps: int, music: bool) -> str:
    shown = "\n\n".join(f"Example: {e.path.name}\n```c3d\n{e.text.strip()}\n```" for e in chosen)
    return (
        "You write scenes for Constructive3D, a plain-text 3D scene language. Answer with the whole scene inside "
        "one ```c3d fence and nothing else.\n\n"
        f"The scene runs {frames} frames at {fps} frames a second ({frames / fps:.1f} s). Make the motion fill it.\n\n"
        f"Rules (use only the commands named here and in the examples):\n{RULES}\n{CURVES}\n"
        f"{MUSIC if music else ''}\n"
        f"Scenes like the one asked for, to learn from (not to copy):\n\n{shown}\n\n"
        f"Write this scene:\n{prompt.strip()}\n"
    )


def _scene_in(answer: str) -> str:
    fenced = re.findall(r"```(?:c3d)?\s*\n(.*?)```", answer, flags=re.S)
    return (max(fenced, key=len) if fenced else answer).strip() + "\n"


def _looked(program: Path, scene: str, frames: int, fps: int, aspect: float, music: bool = False, *,
            settings: Settings | None = None) -> tuple[list[str], list[float]]:
    """The scene's problems, as its check and a look at its first, middle and last frames find them, and how
    much of it the camera sees on each."""
    from . import _Failed, beside, check, loaded

    with scratch.folder("constructive-3d-look", settings=settings) as work:
        folder = Path(work)
        held = folder / "scene.c3d"
        held.write_text(scene, encoding="utf-8")
        # Stand-in music channels loaded before it, as media visualize loads the real ones.
        run = beside(held, loaded({name: [0.5 + 0.5 * math.sin(k / 5) for k in range(frames)] for name in CHANNELS},
                                  folder) if music else [], folder)
        try:
            problems = check(program, held, run)
        except _Failed as failed:
            return [str(failed)], []
        if problems:
            return problems, []
        snapshots = []
        for frame in sorted({0, frames // 2, frames - 1}):
            try:
                ran = subprocess.run([str(program), "eval", str(run), "--frame", str(frame), "--fps", str(fps)],
                                     capture_output=True, text=True, timeout=120)
                snapshots.append(json.loads(ran.stdout))
            except (subprocess.TimeoutExpired, json.JSONDecodeError):
                return ["Constructive3D could not work out the scene's frames to see what the camera sees: check "
                        "that its motion can be evaluated and that the camera is set up"], []
    shares = seen(snapshots, aspect=aspect)
    if shares[-1] < SEEN or max(shares) == 0:
        frames_seen = ", ".join(f"{round(100 * s)}%" for s in shares)
        return [f"the camera sees too little of the scene: at the start, middle and end it sees {frames_seen} of "
                "the objects. Move or turn the camera (select Cam0, position, camera lookat, fovy) so the scene is "
                "in view, the whole of it by the end"], shares
    return [], shares
