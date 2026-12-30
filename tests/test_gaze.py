"""Synthetic face geometry and video-adapter checks. No camera or user data."""
from importlib.util import find_spec
import math
import os
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from blink_motion import EyeState
from gaze import GAZE_INDICES, SideView, head_offset


W, H = 320, 240


def mesh(*, gaze=(0., 0.), yaw=0., pitch=.06, roll=0., depth=0., opening=.30, scale=1.):
    """Make pixel geometry in a face-local coordinate system, then roll it."""
    marks = [None] * 478
    c, s = math.cos(roll), math.sin(roll)

    def point(i, x, y, z=0.):
        u, v = W/2 + c*x - s*y, H/2 + s*x + c*y
        marks[i] = SimpleNamespace(x=u/W, y=v/H, z=z/W)
        return u, v

    point(1, yaw*160, pitch*180 + 9)
    point(234, -80, 0)
    point(454, 80, 0)
    point(10, 0, -81)
    point(152, 0, 99, depth*180)

    def eye(indices, iris, cx, span, offset):
        points = [point(i, cx + x*span, -15 + y*span*opening)
                  for i, (x, y) in zip(indices, ((-.5, 0), (-.25, -.5), (.25, -.5),
                                                (.5, 0), (.25, .5), (-.25, .5)))]
        point(iris, cx + offset*span, -15)
        return opening, span, points

    left = eye((362, 385, 387, 263, 373, 380), 473, 35, 30 * scale, gaze[0])
    right = eye((33, 160, 158, 133, 153, 144), 468, -35, 30, gaze[1])
    return marks, left, right


class GazeTests(unittest.TestCase):
    def test_pose_uses_neither_iris_nor_lid_opening(self):
        for roll in (-.5, 0., .5):
            for opening in (.30, .01):
                for yaw in (-.25, 0., .25):
                    marks, left, right = mesh(roll=roll, yaw=yaw, opening=opening)
                    marks[468] = marks[473] = None
                    self.assertAlmostEqual(head_offset(marks, left, right, W, H), yaw)

    def test_extreme_pose_or_truncated_face_is_not_measurable(self):
        for case in (dict(yaw=.43), dict(yaw=-.43), dict(pitch=.36), dict(depth=1.30),
                     dict(depth=math.nan), dict(scale=.5)):
            self.assertIsNone(head_offset(*mesh(**case), W, H), case)
        marks, left, right = mesh()
        marks[234] = None
        self.assertIsNone(head_offset(marks, left, right, W, H))
        marks, left, right = mesh()
        marks[1].presence = .2
        self.assertIsNone(head_offset(marks, left, right, W, H))
        marks, left, right = mesh()
        left[2][3] = (W - .1, 120.)
        self.assertIsNone(head_offset(marks, left, right, W, H))

    def test_tilted_eyes_both_sides_and_head_only_at_variable_rates(self):
        for sign in (-1, 1):
            for hz in (10, 15, 30, 60):
                for case in (dict(yaw=.24*sign), dict(gaze=(.11*sign, .19*sign))):
                    geometry = mesh(**case, roll=.45)
                    yaw = head_offset(*geometry, W, H)
                    tracker = SideView()
                    tracker.sample(0., yaw, *geometry, W, H)
                    self.assertFalse(tracker.active)
                    for i in range(1, hz):
                        tracker.sample(i/hz, yaw, *geometry, W, H)
                    self.assertTrue(tracker.active, case)

    def test_counter_rotating_irises_do_not_override_a_sustained_head_turn(self):
        tracker = SideView()
        for i, d in enumerate([-.12, -.16] * 5):
            tracker.sample(i/30, .24, *mesh(yaw=.24, gaze=(d, d)), W, H)
            if i >= 3:
                self.assertTrue(tracker.active)

    def test_bad_unilateral_and_converging_irises_do_not_trigger(self):
        for gaze in ((0., 0.), (.04, .06), (-.16, .16), (.28, .01), (.5, .5)):
            tracker = SideView()
            for i in range(10):
                tracker.sample(i/15, 0., *mesh(gaze=gaze), W, H)
                self.assertFalse(tracker.active)
        for bad in (None, SimpleNamespace(x=.39, y=.44, visibility=.1),
                    SimpleNamespace(x=.39, y=.1), SimpleNamespace(x=math.nan, y=.44)):
            marks, left, right = mesh(gaze=(.16, .16))
            marks[468] = bad
            for i in range(10):
                tracker.sample(i/15, 0., marks, left, right, W, H)
                self.assertFalse(tracker.active)

    def test_hysteresis_and_stale_or_opposite_samples(self):
        tracker = SideView()
        for t, offset, expected in ((0., .15, False), (.10, -.15, False), (.45, -.15, False),
                                    (.55, -.15, True), (.65, -.09, True), (.75, -.11, True),
                                    (.85, -.03, False)):
            tracker.sample(t, 0., *mesh(gaze=(offset, offset)), W, H)
            self.assertEqual(tracker.active, expected)


