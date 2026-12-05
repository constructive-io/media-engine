"""The default detector: transformer detectors through ONNX Runtime (MIT).

It runs any detector exported to ONNX in the DETR family's shape: one image
tensor in, `logits` and `pred_boxes` out, which is how D-FINE, RF-DETR,
RT-DETR and their relatives are published. The models it knows by name are
D-FINE and RF-DETR (both Apache-2.0): real-time on a CPU, with no non-maximum
suppression step.

`CONSTRUCTIVE_MEDIA_MODEL_DETECTION` picks the model: a name from `KNOWN`, or a
folder holding `model.onnx` and the `config.json` that names its labels. A
folder may also hold the `preprocessor_config.json` its model was published
with, which says the size of picture it takes.

No weights ship with this repository. A known model is downloaded once into
the models folder and checked against a pinned hash.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import runtime
from ..models import ModelError, Remote, fetch
from ..settings import Settings
from . import Detection, common

DEFAULT_MODEL = "dfine_n"
INPUT_SIZE = 640

#: The files a model folder holds.
WEIGHTS = "model.onnx"
CONFIG = "config.json"
#: A file a model folder may hold: how its model's pictures are prepared.
PREPARATION = "preprocessor_config.json"

#: The mean and spread of each colour that some models have taken out of a picture.
MEAN = (0.485, 0.456, 0.406)
SPREAD = (0.229, 0.224, 0.225)

_HUB = "https://huggingface.co/onnx-community"


@dataclass(frozen=True)
class Known:
    """A published model: what it is, its license and where its files are."""

    summary: str
    license: str
    files: Mapping[str, Remote]
    #: The side of the square picture it takes, in pixels.
    size: int = INPUT_SIZE
    #: Whether `MEAN` and `SPREAD` are taken out of the picture first.
    normalized: bool = False
    #: Its folder in the models folder, when that is not its name: a model
    #: pinned anew is kept apart from the files fetched for it before.
    folder: str | None = None


KNOWN: dict[str, Known] = {
    "dfine_n": Known(
        summary="D-FINE nano, trained on COCO: the fastest",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(
                f"{_HUB}/dfine-nano-coco-ONNX/resolve/89df95b0e8575ff9879f13351bafe69bbe8e6823/onnx/model.onnx",
                "f7febe9695cd6f71120abbeb0642d3d6b6c6bcc36f0ba1d79b66d302b5860814",
            ),
            CONFIG: Remote(
                f"{_HUB}/dfine-nano-coco-ONNX/resolve/89df95b0e8575ff9879f13351bafe69bbe8e6823/config.json",
                "5d21f41e25acc8bc5cc5b2da19ceaf8ee1b55ef3ba55b695d897863e74d230e9",
            ),
        },
        # The export pinned before this one found a third of what the model finds.
        folder="dfine_n-89df95b",
    ),
    "dfine_s": Known(
        summary="D-FINE small, trained on COCO: finds more, at about half the speed",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(
                f"{_HUB}/dfine_s_coco-ONNX/resolve/a3cf03147a9b86c78475139115c8ac142577352d/onnx/model.onnx",
                "cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238",
            ),
            CONFIG: Remote(
                f"{_HUB}/dfine_s_coco-ONNX/resolve/a3cf03147a9b86c78475139115c8ac142577352d/config.json",
                "9338ef3863d6e95627d4ab06009fa85b1dd523b346b5c3595de2b08862136e99",
            ),
        },
    ),
    "rfdetr_nano": Known(
        summary="RF-DETR nano, trained on COCO: finds as much as D-FINE small, a little faster",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(
                f"{_HUB}/rfdetr_nano-ONNX/resolve/eae21cee0687a91bcf9fa071605c48d7705d2d91/onnx/model.onnx",
                "9cbac6b11ce34a03034e4d5a24cfac5f18632fd6761d1311dd640232088d7fee",
            ),
            CONFIG: Remote(
                f"{_HUB}/rfdetr_nano-ONNX/resolve/eae21cee0687a91bcf9fa071605c48d7705d2d91/config.json",
                "246ba9f59fb646d9c76de7a6b8d0b36babc06f03564bb68c5d46fa01eb21faac",
            ),
        },
        size=384,
        normalized=True,
    ),
    "rfdetr_small": Known(
        summary="RF-DETR small, trained on COCO: finds more than either D-FINE, at about a third of the speed of the fastest",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(
                f"{_HUB}/rfdetr_small-ONNX/resolve/63463b68b200177d1fea7015f11f3cebb0ba4eeb/onnx/model.onnx",
                "121cc1476a7b69d865ca4bdc2bca59a3239020d227e4c3f35a811bef81aeb7f1",
            ),
            CONFIG: Remote(
                f"{_HUB}/rfdetr_small-ONNX/resolve/63463b68b200177d1fea7015f11f3cebb0ba4eeb/config.json",
                "246ba9f59fb646d9c76de7a6b8d0b36babc06f03564bb68c5d46fa01eb21faac",
            ),
        },
        size=512,
        normalized=True,
    ),
    "rfdetr_medium": Known(
        summary="RF-DETR medium, trained on COCO: finds the most, at about a quarter of the speed of the fastest",
        license="Apache-2.0",
        files={
            WEIGHTS: Remote(
                f"{_HUB}/rfdetr_medium-ONNX/resolve/8553cefdd984bbaeb9d9ca8743d6a6a1c3e29dce/onnx/model.onnx",
                "768928acf337ac86d069c9d55a929e11e563c1e1d272a3ffc9366248d66b2654",
            ),
            CONFIG: Remote(
                f"{_HUB}/rfdetr_medium-ONNX/resolve/8553cefdd984bbaeb9d9ca8743d6a6a1c3e29dce/config.json",
                "246ba9f59fb646d9c76de7a6b8d0b36babc06f03564bb68c5d46fa01eb21faac",
            ),
        },
        size=576,
        normalized=True,
    ),
}


class OnnxDetector:
    name = "onnx"

    def __init__(
        self,
        model: str | None = None,
        device: str | None = None,
        *,
        settings: Settings | None = None,
    ) -> None:
        settings = settings or Settings.from_env()
        self.model = model or settings.model("detection") or DEFAULT_MODEL
        self.device = device or settings.device
        self._models_dir = settings.models_dir
        self._session: Any = None
        self._input = ""
        self._labels: dict[int, str] = {}
        self._size = INPUT_SIZE
        self._normalized = False

    def folder(self) -> Path:
        """The folder holding the model's files, downloading a known model if needed."""
        if self.model in KNOWN:
            known = KNOWN[self.model]
            folder = self._models_dir / "detection" / (known.folder or self.model)
            for name, remote in known.files.items():
                fetch(remote, folder / name)
            return folder
        folder = Path(self.model).expanduser()
        missing = [name for name in (WEIGHTS, CONFIG) if not (folder / name).is_file()]
        if missing:
            raise ModelError(
                f"no detection model {self.model!r}: it is not one of {', '.join(KNOWN)}, "
                f"and as a folder it lacks {' and '.join(missing)}"
            )
        return folder

    def _load(self) -> Any:
        if self._session is None:
            runtime.available()
            folder = self.folder()
            config = json.loads((folder / CONFIG).read_text())
            labels = config.get("id2label")
            if not labels:
                raise ModelError(f"{folder / CONFIG} names no labels (it has no id2label)")
            self._labels = {int(index): common(label) for index, label in labels.items()}
            self._size, self._normalized = self._preparation(folder, config)
            session = runtime.session(folder / WEIGHTS, self.device)
            outputs = {output.name for output in session.get_outputs()}
            if not {"logits", "pred_boxes"} <= outputs:
                raise ModelError(
                    f"{folder / WEIGHTS} is not a detector this adapter can read: "
                    f"it gives {', '.join(sorted(outputs))}, not logits and pred_boxes"
                )
            self._input = session.get_inputs()[0].name
            self._session = session
        return self._session

    def _preparation(self, folder: Path, config: Mapping[str, Any]) -> tuple[int, bool]:
        """The size of picture the model takes, and whether it is normalized first.

        A known model says both. A folder says them in the file its model was
        published with, when it holds one; RF-DETR is normalized whatever that
        file says, because the ones it is published with say it is not.
        """
        if self.model in KNOWN:
            return KNOWN[self.model].size, KNOWN[self.model].normalized
        size, normalized = INPUT_SIZE, config.get("model_type") == "rf_detr"
        described = folder / PREPARATION
        if described.is_file():
            preparation = json.loads(described.read_text())
            given = preparation.get("size") or {}
            side = given.get("height") if isinstance(given, Mapping) else given
            if side is not None:
                if not isinstance(side, int) or isinstance(side, bool) or side < 1 or (
                    isinstance(given, Mapping) and given.get("width") != side
                ):
                    raise ModelError(f"{described} names no square size a picture can be made: {given!r}")
                size = side
            normalized = normalized or bool(preparation.get("do_normalize"))
        return size, normalized

    def detect(self, images: Sequence[Path], confidence: float = 0.35) -> list[list[Detection]]:
        if not images:
            return []
        session = self._load()
        found: list[list[Detection]] = []
        for path in images:
            logits, boxes = session.run(["logits", "pred_boxes"], {self._input: _pixels(path, self._size, self._normalized)[None]})
            found.append(decode(logits[0], boxes[0], self._labels, confidence))
        return found


