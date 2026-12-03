"""Vim3D: scenes of text commands drawn in OpenGL, for quick previews, pictures moved by sound, and a way to Blender.

[Vim3D](https://github.com/pyramation/vim3d) (BSD-3-Clause) is a program of
its own, in C++ and OpenGL, built from its repository with `make`; the engine
installs none of it. A scene is the commands typed at its `:` prompt, one a
line, so a person and an agent write scenes the same way, and one line says a
whole relation: `copy g p align geo` lays copies along a curve, `children
lookat l00` turns each to face a light, `register ball ty bass 1 16 2` lifts
a ball with the bass. It draws hundreds of frames a second.

This fills three things, one program behind each:

- the `visuals` slot, as `vim3d`: `media visualize` hands it a recording's
  channels, which are loaded into the scene under their names (`loudness`,
  `bass`, `mid`, `treble`, `onset`, `travel`) and move what is registered to
  them. With no scene, `stage.vim3d` beside this file is drawn;
- the `render` slot, as `vim3d`: a render job's frames, as PNG, for a quick
  preview. Its one engine is `opengl`;
- the bridge to other renderers: `export` has Vim3D write the scene as it is
  drawn, frame by frame, and writes that as a glTF binary (`render.gltf`),
  so Blender can make the final frames of a scene Vim3D previews.

A recent vim3d records off screen at any size, though it still needs a
desktop or, on Linux, Xvfb; it exports with no window or screen at all, so
the bridge to Blender needs neither. When the vim3d found can check scenes
(`vim3d --check`), each scene is checked before it is drawn or exported, and a
mistake is told by its line in the scene, as a `scene` error. It is found as
`vim3d` on the PATH, or where a setting says. For `media visualize`:

    CONSTRUCTIVE_MEDIA_EXTRA_VISUALS='{"binary": "~/vim3d/src/vim3d", "timeout": 60}'

where `timeout` is seconds for each second of picture. For `media draw`,
its object in the render setting, with the limits of `render.Limits`:

    CONSTRUCTIVE_MEDIA_EXTRA_RENDER='{"vim3d": {"binary": "~/vim3d/src/vim3d", "limits": {"frames": 5000}}}'

A render's binary, when its own setting names none, is the visuals one.

A scene's paths are read from its own folder, and its own `record` and
`export` lines are left out: what is drawn, how big and how many frames are
the job's.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg, render
from ..render import Limits, Rendered, RenderError, RenderJob
from ..settings import Settings
from ..visuals import VisualsError

VISUALS_SETTING = "CONSTRUCTIVE_MEDIA_EXTRA_VISUALS"
#: The scene drawn when none is given.
STAGE = Path(__file__).with_name("stage.vim3d")
VISUALS_DEFAULTS: dict[str, Any] = {"binary": None, "timeout": 60.0}
RENDER_DEFAULTS: dict[str, Any] = {"binary": None, "limits": None, "lux": None}
#: Lines a scene may hold that the job decides instead.
OWN = ("record ", "export ")


class _Failed(Exception):
    """Vim3D did not do what it was asked: what happened, and whether it was time that ran out."""

    def __init__(self, message: str, *, timeout: bool = False, scene: bool = False) -> None:
        super().__init__(message)
        self.timeout = timeout
        #: The scene itself is wrong, as Vim3D's check said.
        self.scene = scene


#: What each vim3d program can do, by its path and when it was built.
_ABLE: dict[tuple[str, float], dict[str, bool]] = {}


def abilities(program: Path) -> dict[str, bool]:
    """Whether a vim3d program checks scenes (`--check`) and exports with no window (`--no-window`).

    An older vim3d reads an option it does not know as a scene and waits with its window open, so each is
    asked in a way that answers at once, with a short timeout, and the answer kept for that build.
    """
    key = (str(program), program.stat().st_mtime)
    if key in _ABLE:
        return _ABLE[key]
    able = {"check": False, "no_window": False}
    try:
        asked = subprocess.run([str(program), "--check"], capture_output=True, text=True, timeout=5)
        # Its usage, from a vim3d that knows the option (whatever it exits with); an older one never answers.
        able["check"] = "vim3d --check" in (asked.stderr + asked.stdout)
    except subprocess.TimeoutExpired:
        pass
    if able["check"]:
        with tempfile.TemporaryDirectory(prefix="vim3d-able-") as work:
            probe, written = Path(work) / "probe.vim3d", Path(work) / "probe.json"
            probe.write_text(f"add geo\nexport {written} 1 quit\n", encoding="utf-8")
            try:
                subprocess.run([str(program), "--no-window", str(probe)], capture_output=True, timeout=10)
                able["no_window"] = written.is_file()
            except subprocess.TimeoutExpired:
                pass
    _ABLE[key] = able
    return able


def visuals_options(settings: Settings, chosen: bool) -> dict[str, Any]:
    """The visuals defaults, with what the setting says laid over them when this is the adapter chosen."""
    told = settings.extra("visuals") if chosen else None
    if not told:
        return dict(VISUALS_DEFAULTS)
    try:
        given = json.loads(told)
    except json.JSONDecodeError as error:
        raise VisualsError(f"{VISUALS_SETTING} is not JSON: {error}") from None
    if not isinstance(given, dict):
        raise VisualsError(f"{VISUALS_SETTING} is a JSON object, as {{\"binary\": \"~/vim3d/src/vim3d\"}}")
    unknown = sorted(set(given) - set(VISUALS_DEFAULTS))
    if unknown:
        raise VisualsError(f"{VISUALS_SETTING} has {', '.join(unknown)}, which Vim3D does not take; it takes "
                           f"{', '.join(VISUALS_DEFAULTS)}")
    made = {**VISUALS_DEFAULTS, **given}
    if isinstance(made["timeout"], bool) or not isinstance(made["timeout"], (int, float)) or made["timeout"] <= 0:
        raise VisualsError(f"timeout is seconds for each second of picture, more than 0, not {made['timeout']!r}")
    return made


class Vim3D:
    """Draws a Vim3D scene: moved by channels, as a render job's frames, or exported for another renderer."""

    name = "vim3d"
    model = "vim3d"
    kinds = (".vim3d", "")
    engines = ("opengl",)
    formats = ("png",)

    def __init__(self, *, settings: Settings | None = None) -> None:
        self._settings = settings or Settings.from_env()
        self.options = visuals_options(self._settings, self._settings.adapter("visuals") in (None, self.name))
        self._render: dict[str, Any] | None = None

    # The setting for rendering is read when a render asks for it, so `media visualize` never trips on it.

    def render_options(self) -> dict[str, Any]:
        if self._render is None:
            self._render = render.options(self._settings, self.name, RENDER_DEFAULTS)
        return self._render

    @property
    def limits(self) -> Limits:
        return Limits.given(self.render_options()["limits"])

    def binary(self, named: str | None = None) -> Path:
        """The vim3d program this runs."""
        named = named or self.options["binary"]
        on_path = shutil.which("vim3d")
        found = Path(named).expanduser().resolve() if named else (Path(on_path).resolve() if on_path else None)
        if found is None or not found.is_file():
            raise _Failed(
                (f"{found}: no vim3d program there" if found else "no vim3d program on the PATH")
                + ": build it from https://github.com/pyramation/vim3d (cd src && make), and put it on the PATH "
                f"or say where it is with {VISUALS_SETTING}='{{\"binary\": \"~/vim3d/src/vim3d\"}}'")
        return found

    # The visuals slot: unchanged from the plugin it was.

    def draw(self, channels: Mapping[str, Sequence[float]], target: Path, *, fps: int, width: int, height: int,
             scene: Path | None = None) -> Path:
        frames = {len(values) for values in channels.values()}
        if len(frames) != 1 or not next(iter(frames)):
            raise VisualsError("every channel is to have the same number of values, and more than none")
        count = frames.pop()
        drawn = Path(scene).expanduser() if scene is not None else STAGE
        with tempfile.TemporaryDirectory(prefix="vim3d-") as work:
            try:
                program = self.binary()
                shots = self._record(program, drawn, channels, Path(work), count, width, height,
                                     limit=30.0 + float(self.options["timeout"]) * count / fps)
            except _Failed as failed:
                raise VisualsError(str(failed)) from None
            target = Path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(fps),
                       "-i", shots / "frame%06d.ppm", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                       "-pix_fmt", "yuv420p", target)
        return target

    # The render slot.

    def render(self, job: RenderJob, *, engine: str, frames: tuple[int, int] | None,
               progress: Callable[[str], None] | None = None) -> tuple[list[Rendered], list[str]]:
        notes: list[str] = []
        if job.settings.samples is not None:
            notes.append("samples: Vim3D draws each frame once, so it was not used")
        first, last = self._range(job, frames)
        if last + 1 > self.limits.frames:
            raise RenderError("limit", f"Vim3D draws every frame from 0, and {last + 1} is more than the "
                                       f"{self.limits.frames} it may draw in a job")
        if first:
            notes.append(f"Vim3D plays a scene from frame 0, so frames 0 to {first - 1} were drawn and not kept")
        with tempfile.TemporaryDirectory(prefix="vim3d-") as work:
            began = time.perf_counter()
            try:
                program = self.binary(self.render_options()["binary"])
                shots = self._record(program, job.scene, job.channels, Path(work), last + 1, job.settings.width,
                                     job.settings.height, limit=self.limits.seconds)
            except _Failed as failed:
                raise RenderError("timeout" if failed.timeout else "scene" if failed.scene else "renderer",
                                  str(failed)) from None
            took = time.perf_counter() - began
            job.frames_dir.mkdir(parents=True, exist_ok=True)
            try:
                ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-start_number", str(first),
                           "-i", shots / "frame%06d.ppm", "-frames:v", str(last - first + 1),
                           "-start_number", str(first), job.frames_dir / "frame_%06d.png")
            except ffmpeg.FfmpegError as error:
                raise RenderError("frames", f"the frames Vim3D drew could not be written as PNG: {error}") from None
        share = took / (last + 1)
        notes.append("Vim3D times the whole recording, so each frame's seconds is its share")
        if progress:
            progress(f"vim3d drew {last + 1} frames in {took:.1f} s")
        return [Rendered(n, job.frame_path(n, "png"), share) for n in range(first, last + 1)], notes

    def export(self, scene: Path, target: Path, *, frames: tuple[int, int] | None, fps: int, aspect: float,
               channels: Mapping[str, Sequence[float]] | None = None) -> dict[str, Any]:
        """Write `scene` as a glTF binary, frames `first` to `last` of it, and say which and what to know."""
        from ..render import gltf

        first, last = self._range(RenderJob(scene=scene, folder=target.parent, channels=channels), frames)
        if last + 1 > self.limits.frames:
            raise RenderError("limit", f"Vim3D steps every frame from 0, and {last + 1} is more than the "
                                       f"{self.limits.frames} it may in a job")
        lux = self.render_options()["lux"] or gltf.LUX
        with tempfile.TemporaryDirectory(prefix="vim3d-") as work:
            folder = Path(work)
            written = folder / "export.json"
            try:
                program = self.binary(self.render_options()["binary"])
                self._run(program, scene, channels, folder, [f"export {written} {last + 1} quit"],
                          limit=self.limits.seconds, window=False)
            except _Failed as failed:
                raise RenderError("timeout" if failed.timeout else "scene" if failed.scene else "bridge",
                                  str(failed)) from None
            if not written.is_file():
                raise RenderError("bridge", "vim3d exported nothing: is it built from a version with `export`?")
            exported = json.loads(written.read_text(encoding="utf-8"))
        made = gltf.glb(exported, target, fps=fps, aspect=aspect, start=first, end=last, lux=float(lux))
        made["notes"] = made.get("notes", []) + [
            f"exported from Vim3D: {_counted(made['nodes'], 'object')} and {_counted(made['lights'], 'light')}; "
            "materials are its colours, and textures are not carried over"]
        return made

    def _range(self, job: RenderJob, frames: tuple[int, int] | None) -> tuple[int, int]:
        if frames is not None:
            return frames
        if job.channels:
            return 0, len(next(iter(job.channels.values()))) - 1
        raise RenderError("settings", "a Vim3D scene does not say how long it is: say which frames, as --frames 0-89")

    def _record(self, program: Path, drawn: Path, channels: Mapping[str, Sequence[float]] | None, folder: Path,
                count: int, width: int, height: int, *, limit: float) -> Path:
        """Have Vim3D record `count` frames from 0 into a folder of PPMs, and return the folder."""
        shots = folder / "frames"
        shots.mkdir()
        self._run(program, drawn, channels, folder, [f"record {shots} {count} {width} {height}"], limit=limit)
        made = sorted(shots.glob("frame*.ppm"))
        if len(made) != count:
            raise _Failed(f"vim3d drew {len(made)} of {count} frames")
        return shots

    def _run(self, program: Path, drawn: Path, channels: Mapping[str, Sequence[float]] | None, folder: Path,
             ending: Sequence[str], *, limit: float, window: bool = True) -> None:
        """Run `drawn` with the channels loaded before it and `ending` after it, from the scene's own folder.

        A vim3d that checks scenes checks it first, and a mistake is told by its line in `drawn`. One that
        exports with no window does, when `window` is False.
        """
        if not drawn.is_file():
            raise _Failed(f"{drawn}: no such scene")
        lines = []
        for name, values in (channels or {}).items():
            held = folder / f"{name}.chan"
            held.write_text("".join(f"{k} {float(v):.5f}\n" for k, v in enumerate(values)), encoding="utf-8")
            lines += [f"load channel {held}", f"name {name}"]
        # The scene as written, but its own record and export, which would be in another place at another size.
        told = [line.rstrip("\n") for line in drawn.read_text(encoding="utf-8").splitlines()
                if not line.lstrip().startswith(OWN)]
        run = folder / "run.vim3d"
        run.write_text("\n".join([*lines, "", *told, "", *ending, ""]), encoding="utf-8")
        able = abilities(program)
        if able["check"]:
            try:
                checked = subprocess.run([str(program), "--check", str(run)], cwd=drawn.parent, capture_output=True,
                                         text=True, timeout=60)
            except subprocess.TimeoutExpired:
                raise _Failed("vim3d --check took longer than 60 s and was stopped", timeout=True) from None
            if checked.returncode != 0:
                raise _Failed(_placed((checked.stderr or checked.stdout), run, drawn, len(lines) + 1, told),
                              scene=True)
        command = [str(program), "--no-window", str(run)] if not window and able["no_window"] else [str(program), str(run)]
        try:
            ran = subprocess.run(command, cwd=drawn.parent, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            raise _Failed(f"vim3d took longer than {limit:.0f} s and was stopped", timeout=True) from None
        if ran.returncode != 0:
            said = (ran.stderr or ran.stdout or "").strip().splitlines()
            raise _Failed(f"vim3d stopped (exit {ran.returncode})" + (f": {said[-1]}" if said else ""))


def _counted(number: int, thing: str) -> str:
    return f"{number} {thing}" + ("" if number == 1 else "s")


def _placed(said: str, run: Path, drawn: Path, before: int, told: Sequence[str]) -> str:
    """Vim3D's check, its lines numbered as in the scene that was written, not the one the engine ran."""
    import re

    written = drawn.read_text(encoding="utf-8").splitlines()
    kept = [n for n, line in enumerate(written, start=1) if not line.lstrip().startswith(OWN)]
    out = []
    for line in said.strip().splitlines():
        found = re.match(rf"^{re.escape(str(run))}:(\d+):\s*(.*)$", line) or re.match(r"^run\.vim3d:(\d+):\s*(.*)$", line)
        if found:
            at = int(found.group(1)) - before
            where = f"{drawn.name}:{kept[at - 1]}" if 1 <= at <= len(kept) else drawn.name
            out.append(f"{where}: {found.group(2)}")
        elif line.startswith(f"{run}:") or line.startswith("run.vim3d:"):
            continue   # its count of problems, about the file the engine made
        elif line.strip() and line.strip() != "fine":
            out.append(line.strip())
    return "; ".join(out[:5]) + (f"; and {len(out) - 5} more" if len(out) > 5 else "") or "the scene did not pass vim3d --check"
