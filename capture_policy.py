"""Camera worker scheduling. Import only after the user starts capture."""
from collections import deque
import math

import cv2
import numpy as np


def limit_opencv_threads():
    # BGR conversion and the small motion probes can over-subscribe OpenCV.
    # Keep existing stricter limits; MediaPipe's inference threads are separate.
    if cv2.getNumThreads() > 2:
        cv2.setNumThreads(2)


def _thumbnail(frame):
    gray = cv2.cvtColor(cv2.resize(frame, (40, 32)), cv2.COLOR_BGR2GRAY)
    return cv2.blur(gray, (7, 7)).astype(np.float32)


class CapturePolicy:
    """Reduce inference only on a hidden, repeatedly empty, quiet scene."""

    EMPTY_SAMPLES = 6
    PROBE_INTERVAL = .19

    def __init__(self):
        self._last = -math.inf
        self._misses = 0
        self._background = None
        self._wake_until = -math.inf
        self._times = deque(maxlen=256)
        self._next_rate = -math.inf
        self.sample_hz = None

    def should_detect(self, frame, index, now, interval, visible, detector):
        gap = now - self._last
        if visible and self._background is not None:
            self._background = None
            self._misses = 0
            return True
        if detector.needs_fast_sample or gap >= self.PROBE_INTERVAL:
            return True
        if index % interval and gap < max(.060, interval / 32):
            return detector.should_sample(frame)
        if self._background is None or now < self._wake_until:
            return True
        thumb = _thumbnail(frame)
        delta = thumb - self._background
        # Ignore whole-frame exposure changes. Compare against a slow-moving
        # reference so a gradual return can trigger the fast path too.
        motion = np.mean(np.abs(delta - delta.mean()))
        cv2.accumulateWeighted(thumb, self._background, .02)
        if motion >= 1.18:
            self._wake_until = now + .4
            return True
        return detector.should_sample(frame)

    def observed(self, now, frame, face, visible):
        if not face or now - self._last > .5:
            self._times.clear()
            self._next_rate = -math.inf
            self.sample_hz = None
        self._last = now
        if face:
            self._times.append(now)
            while self._times[0] < now - 2.0:
                self._times.popleft()
            span = now - self._times[0]
            if now >= self._next_rate and span >= .75:
                self.sample_hz = round((len(self._times) - 1) / span, 1)
                self._next_rate = now + 1.0
        if face or visible:
            self._misses = 0
            self._background = None
            self._wake_until = -math.inf
        else:
            self._misses += 1
            if self._misses == self.EMPTY_SAMPLES:
                self._background = _thumbnail(frame)
