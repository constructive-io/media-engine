"""Adapters: how the engine reaches every model and every effect.

The engine never imports a model library or an effects library by name. It
asks a registry for whatever fills a *slot* ("effects", "transcription", ...)
and is handed an object that does the job. Three things follow:

- Swapping a model is a setting, not a code change.
- Built-in adapters are MIT, Apache-2.0 or BSD, and so is everything they
  import.
- A tool whose license cannot live in this repository is still usable: its
  adapter ships in a separate package and is found at run time.

A plugin is any installed package that declares an entry point in the
`constructive_media.adapters` group:

    [project.entry-points."constructive_media.adapters"]
    my_plugin = "my_plugin:adapters"

The entry point resolves to an `Adapter`, an iterable of them, or a function
that takes no arguments and returns either.
"""

from __future__ import annotations

import importlib
import warnings
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from importlib import metadata
from typing import Any

from .settings import Settings

ENTRY_POINT_GROUP = "constructive_media.adapters"
BUILTIN = "builtin"

#: Licenses a built-in adapter, and everything it imports, may carry.
PERMISSIVE = frozenset({"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"})

#: Every slot the engine knows, and what fills it.
SLOTS: dict[str, str] = {
    "database": "the PostgreSQL driver",
    "transcription": "speech to text, with word timings",
    "detection": "objects and people in a frame",
    "segmentation": "what each part of a picture shows, told apart by the names it is given",
    "speaker": "a voice as numbers, alike for one person and apart for two",
    "faces": "the faces in a photograph, each as numbers alike for one person and apart for two",
    "appearance": "how someone in a still looks, as numbers alike for the same clothes and build",
    "speech": "text to speech",
    "voice_conversion": "one voice re-spoken in another",
    "image": "image generation",
    "video": "video generation",
    "audio": "a sound made from a description",
    "music": "music made from a description, to go under a script",
    "lip_sync": "a face re-timed to new speech",
    "effects": "audio effects",
    "denoise": "a voice with the noise under it taken off",
    "separation": "a recording pulled apart into the voice and what was under it",
    "text": "text generation and judgement",
    "embedding": "text and image embeddings",
    "browser": "a page opened and watched, for a film of it",
    "visuals": "a moving picture drawn in time with a recording",
    "render": "a scene file made into numbered frames",
    "reading": "the words on a page or a frame, line by line",
}


class AdapterError(LookupError):
    """A slot or adapter that was asked for does not exist."""


class LicenseError(ValueError):
    """A built-in adapter carries a license this repository does not allow."""


@dataclass(frozen=True)
class Adapter:
    """One way of filling a slot.

    `factory` builds the working object and is the only place the adapter's
    dependencies are imported, so registering an adapter costs nothing until
    it is used. `license` is the SPDX identifier covering the adapter's code
    and everything it imports. `origin` is `builtin` for adapters in this
    repository and the plugin's distribution name otherwise.
    """

    slot: str
    name: str
    factory: Callable[[], Any]
    license: str
    summary: str = ""
    origin: str = BUILTIN


def lazy(target: str) -> Callable[[], Any]:
    """A factory for `"package.module:attribute"` that imports on first call."""
    module_name, _, attribute = target.partition(":")
    if not module_name or not attribute:
        raise ValueError(f"expected 'module:attribute', got {target!r}")

    def build(*args: Any, **kwargs: Any) -> Any:
        return getattr(importlib.import_module(module_name), attribute)(*args, **kwargs)

    return build


