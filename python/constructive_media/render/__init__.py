"""Rendering: a scene file made into numbered frames, by whichever renderer the job names.

A render job is a scene, a folder to work in, and how to render it: which
renderer, which of its engines, the size, which frames, how many samples, and
PNG or EXR. Whatever fills the `render` slot reads the scene and writes the
frames; the engine checks them, encodes an MP4 from them when asked, and
writes what happened beside them.

    media draw stage.vim3d out/preview --frames 0-89 --video
    media draw stage.glb out/final --renderer blender --engine cycles --samples 64 --frames 1-240
    media draw job.json

Two renderers fill the slot. `vim3d` is built in: Vim3D draws in OpenGL,
hundreds of frames a second, from a scene of text commands; it is for quick
previews and for scenes made by procedural edits. `blender`, a plugin, runs
Blender with no window: Cycles or EEVEE, from a glTF or USD scene, for final
frames. Which renders a job is the job's choice (`--renderer`, or `renderer`
in a job file), then `CONSTRUCTIVE_MEDIA_ADAPTER_RENDER`, then the one
installed renderer that reads the scene. A Vim3D scene can be rendered by
Blender: the job exports it to glTF first (a bridge), and the result says so.

What a job leaves in its folder:

    frames/frame_000001.png ...   one image a frame, named by the frame's own number
    video.mp4                     when asked, from PNG frames
    job.json                      the job as it was given
    result.json                   status, frames, timings, errors and notes

Frames are named by their number in the scene, not by their place in the
job, so a long range can be split across machines (`--frames 1-120` here,
`--frames 121-240` there), the `frames/` folders poured together, and
`media draw FOLDER --encode` makes the one video from them (`encode`).

An error is always the same shape, whoever made it: a `code` (one of `CODES`),
a `message` in words, and the `frame` it happened on, if it was one.

What a renderer may do is bounded by limits, each a setting of its own:
seconds for the job, frames in it, pixels in a frame, and bytes written.
Each renderer's settings are one object in `CONSTRUCTIVE_MEDIA_EXTRA_RENDER`,
under its name:

    CONSTRUCTIVE_MEDIA_EXTRA_RENDER='{"blender": {"binary": "/Applications/Blender.app/Contents/MacOS/Blender",
                                      "engine": "cycles", "limits": {"seconds": 7200}}}'
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import adapters, ffmpeg
from ..settings import Settings

SLOT = "render"
SETTING = "CONSTRUCTIVE_MEDIA_EXTRA_RENDER"
FORMATS = ("png", "exr")
#: What went wrong, as one word: the scene, the settings asked for, a limit, the renderer, its time, the
#: frames it wrote, encoding the video, or making the scene into one another renderer reads.
CODES = ("scene", "settings", "limit", "renderer", "timeout", "frames", "encode", "bridge")
#: How the frames are named in `frames/`, by their own number.
NAMED = "frame_{:06d}"


class RenderError(RuntimeError):
    """A render job went wrong: what kind of wrong, in words, and on which frame."""

    def __init__(self, code: str, message: str, frame: int | None = None) -> None:
        if code not in CODES:
            raise ValueError(f"{code!r} is not one of {CODES}")
        super().__init__(message)
        self.code, self.message, self.frame = code, message, frame

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "frame": self.frame}


@dataclass(frozen=True)
class Limits:
    """How far a renderer may go in one job."""

    seconds: float = 3600.0
    frames: int = 10_000
    pixels: int = 7680 * 4320
    bytes: int = 20 * 1024 ** 3

    @classmethod
    def given(cls, told: Mapping[str, Any] | None, base: Limits | None = None) -> Limits:
        """`base` with what `told` says laid over it, each a number above 0."""
        base = base or cls()
        if not told:
            return base
        unknown = sorted(set(told) - set(asdict(base)))
        if unknown:
            raise RenderError("settings", f"limits has {', '.join(unknown)}; it takes {', '.join(asdict(base))}")
        for name, value in told.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise RenderError("settings", f"limits.{name} is a number above 0, not {value!r}")
        return replace(base, **{k: (float(v) if k == "seconds" else int(v)) for k, v in told.items()})


@dataclass(frozen=True)
class RenderSettings:
    """How to render: everything a renderer is told besides the scene."""

    #: The renderer's engine (Blender: `cycles` or `eevee`; Vim3D: `opengl`), or None for its default.
    engine: str | None = None
    width: int = 1280
    height: int = 720
    #: The first and last frame, both rendered; None for where the scene says.
    start: int | None = None
    end: int | None = None
    #: Samples a pixel, for a renderer that takes them; None for its default.
    samples: int | None = None
    format: str = "png"
    fps: int = 30
    #: Also encode `video.mp4` from the frames (PNG only).
    video: bool = False


@dataclass(frozen=True)
class RenderJob:
    """A scene, where to work, and how to render it."""

    scene: Path
    folder: Path
    settings: RenderSettings = field(default_factory=RenderSettings)
    #: The renderer asked for by name, or None to choose by configuration and by the scene.
    renderer: str | None = None
    #: Values a frame, for a scene moved by a recording (`media visualize`'s channels), or None.
    channels: Mapping[str, Sequence[float]] | None = None

    @property
    def frames_dir(self) -> Path:
        return self.folder / "frames"

    def frame_path(self, frame: int, fmt: str | None = None) -> Path:
        return self.frames_dir / (NAMED.format(frame) + "." + (fmt or self.settings.format))


@dataclass(frozen=True)
class Rendered:
    """One frame a renderer wrote: its number, where, and how long it took."""

    frame: int
    path: Path
    seconds: float


@runtime_checkable
class Renderer(Protocol):
    """Something that renders a scene file into numbered frames."""

    name: str
    #: What is printed beside what it made, so results can be told apart.
    model: str
    #: The scene files it reads, by suffix (".vim3d", ".glb", ...).
    kinds: tuple[str, ...]
    #: Its engines, the default first.
    engines: tuple[str, ...]
    #: The formats it writes, of `FORMATS`.
    formats: tuple[str, ...]
    #: How far it may go, as configured.
    limits: Limits

    def render(self, job: RenderJob, *, engine: str, frames: tuple[int, int] | None,
               progress: Callable[[str], None] | None = None) -> tuple[list[Rendered], list[str]]:
        """Write the frames from first to last, both included, into `job.frames_dir`, and say what it wrote.

        Each frame is `job.frame_path(n)`. With `frames` None, the scene's own
        range is rendered. The notes are what a person should know, as words:
        a setting it does not use, a light it could not carry over. It raises
        `RenderError` when it cannot, with the frame it was on.
        """
        ...


def options(settings: Settings, name: str, defaults: Mapping[str, Any]) -> dict[str, Any]:
    """`defaults` with this renderer's object in `CONSTRUCTIVE_MEDIA_EXTRA_RENDER` laid over it."""
    told = settings.extra(SLOT)
    if not told:
        return dict(defaults)
    try:
        everyone = json.loads(told)
    except json.JSONDecodeError as error:
        raise RenderError("settings", f"{SETTING} is not JSON: {error}") from None
    if not isinstance(everyone, dict) or not all(isinstance(v, dict) for v in everyone.values()):
        raise RenderError("settings", f"{SETTING} is an object of renderers' settings, each by its name, as "
                                      '{"blender": {"engine": "cycles"}}')
    mine = everyone.get(name) or {}
    unknown = sorted(set(mine) - set(defaults))
    if unknown:
        raise RenderError("settings", f"{SETTING} gives {name} {', '.join(unknown)}, which it does not take; "
                                      f"it takes {', '.join(defaults)}")
    return {**defaults, **mine}


