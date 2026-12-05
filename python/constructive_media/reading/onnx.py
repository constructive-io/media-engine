"""The built-in reader: PP-OCRv6 through ONNX Runtime (MIT), with no OpenCV.

PP-OCR reads a page in two steps, each a small model: one finds where the
lines of text are (a map of how likely each pixel is to be text), the other
reads each line, cut out and laid flat. The models are PaddlePaddle's own
(Apache-2.0); everything around them, the cutting out of lines included, is
done here with numpy, scipy and pillow. The usual way to run them brings
OpenCV, whose wheels bundle LGPL builds of the FFmpeg libraries.

`CONSTRUCTIVE_MEDIA_MODEL_READING` picks the models: a name from `KNOWN`, or a
folder holding `det.onnx`, `rec.onnx` and the `rec.yml` that lists the
characters the reader knows.

It never loops, says where each line is and how sure it is, and counts in its
notes any line it left out as read too unsurely. It makes character mistakes a larger model does
not (a 0 for an O, an S for a $), and reads a page in rows, top to bottom,
whatever its columns: it is a witness, and a reader of its own when nothing
else is there.

No weights ship with this repository. A known model is downloaded once into
the models folder and checked against a pinned hash.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import runtime
from ..models import ModelError, Remote, fetch
from ..settings import Settings
from . import Line, Reading

DEFAULT_MODEL = "ppocrv6_small"

#: The files a model folder holds.
DET, DET_CONFIG, REC, REC_CONFIG = "det.onnx", "det.yml", "rec.onnx", "rec.yml"

#: The longest side a page is looked at, in pixels, for finding its lines.
LONGEST_SIDE = 2000
#: Below this, a pixel is not text; a line found surer than `BOX_SURE` on average is kept; each line's box is
#: grown by this much of its area over its edge, as the finder was trained to have it.
THRESHOLD, BOX_SURE, UNCLIP = 0.2, 0.45, 1.4
#: A line read less surely than this is left out, as noise.
LINE_SURE = 0.5
#: Lines are read at this height, in batches of this many.
LINE_HEIGHT, BATCH = 48, 8
#: What a cut-out line is read at, at least: a width of this many times its height.
NARROWEST = 320 / 48

_HUB = "https://huggingface.co/PaddlePaddle"


@dataclass(frozen=True)
class Known:
    """A published pair of models: what they are, their license and where their files are."""

    summary: str
    license: str
    files: Mapping[str, Remote]


def _pair(size: str, det: tuple[str, str, str], rec: tuple[str, str, str]) -> dict[str, Remote]:
    out = {}
    for (onnx, config), (revision, onnx_hash, config_hash), part in (
            ((DET, DET_CONFIG), det, "det"), ((REC, REC_CONFIG), rec, "rec")):
        base = f"{_HUB}/PP-OCRv6_{size}_{part}_onnx/resolve/{revision}"
        out[onnx] = Remote(f"{base}/inference.onnx", onnx_hash)
        out[config] = Remote(f"{base}/inference.yml", config_hash)
    return out


KNOWN: dict[str, Known] = {
    "ppocrv6_small": Known(
        summary="PP-OCRv6 small, 31 MB: finds lines and reads them",
        license="Apache-2.0",
        files=_pair(
            "small",
            ("28fe5895c24fd108c19eb3e8479f4ab385fbfc62",
             "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e",
             "193f435274bf9f0b5f71a929bbfbcf148282df7e633b34e7c373e8f44741b516"),
            ("b8f84f0b80c529de40b4fbb3544b84fa7233a513",
             "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634",
             "ab078671bb49f06228eadccd34f1bb501e157f7a047095ffb943ba81512c77d1"),
        ),
    ),
}


class OnnxReader:
    name = "onnx"

    def __init__(self, model: str | None = None, device: str | None = None, *,
                 settings: Settings | None = None) -> None:
        settings = settings or Settings.from_env()
        self.model = model or settings.model("reading") or DEFAULT_MODEL
        self.device = device or settings.device
        self.recipe = f"t{THRESHOLD}-b{BOX_SURE}-u{UNCLIP}-s{LONGEST_SIDE}"
        self._models_dir = settings.models_dir
        self._det: Any = None
        self._rec: Any = None
        self._characters: list[str] = []
        self._post: dict[str, float] = {}

    def folder(self) -> Path:
        """The folder holding the models' files, downloading a known pair if needed."""
        if self.model in KNOWN:
            folder = self._models_dir / "reading" / self.model
            for name, remote in KNOWN[self.model].files.items():
                fetch(remote, folder / name)
            return folder
        folder = Path(self.model).expanduser()
        missing = [name for name in (DET, REC, REC_CONFIG) if not (folder / name).is_file()]
        if missing:
            raise ModelError(
                f"no reading model {self.model!r}: it is not one of {', '.join(KNOWN)}, "
                f"and as a folder it lacks {' and '.join(missing)}"
            )
        return folder

    def ready(self) -> bool:
        """Whether the models are here, so reading fetches nothing."""
        if self.model in KNOWN:
            folder = self._models_dir / "reading" / self.model
            return all((folder / name).is_file() for name in KNOWN[self.model].files)
        folder = Path(self.model).expanduser()
        return all((folder / name).is_file() for name in (DET, REC, REC_CONFIG))

    def _load(self) -> tuple[Any, Any]:
        if self._det is None:
            runtime.available()
            folder = self.folder()
            self._characters = characters((folder / REC_CONFIG).read_text(encoding="utf-8"))
            if not self._characters:
                raise ModelError(f"{folder / REC_CONFIG} lists no characters (it has no character_dict)")
            config = folder / DET_CONFIG
            self._post = post_process(config.read_text(encoding="utf-8")) if config.is_file() else {}
            self._rec = runtime.session(folder / REC, self.device)
            self._det = runtime.session(folder / DET, self.device)
        return self._det, self._rec

    def read(self, image: Path) -> Reading:
        import numpy as np
        from PIL import Image

        began = time.monotonic()
        det, rec = self._load()
        with Image.open(image) as opened:
            picture = opened.convert("RGB")
        width, height = picture.size
        pixels = np.asarray(picture)[:, :, ::-1]          # the models were trained on BGR
        rows = self.find(det, pixels)
        boxes = [box for row in rows for box in row]
        cut = [flat(picture, box) for box in boxes]
        # A line written downwards may read from the top or from the bottom: it is read both ways, and the surer
        # reading is kept.
        turned = [k for k, box in enumerate(boxes) if downwards(box)]
        read = self.recognise(rec, cut + [cut[k].rotate(180) for k in turned])
        for n, k in enumerate(turned):
            if read[len(boxes) + n][1] > read[k][1]:
                read[k] = read[len(boxes) + n]
        read = read[:len(boxes)]
        lines: list[Line] = []
        written: list[str] = []
        unsure = 0
        k = 0
        for row in rows:
            kept = []
            for box in row:
                text, sure = read[k]
                k += 1
                if not text.strip():
                    continue
                if sure < LINE_SURE:
                    unsure += 1
                    continue
                xs, ys = [p[0] for p in box], [p[1] for p in box]
                left, top = max(min(xs), 0.0), max(min(ys), 0.0)
                right, bottom = min(max(xs), width), min(max(ys), height)
                kept.append(Line(text.strip(), (left / width, top / height, (right - left) / width,
                                                (bottom - top) / height), round(float(sure), 4)))
            lines += kept
            if kept:
                written.append(" ".join(line.text for line in kept))
        notes = (f"{unsure} line{'s' if unsure != 1 else ''} left out, read less surely than {LINE_SURE}",) \
            if unsure else ()
        return Reading("\n".join(written), tuple(lines), self.name, self.model, time.monotonic() - began,
                       notes=notes)

    def find(self, det: Any, pixels: Any) -> list[list[list[tuple[float, float]]]]:
        """Where the lines of text are, row by row in reading order: each a box of four corners, in pixels of the
        picture, top left first and then clockwise."""
        import numpy as np
        from PIL import Image

        height, width = pixels.shape[:2]
        scale = min(1.0, LONGEST_SIDE / max(height, width))
        h = max(32, int(round(height * scale / 32)) * 32)
        w = max(32, int(round(width * scale / 32)) * 32)
        resized = np.asarray(Image.fromarray(np.ascontiguousarray(pixels)).resize((w, h), Image.Resampling.BILINEAR),
                             dtype=np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        tensor = ((resized - mean) / std).transpose(2, 0, 1)[None].astype(np.float32)
        probability = det.run(None, {det.get_inputs()[0].name: tensor})[0][0, 0]
        boxes = boxes_from(probability, self._post.get("thresh", THRESHOLD), self._post.get("box_thresh", BOX_SURE),
                           self._post.get("unclip_ratio", UNCLIP))
        sx, sy = width / w, height / h
        return in_reading_order([[(x * sx, y * sy) for x, y in box] for box in boxes])

    def recognise(self, rec: Any, lines: Sequence[Any]) -> list[tuple[str, float]]:
        """What each cut-out line says, and how sure the reader is of it."""
        import numpy as np

        out: list[tuple[str, float]] = [("", 0.0)] * len(lines)
        order = sorted(range(len(lines)), key=lambda k: lines[k].size[0] / max(lines[k].size[1], 1))
        for start in range(0, len(order), BATCH):
            batch = order[start:start + BATCH]
            widest = max([NARROWEST] + [lines[k].size[0] / max(lines[k].size[1], 1) for k in batch])
            room = int(math.ceil(LINE_HEIGHT * widest))
            tensor = np.zeros((len(batch), 3, LINE_HEIGHT, room), dtype=np.float32)
            for row, k in enumerate(batch):
                tensor[row, :, :, :] = 0.0
                laid = _line_pixels(lines[k], room)
                tensor[row, :, :, :laid.shape[2]] = laid
            scores = rec.run(None, {rec.get_inputs()[0].name: tensor})[0]
            for row, k in enumerate(batch):
                out[k] = decode(scores[row], self._characters)
        return out


def _line_pixels(line: Any, room: int) -> Any:
    """A cut-out line as the reader takes it: 48 pixels tall, as wide as its shape says up to `room`, BGR, from -1
    to 1."""
    import numpy as np
    from PIL import Image

    w, h = line.size
    wide = min(room, max(1, int(math.ceil(LINE_HEIGHT * w / max(h, 1)))))
    resized = np.asarray(line.resize((wide, LINE_HEIGHT), Image.Resampling.BILINEAR), dtype=np.float32)[:, :, ::-1]
    return ((resized / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)


def decode(scores: Any, known: Sequence[str]) -> tuple[str, float]:
    """One line's text from the reader's scores, step by step (CTC): the likeliest character at each step, the same
    character twice running read once, and the blank (0) read as nothing. The surety is the mean of the kept steps'
    scores. `known` is the reader's characters; a space follows them."""
    import numpy as np

    best = np.asarray(scores).argmax(axis=-1)
    sure = np.asarray(scores).max(axis=-1)
    text, kept, last = [], [], -1
    for step, index in enumerate(best.tolist()):
        if index != last and index != 0:
            text.append(known[index - 1] if index - 1 < len(known) else " ")
            kept.append(float(sure[step]))
        last = index
    return "".join(text), (sum(kept) / len(kept) if kept else 0.0)


def boxes_from(probability: Any, threshold: float = THRESHOLD, box_sure: float = BOX_SURE,
               unclip: float = UNCLIP) -> list[list[tuple[float, float]]]:
    """The boxes of the lines on a map of how likely each pixel is to be text: each patch of likely pixels, as the
    smallest box around it at any angle, kept when it is sure enough on average and grown as the finder expects."""
    import numpy as np
    from scipy import ndimage

    probability = np.asarray(probability, dtype=np.float32)
    marked = probability > threshold
    labels, count = ndimage.label(marked, structure=np.ones((3, 3), dtype=bool))
    out = []
    for index, where in enumerate(ndimage.find_objects(labels), start=1):
        if where is None:
            continue
        ys, xs = np.nonzero(labels[where] == index)
        if len(xs) < 4:
            continue
        points = np.stack([xs + where[1].start, ys + where[0].start], axis=1).astype(np.float64)
        rect = smallest_rectangle(points)
        if rect is None or min(rect[1]) < 3:
            continue
        if box_mean(probability, corners(rect)) < box_sure:
            continue
        (cx, cy), (w, h), angle = rect
        grow = w * h * unclip / (2 * (w + h))
        rect = ((cx, cy), (w + 2 * grow, h + 2 * grow), angle)
        if min(rect[1]) < 5:
            continue
        box = corners(rect)
        top, bottom = probability.shape
        out.append([(min(max(x, 0.0), bottom), min(max(y, 0.0), top)) for x, y in box])
    return out


def smallest_rectangle(points: Any) -> tuple[tuple[float, float], tuple[float, float], float] | None:
    """The smallest rectangle around some points, at whatever angle: its centre, its width and height (the width
    along the angle), and the angle in radians."""
    import numpy as np

    hull = convex_hull(points)
    if len(hull) < 3:
        return None
    edges = np.roll(hull, -1, axis=0) - hull
    angles = np.unique(np.mod(np.arctan2(edges[:, 1], edges[:, 0]), math.pi / 2))
    best = None
    for angle in angles:
        c, s = math.cos(angle), math.sin(angle)
        turned = hull @ np.array([[c, -s], [s, c]])
        low, high = turned.min(axis=0), turned.max(axis=0)
        w, h = high - low
        if best is None or w * h < best[0]:
            mid = (low + high) / 2
            centre = np.array([[c, -s], [s, c]]) @ mid
            best = (w * h, (float(centre[0]), float(centre[1])), (float(w), float(h)), float(angle))
    assert best is not None
    _, centre, (w, h), angle = best
    # The side nearest level is the width, so a line written across is read across; one written downwards comes
    # out taller than it is wide, and is turned when it is cut out.
    if angle > math.pi / 4:
        w, h, angle = h, w, angle - math.pi / 2
    return centre, (w + 1.0, h + 1.0), angle


def convex_hull(points: Any) -> Any:
    """The corners of the smallest convex shape around some points, in order (the monotone chain). Only the
    leftmost and rightmost point of each row can be a corner, so only those are looked at."""
    import numpy as np

    points = np.asarray(points, dtype=np.float64)
    rows: dict[float, list[float]] = {}
    for x, y in points.tolist():
        low_high = rows.get(y)
        if low_high is None:
            rows[y] = [x, x]
        else:
            low_high[0], low_high[1] = min(low_high[0], x), max(low_high[1], x)
    candidates = sorted({(x, y) for y, (a, b) in rows.items() for x in (a, b)})
    if len(candidates) < 3:
        return np.asarray(candidates, dtype=np.float64)

    def turn(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in candidates:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(candidates):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.asarray(lower[:-1] + upper[:-1], dtype=np.float64)


def corners(rect: tuple[tuple[float, float], tuple[float, float], float]) -> list[tuple[float, float]]:
    """A rectangle's four corners: top left, top right, bottom right, bottom left, as a line of text is read."""
    (cx, cy), (w, h), angle = rect
    c, s = math.cos(angle), math.sin(angle)
    along, across = (c * w / 2, s * w / 2), (-s * h / 2, c * h / 2)
    return [(cx - along[0] - across[0], cy - along[1] - across[1]),
            (cx + along[0] - across[0], cy + along[1] - across[1]),
            (cx + along[0] + across[0], cy + along[1] + across[1]),
            (cx - along[0] + across[0], cy - along[1] + across[1])]


def box_mean(probability: Any, box: Sequence[tuple[float, float]]) -> float:
    """How likely to be text the pixels inside a box are, on average."""
    import numpy as np
    from PIL import Image, ImageDraw

    height, width = probability.shape
    xs, ys = [p[0] for p in box], [p[1] for p in box]
    x0, x1 = max(int(math.floor(min(xs))), 0), min(int(math.ceil(max(xs))), width - 1)
    y0, y1 = max(int(math.floor(min(ys))), 0), min(int(math.ceil(max(ys))), height - 1)
    if x1 < x0 or y1 < y0:
        return 0.0
    mask = Image.new("L", (x1 - x0 + 1, y1 - y0 + 1), 0)
    ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in box], fill=1)
    inside = np.asarray(mask, dtype=bool)
    if not inside.any():
        return 0.0
    return float(probability[y0:y1 + 1, x0:x1 + 1][inside].mean())


def flat(picture: Any, box: Sequence[tuple[float, float]]) -> Any:
    """A line cut out of a picture and laid flat: its box straightened into an upright rectangle. A box much taller
    than it is wide is a line written downwards, and is turned to read across."""
    from PIL import Image

    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = box
    wide = max(2, int(round(max(math.dist((x0, y0), (x1, y1)), math.dist((x3, y3), (x2, y2))))))
    tall = max(2, int(round(max(math.dist((x0, y0), (x3, y3)), math.dist((x1, y1), (x2, y2))))))
    # Pillow's quad is the source's top left, bottom left, bottom right and top right.
    cut = picture.transform((wide, tall), Image.Transform.QUAD, (x0, y0, x3, y3, x2, y2, x1, y1),
                            Image.Resampling.BICUBIC)
    if downwards(box):
        cut = cut.rotate(90, expand=True)
    return cut


def in_reading_order(boxes: list[list[tuple[float, float]]]) -> list[list[list[tuple[float, float]]]]:
    """Boxes in rows, top to bottom, and left to right along each row. A box is on a row when its middle is level
    with the row's topmost box, within half the smaller of their heights. A line written downwards (a stamp, a
    margin) is a row of its own, after the rest, top to bottom."""
    def span(box: list[tuple[float, float]]) -> tuple[float, float]:
        return min(p[1] for p in box), max(p[1] for p in box)

    rows: list[list[list[tuple[float, float]]]] = []
    for box in sorted((b for b in boxes if not downwards(b)), key=lambda b: (span(b)[0], min(p[0] for p in b))):
        top, bottom = span(box)
        if rows:
            first_top, first_bottom = span(rows[-1][0])
            if abs((top + bottom) - (first_top + first_bottom)) / 2 <= min(bottom - top, first_bottom - first_top) / 2:
                rows[-1].append(box)
                continue
        rows.append([box])
    rows += [[box] for box in sorted((b for b in boxes if downwards(b)), key=lambda b: span(b)[0])]
    return [sorted(row, key=lambda b: min(p[0] for p in b)) for row in rows]


def downwards(box: Sequence[tuple[float, float]]) -> bool:
    """Whether a box holds a line written downwards: much taller than it is wide."""
    return math.dist(box[0], box[3]) >= 1.5 * math.dist(box[0], box[1])


def characters(config: str) -> list[str]:
    """The characters a reader knows, in the order of its scores, from its `inference.yml`: the list under
    `character_dict`, each a plain or single-quoted YAML scalar."""
    out: list[str] = []
    inside = False
    for raw in config.splitlines():
        if not inside:
            inside = raw.strip() == "character_dict:"
            continue
        found = re.match(r"^\s*- (.*)$", raw)
        if not found:
            if raw.strip():
                break
            continue
        value = found.group(1)
        if len(value) >= 2 and value[0] == value[-1] == "'":
            value = value[1:-1].replace("''", "'")
        elif len(value) >= 2 and value[0] == value[-1] == '"':
            try:
                value = json.loads(value)       # YAML's double quotes escape as JSON's do, for these
            except ValueError:
                value = value[1:-1]
        out.append(value)
    return out


def post_process(config: str) -> dict[str, float]:
    """The finder's own thresholds, from its `inference.yml` (`thresh`, `box_thresh`, `unclip_ratio`)."""
    out: dict[str, float] = {}
    inside = False
    for raw in config.splitlines():
        if raw.startswith("PostProcess:"):
            inside = True
            continue
        if inside and raw and not raw.startswith(" "):
            break
        found = re.match(r"^\s+(thresh|box_thresh|unclip_ratio):\s*([0-9.]+)\s*$", raw) if inside else None
        if found:
            out[found.group(1)] = float(found.group(2))
    return out
