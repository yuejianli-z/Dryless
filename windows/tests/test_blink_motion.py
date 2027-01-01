"""Time traces for issue #3. No camera, audio device, or user profile."""
import importlib.util
import math
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from blink_motion import BlinkMotion, EyeState


OPEN = (.30, .30)
SIDE = (.09, .144)


class MotionTests(unittest.TestCase):
    def warm(self, eyes=OPEN, threshold=.4, ms=0):
        self.motion = BlinkMotion()
        for n in range(10):
            self.assertFalse(self.motion.sample(n / 10, eyes, threshold, ms))
        self.assertTrue(self.motion.valid)

    def test_side_gaze_and_single_sample_blinks(self):
        for hz in (10, 15, 30):
            for dip, expected in ((SIDE, 8), (SIDE[::-1], 8), ((.09, .09), 8),
                                  ((.15, .15), 0), ((.09, .30), 0), (OPEN, 0)):
                with self.subTest(hz=hz, dip=dip):
                    motion = BlinkMotion()
                    count = sum(motion.sample(i / hz, dip if i and i % (hz*3) == 0 else OPEN,
                                              .4, 0) for i in range(25*hz))
                    self.assertEqual(count, expected)

    def test_independent_baselines_and_weaker_dip(self):
        self.warm((.30, .20))
        self.assertFalse(self.motion.sample(1, (.11, .098), .4, 0))
        # A lone marginal sample is not enough.
        self.assertFalse(self.motion.sample(1.04, (.30, .20), .4, 0))
        self.assertFalse(self.motion.sample(1.10, (.11, .098), .4, 0))
        self.assertFalse(self.motion.sample(1.14, (.11, .098), .4, 0))
        self.assertTrue(self.motion.sample(1.20, (.30, .20), .4, 0))

    def test_manual_minimum_uses_sample_time_and_respects_recovery(self):
        for hz in (10, 20, 30):
            for duration, expected in ((.1, False), (.2, True), (.3, True)):
                with self.subTest(hz=hz, duration=duration):
                    self.warm(ms=200)
                    for i in range(round(duration * hz) + 1):
                        self.assertFalse(self.motion.sample(1 + i/hz, SIDE, .4, 200))
                    self.assertEqual(self.motion.sample(1 + duration + .04, OPEN, .4, 200), expected)
        self.warm(ms=200)
        for t, eyes in ((1, SIDE), (1.1, (.14, .14)), (1.2, SIDE), (1.3, OPEN)):
            self.assertFalse(self.motion.sample(t, eyes, .4, 200))

    def test_noisy_threshold_only_counts_after_reopening(self):
        self.warm()
        for i, v in enumerate((.11, .13, .11, .14, .10)):
            self.assertFalse(self.motion.sample(1 + i*.03, (v,v), .4, 0))
        self.assertTrue(self.motion.sample(1.2, OPEN, .4, 0))
        self.assertFalse(self.motion.sample(1.3, OPEN, .4, 0))

    def test_closed_baseline_does_not_collapse_and_fast_sampling_expires(self):
        self.warm()
        for i in range(120):
            self.assertFalse(self.motion.sample(1 + i/15, (.01, .01), .4, 0))
            self.assertFalse(self.motion.open)
            self.assertEqual(self.motion.fast, i/15 < .35)
        self.assertEqual(self.motion.baselines, OPEN)
        self.assertEqual(self.motion.state, EyeState.RESTING)
        self.assertFalse(self.motion.sample(9, OPEN, .4, 0))
        self.assertEqual(self.motion.state, EyeState.OPEN)

    def test_squint_does_not_stick_in_closed_state(self):
        self.warm()
        self.motion.sample(1, SIDE, .4, 0)
        events = [self.motion.sample(1 + i/30, (.15, .15), .4, 0) for i in range(1, 75)]
        self.assertEqual(sum(events), 1)
        self.assertTrue(self.motion.open)
        self.assertFalse(self.motion.fast)

    def test_zero_baseline_and_small_open_eyes(self):
        motion = BlinkMotion()
        for i in range(30):
            self.assertFalse(motion.sample(i/15, (0, 0), .4, 0))
            self.assertFalse(motion.valid)
        for i in range(30, 40):
            self.assertFalse(motion.sample(i/15, (.065, .068), .4, 0))
        self.assertEqual(motion.state, EyeState.CALIBRATING)
        for i, pair in enumerate([(.015,.018)] * 2 + [(.065,.068)] * 2, 40):
            self.assertFalse(motion.sample(i/15, pair, .4, 0))
        self.assertTrue(motion.valid)
        self.assertFalse(motion.sample(44/15, (.015,.018), .4, 0))
        self.assertTrue(motion.sample(45/15, (.065,.068), .4, 0))

    def test_tracking_loss_or_changed_parameters_discard_pending_blink(self):
        for invalid in (None, (.20, math.nan), (.99, .01), (-.12, .19)):
            self.warm()
            self.motion.sample(1, SIDE, .4, 0)
            self.assertFalse(self.motion.sample(1.1, invalid, .4, 0))
            self.assertFalse(self.motion.valid)
            self.assertIsNone(self.motion.ratio)
            self.assertFalse(self.motion.sample(1.2, OPEN, .4, 0))
        self.warm()
        self.motion.sample(1, SIDE, .4, 0)
        self.assertFalse(self.motion.sample(1.1, OPEN, .6, 0))
        self.motion.sample(1.2, SIDE, .6, 0)
        self.assertFalse(self.motion.sample(3.2, OPEN, .6, 0))
        self.assertTrue(self.motion.calibrating)

    def test_long_absence_allows_fresh_calibration_for_smaller_eyes(self):
        self.warm()
        for i in range(10):
            self.assertFalse(self.motion.sample(40 + i / 20, (.08, .075), .4, 0))
        self.assertEqual(self.motion.state, EyeState.CALIBRATING)
        for i, pair in enumerate([(.02,.017)] * 2 + [(.08,.075)] * 2, 10):
            self.assertFalse(self.motion.sample(40 + i/20, pair, .4, 0))
        self.assertTrue(self.motion.valid)
        self.assertEqual(self.motion.baselines, (.08, .075))


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ('cv2','mediapipe','numpy')),
                     'Camera dependencies are optional on the shared CI job')
class VideoAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DRYLESS_DATA_DIR=tmp):
            import blink_detector as bd
            cls.bd = bd

    def setUp(self):
        cfg = patch.multiple(self.bd.config, BLINK_RATIO_THRESHOLD=.4, MIN_CLOSED_MS=0,
                             PROCESS_EVERY_N_FRAMES=2)
        cfg.start()
        self.addCleanup(cfg.stop)
        with patch.object(self.bd.mp_vision.FaceLandmarker, 'create_from_options'):
            self.detector = self.bd.BlinkDetector(use_eye_model=False)  # Synthetic landmark sequence.
        self.addCleanup(self.detector.release)
        self.model = self.detector.landmarker.detect_for_video
        self.frame = self.bd.np.zeros((80, 120, 3), dtype='uint8')
        self.frame[::2] = 40

    def marks(self, eyes, angle=0):
        points = [None] * 478
        for center, indices, value in zip((30, 88),
                                          (self.bd.LEFT_EYE_IDX, self.bd.RIGHT_EYE_IDX), eyes):
            for i, (x, y) in zip(indices, ((-20,0), (-10,-20*value), (10,-20*value),
                                          (20,0), (10,20*value), (-10,20*value))):
                u = center + x*math.cos(angle) - y*math.sin(angle)
                v = 40 + x*math.sin(angle) + y*math.cos(angle)
                points[i] = SimpleNamespace(x=u/120, y=v/80)
        return points

    def detect(self, now, points):
        self.model.return_value = SimpleNamespace(face_landmarks=[] if points is None else [points])
        return self.detector.process_frame(self.frame, now=now, draw=False)

    def test_uncertain_eye_reading_holds_only_the_reminder(self):
        for n in range(12):
            self.detect(n/15, self.marks(OPEN))
        _, blink, _, _ = self.detect(.8, self.marks((.11, .165)))
        self.assertFalse(blink)
        self.assertTrue(self.detector.measurement_valid)
        self.assertFalse(self.detector.reminder_valid)
        self.assertFalse(self.detector.get_stats(20.)['alerting'])
        self.assertFalse(self.detect(.9, self.marks(OPEN))[1])
        self.assertTrue(self.detector.reminder_valid)

    def test_pose_compensation_monotonic_time_and_fast_path(self):
        original = self.frame.copy()
        for n in range(9):
            self.detect(n/15, self.marks(OPEN, .42))
        self.assertTrue(self.detector.measurement_valid)
        self.assertFalse(self.detector.should_sample(self.frame))
        self.assertTrue(self.detector.reminder_valid)
        changed = self.frame.copy()
        changed[29:45,22:42] = 255
        self.assertTrue(self.detector.should_sample(changed))
        self.detect(.7, self.marks(SIDE,.42))
        self.assertTrue(self.detector.needs_fast_sample)
        _, blink, elapsed, _ = self.detect(.8, self.marks(OPEN,.42))
        self.assertTrue(blink)
        self.assertEqual(elapsed, 0)
        self.detect(.8, self.marks(OPEN))
        times = [call.args[1] for call in self.model.call_args_list]
        self.assertEqual(times, sorted(set(times)))
        self.bd.np.testing.assert_array_equal(self.frame, original)

    def test_failed_read_drops_pending_closure_and_prioritizes_next_frame(self):
        for i in range(10):
            self.detect(i / 15, self.marks(OPEN))
        self.detect(.70, self.marks(SIDE))
        self.detector.tracking_lost(.75)
        self.assertFalse(self.detector.measurement_valid or self.detector.face_detected)
        self.assertTrue(self.detector.needs_fast_sample)
        _, blink, _, _ = self.detect(.8, self.marks(OPEN))
        self.assertFalse(blink)
        self.assertTrue(self.detector.measurement_valid)

    def test_missing_unreliable_or_degenerate_eyes(self):
        for i in range(9):
            self.detect(i/15, self.marks(OPEN))
        bad = self.marks(OPEN)
        bad[362].visibility = .1
        folded = self.marks(OPEN)
        folded[263] = folded[362]
        for i, points in enumerate((bad, folded, [], self.marks((.2, math.nan)))):
            _, blink, elapsed, _ = self.detect(1 + i/15, points)
            self.assertTrue(self.detector.face_detected)
            self.assertFalse(self.detector.measurement_valid or blink or elapsed)
            self.assertIsNone(self.detector._ratio)
        self.detect(1.5, None)
        self.assertFalse(self.detector.face_detected)
        self.assertFalse(self.detector.measurement_valid)


if __name__ == '__main__':
    unittest.main()
