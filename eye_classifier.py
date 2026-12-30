"""Intel open-closed-eye-0001, run on two registered crops in one CPU batch."""
import math
from pathlib import Path

import cv2
import numpy as np


_MODEL = Path(__file__).with_name("open-closed-eye.onnx")
_SIZE = 32
_CENTER = (_SIZE - 1) * .5


def _geometry(eye):
    """Corner midpoint and width, independent of eyelid opening or iris position."""
    if eye is None:
        return None
    _, span, points = eye
    if len(points) < 4 or not (8. <= span < math.inf):
        return None
    a, b = points[0], points[3]
    if a is None or b is None:
        return None
    return (a[0] + b[0]) * .5, (a[1] + b[1]) * .5, span


def _crop(frame, geometry, cosine, sine):
    # Map output pixel centers directly into the source. This combines the
    # reference demo's 1.8x square, roll correction and resize in one pass.
    x, y, span = geometry
    scale = 1.8 * span / _SIZE
    u, v = scale * cosine, scale * sine
    extent = _CENTER * (abs(u) + abs(v))
    h, w = frame.shape[:2]
    if not (extent <= x <= w - 1 - extent and extent <= y <= h - 1 - extent):
        return None
    transform = np.array(((u, -v, x - _CENTER * (u - v)),
                          (v,  u, y - _CENTER * (u + v))), dtype=np.float32)
    return cv2.warpAffine(frame, transform, (_SIZE, _SIZE),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)


class EyeClassifier:
    """One instance per detector worker. No frames are kept between calls."""

    def __init__(self):
        # Reading bytes handles Windows paths containing non-ASCII characters.
        self._net = cv2.dnn.readNetFromONNX(np.frombuffer(_MODEL.read_bytes(), np.uint8))

    def predict(self, frame, left, right):
        """Return left/right open probabilities, or None for incomplete crops.

        The network only knows open and closed. The caller checks visibility
        and image quality separately before interpreting these scores.
        """
        a, b = _geometry(left), _geometry(right)
        if a is None or b is None:
            return None
        # The interocular axis is more stable than angles of individual lids.
        dx, dy = a[0] - b[0], a[1] - b[1]
        distance = math.hypot(dx, dy)
        if not (max(a[2], b[2]) < distance < math.inf):
            return None
        scale = math.copysign(1. / distance, dx)
        cosine, sine = dx * scale, dy * scale
        left_crop = _crop(frame, a, cosine, sine)
        right_crop = _crop(frame, b, cosine, sine)
        if left_crop is None or right_crop is None:
            return None
        blob = cv2.dnn.blobFromImages([left_crop, right_crop], 1. / 255, (_SIZE, _SIZE),
                                      (127., 127., 127.), swapRB=False)
        self._net.setInput(blob)
        # As in Intel's gaze_estimation_demo, column one is P(open) for
        # the original ONNX weights, verified with the official eye samples.
        scores = self._net.forward().reshape(2, 2)
        p, q = float(scores[0, 1]), float(scores[1, 1])
        return (p, q) if 0. <= p <= 1. and 0. <= q <= 1. else None
