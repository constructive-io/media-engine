"""The default face finder: YuNet finds faces, SFace puts each into numbers.

Both are OpenCV's own models from its model zoo, run here through ONNX
Runtime (MIT) with numpy and Pillow, and without OpenCV, whose wheels the
engine does not take (docs/LICENSING.md).

- YuNet (MIT) finds faces and five points on each: small and fast, and it
  finds faces down to about ten pixels across.
- SFace (Apache-2.0) turns a face, cut out by those five points, into 128
  numbers. Two faces of one person have a cosine of 0.363 or more by its
  makers' measure; 99.4% of the pairs in their test were told right.

A large photograph is looked at whole and then in four overlapping quarters,
so the faces at the back of a family group are seen at a size YuNet can find.

No weights ship with this repository. The two files are downloaded once into
the models folder and checked against a pinned hash.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import runtime
from ..models import Remote, fetch
from ..settings import Settings
from . import Face, upright
from .align import crop

MODEL = "yunet-2023mar+sface-2021dec"
#: The side of the square YuNet is shown.
SIZE = 640
#: Faces fewer pixels across than this, in the photograph, are left out: their
#: numbers are noise, and nobody can tell who they are either.
LEAST_PIXELS = 24
#: Above this many pixels on its long side, a photograph is also looked at in quarters.
TILE_ABOVE = 1400
#: Two boxes that overlap by more than this are one face.
OVERLAP = 0.3

_YUNET = "https://huggingface.co/opencv/face_detection_yunet/resolve/3cc26e7f1014a5ee5d74a42acee58bafc9d0a310"
_SFACE = "https://huggingface.co/opencv/face_recognition_sface/resolve/3d7082438a6e4551e840c9b2bb60b71e8da4b524"

FILES: dict[str, Remote] = {
    "yunet.onnx": Remote(f"{_YUNET}/face_detection_yunet_2023mar.onnx",
                         "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    "sface.onnx": Remote(f"{_SFACE}/face_recognition_sface_2021dec.onnx",
                         "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"),
}

#: The two models by name, as docs/MODELS.md lists them: what each is, its license and its file.
PARTS: dict[str, tuple[str, str, Remote]] = {
    "yunet-2023mar": ("YuNet: finds faces and five points on each, down to about ten pixels across", "MIT",
                      FILES["yunet.onnx"]),
    "sface-2021dec": ("SFace: a face as 128 numbers, close for one person and apart for two", "Apache-2.0",
                      FILES["sface.onnx"]),
}


class OnnxFaces:
    name = "onnx"
    model = MODEL

    def __init__(self, device: str | None = None, *, settings: Settings | None = None) -> None:
        settings = settings or Settings.from_env()
        self.device = device or settings.device
        self._folder = settings.models_dir / "faces" / MODEL
        self._finder: Any = None
        self._namer: Any = None

    def _load(self) -> None:
        if self._finder is None:
            runtime.available()
            paths = {name: fetch(remote, self._folder / name) for name, remote in FILES.items()}
            self._finder = runtime.session(paths["yunet.onnx"], self.device)
            self._namer = runtime.session(paths["sface.onnx"], self.device)

    def find(self, images: Sequence[Path], confidence: float = 0.6) -> list[list[Face]]:
        self._load()
        return [self.faces(upright(path), confidence) for path in images]

    def faces(self, image: Any, confidence: float = 0.6) -> list[Face]:
        """The faces in a Pillow RGB image, each with its numbers."""
        self._load()
        width, height = image.size
        found = self._look(image, 0, 0, width, height, confidence)
        if max(width, height) > TILE_ABOVE:
            for left, top, right, bottom in quarters(width, height):
                found += self._look(image, left, top, right, bottom, confidence)
        kept = [row for row in nms(found, OVERLAP)
                if min(row[2] - row[0], row[3] - row[1]) >= LEAST_PIXELS]
        faces = []
        for x0, y0, x1, y1, score, *points in kept:
            pairs = list(zip(points[0::2], points[1::2]))
            vector = self._numbers(image, pairs)
            faces.append(Face(
                x=max(x0, 0) / width, y=max(y0, 0) / height,
                w=(min(x1, width) - max(x0, 0)) / width, h=(min(y1, height) - max(y0, 0)) / height,
                score=float(score),
                landmarks=tuple(float(v / (width if i % 2 == 0 else height)) for i, v in enumerate(points)),
                embedding=vector,
            ))
        faces.sort(key=lambda face: (round(face.y, 1), face.x))
        return faces

    def _look(self, image: Any, left: int, top: int, right: int, bottom: int,
              confidence: float) -> list[list[float]]:
        """YuNet's faces in one part of the image, in the image's pixels."""
        import numpy as np
        from PIL import Image

        part = image.crop((left, top, right, bottom)) if (left, top, right, bottom) != (0, 0, *image.size) else image
        scale = SIZE / max(part.size)
        shown = part.resize((max(1, round(part.size[0] * scale)), max(1, round(part.size[1] * scale))),
                            Image.Resampling.BILINEAR)
        canvas = np.zeros((SIZE, SIZE, 3), dtype=np.float32)
        canvas[:shown.size[1], :shown.size[0]] = np.asarray(shown, dtype=np.float32)
        # YuNet was taught on OpenCV's blue-green-red order, at 0 to 255.
        blob = canvas[:, :, ::-1].transpose(2, 0, 1)[None].copy()
        outputs = dict(zip([o.name for o in self._finder.get_outputs()],
                           self._finder.run(None, {self._finder.get_inputs()[0].name: blob})))
        rows = decode(outputs, confidence)
        for row in rows:
            for i in range(0, 4):
                row[i] = row[i] / scale + (left if i % 2 == 0 else top)
            for i in range(5, 15):
                row[i] = row[i] / scale + (left if i % 2 == 1 else top)
        return rows

    def _numbers(self, image: Any, points: list[tuple[float, float]]) -> Any:
        """SFace's 128 numbers for the face at these five points, at unit length."""
        import numpy as np

        face = crop(image, points, 112)
        # SFace takes red-green-blue at 0 to 255.
        blob = np.asarray(face, dtype=np.float32).transpose(2, 0, 1)[None].copy()
        vector = self._namer.run(None, {self._namer.get_inputs()[0].name: blob})[0][0].astype(np.float32)
        return vector / (np.linalg.norm(vector) or 1.0)