def renderer(name: str | None = None, *, scene: Path | None = None, settings: Settings | None = None) -> Any:
    """The renderer named, else the configured one, else the one installed renderer that reads `scene`."""
    settings = settings or Settings.from_env()
    chosen = name or settings.adapter(SLOT)
    if chosen or scene is None:
        return adapters.get(SLOT, chosen, settings=settings)
    suffix = Path(scene).suffix.lower()
    readers = [a.name for a in adapters.registry().available(SLOT)
               if suffix in getattr(adapters.get(SLOT, a.name, settings=settings), "kinds", ())]
    if len(readers) == 1:
        return adapters.get(SLOT, readers[0], settings=settings)
    if not readers:
        return adapters.get(SLOT, None, settings=settings)
    raise RenderError("settings", f"{', '.join(readers)} all read {suffix} scenes: say which with --renderer")


def run(job: RenderJob, *, renderer: Any = None, bridge: Any = None, settings: Settings | None = None,
        progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Render `job` from start to finish, and write and return what happened (`result.json`).

    The job's folder gets `job.json` at once and `result.json` as it ends,
    whatever the end: `status` is `done` or `failed`, and `errors` says why.
    `bridge` is the renderer that makes a scene this one cannot read into
    one it can (`export(scene, target, frames=, channels=)`), found among
    the installed renderers when not given.
    """
    settings = settings or Settings.from_env()
    began = time.perf_counter()
    folder = job.folder.expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    job = replace(job, folder=folder, scene=job.scene.expanduser())
    (folder / "job.json").write_text(json.dumps(_described(job), indent=2), encoding="utf-8")
    told: dict[str, Any] = {
        "status": "running", "scene": str(job.scene), "folder": str(folder), "renderer": None, "model": None,
        "engine": None, "settings": asdict(job.settings), "bridge": None, "frames": [], "video": None,
        "timings": {}, "errors": [], "notes": [],
    }
    _write(folder, told)
    try:
        does = renderer if renderer is not None else globals()["renderer"](job.renderer, scene=job.scene,
                                                                           settings=settings)
        told.update(renderer=does.name, model=does.model)
        engine, frames = _checked(job, does)
        told["engine"] = engine
        scene = job.scene
        if scene.suffix.lower() not in does.kinds:
            scene, told["bridge"] = _bridged(job, does, frames, bridge, settings)
            # The scene's own range is the range that was exported.
            frames = frames or (told["bridge"]["start"], told["bridge"]["end"])
        job.frames_dir.mkdir(parents=True, exist_ok=True)
        if progress:
            progress(f"rendering {job.scene.name} with {does.name} ({engine})")
        started = time.perf_counter()
        made, notes = does.render(replace(job, scene=scene), engine=engine, frames=frames, progress=progress)
        told["notes"] += list(notes)
        told["timings"]["render"] = round(time.perf_counter() - started, 3)
        told["frames"] = _verified(job, made, does.limits)
        seconds = [f["seconds"] for f in told["frames"]]
        told["timings"]["per_frame"] = round(sum(seconds) / len(seconds), 3) if seconds else None
        if job.settings.video:
            started = time.perf_counter()
            told["video"] = str(_encoded(job, [f["frame"] for f in told["frames"]]))
            told["timings"]["encode"] = round(time.perf_counter() - started, 3)
        told["status"] = "done"
    except RenderError as error:
        told["status"] = "failed"
        told["errors"].append(error.as_dict())
    except adapters.AdapterError as error:
        told["status"] = "failed"
        told["errors"].append(RenderError("renderer", str(error)).as_dict())
    except Exception as error:  # whatever else went wrong, the result says so rather than staying "running"
        told["status"] = "failed"
        told["errors"].append(RenderError("renderer", f"{type(error).__name__}: {error}").as_dict())
    told["timings"]["total"] = round(time.perf_counter() - began, 3)
    _write(folder, told)
    return told


def _checked(job: RenderJob, does: Any) -> tuple[str, tuple[int, int] | None]:
    """The engine to render with and the frames to render, or why the job cannot be done."""
    given = job.settings
    if not job.scene.is_file():
        raise RenderError("scene", f"{job.scene}: no such scene")
    engine = given.engine or does.engines[0]
    if engine not in does.engines:
        raise RenderError("settings", f"{does.name} renders with {', '.join(does.engines)}, not {engine}")
    if given.format not in FORMATS or given.format not in does.formats:
        raise RenderError("settings", f"{does.name} writes {', '.join(does.formats)}, not {given.format}")
    if given.video and given.format != "png":
        raise RenderError("settings", "a video is encoded from PNG frames: ask for png, or no video")
    if given.width <= 0 or given.height <= 0 or (given.video and (given.width % 2 or given.height % 2)):
        raise RenderError("settings", f"the size is two numbers of pixels above 0 (even, for a video), "
                                      f"not {given.width}x{given.height}")
    if given.fps <= 0:
        raise RenderError("settings", f"fps is frames a second, above 0, not {given.fps}")
    if given.samples is not None and given.samples <= 0:
        raise RenderError("settings", f"samples is a number above 0, not {given.samples}")
    if given.width * given.height > does.limits.pixels:
        raise RenderError("limit", f"{given.width}x{given.height} is more than the {does.limits.pixels} pixels "
                                   f"a frame {does.name} may render")
    if (given.start is None) != (given.end is None):
        raise RenderError("settings", "give the first frame and the last, or neither")
    frames = None
    if given.start is not None:
        if given.start < 0 or given.end < given.start:
            raise RenderError("settings", f"frames {given.start} to {given.end}: the first is 0 or more and the "
                                          "last no earlier")
        frames = (given.start, given.end)
        if given.end - given.start + 1 > does.limits.frames:
            raise RenderError("limit", f"{given.end - given.start + 1} frames is more than the "
                                       f"{does.limits.frames} {does.name} may render in a job")
    return engine, frames


def _bridged(job: RenderJob, does: Any, frames: tuple[int, int] | None, bridge: Any,
             settings: Settings) -> tuple[Path, dict[str, Any]]:
    """The scene made into one `does` reads, by the renderer that reads it, and what was done."""
    suffix = job.scene.suffix.lower()
    if bridge is None:
        for found in adapters.registry().available(SLOT):
            other = adapters.get(SLOT, found.name, settings=settings)
            if suffix in getattr(other, "kinds", ()) and hasattr(other, "export"):
                bridge = other
                break
    if bridge is None:
        raise RenderError("scene", f"{does.name} reads {', '.join(does.kinds)} scenes, and nothing installed "
                                   f"makes a {suffix} scene into one")
    target = job.folder / "bridge" / (job.scene.stem + ".glb")
    if ".glb" not in does.kinds:
        raise RenderError("scene", f"{does.name} does not read .glb, which is what {bridge.name} exports")
    began = time.perf_counter()
    try:
        made = bridge.export(job.scene, target, frames=frames, fps=job.settings.fps,
                             aspect=job.settings.width / job.settings.height, channels=job.channels)
    except RenderError as error:
        raise RenderError("bridge", f"{bridge.name} could not export {job.scene.name}: {error.message}",
                          error.frame) from None
    return target, {"from": bridge.name, "scene": str(target), "start": made["start"], "end": made["end"],
                    "seconds": round(time.perf_counter() - began, 3), "notes": made.get("notes", [])}


def _verified(job: RenderJob, made: Sequence[Rendered], limits: Limits) -> list[dict[str, Any]]:
    """Each frame the renderer said it wrote, seen to be there at the size asked for, within the limits."""
    if not made:
        raise RenderError("frames", "the renderer wrote no frames")
    told, written = [], 0
    for one in sorted(made, key=lambda r: r.frame):
        path = Path(one.path)
        if not path.is_file():
            raise RenderError("frames", f"frame {one.frame} is not at {path}", one.frame)
        size = _size(path)
        if size != (job.settings.width, job.settings.height):
            raise RenderError("frames", f"frame {one.frame} is {size[0]}x{size[1]}, not "
                                        f"{job.settings.width}x{job.settings.height}", one.frame)
        written += path.stat().st_size
        if written > limits.bytes:
            raise RenderError("limit", f"the frames passed {limits.bytes} bytes at frame {one.frame}", one.frame)
        told.append({"frame": one.frame, "path": str(path), "seconds": round(one.seconds, 3),
                     "bytes": path.stat().st_size})
    if len(told) > limits.frames:
        raise RenderError("limit", f"{len(told)} frames is more than the {limits.frames} allowed")
    return told


def _size(path: Path) -> tuple[int, int]:
    """An image's width and height, read from its header."""
    with path.open("rb") as held:
        head = held.read(32)
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    shown = ffmpeg.probe(path)
    if shown is None or not shown.width:
        raise RenderError("frames", f"{path.name} is not a picture")
    return int(shown.width), int(shown.height or 0)


def _encoded(job: RenderJob, numbers: Sequence[int]) -> Path:
    """`video.mp4` from the frames, which run on with no gaps."""
    first, last = numbers[0], numbers[-1]
    if list(numbers) != list(range(first, last + 1)):
        raise RenderError("encode", "the frames have gaps, so no video was made from them")
    target = job.folder / "video.mp4"
    try:
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(job.settings.fps),
                   "-start_number", str(first), "-i", job.frames_dir / (NAMED.replace("{:06d}", "%06d") + ".png"),
                   "-frames:v", str(len(numbers)), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                   "-movflags", "+faststart", target)
    except ffmpeg.FfmpegError as error:
        raise RenderError("encode", f"ffmpeg could not encode the frames: {error}") from None
    return target


