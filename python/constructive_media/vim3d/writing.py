"""A Vim3D scene written from a prompt, by the engine's own text model: retrieval for 3D.

    media scene "a glowing orb climbs a spiral staircase; every step turns to watch it" stairs.vim3d
    media draw stairs.vim3d out/ --frames 0-149 --video --renderer blender

The model is never asked to remember Vim3D. Before it writes, the engine puts in front of it:

- the language as it is: the command table the `vim3d` found prints (`vim3d --commands`), so the model
  is told the commands, their arguments and what each needs, never a stale copy;
- the rules that most often go wrong (the current object, `s Cam0`, sizes, set-or-turned animation);
- the scenes from the library most like the prompt, whole, as worked examples: found by the
  embedding slot when there is one, else by the words they share. The library is the scenes beside
  this file, and any `.vim3d` file in the folders the `library` setting names, so it grows with the
  scenes worth keeping. A scene's opening comment says what it is; that is what it is found by.

Then it checks what was written, and hands every problem back to be fixed, until the scene is clean or
the attempts run out:

1. `curve` lines are written out as Vim3D points (below);
2. `vim3d --check` names every mistake by its line;
3. Vim3D exports a few of its frames, and the engine works out how much of the scene the camera sees
   on each: a scene the camera does not see is sent back like a mistake.

Vim3D has no arithmetic, so a curve with many points is long to write by hand. A model writes one line:

    curve NAME line X1 Y1 Z1 X2 Y2 Z2 POINTS [ease in|out|inout]
    curve NAME circle CX CY CZ R POINTS [from DEG to DEG]          (in the floor's plane, x and z)
    curve NAME helix CX CY CZ R HEIGHT TURNS POINTS                (up from CY, about the vertical)

and the engine writes the points, between `begin draw` and `end`, named NAME, with the line above as a
comment. The scene it saves is plain Vim3D, which Vim3D, `media draw` and Blender all take as it is.

What it needs: the `text` slot (a chat-completions server; a small local model will do), and a `vim3d`
that checks scenes (`vim3d --check`). The `embedding` slot is used when there is one.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..settings import Settings
from .. import scratch

LIBRARY = Path(__file__).with_name("library")
STAGE = Path(__file__).with_name("stage.vim3d")
#: How often a long answer is said to be still coming, in seconds.
EVERY_S = 10.0
#: How much of the scene the camera must see on its last frame (things may wait out of sight before then).
SEEN = 0.5

RULES = """\
- One command a line, words split by spaces. A comment is a whole line starting with #. Names have no spaces.
- Most commands act on the CURRENT object: add, file, begin draw ... end and curve make the new thing current.
  Name a thing straight after making it (name NAME), then set it. s NAME goes back to something by name.
- The camera already exists and is called Cam0. Set it up with: s Cam0, then position X Y Z, camera lookat X Y Z,
  up 0 1 0, fovy DEG (30 to 45 looks natural), zfar 3000. Never add a camera called Cam0.
- y is up. A cube is 10 units from its corner at the origin to (10, 10, 10). A sphere's radius is 10 unless given
  (add sphere 4). From a camera at negative z, positive x is on the LEFT. m X Y Z moves BY; position X Y Z puts AT.
- Light it: at least one add light with diffuse 1 1 1 1 and light atten 1 0 0 (lights fade with distance
  otherwise). Give objects an ambient colour so their shadowed sides are not black. view bgcolor R G B for behind.
