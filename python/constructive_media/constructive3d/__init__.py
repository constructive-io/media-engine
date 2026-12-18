"""Constructive3D: scenes of text commands, for pictures moved by sound and a render job's frames.

[Constructive3D](https://github.com/constructive-io/constructive-3d) (MIT) is a
program of its own, `constructive-3d`, installed with npm; the engine installs
none of it. A scene is a `.c3d` file of commands, one a line, so a person and
an agent write scenes the same way, and one line says a whole relation:
`path moon round` carries a moon along a curve, `lookat moon planet` keeps it
facing a planet, `register ball ty bass 1 16 2` lifts a ball with the bass.

This fills two slots, one program behind both:

- the `visuals` slot, as `constructive-3d`: `media visualize` hands it a
  recording's channels, which are loaded into the scene under their names
  (`loudness`, `bass`, `mid`, `treble`, `onset`, `travel`) and move what is
  registered to them. With no scene, `stage.c3d` beside this file is drawn;
- the `render` slot, as `constructive-3d`: a render job's frames, as PNG. Its
  one engine is `webgl`.

It draws with no window, in a Chrome or Chromium it finds or is told of. Each
scene is checked before it is drawn (`constructive-3d check`), and a mistake is
told by its line in the scene, as a `scene` error. The program is found as
`constructive-3d` on the PATH (`npm install -g constructive-3d`), or where a
setting says. For `media visualize`:

    CONSTRUCTIVE_MEDIA_EXTRA_VISUALS='{"binary": "~/node_modules/.bin/constructive-3d", "timeout": 60}'

where `timeout` is seconds for each second of picture, and `browser` may name
the Chrome to draw in. For `media draw`, its object in the render setting,
with the limits of `render.Limits`:

    CONSTRUCTIVE_MEDIA_EXTRA_RENDER='{"constructive-3d": {"limits": {"frames": 5000}}}'

A render's binary and browser, when its own setting names none, are the
visuals ones. A scene's paths are read from its own folder.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .. import ffmpeg, render, scratch
from ..render import Limits, Rendered, RenderError, RenderJob
from ..settings import Settings
from ..visuals import VisualsError

PROGRAM = "constructive-3d"
VISUALS_SETTING = "CONSTRUCTIVE_MEDIA_EXTRA_VISUALS"
#: The scene drawn when none is given.
STAGE = Path(__file__).with_name("stage.c3d")
VISUALS_DEFAULTS: dict[str, Any] = {"binary": None, "browser": None, "timeout": 60.0}
RENDER_DEFAULTS: dict[str, Any] = {"binary": None, "browser": None, "limits": None}


class _Failed(Exception):
    """Constructive3D did not do what it was asked: what happened, and whether it was time that ran out."""

    def __init__(self, message: str, *, timeout: bool = False, scene: bool = False) -> None:
        super().__init__(message)
        self.timeout = timeout
        #: The scene itself is wrong, as the check said.
        self.scene = scene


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
        raise VisualsError(f"{VISUALS_SETTING} is a JSON object, as {{\"timeout\": 60}}")
    unknown = sorted(set(given) - set(VISUALS_DEFAULTS))
    if unknown:
        raise VisualsError(f"{VISUALS_SETTING} has {', '.join(unknown)}, which Constructive3D does not take; it "
                           f"takes {', '.join(VISUALS_DEFAULTS)}")
    made = {**VISUALS_DEFAULTS, **given}
    if isinstance(made["timeout"], bool) or not isinstance(made["timeout"], (int, float)) or made["timeout"] <= 0:
        raise VisualsError(f"{VISUALS_SETTING}: timeout is seconds for each second of picture, above 0")
    return made


def loaded(channels: Mapping[str, Sequence[float]] | None, folder: Path) -> list[str]:
    """The scene lines that load `channels`, each written as a file in `folder` and named."""
    lines = []
    for name, values in (channels or {}).items():
        held = folder / f"{name}.chan"
        held.write_text("".join(f"{k} {float(v):.5f}\n" for k, v in enumerate(values)), encoding="utf-8")
        lines += [f'load channel "{held}"', f"name {name}"]
    return lines


def beside(scene: Path, lines: Sequence[str], folder: Path) -> Path:
    """A scene of the engine's own that reads `lines` and then includes `scene`, or `scene` when there are none.

    It is written beside the scene, which is where the paths a scene names are read from, or in `folder`
    when nothing can be written there; a mistake is still told by its line in the scene as written.
    """
    if not lines:
        return scene
    for where in (scene.parent, folder):
        named = scene.name if where == scene.parent else scene.resolve()
        try:
            with tempfile.NamedTemporaryFile("w", dir=where, prefix=f".{scene.stem}.", suffix=".c3d", delete=False,
                                             encoding="utf-8") as held:
                held.write("\n".join([*lines, f'include "{named}"', ""]))
            return Path(held.name)
        except OSError:
            continue
    raise _Failed(f"{folder}: the scene to run could not be written there")


def check(program: Path, scene: Path, run: Path | None = None) -> list[str]:
    """What `constructive-3d check` says is wrong with `scene` (run as `run`), a problem a line; none when fine."""
    run = run or scene
    try:
        ran = subprocess.run([str(program), "check", str(run)], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise _Failed(f"{PROGRAM} check took longer than 60 s and was stopped", timeout=True) from None
    if ran.returncode == 0:
        return []
    said = []
    for line in (ran.stderr or ran.stdout).splitlines():
        for full in (str(scene.resolve()), str(scene), str(run.resolve()), str(run)):
            line = line.replace(full, scene.name)
        if line.strip():
            said.append(line.strip())
    return said or [f"the scene did not pass {PROGRAM} check"]


def _digits(count: int) -> int:
    """How many digits the program numbers `count` frames with."""
    return max(4, len(str(count)))


def _browser(named: str | None, settings: Settings) -> str:
    """The Chrome or Chromium it draws in: the one named, else the one `media film` would use."""
    from ..browser import BrowserError
    from ..browser.chrome import _found

    try:
        return _found(str(Path(named).expanduser()) if named else settings.model("browser"))
    except BrowserError as error:
        raise _Failed(str(error)) from None


class Constructive3D:
    """Draws a Constructive3D scene: moved by channels, or as a render job's frames."""

    name = "constructive-3d"
    model = "constructive-3d"
    kinds = (".c3d", "")
    engines = ("webgl",)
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
        """The constructive-3d program this runs."""
        named = named or self.options["binary"]
        on_path = shutil.which(PROGRAM)
        found = Path(named).expanduser().absolute() if named else (Path(on_path).absolute() if on_path else None)
        if found is None or not found.is_file():
            raise _Failed(
                (f"{found}: no {PROGRAM} program there" if found else f"no {PROGRAM} program on the PATH")
                + f": install it with npm install -g {PROGRAM}, or say where it is with "
                f"{VISUALS_SETTING}='{{\"binary\": \"~/node_modules/.bin/{PROGRAM}\"}}'")
        return found

    # The visuals slot.

    def draw(self, channels: Mapping[str, Sequence[float]], target: Path, *, fps: int, width: int, height: int,
             scene: Path | None = None) -> Path:
        frames = {len(values) for values in channels.values()}
        if len(frames) != 1 or not next(iter(frames)):
            raise VisualsError("every channel is to have the same number of values, and more than none")
        count = frames.pop()
        drawn = Path(scene).expanduser() if scene is not None else STAGE
        with scratch.folder("constructive-3d", settings=self._settings) as work:
            try:
                shots = self._shots(self.binary(), drawn, channels, Path(work), (0, count - 1), width, height, fps,
                                    browser=self.options["browser"],
                                    limit=30.0 + float(self.options["timeout"]) * count / fps)
            except _Failed as failed:
                raise VisualsError(str(failed)) from None
            target = Path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(fps),
                       "-start_number", "1", "-i", shots / f"shot-%0{_digits(count)}d.png",
                       "-c:v", "libx264", "-preset", "medium",
                       "-crf", "18", "-pix_fmt", "yuv420p", target)
        return target

    # The render slot.

    def render(self, job: RenderJob, *, engine: str, frames: tuple[int, int] | None,
               progress: Callable[[str], None] | None = None) -> tuple[list[Rendered], list[str]]:
        notes: list[str] = []
        if job.settings.samples is not None:
            notes.append("samples: Constructive3D draws each frame once, so it was not used")
        if frames is None and not job.channels:
            raise RenderError("settings", "a Constructive3D scene does not say how long it is: say which frames, "
                                          "as --frames 0-89")
        first, last = frames or (0, len(next(iter(job.channels.values()))) - 1)
        told = self.render_options()
        with scratch.folder("constructive-3d", settings=self._settings) as work:
            began = time.perf_counter()
            try:
                shots = self._shots(self.binary(told["binary"]), job.scene, job.channels, Path(work), (first, last),
                                    job.settings.width, job.settings.height, job.settings.fps,
                                    browser=told["browser"] or self.options["browser"], limit=self.limits.seconds)
            except _Failed as failed:
                raise RenderError("timeout" if failed.timeout else "scene" if failed.scene else "renderer",
                                  str(failed)) from None
            took = time.perf_counter() - began
            job.frames_dir.mkdir(parents=True, exist_ok=True)
            digits = _digits(last - first + 1)
            for k, number in enumerate(range(first, last + 1), start=1):
                shutil.move(shots / f"shot-{k:0{digits}d}.png", job.frame_path(number, "png"))
        count = last - first + 1
        notes.append("Constructive3D times the whole range, so each frame's seconds is its share")
        if progress:
            progress(f"{PROGRAM} drew {count} frames in {took:.1f} s")
        return [Rendered(n, job.frame_path(n, "png"), took / count) for n in range(first, last + 1)], notes

    def _shots(self, program: Path, drawn: Path, channels: Mapping[str, Sequence[float]] | None, folder: Path,
               frames: tuple[int, int], width: int, height: int, fps: int, *, browser: str | None,
               limit: float) -> Path:
        """Check `drawn`, draw `frames` of it with the channels loaded before it, and return the folder of PNGs."""
        if not drawn.is_file():
            raise _Failed(f"{drawn}: no such scene")
        run = beside(drawn, loaded(channels, folder), folder)
        shots = folder / "frames"
        try:
            problems = check(program, drawn, run)
            if problems:
                raise _Failed("; ".join(problems[:5])
                              + (f"; and {len(problems) - 5} more" if len(problems) > 5 else ""), scene=True)
            command = [str(program), "render", str(run), "--frames", f"{frames[0]}-{frames[1]}", "--out", str(shots),
                       "--size", f"{width}x{height}", "--fps", str(fps)]
            command += ["--browser", _browser(browser, self._settings)]
            # A group of its own, so that when it is stopped the browser it started is stopped with it, and its
            # temporary files in the scratch folder, so that they go with it too.
            running = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                       start_new_session=os.name == "posix",
                                       env={**os.environ, **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(folder))})
            try:
                out, err = running.communicate(timeout=limit)
                ran = subprocess.CompletedProcess(command, running.returncode, out, err)
            except BaseException as stopped:   # too long, or the person stopped the engine itself
                if os.name == "posix":
                    os.killpg(running.pid, signal.SIGKILL)
                else:
                    running.kill()
                running.communicate()
                if not isinstance(stopped, subprocess.TimeoutExpired):
                    raise
                raise _Failed(f"{PROGRAM} took longer than {limit:.0f} s and was stopped", timeout=True) from None
        finally:
            if run != drawn:
                run.unlink(missing_ok=True)
        if ran.returncode != 0:
            said = (ran.stderr or ran.stdout or "").strip().splitlines()
            raise _Failed(f"{PROGRAM} stopped (exit {ran.returncode})" + (f": {said[-1]}" if said else ""))
        count = frames[1] - frames[0] + 1
        made = len(list(shots.glob("shot-*.png"))) if shots.is_dir() else 0
        if made != count:
            raise _Failed(f"{PROGRAM} drew {made} of {count} frames")
        return shots