class Registry:
    """The adapters available to one engine."""

    def __init__(self) -> None:
        self._adapters: dict[tuple[str, str], Adapter] = {}
        self._defaults: dict[str, str] = {}
        self._instances: dict[tuple[str, str], Any] = {}

    def register(self, adapter: Adapter, *, default: bool = False) -> Adapter:
        """Add an adapter. The first default registered for a slot stays."""
        if adapter.slot not in SLOTS:
            raise AdapterError(
                f"unknown slot {adapter.slot!r}; slots are: {', '.join(SLOTS)}"
            )
        if adapter.origin == BUILTIN and adapter.license not in PERMISSIVE:
            raise LicenseError(
                f"built-in adapter {adapter.slot}/{adapter.name} is {adapter.license!r}; "
                "built-in adapters are MIT, Apache-2.0 or BSD only. Ship it as a plugin."
            )
        key = (adapter.slot, adapter.name)
        if key in self._adapters:
            raise AdapterError(
                f"{adapter.slot}/{adapter.name} is already registered "
                f"by {self._adapters[key].origin}"
            )
        self._adapters[key] = adapter
        if default:
            self._defaults.setdefault(adapter.slot, adapter.name)
        return adapter

    def discover(self, entry_points: Iterable[Any] | None = None) -> list[Adapter]:
        """Register the adapters that installed plugins provide.

        A plugin that fails to load is reported as a warning and skipped: one
        broken plugin must not take the engine down with it.
        """
        if entry_points is None:
            entry_points = metadata.entry_points(group=ENTRY_POINT_GROUP)
        found: list[Adapter] = []
        for entry_point in entry_points:
            origin = _origin(entry_point)
            try:
                for adapter in _adapters_from(entry_point.load()):
                    found.append(self.register(replace(adapter, origin=origin)))
            except Exception as error:  # noqa: BLE001 - any plugin failure is survivable
                warnings.warn(
                    f"constructive-media plugin {origin!r} was skipped: {error}",
                    RuntimeWarning,
                    stacklevel=2,
                )
        return found

    def available(self, slot: str | None = None) -> list[Adapter]:
        """Every registered adapter, or the ones for one slot."""
        if slot is not None:
            _known(slot)
        return [a for a in self._adapters.values() if slot in (None, a.slot)]

    def describe(self, slot: str, name: str | None = None, *, settings: Settings | None = None) -> Adapter:
        """The adapter `get` would use, without building it.

        The name comes from the argument, then from settings, then from the
        slot's default.
        """
        _known(slot)
        chosen = name or (settings.adapter(slot) if settings else None) or self._defaults.get(slot)
        names = [a.name for a in self.available(slot)]
        if chosen is None:
            raise AdapterError(
                f"nothing fills the {slot!r} slot yet ({SLOTS[slot]}). "
                + (f"Choose one of: {', '.join(names)}." if names else "Install a plugin that provides one.")
            )
        try:
            return self._adapters[(slot, chosen)]
        except KeyError:
            raise AdapterError(
                f"no {slot!r} adapter named {chosen!r}. "
                + (f"Available: {', '.join(names)}." if names else "None are installed.")
            ) from None

    def get(self, slot: str, name: str | None = None, *, settings: Settings | None = None) -> Any:
        """The working object for a slot, built once and reused."""
        adapter = self.describe(slot, name, settings=settings)
        key = (adapter.slot, adapter.name)
        if key not in self._instances:
            self._instances[key] = adapter.factory()
        return self._instances[key]


