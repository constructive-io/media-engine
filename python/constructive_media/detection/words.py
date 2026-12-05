"""A detector that finds what it is told to look for, by name.

The other detectors know the classes they were trained on and nothing else. This
one is given names in words ("tripod", "parcel", "traffic cone") and looks for
those, so a thing no fixed list has can still be found. It is slower and makes
more mistakes than a detector trained for a class, so use that one for a
class it has: people, cars, the rest of COCO.

It runs OWLv2 (Apache-2.0) through ONNX Runtime: a picture and the names go in
together, and for each of some thousands of places in the picture it answers
how well each name fits and a box. `CONSTRUCTIVE_MEDIA_MODEL_DETECTION` picks
the model: a name from `KNOWN`, or a folder holding `model.onnx`, `vocab.json`
and `merges.txt`.

What to look for is given when the detector is made (`things=`), by
`looking_for`, or in the settings:

    CONSTRUCTIVE_MEDIA_EXTRA_DETECTION='{"find": ["tripod", "microphone"]}'

No weights ship with this repository. A known model is downloaded once into
the models folder and checked against a pinned hash.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import runtime
from ..models import ModelError, Remote, fetch
from ..settings import Settings
from . import Detection

DEFAULT_MODEL = "owlv2_base"

#: The files a model folder holds.
WEIGHTS = "model.onnx"
VOCAB = "vocab.json"
MERGES = "merges.txt"

#: The mean and spread of each colour CLIP's pictures have taken out of them.
MEAN = (0.48145466, 0.4578275, 0.40821073)
SPREAD = (0.26862954, 0.26130258, 0.27577711)
#: The most numbers a name may be written in, its start and end marks among them.
NAME_LENGTH = 16
#: The most names looked for in one pass over a picture.
NAMES_AT_ONCE = 32
#: Two boxes of one name that share this much of their ground are one thing.
SAME_THING = 0.5
#: The most boxes kept for a picture.
MOST = 100

_HUB = "https://huggingface.co/onnx-community"
_OWLV2 = f"{_HUB}/owlv2-base-patch16-ensemble-ONNX/resolve/180d6ef7599bd69bb48db5c72bd49ad03ddfab80"


@dataclass(frozen=True)
class Known:
    """A published model: what it is, its license, where its files are and the picture it takes."""

    summary: str
    license: str
    files: Mapping[str, Remote]
    size: int


KNOWN: dict[str, Known] = {
    "owlv2_base": Known(
        summary="OWLv2 base: finds things by the names it is given, at about a picture a second on a CPU",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(f"{_OWLV2}/onnx/model.onnx",
                            "ca3ea10811d55cd8763058c6eaddec514bbb91cc07ab774a0db0775346aef732"),
            VOCAB: Remote(f"{_OWLV2}/vocab.json",
                          "5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363"),
            MERGES: Remote(f"{_OWLV2}/merges.txt",
                           "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a"),
        },
        size=960,
    ),
}


def names(things: Iterable[str] | str | None) -> tuple[str, ...]:
    """Names to look for as they are kept: lower case, one space between words, each once, in the order given.

    A string is names with commas between.
    """
    if things is None:
        return ()
    if isinstance(things, str):
        things = things.split(",")
    kept: dict[str, None] = {}
    for thing in things:
        name = " ".join(str(thing).lower().split())
        if name:
            kept.setdefault(name)
    return tuple(kept)


class WordsDetector:
    name = "words"

    def __init__(
        self,
        model: str | None = None,
        device: str | None = None,
        *,
        things: Iterable[str] | str | None = None,
        settings: Settings | None = None,
    ) -> None:
        settings = settings or Settings.from_env()
        # The model the settings name may be the other detectors': it is this one's only when it is one of
        # these by name, or a folder with a vocabulary in it.
        named = settings.model("detection")
        if named and named not in KNOWN and not (Path(named).expanduser() / VOCAB).is_file():
            named = None
        self.model = model or named or DEFAULT_MODEL
        self.device = device or settings.device
        self.things = names(things) or _from_settings(settings)
        self._models_dir = settings.models_dir
        self._loaded: dict[str, Any] = {}

    def looking_for(self, things: Iterable[str] | str) -> WordsDetector:
        """This detector, looking for other things. The model it has loaded is shared, not loaded again."""
        other = copy.copy(self)
        other.things = names(things)
        return other

    def folder(self) -> Path:
        """The folder holding the model's files, downloading a known model if needed."""
        if self.model in KNOWN:
            folder = self._models_dir / "detection" / self.model
            for name, remote in KNOWN[self.model].files.items():
                fetch(remote, folder / name)
            return folder
        folder = Path(self.model).expanduser()
        missing = [name for name in (WEIGHTS, VOCAB, MERGES) if not (folder / name).is_file()]
        if missing:
            raise ModelError(
                f"no detection model {self.model!r} that takes names: it is not one of {', '.join(KNOWN)}, "
                f"and as a folder it lacks {', '.join(missing)}"
            )
        return folder

    def _load(self) -> dict[str, Any]:
        if not self._loaded:
            from .bpe import Tokenizer

            runtime.available()
            folder = self.folder()
            session = runtime.session(folder / WEIGHTS, self.device)
            given = {one.name: one for one in session.get_inputs()}
            gives = {one.name for one in session.get_outputs()}
            if not {"pixel_values", "input_ids", "attention_mask"} <= set(given) or not {"logits", "pred_boxes"} <= gives:
                raise ModelError(
                    f"{folder / WEIGHTS} is not a detector that takes names: it takes {', '.join(sorted(given))} "
                    f"and gives {', '.join(sorted(gives))}, not pixel_values, input_ids and attention_mask for "
                    "logits and pred_boxes"
                )
            size = KNOWN[self.model].size if self.model in KNOWN else _size(folder, given["pixel_values"].shape)
            self._loaded.update(session=session, size=size, tokenizer=Tokenizer(folder / VOCAB, folder / MERGES))
        return self._loaded

    def detect(self, images: Sequence[Path], confidence: float = 0.35) -> list[list[Detection]]:
        if not images:
            return []
        if not self.things:
            raise ModelError(
                "the words detector finds what it is told to look for, and was told nothing: name things with "
                '--find, or in CONSTRUCTIVE_MEDIA_EXTRA_DETECTION as {"find": ["tripod", "microphone"]}'
            )
        loaded = self._load()
        asked = [written(loaded["tokenizer"], self.things[start:start + NAMES_AT_ONCE])
                 for start in range(0, len(self.things), NAMES_AT_ONCE)]
        found: list[list[Detection]] = []
        for path in images:
            pixels, wide, tall = _pixels(path, loaded["size"])
            boxes: list[Detection] = []
            for start, (numbers, mask) in zip(range(0, len(self.things), NAMES_AT_ONCE), asked):
                logits, places = loaded["session"].run(
                    ["logits", "pred_boxes"],
                    {"pixel_values": pixels[None], "input_ids": numbers, "attention_mask": mask},
                )
                boxes.extend(decode(logits[0], places[0], self.things[start:start + NAMES_AT_ONCE], confidence,
                                    wide, tall))
            found.append(apart(boxes)[:MOST])
        return found