- Colours are four numbers 0 to 1: diffuse R G B A, ambient R G B A, specular R G B A, emission R G B A.
- Motion is set up once and acts every frame:
  - path OBJ CURVE moves OBJ along CURVE's points, ONE POINT A FRAME, round again at the end. To play a curve once
    from frame START and hold its last point: path OBJ CURVE 0 0 0 1 -START START END with END = START + POINTS - 1,
    and put OBJ at the curve's first point beforehand (position X Y Z) so it waits there.
  - lookat OBJ TARGET turns OBJ (or the camera Cam0) to face TARGET every frame; children lookat TARGET does it for
    every copy made by copy.
  - copy THING CURVE align geo puts a copy of THING on every point of CURVE (each copy keeps THING's own offset).
  - ref REF PARAM TARGET PARAM 1 SCALE OFFSET makes TARGET's PARAM = SCALE * REF's PARAM + OFFSET every frame.
    PARAMs: tx ty tz (where), diffr diffg diffb (colour 0 to 1).
  - at FRAME COMMAND runs a command on that frame (needs the first line vim3d 2).
- Do not write record, export or quit: the engine decides those.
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
    found = [STAGE, *sorted(LIBRARY.glob("*.vim3d"))]
    for folder in folders:
        found += sorted(Path(folder).expanduser().glob("*.vim3d"))
    examples = []
    for path in found:
        text = path.read_text(encoding="utf-8")
        about = " ".join(line.lstrip("# ").strip() for line in _opening(text))
        examples.append(Example(path, about or path.stem.replace("-", " "), text))
    return examples


def _opening(text: str) -> list[str]:
    """The comment a scene opens with, after a version line."""
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and lines[0].strip().startswith("vim3d "):
        lines = lines[1:]
    head = []
    for line in lines:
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
    """The scene with each `curve` line written out as Vim3D points, the line kept above them as a comment."""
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
                f"name {name}"]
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


def seen(exported: dict[str, Any], *, aspect: float) -> list[float]:
    """For each frame of a Vim3D export, the share of its drawn objects whose middles the camera sees."""
    nodes = exported.get("nodes") or []
    middles = {}
    for index, node in enumerate(nodes):
        corners = [p for part in node.get("mesh") or [] for p in _triples(part.get("positions") or [])]
        if corners:
            middles[index] = tuple(sum(c[i] for c in corners) / len(corners) for i in range(3))
    shares = []
    for sample in exported.get("samples") or []:
        if not middles:
            shares.append(0.0)
            continue
        worlds: list[list[float] | None] = []
        for index, node in enumerate(nodes):
            local = sample["matrices"][index]
            parent = node.get("parent", -1)
            worlds.append(local if parent is None or parent < 0 else _times(worlds[parent], local))
        inside = 0
        for index, middle in middles.items():
            where = _apply(worlds[index], middle)
            if _in_view(where, sample, aspect, (exported.get("camera") or {}).get("zfar", 500.0)):
                inside += 1
        shares.append(inside / len(middles))
    return shares


def _triples(flat: Sequence[float]) -> list[tuple[float, float, float]]:
    return [(flat[i], flat[i + 1], flat[i + 2]) for i in range(0, len(flat) - 2, 3)]


def _times(a: Sequence[float], b: Sequence[float]) -> list[float]:
    """Two column-major 4x4 matrices multiplied."""
    return [sum(a[r + 4 * k] * b[k + 4 * c] for k in range(4)) for c in range(4) for r in range(4)]


def _apply(m: Sequence[float], p: Sequence[float]) -> tuple[float, float, float]:
    return tuple(m[r] * p[0] + m[r + 4] * p[1] + m[r + 8] * p[2] + m[r + 12] for r in range(3))  # type: ignore


def _in_view(point: Sequence[float], sample: dict[str, Any], aspect: float, far: float) -> bool:
    eye, focus = sample.get("eye", [0, 0, -10]), sample.get("focus", [0, 0, 0])
    up = sample.get("up", [0, 1, 0])
    ahead = [f - e for f, e in zip(focus, eye)]
    size = math.sqrt(sum(v * v for v in ahead)) or 1.0
    ahead = [v / size for v in ahead]
    side = [ahead[1] * up[2] - ahead[2] * up[1], ahead[2] * up[0] - ahead[0] * up[2], ahead[0] * up[1] - ahead[1] * up[0]]
    size = math.sqrt(sum(v * v for v in side)) or 1.0
    side = [v / size for v in side]
    top = [side[1] * ahead[2] - side[2] * ahead[1], side[2] * ahead[0] - side[0] * ahead[2],
           side[0] * ahead[1] - side[1] * ahead[0]]
    rel = [p - e for p, e in zip(point, eye)]
    depth = sum(r * a for r, a in zip(rel, ahead))
    if not 0.01 < depth < far:
        return False
    half = math.tan(math.radians(float(sample.get("fovy", 45))) / 2)
    across = sum(r * s for r, s in zip(rel, side)) / (depth * half * aspect)
    upward = sum(r * t for r, t in zip(rel, top)) / (depth * half)
    return abs(across) <= 1.0 and abs(upward) <= 1.0