def decode(outputs: dict[str, Any], confidence: float, size: int = SIZE) -> list[list[float]]:
    """YuNet's raw answer as rows of x0, y0, x1, y1, score and ten point coordinates.

    It answers on three grids, of 8, 16 and 32 pixels. Each cell says how sure
    it is of a face (two numbers whose geometric mean is the score), where the
    box is relative to the cell, and where the five points are.
    """
    import numpy as np

    rows: list[list[float]] = []
    for stride in (8, 16, 32):
        cols = size // stride
        cls = np.clip(outputs[f"cls_{stride}"][0, :, 0], 0, 1)
        obj = np.clip(outputs[f"obj_{stride}"][0, :, 0], 0, 1)
        score = np.sqrt(cls * obj)
        for index in np.flatnonzero(score >= confidence):
            r, c = divmod(int(index), cols)
            bx, by, bw, bh = outputs[f"bbox_{stride}"][0, index]
            cx, cy = (c + bx) * stride, (r + by) * stride
            w, h = float(np.exp(bw)) * stride, float(np.exp(bh)) * stride
            kps = outputs[f"kps_{stride}"][0, index]
            points = []
            for n in range(5):
                points += [float((kps[2 * n] + c) * stride), float((kps[2 * n + 1] + r) * stride)]
            rows.append([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, float(score[index]), *points])
    return rows


def nms(rows: list[list[float]], overlap: float) -> list[list[float]]:
    """The surest of each set of boxes that overlap by more than `overlap` (intersection over union)."""
    kept: list[list[float]] = []
    for row in sorted(rows, key=lambda r: -r[4]):
        if all(iou(row, other) <= overlap for other in kept):
            kept.append(row)
    return kept


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def quarters(width: int, height: int, share: float = 0.6) -> list[tuple[int, int, int, int]]:
    """Four overlapping parts of an image, each `share` of its width and height."""
    w, h = round(width * share), round(height * share)
    return [(0, 0, w, h), (width - w, 0, width, h), (0, height - h, w, height), (width - w, height - h, width, height)]