def encode(folder: str | Path, *, fps: int = 30) -> dict[str, Any]:
    """`video.mp4` from the PNG frames in `folder/frames`, wherever they were rendered, and say what was made.

    For a range split across machines: each renders its part into its own
    folder, the `frames/` folders are poured into one, and this encodes them.
    The frames must run on with no gaps; `result.json` there, if any, is
    given the video.
    """
    held = Path(folder).expanduser()
    frames_dir = held / "frames"
    numbered = sorted(int(p.stem.split("_")[1]) for p in frames_dir.glob("frame_*.png")
                      if p.stem.split("_")[1].isdigit()) if frames_dir.is_dir() else []
    if not numbered:
        raise RenderError("frames", f"{frames_dir}: no PNG frames to encode")
    if fps <= 0:
        raise RenderError("settings", f"fps is frames a second, above 0, not {fps}")
    # The gaps, found between neighbours: never the whole range at once, however far apart the numbers are.
    missing, count = [], 0
    for before, after in zip(numbered, numbered[1:]):
        if after - before > 1:
            count += after - before - 1
            missing += list(range(before + 1, min(after, before + 1 + 10 - len(missing))))
    if count:
        shown = ", ".join(str(n) for n in missing[:10]) + (f" and {count - 10} more" if count > 10 else "")
        raise RenderError("encode", f"frames {shown} are missing between {numbered[0]} and {numbered[-1]}")
    sizes: dict[tuple[int, int], int] = {}
    for n in numbered:
        size = _size(frames_dir / (NAMED.format(n) + ".png"))
        sizes.setdefault(size, n)
    if len(sizes) != 1:
        shown = ", ".join(f"{w}x{h} (frame {n})" for (w, h), n in sizes.items())
        raise RenderError("encode", f"the frames are not all one size: {shown}")
    width, height = next(iter(sizes))
    job = RenderJob(scene=held, folder=held, settings=RenderSettings(width=width, height=height, fps=fps))
    began = time.perf_counter()
    video = _encoded(job, numbered)
    told = {"folder": str(held), "video": str(video), "frames": len(numbered), "start": numbered[0],
            "end": numbered[-1], "fps": fps, "size": [width, height], "seconds": round(time.perf_counter() - began, 3)}
    result = held / "result.json"
    if result.is_file():
        try:
            written = json.loads(result.read_text(encoding="utf-8"))
            written["video"] = str(video)
            result.write_text(json.dumps(written, indent=2, ensure_ascii=False), encoding="utf-8")
        except json.JSONDecodeError:
            pass
    return told