def builtins() -> Iterator[Adapter]:
    """The adapters this repository ships. Each is the default for its slot."""
    yield Adapter(
        slot="database",
        name="pg8000",
        factory=lazy("constructive_media.db.pg8000:Pg8000Driver"),
        license="BSD-3-Clause",
        summary="PostgreSQL through pg8000, a pure-Python driver",
    )
    yield Adapter(
        slot="transcription",
        name="whispercpp",
        factory=lazy("constructive_media.transcription.whispercpp:WhisperCpp"),
        license="MIT",
        summary="Speech to timed words with Whisper, run by the whisper.cpp program",
    )
    yield Adapter(
        slot="detection",
        name="onnx",
        factory=lazy("constructive_media.detection.onnx:OnnxDetector"),
        license="MIT",
        summary="Objects and people with D-FINE, RF-DETR and other ONNX detectors, real-time on a CPU",
    )
    yield Adapter(
        slot="detection",
        name="torchvision",
        factory=lazy("constructive_media.detection.torchvision:TorchvisionDetector"),
        license="BSD-3-Clause",
        summary="Objects and people with torchvision's detection models",
    )
    yield Adapter(
        slot="detection",
        name="words",
        factory=lazy("constructive_media.detection.words:WordsDetector"),
        license="MIT",
        summary="Things found by the names it is given, with OWLv2 through ONNX Runtime",
    )
    yield Adapter(
        slot="segmentation",
        name="words",
        factory=lazy("constructive_media.segmentation.words:WordsSegmenter"),
        license="MIT",
        summary="The ground a picture shows, coloured in by the names it is given, with CLIPSeg through ONNX Runtime",
    )
    yield Adapter(
        slot="speaker",
        name="onnx",
        factory=lazy("constructive_media.speakers.onnx:OnnxSpeaker"),
        license="MIT",
        summary="Who is speaking, with CAM++ and other ONNX speaker models, far faster than real time",
    )
    yield Adapter(
        slot="faces",
        name="onnx",
        factory=lazy("constructive_media.faces.onnx:OnnxFaces"),
        license="MIT",
        summary="Faces found with YuNet and told apart with SFace, OpenCV's own models, run on a CPU",
    )
    yield Adapter(
        slot="appearance",
        name="colors",
        factory=lazy("constructive_media.watch.appearance:Colors"),
        license="MIT",
        summary="How someone looks by the colours of their upper and lower half, with no model",
    )
    yield Adapter(
        slot="appearance",
        name="clip",
        factory=lazy("constructive_media.watch.appearance:Clip"),
        license="MIT",
        summary="How someone looks, with CLIP's picture half through ONNX Runtime: clothes, build and what they carry",
    )
    yield Adapter(
        slot="reading",
        name="onnx",
        factory=lazy("constructive_media.reading.onnx:OnnxReader"),
        license="MIT",
        summary="The words on a page with PP-OCRv6, run through ONNX Runtime on a CPU, each line with its place",
    )
    yield Adapter(
        slot="reading",
        name="http",
        factory=lazy("constructive_media.reading.http:PageServer"),
        license="MIT",
        summary="The words on a page, by any vision or OCR model on a server that speaks the chat-completions API",
    )
    yield Adapter(
        slot="image",
        name="mflux",
        factory=lazy("constructive_media.generate.mflux:Mflux"),
        license="MIT",
        summary="Pictures from a description with FLUX.2, run by the mflux program on Apple silicon",
    )
    yield Adapter(
        slot="video",
        name="diffusers",
        factory=lazy("constructive_media.generate.diffusers:DiffusersVideo"),
        license="MIT",
        summary="Video from a description with Wan, run through diffusers",
    )
    yield Adapter(
        slot="audio",
        name="moss",
        factory=lazy("constructive_media.generate.moss:Moss"),
        license="MIT",
        summary="Sounds from a description with MOSS-SoundEffect, run by mlx-speech on Apple silicon",
    )
    yield Adapter(
        slot="music",
        name="acestep",
        factory=lazy("constructive_media.generate.acestep:AceStep"),
        license="MIT",
        summary="Music from a description with ACE-Step 1.5, run in an interpreter that has it",
    )
    yield Adapter(
        slot="effects",
        name="ffmpeg",
        factory=lazy("constructive_media.effects.ffmpeg:FfmpegEffects"),
        license="MIT",
        summary="Reverb, delay, compression and gain through the ffmpeg program",
    )
    yield Adapter(
        slot="speech",
        name="http",
        factory=lazy("constructive_media.speech.http:SpeechServer"),
        license="MIT",
        summary="Words said aloud, by any server that speaks the audio/speech API",
    )
    yield Adapter(
        slot="speech",
        name="mlx",
        factory=lazy("constructive_media.speech.mlx:MlxSpeech"),
        license="MIT",
        summary="Words said aloud on this machine by a model run through MLX, cloning a voice from a recording",
    )
    yield Adapter(
        slot="speech",
        name="kokoro",
        factory=lazy("constructive_media.speech.kokoro:KokoroSpeech"),
        license="MIT",
        summary="Words said aloud on this machine by Kokoro, a small quick model with voices of its own",
    )
    yield Adapter(
        slot="denoise",
        name="ffmpeg",
        factory=lazy("constructive_media.denoise.ffmpeg:FfmpegDenoiser"),
        license="MIT",
        summary="A steady noise taken off by its spectrum, through the ffmpeg program",
    )
    yield Adapter(
        slot="text",
        name="http",
        factory=lazy("constructive_media.text.http:ChatServer"),
        license="MIT",
        summary="A model that reads and answers, on any server that speaks the chat-completions API",
    )
    yield Adapter(
        slot="embedding",
        name="http",
        factory=lazy("constructive_media.text.http:EmbeddingServer"),
        license="MIT",
        summary="Text as numbers to search by, from any server that speaks the embeddings API",
    )
    yield Adapter(
        slot="browser",
        name="chrome",
        factory=lazy("constructive_media.browser.chrome:Chrome"),
        license="MIT",
        summary="A page filmed or printed by a Chrome or Chromium on this machine, run with no window",
    )
    yield Adapter(
        slot="visuals",
        name="constructive-3d",
        factory=lazy("constructive_media.constructive3d:Constructive3D"),
        license="MIT",
        summary="A Constructive3D scene moved by a recording, drawn by the constructive-3d program on this machine",
    )
    yield Adapter(
        slot="render",
        name="constructive-3d",
        factory=lazy("constructive_media.constructive3d:Constructive3D"),
        license="MIT",
        summary="Frames of a Constructive3D scene, drawn in WebGL by the constructive-3d program with no window",
    )


_registry: Registry | None = None


def registry() -> Registry:
    """The process-wide registry: built-ins first, then installed plugins."""
    global _registry
    if _registry is None:
        fresh = Registry()
        for adapter in builtins():
            fresh.register(adapter, default=True)
        fresh.discover()
        _registry = fresh
    return _registry


def get(slot: str, name: str | None = None, *, settings: Settings | None = None) -> Any:
    """The working object for a slot, from the process-wide registry."""
    return registry().get(slot, name, settings=settings or Settings.from_env())


def _known(slot: str) -> None:
    if slot not in SLOTS:
        raise AdapterError(f"unknown slot {slot!r}; slots are: {', '.join(SLOTS)}")


def _origin(entry_point: Any) -> str:
    distribution = getattr(entry_point, "dist", None)
    name = getattr(distribution, "name", None) or getattr(entry_point, "name", None)
    return name if name and name != BUILTIN else "plugin"


def _adapters_from(loaded: Any) -> Iterator[Adapter]:
    if callable(loaded) and not isinstance(loaded, Adapter):
        loaded = loaded()
    if isinstance(loaded, Adapter):
        loaded = [loaded]
    for adapter in loaded:
        if not isinstance(adapter, Adapter):
            raise TypeError(f"expected an Adapter, got {type(adapter).__name__}")
        yield adapter
