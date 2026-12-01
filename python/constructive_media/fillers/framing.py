"""The punch-in: a jump cut hidden as a change of camera.

Where a cut jumps, the shot after it is shown a little closer (`ZOOM`), framed on the
speaker, and the next shot that jumps goes back out. A viewer reads a change of size as a
second camera, not as a jump; an editor does this by hand on every panel. Nothing in the
picture is made up, so nothing can melt. The price is softness: the closer shot is the
same pixels made bigger.

The speaker is found by torchvision's keypoint model (BSD-3-Clause): of the faces seen
clearly, the biggest (eye to ear). The crop puts their eyes a little above the middle,
the way a camera operator would, and never goes past the edge of the frame.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

ZOOM = 1.15
#: Where the speaker's eyes sit in the closer shot, from the top.
EYES_AT = 0.38
CLEAR = 3.0
PERSON = 0.7


@dataclass(frozen=True)
class Punch:
    """A crop of the frame, in pixels, shown at the frame's full size."""

    x: int
    y: int
    width: int
    height: int


_network = None


def _model():
    global _network
    if _network is None:
        from torchvision.models.detection import KeypointRCNN_ResNet50_FPN_Weights, keypointrcnn_resnet50_fpn

        _network = keypointrcnn_resnet50_fpn(weights=KeypointRCNN_ResNet50_FPN_Weights.DEFAULT, progress=False).eval()
    return _network


def speaker(frame: np.ndarray) -> tuple[float, float] | None:
    """Where the speaker's eyes are (pixels): the biggest face seen clearly, or None."""
    import torch

    with torch.no_grad():
        found = _model()([torch.from_numpy(np.ascontiguousarray(frame)).permute(2, 0, 1).float() / 255])[0]
    best, size = None, 0.0
    for k, score in enumerate(found["scores"]):
        if score < PERSON:
            continue
        points = found["keypoints"][k, :5, :2].numpy()  # nose, eyes, ears
        sure = found["keypoints_scores"][k, :5].numpy()
        if np.median(sure) < CLEAR:
            continue
        span = float(np.ptp(points[:, 0]))
        if span > size:
            eyes = points[1:3].mean(axis=0)
            best, size = (float(eyes[0]), float(eyes[1])), span
    return best


def punch(width: int, height: int, eyes: tuple[float, float] | None, zoom: float = ZOOM) -> Punch:
    """The closer framing: `zoom` times closer, on the speaker's eyes, inside the frame."""
    w = int(round(width / zoom / 2)) * 2
    h = int(round(height / zoom / 2)) * 2
    ex, ey = eyes if eyes else (width / 2, height * EYES_AT)
    x = min(max(0, int(round(ex - w / 2))), width - w)
    y = min(max(0, int(round(ey - h * EYES_AT))), height - h)
    return Punch(x, y, w, h)