def _from_settings(settings: Settings) -> tuple[str, ...]:
    extra = settings.extra("detection")
    if not extra:
        return ()
    try:
        given = json.loads(extra)
        find = given.get("find") if isinstance(given, Mapping) else None
    except ValueError:
        find = None
    if find is None:
        return ()
    if not isinstance(find, (str, list)):
        raise ModelError('CONSTRUCTIVE_MEDIA_EXTRA_DETECTION names what to find as {"find": ["tripod", "microphone"]}')
    return names(find)


def _size(folder: Path, shape: Sequence[Any]) -> int:
    """The side of the square picture a model in a folder takes: what its graph or its published file says."""
    if len(shape) == 4 and isinstance(shape[2], int) and shape[2] == shape[3]:
        return shape[2]
    described = folder / "preprocessor_config.json"
    if described.is_file():
        given = json.loads(described.read_text()).get("size") or {}
        side = given.get("height") if isinstance(given, Mapping) else given
        if isinstance(side, int) and not isinstance(side, bool) and side > 0:
            return side
    return KNOWN[DEFAULT_MODEL].size


def written(tokenizer: Any, things: Sequence[str]) -> tuple[Any, Any]:
    """Names as the two arrays the model takes: each name's numbers in a row, and which of them are the name."""
    import numpy as np

    numbers = np.zeros((len(things), NAME_LENGTH), dtype=np.int64)
    mask = np.zeros_like(numbers)
    for row, thing in enumerate(things):
        row_numbers = tokenizer.encode(thing)
        if len(row_numbers) > NAME_LENGTH:
            raise ModelError(f"`{thing}` is too long a name to look for: say it in fewer words")
        numbers[row, :len(row_numbers)] = row_numbers
        mask[row, :len(row_numbers)] = 1
    return numbers, mask


def decode(logits: Any, boxes: Any, things: Sequence[str], confidence: float, wide: float = 1.0,
           tall: float = 1.0) -> list[Detection]:
    """One picture's detections from the model's raw answer, surest first.

    `logits` is `places x names` and `boxes` is `places x 4`: centre, width
    and height as shares of the square the picture was set in. Each place
    speaks for the name that fits it best. `wide` and `tall` are how much of
    that square the picture fills, so the boxes come back as shares of the
    picture.
    """
    import numpy as np

    scores = 1.0 / (1.0 + np.exp(-np.asarray(logits, dtype=np.float64)))
    best = scores.argmax(axis=-1)
    score = scores.max(axis=-1)
    found = []
    for place in np.argsort(-score, kind="stable"):
        if score[place] < confidence:
            break
        cx, cy, w, h = (float(v) for v in boxes[place])
        found.append(Detection.from_corners(
            things[int(best[place])], float(score[place]),
            cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, wide, tall,
        ))
    return found


def apart(found: Sequence[Detection], same: float = SAME_THING) -> list[Detection]:
    """The boxes with each thing once: of boxes of one name on one thing, the surest is kept."""
    from .check import overlap

    kept: list[Detection] = []
    for box in sorted(found, key=lambda one: -one.confidence):
        if box.w > 0 and box.h > 0 and all(one.label != box.label or overlap(one, box) < same for one in kept):
            kept.append(box)
    return kept


def _pixels(path: Path, size: int) -> tuple[Any, float, float]:
    """An image file as the `3 x size x size` array the model takes, and how much of it the picture fills.

    The picture is set in the top left of a grey square as wide as its longer
    side, as the model was trained, so nothing in it is stretched.
    """
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        picture = image.convert("RGB")
    side = max(picture.size)
    square = Image.new("RGB", (side, side), (128, 128, 128))
    square.paste(picture, (0, 0))
    pixels = np.asarray(square.resize((size, size), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    pixels = (pixels - np.array(MEAN, dtype=np.float32)) / np.array(SPREAD, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)), picture.size[0] / side, picture.size[1] / side
