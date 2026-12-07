"""A segmenter that colours in what it is told to look for, by name.

It runs CLIPSeg (Apache-2.0) through ONNX Runtime: a picture and a name go in
together, and it answers, for every pixel, how well the name fits. The model
looks at a small square, so a large picture, as one taken from above, is
looked at in overlapping squares and the answers laid together.
`CONSTRUCTIVE_MEDIA_MODEL_SEGMENTATION` picks the model: a name from `KNOWN`,
or a folder holding `model.onnx`, `vocab.json` and `merges.txt`.

No weights ship with this repository. A known model is downloaded once into
the models folder and checked against a pinned hash.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import runtime
from ..detection.words import MERGES, NAME_LENGTH, VOCAB, WEIGHTS, names as tidy
from ..models import ModelError, Remote, fetch
from ..settings import Settings
from . import SegmentationError, Segments

DEFAULT_MODEL = "clipseg_rd64"

#: The mean and spread of each colour the model's pictures have taken out of them.
MEAN = (0.485, 0.456, 0.406)
SPREAD = (0.229, 0.224, 0.225)

_CLIPSEG = "https://huggingface.co/Xenova/clipseg-rd64-refined/resolve/924dc94f85f58739f353f94258b33bc47eae4862"


@dataclass(frozen=True)
class Known:
    """A published model: what it is, its license, where its files are and the picture it takes."""

    summary: str
    license: str
    files: Mapping[str, Remote]
    size: int


KNOWN: dict[str, Known] = {
    "clipseg_rd64": Known(
        summary="CLIPSeg: colours in what it is given the name of, a square of a picture in about a second on a CPU",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(f"{_CLIPSEG}/onnx/model.onnx",
                            "25c50e9a236fa16f309aafd54d363adb7cee9cc7ead8d93cf31a2610f8af4b37"),
            VOCAB: Remote(f"{_CLIPSEG}/vocab.json",
                          "5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363"),
            MERGES: Remote(f"{_CLIPSEG}/merges.txt",
                           "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a"),
        },
        size=352,
    ),
}


class WordsSegmenter:
    name = "words"

    def __init__(self, model: str | None = None, device: str | None = None, *,
                 settings: Settings | None = None) -> None:
        settings = settings or Settings.from_env()
        self.model = model or settings.model("segmentation") or DEFAULT_MODEL
        self.device = device or settings.device
        self._models_dir = settings.models_dir
        self._loaded: dict[str, Any] = {}

    def folder(self) -> Path:
        """The folder holding the model's files, downloading a known model if needed."""
        if self.model in KNOWN:
            folder = self._models_dir / "segmentation" / self.model
            for name, remote in KNOWN[self.model].files.items():
                fetch(remote, folder / name)
            return folder
        folder = Path(self.model).expanduser()
        missing = [name for name in (WEIGHTS, VOCAB, MERGES) if not (folder / name).is_file()]
        if missing:
            raise ModelError(
                f"no segmentation model {self.model!r}: it is not one of {', '.join(KNOWN)}, "
                f"and as a folder it lacks {', '.join(missing)}"
            )
        return folder

    def _load(self) -> dict[str, Any]:
        if not self._loaded:
            from ..detection.bpe import Tokenizer

            runtime.available()
            folder = self.folder()
            session = runtime.session(folder / WEIGHTS, self.device)
            given = {one.name: one for one in session.get_inputs()}
            gives = {one.name for one in session.get_outputs()}
            if not {"pixel_values", "input_ids", "attention_mask"} <= set(given) or "logits" not in gives:
                raise ModelError(
                    f"{folder / WEIGHTS} is not a segmenter that takes names: it takes {', '.join(sorted(given))} "
                    f"and gives {', '.join(sorted(gives))}, not pixel_values, input_ids and attention_mask for logits"
                )
            shape = given["pixel_values"].shape
            size = KNOWN[self.model].size if self.model in KNOWN else (
                shape[2] if len(shape) == 4 and isinstance(shape[2], int) else KNOWN[DEFAULT_MODEL].size)
            self._loaded.update(session=session, size=size, tokenizer=Tokenizer(folder / VOCAB, folder / MERGES))
        return self._loaded

    def segment(self, image: Path, names: Sequence[str], tile: int | None = None) -> Segments:
        import numpy as np
        from PIL import Image

        names = tidy(names)
        if not names:
            raise SegmentationError("a picture is told apart into the names it is given, and none were given")
        loaded = self._load()
        numbers, mask = written(loaded["tokenizer"], names)
        with Image.open(image) as opened:
            picture = opened.convert("RGB")
        wide, tall = picture.size
        total = np.zeros((len(names), tall, wide), dtype=np.float32)
        looks = np.zeros((tall, wide), dtype=np.float32)
        for left, top, side in squares(wide, tall, tile):
            square = picture.crop((left, top, left + side, top + side))
            pixels = _pixels(square, loaded["size"])
            logits = loaded["session"].run(["logits"], {
                "pixel_values": np.repeat(pixels[None], len(names), axis=0),
                "input_ids": numbers, "attention_mask": mask,
            })[0]
            scores = 1.0 / (1.0 + np.exp(-np.asarray(logits, dtype=np.float32).reshape(len(names), *logits.shape[-2:])))
            for row, one in enumerate(scores):
                full = np.asarray(Image.fromarray(one).resize((side, side), Image.Resampling.BILINEAR))
                total[row, top:top + side, left:left + side] += full
            looks[top:top + side, left:left + side] += 1
        return Segments(names, total / looks)


def squares(wide: int, tall: int, tile: int | None = None) -> list[tuple[int, int, int]]:
    """The squares a picture is looked at in, each `(left, top, side)`: they overlap by half and cover it all.

    A square is never wider than the picture's shorter side, so nothing but the picture is ever looked at; with
    no `tile` it is that wide.
    """
    if tile is not None and tile < 16:
        raise SegmentationError(f"a tile is a square of 16 pixels or more a side, not {tile}")
    side = min(tile or wide, wide, tall)

    def starts(length: int) -> list[int]:
        return sorted({*range(0, length - side, max(side // 2, 1)), length - side})

    return [(left, top, side) for top in starts(tall) for left in starts(wide)]


def written(tokenizer: Any, names: Sequence[str]) -> tuple[Any, Any]:
    """Names as the two arrays the model takes: each name's numbers in a row, and which of them are the name."""
    import numpy as np

    rows = [tokenizer.encode(name) for name in names]
    for name, row in zip(names, rows):
        if len(row) > NAME_LENGTH:
            raise SegmentationError(f"`{name}` is too long a name to look for: say it in fewer words")
    longest = max(len(row) for row in rows)
    numbers = np.full((len(rows), longest), tokenizer.end, dtype=np.int64)
    mask = np.zeros_like(numbers)
    for at, row in enumerate(rows):
        numbers[at, :len(row)] = row
        mask[at, :len(row)] = 1
    return numbers, mask


def _pixels(picture: Any, size: int) -> Any:
    """A square picture as the `3 x size x size` array the model takes."""
    import numpy as np
    from PIL import Image

    pixels = np.asarray(picture.resize((size, size), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    pixels = (pixels - np.array(MEAN, dtype=np.float32)) / np.array(SPREAD, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1))
