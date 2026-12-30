"""Local person fallback for frames on which the face tracker found no face."""
import math
from pathlib import Path


class PersonMask:
    """Return a coarse presence vote. Never retain the image or probability mask."""

    def __init__(self):
        from mediapipe.tasks.python import BaseOptions, vision
        model = Path(__file__).with_name("selfie_segmenter_landscape.tflite")
        self._task = vision.ImageSegmenter.create_from_options(
            vision.ImageSegmenterOptions(base_options=BaseOptions(model_asset_buffer=model.read_bytes()),
                                         output_confidence_masks=True, output_category_mask=False))

    def vote(self, frame):
        import cv2
        import mediapipe as mp
        import numpy as np
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (256, max(96, min(256, round(h * 256 / w)))),
                           interpolation=cv2.INTER_LINEAR)
        image = mp.Image(image_format=mp.ImageFormat.SRGB,
                         data=cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
        result = self._task.segment(image)
        if not result.confidence_masks:
            return None
        mask = result.confidence_masks[0].numpy_view()
        # Ignore isolated specks and do not make a positive/negative decision
        # at the boundary of a partial silhouette.
        strong = np.count_nonzero(mask >= .85) / mask.size
        if strong >= .025:
            return True
        if strong < .006 and np.count_nonzero(mask >= .6) < .02 * mask.size:
            return False
        return None

    def close(self):
        self._task.close()


class PresenceTracker:
    """Use face detection for the fast path. Probe only on sustained absence."""

    START_DELAY = .40
    CONFIRM_DELAY = .30
    INTERVAL = .75
    UNLOAD_AFTER = 45.

    def __init__(self, factory=PersonMask):
        self._factory = factory
        self._model = None
        self._missing_since = None
        self._last_probe = self._retry = -math.inf
        self._vote = None
        self.state = "checking"

    def close(self):
        model, self._model = self._model, None
        if model is not None:
            try:
                model.close()
            except (RuntimeError, ValueError, OSError):
                pass

    def sample(self, now, frame, face):
        if face or frame is None:
            self._missing_since = self._vote = None
            self.state = "face" if face else "checking"
            if self._model is not None and now - self._last_probe >= self.UNLOAD_AFTER:
                self.close()
            return self.state
        if self._missing_since is None:
            self._missing_since = now
            self.state = "checking"
        interval = self.INTERVAL if self._vote == self.state else self.CONFIRM_DELAY
        if (now - self._missing_since < self.START_DELAY or now < self._retry
                or now - self._last_probe < interval):
            return self.state
        self._last_probe = now
        try:
            if self._model is None:
                self._model = self._factory()
            vote = self._model.vote(frame)
        except Exception as exc:
            # A missing or unsupported secondary model must never interrupt
            # the primary detector or tell the user they left their desk.
            print("[presence] unavailable:", type(exc).__name__)
            self.close()
            self._retry = now + 30.
            vote = None
        if vote is None:
            self._vote = None
            self.state = "checking"
        else:
            candidate = "person" if vote else "away"
            if candidate == self._vote:
                self.state = candidate
            self._vote = candidate
        return self.state