def decode(logits: Any, boxes: Any, labels: Mapping[int, str], confidence: float) -> list[Detection]:
    """One image's detections from the model's raw answer, surest first.

    `logits` is `queries x classes` and `boxes` is `queries x 4`: centre, width
    and height as shares of the image. Each query speaks for its likeliest class.
    """
    import numpy as np

    scores = 1.0 / (1.0 + np.exp(-np.asarray(logits, dtype=np.float64)))
    best = scores.argmax(axis=-1)
    score = scores.max(axis=-1)
    found = []
    for query in np.argsort(-score, kind="stable"):
        if score[query] < confidence:
            break
        cx, cy, w, h = (float(v) for v in boxes[query])
        found.append(Detection.from_corners(
            labels.get(int(best[query]), str(int(best[query]))), float(score[query]),
            cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, 1.0, 1.0,
        ))
    return found


def _pixels(path: Path, size: int = INPUT_SIZE, normalized: bool = False) -> Any:
    """An image file as the `3 x size x size` array the model takes.

    The image is stretched to a square, so the box shares the model answers
    with are already shares of the original frame. `normalized` takes `MEAN`
    out of each colour and divides by `SPREAD`, for a model trained that way.
    """
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        square = image.convert("RGB").resize((size, size), Image.Resampling.BILINEAR)
    pixels = np.asarray(square, dtype=np.float32) / 255.0
    if normalized:
        pixels = (pixels - np.array(MEAN, dtype=np.float32)) / np.array(SPREAD, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1))

