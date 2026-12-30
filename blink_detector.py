"""MediaPipe video adapter for Dryless blink recognition."""
from collections import deque
from pathlib import Path
import ctypes
import math
import time

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

import config
from blink_motion import BlinkMotion, EyeState
from eye_classifier import EyeClassifier
from gaze import GAZE_INDICES, SideView, head_offset, pixel_point

_FACE_MODEL = str(Path(__file__).resolve().with_name("face_landmarker.task"))
LEFT_EYE_IDX = [362, 385, 387, 263, 373, 380]
RIGHT_EYE_IDX = [33, 160, 158, 133, 153, 144]
_EYES = (*LEFT_EYE_IDX, *RIGHT_EYE_IDX)
_EYE_COUNT = max(_EYES) + 1
_TRACKED = (*_EYES, *GAZE_INDICES)


def _sparse_adapter(task):
    """Use only the pinned wheel's own result types and serial dispatcher."""
    if getattr(mp, "__version__", "") != "0.10.33" or type(task) is not mp_vision.FaceLandmarker:
        return None
    try:
        from mediapipe.tasks.python.vision import face_landmarker as api
        return (api.FaceLandmarkerResultC, api.landmark_lib.NormalizedLandmark.from_ctypes,
                api.FaceLandmarkerResult.from_ctypes, task._lib.MpFaceLandmarkerDetectForVideo,
                task._lib.MpFaceLandmarkerCloseResult, task._handle)
    except (AttributeError, ImportError):
        return None


def _eye_points(result, convert, indices=_EYES):
    """Copy the requested landmarks before their native result is closed."""
    if not result.face_landmarks_count:
        return None
    face = result.face_landmarks[0]
    if face.landmarks_count < _EYE_COUNT:
        return []
    points = [None] * face.landmarks_count
    for index in indices:
        if index < len(points):
            points[index] = convert(face.landmarks[index])
    return points


def _measure_eye(landmarks, indices, width, height):
    if len(landmarks) <= max(indices):
        return None
    points = []
    for i in indices:
        point = pixel_point(landmarks[i], width, height)
        if point is None:
            return None
        points.append(point)
    # Measure perpendicular to the corner axis in pixels. This compensates
    # for in-plane head tilt and for non-square video aspect ratios.
    dx = points[3][0] - points[0][0]
    dy = points[3][1] - points[0][1]
    span = math.hypot(dx, dy)
    if span < 8 or abs(dx) < .5 * span:
        return None
    def gap(upper, lower):
        x, y = points[upper]
        u, v = points[lower]
        return (dx * (v - y) - dy * (u - x)) / (span * span)
    first, second = gap(1, 5), gap(2, 4)
    if min(first, second) < -.06 or abs(first - second) > .45:
        return None
    return max(0., (first + second) / 2), span, points


def _eye_contrast(frame, eye):
    """Verify image detail independently of the fitted face mesh.

    The mesh can infer an eye behind an opaque object. Sample a small patch
    centered on its corners even when the lid gap goes to zero. A visible
    closed lid still has a lash line. No extra inference or retained image.
    """
    _, span, points = eye
    cx = round((points[0][0] + points[3][0]) * .5)
    cy = round((points[0][1] + points[3][1]) * .5)
    rx, ry = max(2, round(span * .25)), max(2, round(span * .16))
    patch = frame[max(0, cy-ry):cy+ry, max(0, cx-rx):cx+rx]
    if not patch.size:
        return 0.
    return cv2.meanStdDev(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY))[1][0, 0]


def _roi(frame, rect):
    x, y, w, h = rect
    patch = cv2.resize(frame[y:y+h, x:x+w], (16, 8), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)