@unittest.skipUnless(all(find_spec(name) for name in ('cv2', 'numpy', 'mediapipe')),
                     'Camera dependencies optional on shared CI')
class VideoGazeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DRYLESS_DATA_DIR=tmp):
            import blink_detector as bd
            cls.bd = bd

    def test_sparse_video_indices_preserve_optional_landmarks(self):
        for n in (468, 478):
            face = SimpleNamespace(landmarks_count=n, landmarks=list(range(n)))
            source = SimpleNamespace(face_landmarks_count=1, face_landmarks=[face])
            points = self.bd._eye_points(source, int, self.bd._TRACKED)
            expected = set(self.bd._EYES) | {i for i in GAZE_INDICES if i < n}
            self.assertEqual({p for p in points if p is not None}, expected)

    def test_featureless_eye_has_no_authority_even_when_mesh_infers_a_lid(self):
        with patch.object(self.bd.mp_vision.FaceLandmarker, 'create_from_options'):
            detector = self.bd.BlinkDetector(use_eye_model=False)  # Synthetic stripes have no eyelids.
        self.addCleanup(detector.release)
        frame = self.bd.np.full((H, W, 3), 100, dtype='uint8')
        frame[::2] += 60
        now = 0.
        for opening, cover, count in ((.3, None, 16), (.3, 'left', 42), (.3, None, 16),
                                       (.05, 'right', 54), (.3, None, 16), (.05, 'both', 54),
                                       (.3, None, 16), (.05, None, 54)):
            detector.landmarker.detect_for_video.return_value = SimpleNamespace(
                face_landmarks=[mesh(opening=opening)[0]])
            sample = frame.copy()
            if cover in ('left', 'both'):
                sample[:, :W//2] = 100
            if cover in ('right', 'both'):
                sample[:, W//2:] = 100
                sample[::2, W//2:] = 107
            for _ in range(count):
                now += .05
                detector.process_frame(sample, now=now, draw=False)
                if cover:
                    self.assertEqual(detector.eye_state, EyeState.UNKNOWN)
                    self.assertTrue(detector.face_detected)
                    self.assertFalse(detector.reminder_valid)
            if not cover:
                self.assertEqual(detector.eye_state, EyeState.OPEN if opening > .2 else EyeState.RESTING)
            self.assertEqual(detector.blink_count, 0)

    def test_indicator_resets_on_closure_or_loss_without_changing_blink_count(self):
        with patch.object(self.bd.mp_vision.FaceLandmarker, 'create_from_options'):
            detector = self.bd.BlinkDetector(use_eye_model=False)
        self.addCleanup(detector.release)
        frame = self.bd.np.zeros((H, W, 3), dtype='uint8')
        frame[::2] = 40
        now = 0.

        def feed(marks, count=1):
            nonlocal now
            detector.landmarker.detect_for_video.return_value = SimpleNamespace(
                face_landmarks=[] if marks is None else [marks])
            for _ in range(count):
                now += .05
                detector.process_frame(frame, now=now, draw=False)

        side = mesh(gaze=(.15, .17))[0]
        with patch.multiple(self.bd.config, BLINK_RATIO_THRESHOLD=.6, MIN_CLOSED_MS=0,
                            MIN_CLOSED_FRAMES=0):
            feed(mesh()[0], 12)
            self.assertEqual(detector.eye_state, EyeState.OPEN)
            self.assertFalse(detector.side_view)
            feed(side, 5)
            self.assertTrue(detector.side_view)
            feed(mesh(gaze=(.15, .17), opening=.03)[0], 2)
            self.assertFalse(detector.side_view)
            self.assertEqual(detector.eye_state, EyeState.CLOSED)
            feed(side, 5)
            self.assertTrue(detector.side_view)
            self.assertEqual(detector.blink_count, 1)
            detector.tracking_lost(now + .01)
            self.assertFalse(detector.side_view)
            feed(side)
            self.assertFalse(detector.side_view)
            feed(mesh(yaw=-.25)[0], 5)
            self.assertTrue(detector.side_view)
            feed(None)
            self.assertFalse(detector.side_view)
            self.assertEqual(detector.eye_state, EyeState.ABSENT)
            feed(mesh()[0], 12)
            feed(mesh(pitch=.36, opening=.02)[0], 45)
            self.assertNotEqual(detector.eye_state, EyeState.RESTING)
            self.assertFalse(detector.side_view)
