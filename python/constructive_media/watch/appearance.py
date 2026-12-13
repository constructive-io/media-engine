"""How someone looks, as numbers: the built-in `appearance` adapter.

A person seen on one camera and then on another is rarely seen face on. What
does carry from camera to camera is what they wear. `Colors` describes the
upper and the lower half of a person's box by the colours in it, as two
histograms of hue, saturation and brightness (8 x 4 x 4 each, 256 numbers in
all), square-rooted and set at unit length so that their cosine is the
Bhattacharyya likeness of the two histograms.

It needs no model and no download, and it is honest about what it is: two
people in dark coats look alike to it, and the same coat under a sodium lamp
and under daylight does not. A learned re-identification model fills the same
slot (`Clip`, below, or a re-identification model from a plugin); numbers from
two models are never compared, and each is kept in a column of its own.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from ..models import Remote
from ..settings import Settings

MODEL = "colors-hsv-8x4x4x2"
SIZE = 256
#: The part of a person's box each half is taken from, as shares of its height,
#: and the middle share of its width, so the wall behind them counts for less.
UPPER = (0.12, 0.5)
LOWER = (0.5, 0.92)
MIDDLE = 0.6


@runtime_checkable
class Describer(Protocol):
    name: str
    #: Recorded beside every sighting. Numbers from two models cannot be compared.
    model: str
    size: int

    def describe(self, image: Any, boxes: Sequence[tuple[float, float, float, float]]) -> list[Any]:
        """Numbers at unit length for each box (left, top, width, height as shares) of a Pillow RGB image."""
        ...


class Colors:
    name = "colors"
    model = MODEL
    size = SIZE

    def __init__(self, *, settings: Settings | None = None) -> None:
        self.settings = settings

    def describe(self, image: Any, boxes: Sequence[tuple[float, float, float, float]]) -> list[Any]:
        return [signature(image, box) for box in boxes]


def signature(image: Any, box: tuple[float, float, float, float]) -> Any:
    """The 256 numbers for one box of a Pillow RGB image."""
    import numpy as np

    width, height = image.size
    x, y, w, h = box
    left = x + w * (1 - MIDDLE) / 2
    right = x + w * (1 + MIDDLE) / 2
    halves = []
    for top, bottom in (UPPER, LOWER):
        crop = (round(left * width), round((y + h * top) * height),
                max(round(right * width), round(left * width) + 1),
                max(round((y + h * bottom) * height), round((y + h * top) * height) + 1))
        pixels = np.asarray(image.crop(crop).convert("HSV"), dtype=np.uint16).reshape(-1, 3)
        index = (pixels[:, 0] // 32) * 16 + (pixels[:, 1] // 64) * 4 + pixels[:, 2] // 64
        halves.append(np.bincount(index, minlength=128).astype(np.float32))
    numbers = np.sqrt(np.concatenate([half / (half.sum() or 1.0) for half in halves]))
    return numbers / (np.linalg.norm(numbers) or 1.0)


CLIP_MODEL = "clip-vit-b32-openai"
_CLIP = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523"
CLIP_FILE = Remote(
    f"{_CLIP}/onnx/vision_model.onnx", "fd6e1402a588279d1723c7534d4bcba5bc0b14b47dfab0e46f8c47b8270d7d40")
#: The models the appearance slot knows by name, as docs/MODELS.md lists them.
PARTS = {
    CLIP_MODEL: ("CLIP ViT-B/32's picture half: how someone looks, as 512 numbers", "MIT", CLIP_FILE),
}
#: CLIP's own size and colour scaling.
_SIDE = 224
_MEAN = (0.48145466, 0.4578275, 0.40821073)
_STD = (0.26862954, 0.26130258, 0.27577711)


class Clip:
    """How someone looks, from CLIP's picture half (ViT-B/32, OpenAI, MIT), through ONNX Runtime.

    CLIP was taught to put pictures and what is said of them close together, so
    its 512 numbers carry what someone is wearing, carrying and doing far better
    than colours can: a grey hoodie and jeans, a hat, a backpack. It was not
    taught to tell people apart, and is not good enough to know anyone again a
    day later; within minutes or hours, across cameras, it is a strong lead.

    A person's box is padded to a square with grey, not cut to one, so the whole
    of them is described. The file (about 350 MB) is downloaded once into the
    models folder and checked against a pinned hash.
    """

    name = "clip"
    model = CLIP_MODEL
    size = 512

    def __init__(self, device: str | None = None, *, settings: Settings | None = None) -> None:
        settings = settings or Settings.from_env()
        self.device = device or settings.device
        self._folder = settings.models_dir / "appearance" / CLIP_MODEL
        self._session: Any = None

    def _load(self) -> Any:
        if self._session is None:
            from .. import runtime
            from ..models import fetch

            runtime.available()
            self._session = runtime.session(fetch(CLIP_FILE, self._folder / "vision_model.onnx"), self.device)
        return self._session

    def describe(self, image: Any, boxes: Sequence[tuple[float, float, float, float]]) -> list[Any]:
        import numpy as np

        if not boxes:
            return []
        session = self._load()
        blobs = np.stack([square(image, box) for box in boxes])
        vectors = session.run(None, {session.get_inputs()[0].name: blobs})[0].astype(np.float32)
        return [v / (np.linalg.norm(v) or 1.0) for v in vectors]


def square(image: Any, box: tuple[float, float, float, float]) -> Any:
    """One box of a Pillow RGB image, padded to a square with grey, at CLIP's size and scaling, channels first."""
    import numpy as np
    from PIL import Image

    width, height = image.size
    x, y, w, h = box
    crop = image.crop((round(x * width), round(y * height),
                       max(round((x + w) * width), round(x * width) + 1),
                       max(round((y + h) * height), round(y * height) + 1)))
    side = max(crop.size)
    canvas = Image.new("RGB", (side, side), (124, 116, 104))
    canvas.paste(crop, ((side - crop.size[0]) // 2, (side - crop.size[1]) // 2))
    pixels = np.asarray(canvas.resize((_SIDE, _SIDE), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    pixels = (pixels - np.asarray(_MEAN, dtype=np.float32)) / np.asarray(_STD, dtype=np.float32)
    return pixels.transpose(2, 0, 1)