class BlinkDetector:
    def __init__(self, *, use_eye_model=True):
        # The buffer avoids path-encoding issues without a shared temp file.
        options = mp_vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_buffer=Path(_FACE_MODEL).read_bytes()),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=.3,
            min_face_presence_confidence=.3,
            min_tracking_confidence=.3,
            output_face_blendshapes=False,
        )
        self.landmarker = mp_vision.FaceLandmarker.create_from_options(options)
        self._adapter = _sparse_adapter(self.landmarker)
        self._last_ms = -1
        self._motion = BlinkMotion()
        self._side = SideView()
        self._rois = []
        self._anchor = None
        self._mesh_times = deque(maxlen=256)
        self.mesh_hz = self.eye_scores = None
        self.eye_quality = "unavailable"
        try:
            self._classifier = EyeClassifier() if use_eye_model else None
        except (OSError, cv2.error):
            # Preserve the geometric path on machines with a broken DNN backend.
            self._classifier = None
        # detect_for_video is synchronous. Only the latest image size is kept,
        # and OpenCV replaces the destination on a format or resolution change.
        self._rgb = None
        self._shape = None
        self.blink_count = 0
        self.face_detected = self.measurement_valid = self.calibrating = False
        self.needs_fast_sample = False
        self.last_blink_time = None
        self.current_openness = 0.
        self._is_open = False
        self._ratio = None

    def _detect(self, image):
        if self._adapter:
            result_type, convert, full_result, detect, close, handle = self._adapter
            try:
                result = result_type()
                detect(handle, image._image_ptr, None, self._last_ms, ctypes.byref(result))
            except (AttributeError, TypeError, ValueError, RuntimeError, ctypes.ArgumentError):
                # A rejected call may have consumed its timestamp. Never reuse it.
                self._adapter = None
                self._last_ms += 1
            else:
                try:
                    return _eye_points(result, convert, _TRACKED)
                except Exception:
                    # Reuse this inference with the stock converter. No second
                    # inference or mutable global adapter, even on fallback.
                    self._adapter = None
                    faces = full_result(result).face_landmarks
                    return faces[0] if faces else None
                finally:
                    close(ctypes.byref(result))
        faces = self.landmarker.detect_for_video(image, self._last_ms).face_landmarks
        return faces[0] if faces else None

    def should_sample(self, frame):
        """Check for a short motion on a frame we would otherwise skip."""
        if frame.shape != self._shape:
            return True
        for rect, before in self._rois:
            diff = cv2.absdiff(_roi(frame, rect), before)
            if cv2.mean(diff)[0] >= (6 if self._anchor else 10):
                return True
        return False

    def _predict(self, frame, left, right):
        if self._classifier is not None:
            try:
                return self._classifier.predict(frame, left, right)
            except cv2.error:
                self._classifier = None
        return None

    def _stable_eyes(self, frame, now):
        """Reuse *positions* briefly, never a classification or a closure."""
        if self._anchor is None or self._motion.fast or len(self._rois) != 2:
            return None
        stamp, marks, left, right = self._anchor
        if not 0 < now - stamp < .12 or self.should_sample(frame):
            return None
        scores = self._predict(frame, left, right)
        if not scores or min(scores) < .70:
            return None
        self.eye_scores = scores
        return marks, left, right

    @property
    def eye_state(self):
        return self._motion.state

    @property
    def side_view(self):
        return self._side.active

    @property
    def reminder_valid(self):
        return self.eye_state in (EyeState.OPEN, EyeState.CLOSED, EyeState.OPENING, EyeState.RESTING)

    def tracking_lost(self, now):
        """A failed read breaks closure evidence, unlike a deliberate stride."""
        self._side.reset()
        self._motion.sample(now, None, config.BLINK_RATIO_THRESHOLD,
                            config.MIN_CLOSED_MS, config.MIN_CLOSED_FRAMES, face_present=False)
        self.face_detected = self.measurement_valid = self.calibrating = False
        self.last_blink_time = self._ratio = None
        self._is_open = False
        self.needs_fast_sample = True
        self._rois.clear()
        self._anchor = self.eye_scores = self.mesh_hz = None
        self._mesh_times.clear()
        self.eye_quality = "unavailable"

    def process_frame(self, frame, *, now=None, draw=True):
        """Process a captured BGR frame. All times are monotonic seconds."""
        now = time.monotonic() if now is None else now
        self.eye_scores = None
        stable = self._stable_eyes(frame, now)
        if stable is None:
            self._anchor = None
            self._rois.clear()
            self._rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB, dst=self._rgb)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=self._rgb)
            self._last_ms = max(self._last_ms + 1, int(now * 1000))
            marks = self._detect(mp_img)
            self._mesh_times.append(now)
        else:
            marks, left, right = stable
        while self._mesh_times and now - self._mesh_times[0] > 2.:
            self._mesh_times.popleft()
        span = now - self._mesh_times[0] if self._mesh_times else 0.
        self.mesh_hz = round((len(self._mesh_times) - 1) / span, 1) if span >= .75 else None
        self._shape = frame.shape
        self.face_detected = marks is not None
        self.eye_quality = "landmarks" if self.face_detected else "no_face"
        self.current_openness = 0.
        height, width = frame.shape[:2]
        eyes = yaw = None
        if self.face_detected:
            if stable is None:
                left = _measure_eye(marks, LEFT_EYE_IDX, width, height)
                right = _measure_eye(marks, RIGHT_EYE_IDX, width, height)
            if left and right and min(left[1], right[1]) >= .40 * max(left[1], right[1]):
                eyes = left[0], right[0]
                self.current_openness = sum(eyes) / 2
                yaw = head_offset(marks, left, right, width, height)
                self.eye_quality = "pose"
                if yaw is not None:
                    weaker, stronger = sorted((_eye_contrast(frame, left), _eye_contrast(frame, right)))
                    # Reject featureless or extremely one-sided evidence.
                    # Low contrast never constitutes proof of closed eyes.
                    if weaker < max(3., stronger * .12):
                        yaw = None
                        self.eye_quality = "contrast"
                    else:
                        if stable is None:
                            self.eye_scores = self._predict(frame, left, right)
                        self.eye_quality = ("ok" if self.eye_scores else
                                            "crop" if self._classifier else "unavailable")
                        if self.eye_quality == "crop":
                            yaw = None
        if yaw is None:
            self.eye_scores = self._anchor = None
            self._rois.clear()

        blinked = self._motion.sample(now, eyes, config.BLINK_RATIO_THRESHOLD,
                                      config.MIN_CLOSED_MS, config.MIN_CLOSED_FRAMES,
                                      face_present=self.face_detected, reliable_view=yaw is not None,
                                      scores=self.eye_scores)
        if blinked:
            self.blink_count += 1
        if blinked or not self.measurement_valid or not self._motion.valid or self.last_blink_time is None:
            self.last_blink_time = now
        self.measurement_valid = self._motion.valid
        self.calibrating = self._motion.calibrating
        self.needs_fast_sample = self._motion.fast
        self._is_open = self.eye_state == EyeState.OPEN
        if self._is_open and yaw is not None:
            self._side.sample(now, yaw, marks, left, right, width, height)
        else:
            self._side.reset()
        self._ratio = self._motion.ratio
        if (self._is_open and not self.needs_fast_sample and self.eye_scores
                and min(self.eye_scores) >= .70):
            if stable is None:
                self._anchor = (now, marks, left, right)
        else:
            self._anchor = None
        if eyes and (self.measurement_valid or self.calibrating):
            for _, span, points in (left, right):
                if (stable is None and not self.needs_fast_sample
                        and (config.PROCESS_EVERY_N_FRAMES > 1 or self._anchor)):
                    cx = (points[0][0] + points[3][0]) * .5
                    cy = (points[0][1] + points[3][1]) * .5
                    x, y = max(0, int(cx - span * .55)), max(0, int(cy - span * .34))
                    rect = (x, y, int(span * 1.1), int(span * .58))
                    self._rois.append((rect, _roi(frame, rect)))
                if draw and self.reminder_valid:
                    color = ((74, 161, 78) if self._is_open else
                             (179, 68, 68))
                    cv2.polylines(frame, [np.array(points, dtype=np.int32)],
                                  True, color, 1, cv2.LINE_AA)

        baseline = self._motion.baselines
        debug = {
            "mesh_refreshed": stable is None,
            "eye_quality": self.eye_quality,
            "eye_scores": self.eye_scores,
            "openness": self.current_openness,
            "baseline": sum(baseline) / 2 if baseline else None,
            "ratio": self._ratio,
            "is_open": self._is_open,
            "eye_state": self.eye_state.value,
            "calibrating": self.calibrating,
        }
        return frame, blinked, max(0., now - self.last_blink_time), debug

    def get_stats(self, no_blink_sec):
        return {
            "face_detected": self.face_detected,
            "no_blink_sec": round(no_blink_sec, 1),
            "blink_count": self.blink_count,
            "alerting": (self.reminder_valid and self._is_open
                         and no_blink_sec >= config.NO_BLINK_ALERT_SEC),
        }

    def reset(self):
        self.last_blink_time = None

    def release(self):
        self._side.reset()
        self._rois.clear()
        self._anchor = self._classifier = None
        self._rgb = None
        self._adapter = None
        self.landmarker.close()