def _described(job: RenderJob) -> dict[str, Any]:
    # Whole paths, so the job loads back from its own folder to the same scene and folder.
    return {"scene": str(job.scene.resolve()), "folder": str(job.folder.resolve()), "renderer": job.renderer,
            "settings": asdict(job.settings), "channels": sorted(job.channels) if job.channels else None}


def _write(folder: Path, told: Mapping[str, Any]) -> None:
    (folder / "result.json").write_text(json.dumps(told, indent=2, ensure_ascii=False), encoding="utf-8")


def load(path: str | Path) -> RenderJob:
    """A job from a JSON file: `scene`, `folder`, and optionally `renderer` and `settings`, paths from its folder."""
    held = Path(path).expanduser()
    try:
        given = json.loads(held.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RenderError("settings", f"{held}: {error}") from None
    if not isinstance(given, dict) or "scene" not in given or "folder" not in given:
        raise RenderError("settings", f"{held}: a job is an object with scene and folder")
    unknown = sorted(set(given) - {"scene", "folder", "renderer", "settings", "channels"})
    if unknown:
        raise RenderError("settings", f"{held}: a job has no {', '.join(unknown)}")
    if given.get("channels"):
        raise RenderError("settings", f"{held}: this job was moved by a recording's channels "
                                      f"({', '.join(given['channels'])}), which a job file does not hold: make it "
                                      "again with media visualize")
    told = given.get("settings") or {}
    known = set(RenderSettings.__dataclass_fields__)
    if not isinstance(told, dict) or set(told) - known:
        raise RenderError("settings", f"{held}: settings take {', '.join(sorted(known))}")
    kinds = {"engine": (str, type(None)), "format": (str,), "video": (bool,), "samples": (int, type(None)),
             "start": (int, type(None)), "end": (int, type(None)), "width": (int,), "height": (int,), "fps": (int,)}
    for name, value in told.items():
        if not isinstance(value, kinds[name]) or (isinstance(value, bool) and bool not in kinds[name]):
            raise RenderError("settings", f"{held}: settings.{name} is {value!r}, which is not "
                                          + " or ".join(k.__name__ for k in kinds[name] if k is not type(None)))
    base = held.parent
    return RenderJob(scene=base / given["scene"], folder=base / given["folder"], renderer=given.get("renderer"),
                     settings=RenderSettings(**told))
