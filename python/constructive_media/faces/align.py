"""A face turned and scaled so its eyes, nose and mouth sit where a model expects.

Face models are taught on faces cut out the same way: five points moved onto
five fixed places in a small square. The fewest changes that do that, without
stretching the face, are a turn, one scale and a shift (a similarity), found by
least squares (Umeyama, 1991). Pillow does the warp, so no OpenCV is needed.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

#: Where the five points go in a 112 x 112 square, as faces were cut for the
#: ArcFace family of models, SFace among them.
TEMPLATE_112 = (
    (38.2946, 51.6963),
    (73.5318, 51.5014),
    (56.0252, 71.7366),
    (41.5493, 92.3655),
    (70.7299, 92.2041),
)


def similarity(source: Any, target: Any) -> Any:
    """The 2 x 3 matrix that best takes the `source` points onto the `target` points."""
    import numpy as np

    source = np.asarray(source, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    count = len(source)
    mean_s, mean_t = source.mean(axis=0), target.mean(axis=0)
    centred_s, centred_t = source - mean_s, target - mean_t
    covariance = centred_t.T @ centred_s / count
    u, singular, vt = np.linalg.svd(covariance)
    sign = np.eye(2)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        sign[1, 1] = -1
    rotation = u @ sign @ vt
    spread = (centred_s ** 2).sum() / count
    scale = (singular * np.diag(sign)).sum() / spread if spread else 1.0
    shift = mean_t - scale * rotation @ mean_s
    return np.hstack([scale * rotation, shift[:, None]])


def crop(image: Any, points: Sequence[tuple[float, float]], size: int = 112,
         template: Sequence[tuple[float, float]] = TEMPLATE_112) -> Any:
    """The face whose five points (in pixels of `image`) are given, as a `size` square."""
    import numpy as np
    from PIL import Image

    placed = np.asarray(template, dtype=np.float64) * (size / 112.0)
    forward = np.vstack([similarity(points, placed), [0.0, 0.0, 1.0]])
    # Pillow asks, for each pixel of the result, where to read from: the inverse.
    back = np.linalg.inv(forward)
    return image.transform((size, size), Image.Transform.AFFINE, data=tuple(back[:2].ravel()),
                           resample=Image.Resampling.BILINEAR)
