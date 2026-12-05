"""Visuals: a moving picture made from a recording, in time with it.

The engine listens to the recording and writes down, once a frame, how it
sounds: how loud it is, how much of it is low, middle and high, where a new
sound starts, and how far it has come. Those are the channels. Whatever fills
the `visuals` slot is handed the channels and draws a picture that moves with
them, a frame a value; the engine lays the recording back under the picture.

    media visualize song.wav out/song.mp4 --scene stage.vim3d

`vim3d` fills the slot (`constructive_media.vim3d`): a Vim3D scene of text
commands, with the channels loaded into it by name, drawn by the vim3d
program (BSD-3-Clause), which is installed separately.

The channels, each one value a frame:

- `loudness`, 0 to 1: how loud, on a scale set by the loudest moment;
- `bass`, `mid`, `treble`, 0 to 1: the same for the sound below, between and
  above the `bands` (250 and 2000 Hz unless told);
- `onset`, 0 to 1: high where a new sound starts, falling away after;
- `travel`, 0 and up: the loudness added up, a second at full loudness being
  1, for what should keep turning while there is sound and stand still in
  silence.

Nothing here is tuned for one recording; every number is a setting:

- `fps`, frames a second, and so values a second in every channel;
- `floor`, decibels under the loudest moment that count as silence (0): the
  recording's own quiet, its quietest twentieth, is 0 when it is louder;
- `attack` and `release`, seconds a channel takes to rise to a louder sound
  and to fall back from it, so the picture neither jitters nor lags;
- `bands`, the two frequencies, in Hz, between bass, mid and treble.

With `renderer`, a renderer of the `render` slot draws it in place of the
visuals adapter: the scene and the channels go to it as a render job. Under
`blender`, a Vim3D scene is exported to glTF with the channels' motion baked
in, rendered with Cycles or EEVEE (`engine`, `samples`), and the recording
laid under it, all in one command. `keep` keeps the render job's folder (its
frames and `result.json`).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import adapters, ffmpeg
from ..settings import Settings
from .. import scratch

#: What the result is written as. The name of the file says which.
KINDS = (".mp4", ".mov", ".m4v")
#: Sound as every player takes it.
SOUND = ("-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2")
#: The rate the recording is listened to at.
RATE = 44_100

FPS = 30
WIDTH, HEIGHT = 1280, 720
FLOOR_DB = 50.0
ATTACK_S = 0.03
RELEASE_S = 0.25
BANDS = (250.0, 2000.0)
#: Frames heard at once: enough to be quick, few enough that an hour is never held whole.
BATCH = 2048
#: Decibels (of energy, against full scale) under which a frame is silence, however steady.
SILENT_DB = -100.0
#: The names of the channels, in the order they are written.
CHANNELS = ("loudness", "bass", "mid", "treble", "onset", "travel")


class VisualsError(RuntimeError):
    """A recording could not be made into a picture."""


@runtime_checkable
class Visualizer(Protocol):
    """Something that draws a picture moved by channels, a frame a value."""

    name: str
    #: What is printed beside what it made, so results can be told apart.
    model: str

    def draw(self, channels: Mapping[str, Sequence[float]], target: Path, *, fps: int, width: int, height: int,
             scene: Path | None = None) -> Path:
        """Write a silent MP4 to `target` with one frame for each value in the channels, and return where it is.

        Every channel has the same number of values. `scene` is the adapter's
        own description of what to draw; with none, it draws its own.
        """
        ...


def visualizer(name: str | None = None, *, settings: Settings | None = None) -> Visualizer:
    """The chosen visualizer, or the configured one."""
    return adapters.get("visuals", name, settings=settings)


def channels(
    recording: str | Path, *, fps: int = FPS, start: float = 0.0, end: float | None = None,
    floor: float = FLOOR_DB, attack: float = ATTACK_S, release: float = RELEASE_S,
    bands: Sequence[float] = BANDS,
) -> dict[str, list[float]]:
    """How `recording` sounds, once a frame from `start` to `end`: see the module for each channel."""
    import numpy as np

    from ..audio import pcm

    if fps <= 0:
        raise VisualsError(f"fps is frames a second, more than 0, not {fps}")
    if floor <= 0:
        raise VisualsError(f"floor is decibels under the loudest moment, more than 0, not {floor}")
    if attack < 0 or release < 0:
        raise VisualsError("attack and release are seconds, 0 or more")
    low, high = (float(b) for b in bands) if len(bands) == 2 else (0.0, 0.0)
    if not 0 < low < high < RATE / 2:
        raise VisualsError(f"bands are two frequencies, the lower first, between 0 and {RATE // 2} Hz, not {bands}")
    sound = pcm.read(Path(recording).expanduser(), rate=RATE, stereo=False).astype(np.float32)
    first = max(0, int(round(start * RATE)))
    last = len(sound) if end is None else min(len(sound), int(round(end * RATE)))
    sound = sound[first:last]
    frames = int(round(len(sound) / RATE * fps))
    if frames <= 0:
        raise VisualsError("nothing to draw: the stretch asked for holds no sound")
    hop = RATE / fps
    size = 1 << int(np.ceil(np.log2(2 * hop)))
    window = np.hanning(size).astype(np.float32)
    padded = np.pad(sound, (size // 2, size))
    pitch = np.fft.rfftfreq(size, 1 / RATE)
    reaches = {"loudness": pitch >= 20, "bass": (pitch >= 20) & (pitch < low),
               "mid": (pitch >= low) & (pitch < high), "treble": pitch >= high}

    def spectra():
        """The power spectrum of each frame, a batch at a time, so a long recording is never held whole."""
        for begin in range(0, frames, BATCH):
            heard = np.stack([padded[int(k * hop): int(k * hop) + size]
                              for k in range(begin, min(frames, begin + BATCH))]) * window
            yield (np.abs(np.fft.rfft(heard, axis=1)) ** 2).astype(np.float32)

    # Once for each band's energy and the loudest bin, then again for where new sounds start on that scale.
    parts: dict[str, list] = {name: [] for name in reaches}
    loudest = 0.0
    for power in spectra():
        for name, reach in reaches.items():
            parts[name].append(power[:, reach].sum(axis=1))
        loudest = max(loudest, float(power.max()))
    made: dict[str, np.ndarray] = {name: _scaled(np.concatenate(each), floor) for name, each in parts.items()}
    grown, before = [], None
    for power in spectra():
        level = np.log1p(power / (loudest or 1.0) * 1e4)
        joined = level if before is None else np.vstack([before, level])
        grown.append(np.maximum(joined[1:] - joined[:-1], 0).sum(axis=1))
        before = level[-1:]
    onset = np.concatenate([[0.0], *grown])
    made["onset"] = onset / (np.percentile(onset, 99) or onset.max() or 1.0)
    made = {name: _followed(np.clip(values, 0, 1), fps, attack, release) for name, values in made.items()}
    made["travel"] = np.cumsum(made["loudness"]) / fps
    return {name: [round(float(v), 4) for v in made[name]] for name in CHANNELS}


def visualize(
    recording: str | Path, output: str | Path, *, scene: str | Path | None = None, fps: int = FPS,
    width: int = WIDTH, height: int = HEIGHT, start: float = 0.0, end: float | None = None,
    floor: float = FLOOR_DB, attack: float = ATTACK_S, release: float = RELEASE_S, bands: Sequence[float] = BANDS,
    features: str | Path | None = None, adapter: str | None = None, visualizer: Any = None,
    renderer: str | None = None, engine: str | None = None, samples: int | None = None,
    keep: str | Path | None = None, settings: Settings | None = None,
) -> dict[str, Any]:
    """Write `output`, a picture moved by how `recording` sounds with the recording under it, and say what was written."""
    source, target = Path(recording).expanduser(), Path(output).expanduser()
    if not source.is_file():
        raise VisualsError(f"{source}: no such recording")
    if target.suffix.lower() not in KINDS:
        raise VisualsError(f"{target.name}: the name says what kind of file is written, and it is one of "
                           f"{', '.join(KINDS)}")
    if target.exists() and os.path.samefile(target, source):
        raise VisualsError(f"{target} is what was handed in: write the result somewhere else")
    drawn_from = Path(scene).expanduser() if scene is not None else None
    if drawn_from is not None and not drawn_from.is_file():
        raise VisualsError(f"{drawn_from}: no such scene")
    if features is not None:
        kept = Path(features).expanduser()
        for other, what in ((source, "the recording"), (drawn_from, "the scene"), (target, "the video")):
            if other is not None and (kept.resolve() == other.resolve()
                                      or (kept.exists() and other.exists() and os.path.samefile(kept, other))):
                raise VisualsError(f"{kept} is {what}: write the channels somewhere else")
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise VisualsError(f"the size is two even numbers of pixels, not {width}x{height}")
    heard = ffmpeg.probe(source)
    if heard is None or not (heard.has_audio or heard.medium == "audio") or not heard.duration_s:
        raise VisualsError(f"{source} holds no sound")
    first = max(0.0, start)
    last = float(heard.duration_s) if end is None else min(float(heard.duration_s), end)
    if last <= first:
        raise VisualsError(f"nothing to draw: the stretch asked for, {first:.2f} to {last:.2f} s, is empty")
    moved = channels(source, fps=fps, start=first, end=last, floor=floor, attack=attack, release=release,
                     bands=bands)
    frames = len(moved["loudness"])
    if features is not None:
        kept = Path(features).expanduser()
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps({"fps": fps, "start": first, "channels": moved}), encoding="utf-8")
    with scratch.folder("visuals", settings=settings) as work:
        began = time.perf_counter()
        if renderer is not None:
            # A renderer of the render slot draws it instead: the scene and the channels go to it as a render job,
            # and its frames, encoded, are the picture. Under Blender, Vim3D still works out the motion.
            from .. import render
            from ..vim3d import STAGE

            folder = Path(keep).expanduser() if keep is not None else Path(work) / "render"
            # What a render job writes in its folder must not be the recording or the video being made.
            for written in ("video.mp4", "job.json", "result.json", "frames", "bridge"):
                held = folder / written
                kept_channels = Path(features).expanduser() if features is not None else None
                for other, what in ((source, "the recording"), (target, "the video being made"),
                                    (kept_channels, "the channels' file (--features)")):
                    if other is None:
                        continue
                    if held.resolve() == other.resolve() or (held.exists() and other.exists()
                                                             and os.path.samefile(held, other)):
                        raise VisualsError(f"--keep {folder}: the render job would write {written} over {what}; "
                                           "keep it somewhere else")
            job = render.RenderJob(scene=drawn_from or STAGE, folder=folder, renderer=renderer, channels=moved,
                                   settings=render.RenderSettings(engine=engine, width=width, height=height,
                                                                  start=0, end=frames - 1, samples=samples,
                                                                  fps=fps, video=True))
            rendered = render.run(job, settings=settings)
            if rendered["status"] != "done":
                wrong = rendered["errors"][0] if rendered["errors"] else {"code": "renderer", "message": "it failed"}
                raise VisualsError(f"{renderer}: {wrong['code']}: {wrong['message']}")
            does = type("Rendered", (), {"name": rendered["renderer"], "model": rendered["model"]})()
            made = rendered["video"]
        else:
            does = visualizer if visualizer is not None else globals()["visualizer"](adapter, settings=settings)
            made = does.draw(moved, Path(work) / "drawn.mp4", fps=fps, width=width, height=height, scene=drawn_from)
        took = time.perf_counter() - began
        made = Path(made) if isinstance(made, (str, Path)) else None
        drawn = ffmpeg.probe(made) if made is not None and made.is_file() else None
        if drawn is None or drawn.medium != "video" or not drawn.duration_s:
            raise VisualsError(f"the {does.name} adapter drew no picture for {source.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", made,
                   "-ss", f"{first:.3f}", "-t", f"{last - first:.3f}", "-i", source,
                   "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", *SOUND,
                   "-t", f"{last - first:.3f}", "-movflags", "+faststart", target)
    written = ffmpeg.probe(target)
    if written is None or written.medium != "video":
        raise VisualsError(f"{target} was not written as a video")
    return {
        "recording": source.name, "output": str(target), "scene": str(drawn_from) if drawn_from else None,
        "start": round(first, 3), "end": round(last, 3), "seconds": round(float(written.duration_s or 0), 2),
        "frames": frames, "fps": fps, "size": [written.width, written.height],
        "floor": floor, "attack": attack, "release": release, "bands": [float(b) for b in bands],
        "features": str(Path(features).expanduser()) if features is not None else None,
        "adapter": does.name, "model": does.model, "took": round(took, 2),
        "render": str(Path(keep).expanduser()) if renderer is not None and keep is not None else None,
    }


def _scaled(energy: Any, floor: float) -> Any:
    """Energy as 0 to 1: the loudest frame 1, and 0 at the recording's quiet or `floor` decibels under, the higher.

    The recording's quiet is its quietest twentieth: music that is never
    still moves the picture across the whole of it, and a pause in speech
    still falls to nothing.
    """
    import numpy as np

    level = 10 * np.log10(np.maximum(energy, 1e-12))
    top = float(level.max())
    bottom = max(top - floor, float(np.percentile(level, 5)))
    if top - bottom < 1e-3:
        # Nearly always at its loudest: the floor sets the scale, so a steady sound is 1 and what is
        # quieter falls below it.
        bottom = top - floor
    scaled = np.clip((level - bottom) / (top - bottom), 0, 1)
    return np.where(level > SILENT_DB, scaled, 0.0)


def _followed(values: Any, fps: int, attack: float, release: float) -> Any:
    """`values` rising over `attack` seconds and falling over `release`, as a meter's needle does."""
    import numpy as np

    rise = 1 - np.exp(-1 / (attack * fps)) if attack > 0 else 1.0
    fall = 1 - np.exp(-1 / (release * fps)) if release > 0 else 1.0
    out = np.empty_like(values, dtype=np.float64)
    held = 0.0
    for k, value in enumerate(values):
        held += (value - held) * (rise if value > held else fall)
        out[k] = held
    return out