def write(
    prompt: str, target: str | Path, *, frames: int = 150, fps: int = 30, aspect: float = 16 / 9, attempts: int = 4,
    examples: int = 3, writer: Any = None, embedder: Any = None, program: str | Path | None = None,
    folders: Sequence[Path] = (), music: bool = False, settings: Settings | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Write a Vim3D scene for `prompt` at `target`, checked by Vim3D, and say how it went."""
    from .. import text
    from . import Vim3D, abilities

    if not prompt.strip():
        raise SceneWriteError("say what the scene is to be")
    if frames <= 0 or attempts <= 0:
        raise SceneWriteError("frames and attempts are numbers above 0")
    settings = settings or Settings.from_env()
    target = Path(target).expanduser()
    from . import _Failed

    try:
        vim3d = Path(program).expanduser().resolve() if program else Vim3D(settings=settings).binary(
            Vim3D(settings=settings).render_options()["binary"])
    except _Failed as failed:
        raise SceneWriteError(str(failed)) from None
    able = abilities(vim3d)
    if not able["check"]:
        raise SceneWriteError(f"{vim3d} cannot check scenes (vim3d --check): build a newer Vim3D")
    table = subprocess.run([str(vim3d), "--commands"], capture_output=True, text=True, timeout=30).stdout.strip()
    writer = writer if writer is not None else text.writer(settings=settings)
    if embedder is None:
        try:
            embedder = text.embedder(settings=settings)
        except Exception:
            embedder = None
    chosen = closest(prompt, library(folders), examples, embedder=embedder)
    brief = _brief(prompt, table, chosen, frames, fps, music)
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
        answer = "".join(pieces)
        written = _scene_in(answer)
        problems: list[str] = []
        try:
            scene = expand(written)
        except SceneWriteError as error:
            problems = [str(error)]
            scene = None
        if scene is not None:
            problems = _check(vim3d, scene, target, frames if music else 0, settings=settings)
        shares: list[float] = []
        if scene is not None and not problems and able["no_window"]:
            shares = _looked(vim3d, scene, target, frames, aspect, music, settings=settings)
            if not shares:
                problems = ["Vim3D could not export the scene to see what the camera sees: check that it runs to "
                            "the end (no quit, no endless curve) and that the camera is set up"]
            elif shares[-1] < SEEN or max(shares) == 0:
                frames_seen = ", ".join(f"{round(100 * s)}%" for s in shares)
                problems = [f"the camera sees too little of the scene: at the start, middle and end it sees "
                            f"{frames_seen} of the objects. Move or turn the camera (s Cam0, position, camera lookat, "
                            "fovy) so the scene is in view, the whole of it by the end"]
        told["attempts"].append({"attempt": attempt, "seconds": round(time.perf_counter() - began, 1),
                                 "problems": problems, "seen": [round(s, 2) for s in shares]})
        if progress:
            progress(f"attempt {attempt}: " + (f"{len(problems)} problem(s): {problems[0]}" if problems else "clean"))
        if scene is not None and not problems:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(scene, encoding="utf-8")
            told["status"] = "done"
            return told
        asked = (brief + "\n\nYour last scene was:\n```vim3d\n" + written.strip() + "\n```\n\nIt has these "
                 "problems; write the whole scene again with them fixed:\n- " + "\n- ".join(problems))
    told["status"] = "failed"
    last = scene if scene is not None else written
    if last.strip():
        kept = target.with_suffix(".unchecked.vim3d")
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(last, encoding="utf-8")
        told["kept"] = str(kept)
    return told


def _brief(prompt: str, table: str, chosen: Sequence[Example], frames: int, fps: int, music: bool) -> str:
    shown = "\n\n".join(f"Example: {e.path.name}\n```vim3d\n{e.text.strip()}\n```" for e in chosen)
    return (
        "You write scenes for Vim3D, a plain-text 3D scene language. Answer with the whole scene inside one "
        "```vim3d fence and nothing else.\n\n"
        f"The scene runs {frames} frames at {fps} frames a second ({frames / fps:.1f} s). Make the motion fill it.\n\n"
        f"Rules:\n{RULES}\n{CURVES}\n{MUSIC if music else ''}\nEvery command Vim3D knows (use only these, with these arguments):\n{table}\n\n"
        f"Scenes like the one asked for, to learn from (not to copy):\n\n{shown}\n\n"
        f"Write this scene:\n{prompt.strip()}\n"
    )


def _scene_in(answer: str) -> str:
    fenced = re.findall(r"```(?:vim3d)?\s*\n(.*?)```", answer, flags=re.S)
    return (max(fenced, key=len) if fenced else answer).strip() + "\n"


def _with_channels(scene: str, folder: Path, frames: int) -> tuple[str, int]:
    """The scene with stand-in music channels loaded before it, as media visualize loads the real ones."""
    lines = []
    for name in CHANNELS:
        held = folder / f"{name}.chan"
        held.write_text("".join(f"{k} {0.5 + 0.5 * math.sin(k / 5):.4f}\n" for k in range(frames)), encoding="utf-8")
        lines += [f"load channel {held}", f"name {name}"]
    # A version line has to stay first.
    first, _, rest = scene.partition("\n")
    if first.strip().startswith("vim3d "):
        return "\n".join([first, *lines, rest]), len(lines)
    return "\n".join([*lines, scene]), len(lines)


def _check(vim3d: Path, scene: str, target: Path, music_frames: int = 0, *,
           settings: Settings | None = None) -> list[str]:
    """Vim3D's own check of the scene, run from where it will be saved (paths are read from there)."""
    folder = target.parent if target.parent.is_dir() else Path.cwd()
    added = 0
    with scratch.folder("vim3d-music", settings=settings) as stand:
        if music_frames:
            scene, added = _with_channels(scene, Path(stand), music_frames)
        return _checked(vim3d, scene, folder, added)


def _checked(vim3d: Path, scene: str, folder: Path, added: int) -> list[str]:
    # In the scene's own folder, not in scratch: Vim3D reads the paths a scene names from where the scene is.
    with tempfile.NamedTemporaryFile("w", suffix=".vim3d", dir=folder, delete=False, encoding="utf-8") as held:
        held.write(scene)
    try:
        ran = subprocess.run([str(vim3d), "--check", held.name], cwd=folder, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return ["vim3d --check took longer than 60 s"]
    finally:
        Path(held.name).unlink(missing_ok=True)
    out = []
    if ran.returncode not in (0, 2):
        return [f"vim3d --check stopped (exit {ran.returncode}) without saying why"]
    for line in (ran.stderr + ran.stdout).splitlines():
        line = line.replace(held.name, "scene").replace(Path(held.name).name, "scene")
        if not line.strip() or re.match(r"^.*scene: (fine|\d+ problems?)$", line.strip()):
            continue
        # Lines numbered as in the scene written, not counting the stand-in channels put before it.
        found = re.match(r"^scene:(\d+):(.*)$", line)
        if found and added:
            line = f"scene:{max(1, int(found.group(1)) - added)}:{found.group(2)}"
        out.append(line)
    if ran.returncode == 2 and not out:
        return ["vim3d --check found problems but did not name them"]
    return out


def _looked(vim3d: Path, scene: str, target: Path, frames: int, aspect: float, music: bool = False, *,
            settings: Settings | None = None) -> list[float]:
    """How much of the scene the camera sees at its first, middle and last frames, from Vim3D's export."""
    folder = target.parent if target.parent.is_dir() else Path.cwd()
    with scratch.folder("vim3d-look", settings=settings) as work:
        if music:
            scene, _ = _with_channels(scene, Path(work), frames)
        written = Path(work) / "look.json"
        run = Path(work) / "look.vim3d"
        run.write_text(scene + f"\nexport {written} {frames} quit\n", encoding="utf-8")
        try:
            subprocess.run([str(vim3d), "--no-window", str(run)], cwd=folder, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            return []
        if not written.is_file():
            return []
        exported = json.loads(written.read_text(encoding="utf-8"))
    samples = exported.get("samples") or []
    keep = sorted({0, len(samples) // 2, len(samples) - 1}) if samples else []
    exported["samples"] = [samples[k] for k in keep]
    return seen(exported, aspect=aspect)

