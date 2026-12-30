"""Combined eye scores, motion, sampling and reminder regressions. No webcam."""
from importlib.util import find_spec
import os
import tempfile
import unittest
from unittest.mock import patch

from blink_motion import BlinkMotion, EyeState, OpenEyeClock


OPEN, SHUT = (.29, .27), (.045, .055)
UP, DOWN = (.98, .97), (.03, .01)


class FusionTests(unittest.TestCase):
    def setUp(self):
        self.m = BlinkMotion()
        self.clock = OpenEyeClock()
        self.i = self.events = 0

    def feed(self, eyes, scores, n=1, **kwargs):
        for _ in range(n):
            t = self.i / 30.
            self.i += 1
            blink = self.m.sample(t, eyes, .75, 0, scores=scores, **kwargs)
            self.events += blink
            self.clock.sample(t, self.m.state, blink)
        return self.m.state

    def test_low_camera_angle_narrow_open_then_visible_blink(self):
        eyes = (.088, .043)
        self.assertEqual(self.feed(eyes, UP, 20), EyeState.OPEN)
        self.assertTrue(self.clock.running)
        self.assertEqual(self.feed((.01, .01), DOWN, 2), EyeState.CLOSED)
        self.assertFalse(self.clock.running)
        self.assertEqual(self.feed(eyes, UP), EyeState.OPEN)
        self.assertEqual((self.events, self.clock.elapsed), (1, 0.))

    def test_narrow_bootstrap_with_uncertain_open_scores_uses_motion(self):
        eyes, unsure = (.085, .04), (.75, .52)
        self.assertEqual(self.feed(eyes, unsure, 15), EyeState.CALIBRATING)
        self.feed((.012, .012), DOWN, 3)
        self.assertEqual(self.feed(eyes, unsure, 3), EyeState.OPEN)
        self.assertEqual(self.events, 0)

    def test_no_startup_closed_reminder_or_phantom_blink(self):
        self.assertEqual(self.feed(SHUT, DOWN, 300), EyeState.CALIBRATING)
        self.assertEqual(self.clock.elapsed, 0.)
        self.assertEqual(self.feed(OPEN, UP, 8), EyeState.OPEN)
        self.assertEqual((self.events, self.clock.elapsed), (0, 0.))

    def test_early_reopening_needs_both_eyes_rising_and_preserves_baseline(self):
        self.feed(OPEN, UP, 30)
        self.feed((.02, .03), DOWN, 3)
        self.assertNotEqual(self.feed((.05, .14), UP), EyeState.OPEN)
        self.assertEqual(self.events, 0)
        self.assertEqual(self.feed((.12, .11), UP), EyeState.OPEN)
        self.assertEqual((self.events, self.clock.elapsed), (1, 0.))
        self.feed(OPEN, UP, 3)
        self.assertEqual(self.m.baselines, OPEN)

    def test_motion_conflict_never_arms_a_reminder_or_rest(self):
        self.feed(OPEN, UP, 30)
        self.assertEqual(self.feed(OPEN, DOWN, 300), EyeState.UNKNOWN)
        self.assertFalse(self.clock.running)
        self.assertEqual(self.feed(OPEN, UP), EyeState.OPEN)
        self.assertEqual((self.events, self.clock.elapsed), (0, 0.))

    def test_rest_needs_new_evidence_after_a_disagreement(self):
        self.feed(OPEN, UP, 30)
        self.assertEqual(self.feed(SHUT, DOWN, 55), EyeState.CLOSED)
        self.assertNotEqual(self.feed(SHUT, (.05, .97)), EyeState.RESTING)
        self.assertNotEqual(self.feed(SHUT, DOWN, 60), EyeState.RESTING)
        self.assertEqual(self.feed(SHUT, DOWN), EyeState.RESTING)
        self.feed(OPEN, UP)
        self.assertEqual((self.events, self.clock.elapsed), (0, 0.))

    def test_no_rest_on_single_eye_pose_or_missing_face(self):
        for pair, scores, kwargs in (((.04, .29), (.04, .95), {}),
                                     (SHUT, DOWN, dict(reliable_view=False)),
                                     (None, None, dict(face_present=False))):
            self.feed(OPEN, UP, 30)
            self.assertIn(self.feed(pair, scores, 100, **kwargs),
                          (EyeState.UNKNOWN, EyeState.ABSENT))
            self.assertFalse(self.clock.running)
            self.feed(OPEN, UP, 10)
            self.assertEqual(self.events, 0)

    def test_consecutive_frames_never_invented_by_scores_or_after_a_gap(self):
        self.feed(OPEN, UP, 20, min_frames=2)
        self.feed(SHUT, DOWN, min_frames=2)
        self.feed(OPEN, UP, min_frames=2)
        self.assertEqual(self.events, 0)
        self.feed(SHUT, DOWN, 2, min_frames=2)
        self.i += 10
        self.feed(OPEN, UP, min_frames=2)
        self.assertEqual(self.events, 0)
        self.feed(SHUT, DOWN, 2, min_frames=2)
        self.feed(OPEN, UP, min_frames=2)
        self.assertEqual(self.events, 1)


@unittest.skipUnless(all(find_spec(n) for n in ('cv2', 'mediapipe', 'numpy')),
                     'Camera dependencies optional on the shared CI')
class SamplingTests(unittest.TestCase):
    def test_position_reuse_never_reuses_a_score_or_hides_a_closure(self):
        from test_gaze import mesh, H, W
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DRYLESS_DATA_DIR=tmp):
            import blink_detector as bd
        with patch.object(bd.mp_vision.FaceLandmarker, 'create_from_options'), \
                patch.object(bd, 'EyeClassifier') as classifier:
            detector = bd.BlinkDetector()
        self.addCleanup(detector.release)
        model = classifier.return_value.predict
        frame = bd.np.full((H, W, 3), 90, dtype='uint8')
        frame[::2] += 40
        with patch.object(detector, '_detect') as locate, patch.multiple(
                bd.config, PROCESS_EVERY_N_FRAMES=1, BLINK_RATIO_THRESHOLD=.75,
                MIN_CLOSED_MS=0, MIN_CLOSED_FRAMES=0):
            model.return_value = UP
            locate.return_value = mesh(pitch=.20, depth=.67, opening=.09)[0]
            for i in range(35):
                detector.process_frame(frame, now=i/30, draw=False)
            self.assertEqual(detector.eye_state, EyeState.OPEN)
            self.assertEqual(model.call_count, 35)
            self.assertLess(locate.call_count, 20)
            self.assertGreater(detector.mesh_hz, 5)
            model.return_value = DOWN
            locate.return_value = mesh(pitch=.20, depth=.67, opening=.015)[0]
            result = detector.process_frame(frame, now=35/30, draw=False)
            self.assertTrue(result[3]['mesh_refreshed'])
            self.assertEqual(detector.eye_state, EyeState.CLOSED)
            model.return_value = UP
            locate.return_value = mesh(pitch=.20, depth=.67, opening=.09)[0]
            self.assertTrue(detector.process_frame(frame, now=36/30, draw=False)[1])
            occluded = frame.copy()
            occluded[:, :W//2] = 90
            detector.process_frame(occluded, now=37/30, draw=False)
            self.assertEqual((detector.eye_quality, detector.eye_scores), ('contrast', None))
            self.assertEqual(detector.eye_state, EyeState.UNKNOWN)
            detector.tracking_lost(38/30)
            self.assertIsNone(detector.mesh_hz)
            self.assertFalse(detector.reminder_valid)
            self.assertEqual(detector.blink_count, 1)
