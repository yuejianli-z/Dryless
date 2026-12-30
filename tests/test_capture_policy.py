import importlib.util
import unittest
from unittest.mock import patch

has_cv = all(importlib.util.find_spec(name) for name in ("cv2", "numpy"))


class Detector:
    needs_fast_sample = False
    motion = False

    def should_sample(self, frame):
        return self.motion


@unittest.skipUnless(has_cv, "Windows camera packages required")
class CaptureTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from capture_policy import CapturePolicy
        self.gray = np.full((96, 120, 3), 110, dtype=np.uint8)
        self.detector = Detector()
        self.policy = CapturePolicy()

    def frames(self, count, *, visible=False, face=False, flicker=False):
        calls = []
        for i in range(1, count + 1):
            frame = self.gray + i % 20 if flicker else self.gray
            if self.policy.should_detect(frame, i, i / 30, 2, visible, self.detector):
                self.policy.observed(i / 30, frame, face, visible)
                calls.append(i)
        return calls

    def test_preview_never_slows(self):
        self.assertEqual(151, len(self.frames(300, visible=True)))

    def test_hidden_still_tracks_face_without_eye_signal(self):
        self.assertEqual(151, len(self.frames(300, face=True)))
        self.assertAlmostEqual(15, self.policy.sample_hz, delta=.2)
        self.policy.observed(10.1, self.gray, False, False)
        self.assertIsNone(self.policy.sample_hz)

    def test_empty_and_exposure_change(self):
        calls = self.frames(300, flicker=True)
        self.assertEqual(54, len(calls))
        self.assertLessEqual(max(j-i for i,j in zip(calls, calls[1:])), 6)
        self.assertIsNone(self.policy.sample_hz)

    def test_reappear_or_reveal_preview(self):
        self.frames(10)
        self.assertFalse(self.policy.should_detect(self.gray, 12, .4, 2, False, self.detector))
        changed = self.gray.copy()
        changed[:, :30] = 30
        self.assertTrue(self.policy.should_detect(changed, 12, .4, 2, False, self.detector))
        self.policy.observed(.4, changed, False, False)
        self.assertTrue(self.policy.should_detect(self.gray, 14, 14/30, 2, False, self.detector))
        self.assertTrue(self.policy.should_detect(self.gray, 15, .5, 2, True, self.detector))

    def test_motion_and_fast_samples_override_skips(self):
        self.frames(10)
        self.detector.motion = True
        self.assertTrue(self.policy.should_detect(self.gray, 11, 11/30, 2, False, self.detector))
        self.detector.motion = False
        self.detector.needs_fast_sample = True
        self.assertTrue(self.policy.should_detect(self.gray, 11, 11/30, 2, False, self.detector))

    def test_gap_clears_previous_rate(self):
        self.frames(60, face=True)
        self.assertIsNotNone(self.policy.sample_hz)
        self.policy.observed(4, self.gray, True, False)
        self.assertIsNone(self.policy.sample_hz)

    def test_limit_does_not_raise_existing_setting(self):
        from capture_policy import limit_opencv_threads
        with patch("capture_policy.cv2") as cv:
            for n in (0, 1, 2):
                cv.getNumThreads.return_value = n
                limit_opencv_threads()
            cv.setNumThreads.assert_not_called()
            for n in (3, 4, 20):
                cv.reset_mock()
                cv.getNumThreads.return_value = n
                limit_opencv_threads()
                cv.setNumThreads.assert_called_once_with(2)
