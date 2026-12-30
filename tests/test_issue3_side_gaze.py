"""Regression for changing gaze AFTER center calibration, using synthetic eye ratios."""
import importlib.util
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from blink_motion import BlinkMotion


CENTER = (.30, .30)
SIDE = (.216, .375)
RATES = (10, 15, 30, 60)


def trace(hz, dip, *, reverse=False, duration=0, swap=False, frames=0):
    """25 s of open readings with one test event every 3 s after calibration."""
    motion = BlinkMotion()
    for i in range(25 * hz):
        eyes = CENTER if i < 2 * hz else SIDE
        flip = reverse
        if swap and i >= 13 * hz:
            flip = not flip
        if swap and i >= 22 * hz:
            eyes = CENTER
        if i >= 3 * hz and i % (3 * hz) < max(1, round(.10 * hz)):
            eyes = tuple(v * relative for v, relative in zip(eyes, dip))
        if flip:
            eyes = eyes[::-1]
        now = i / hz
        blinked = motion.sample(now, eyes, .40, duration, min_frames=frames)
        yield now, blinked, motion.state


class SideGazeTests(unittest.TestCase):
    def test_strict_gate_with_mixed_or_agreeing_eye_scores_during_a_turn(self):
        # Re-run the transition sweep with a strong classifier and with a
        # foreshortened far eye. Neither should erase the measured motion.
        for cut in (.125, .20):
            class WithScores(BlinkMotion):
                def sample(self, now, eyes, *args, **kwargs):
                    scores = tuple(.02 if v < cut else .96 for v in eyes)
                    return super().sample(now, eyes, *args, scores=scores, **kwargs)
            with patch(__name__ + '.BlinkMotion', WithScores):
                self.test_auto_blink_during_gaze_transition()

    def test_auto_blink_during_gaze_transition(self):
        # Change gaze over 65 ms. Blink at 120 ms, before calibration settles.
        # Sweep the same 85 ms dip across 20 phases of each sample cadence.
        for dip, expected in (((.30, .48), 1), ((.32, .32), 1), ((.48, .50), 0),
                              ((.18, 1.), 0), ((1., 1.), 0)):
            for side in (SIDE, (.198, .357), (.233, .388)):
                for hz in (15, 24, 30, 60):
                    for phase in range(20):
                        motion = BlinkMotion()
                        count = 0
                        for i in range(-12, hz):
                            t = (i + phase / 20) / hz
                            turn = max(0., min(1., t / .065))
                            closure = max(0., min(1., (t - .087) / .033, (.238 - t) / .033))
                            eyes = tuple((.30 + (v - .30) * turn) * (1 - (1 - d) * closure)
                                         for v, d in zip(side, dip))
                            if phase % 2:
                                eyes = eyes[::-1]
                            count += motion.sample(2 + t, eyes, .40, 0)
                        self.assertEqual(count, expected, (dip, side, hz, phase))
                        self.assertTrue(motion.open)

    def test_recheck_cannot_bypass_manual_gates_or_bridge_missing_evidence(self):
        dip = tuple(v * d for v, d in zip(SIDE, (.30, .48)))
        for ms, frames, between in ((80, 0, []), (0, 2, []), (0, 0, [None]),
                                    (0, 0, [SIDE, None]), (0, 0, [CENTER]),
                                    (0, 0, [(.14, .16)] * 9)):
            motion = BlinkMotion()
            data = [CENTER] * 12 + [SIDE] * 2 + [dip] + between + [SIDE] * 15
            self.assertFalse(any(motion.sample(i / 30, eyes, .40, ms, frames)
                                 for i, eyes in enumerate(data)))

    def test_outlier_cannot_latch_closed_or_make_a_wink_count(self):
        for threshold, pose, dip, expected in (
                (.80, (.21, .40), (.03, .03), 1), (.60, (.21, .54), (.03, .03), 1),
                (.40, (.21, .40), (.11, .11), 1), (.60, (.21, .44), (.04, .30), 0)):
            motion = BlinkMotion()
            data = [CENTER] * 12 + [pose, dip] + [CENTER] * 90
            self.assertEqual(sum(motion.sample(i / 30, eyes, threshold, 0)
                                 for i, eyes in enumerate(data)), expected)
            self.assertTrue(motion.open)
            self.assertEqual(motion.baselines, CENTER)

    @unittest.skipUnless(all(importlib.util.find_spec(name) for name in ('cv2','mediapipe','numpy')),
                         'Vision dependencies are optional for the shared CI job')
    def test_detector_uses_configured_closure_frames_not_sampling_stride(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DRYLESS_DATA_DIR=tmp):
            import blink_detector as bd
            with patch.multiple(bd.config, BLINK_RATIO_THRESHOLD=.4, PROCESS_EVERY_N_FRAMES=3,
                                MIN_CLOSED_FRAMES=2, MIN_CLOSED_MS=0), patch.object(
                    bd.mp_vision.FaceLandmarker, 'create_from_options'):
                detector = bd.BlinkDetector(use_eye_model=False)  # Synthetic landmark sequence.
                self.addCleanup(detector.release)
                frame = bd.np.zeros((80, 120, 3), dtype='uint8')
                frame[::2] = 40
                closed = (.09, .144)
                samples = [CENTER] * 12 + [closed, CENTER, closed, closed, CENTER, CENTER]
                events = []
                with patch.object(detector, '_detect') as model:
                    for i, eyes in enumerate(samples):
                        points = [None] * 478
                        for x, indices, value in zip((30, 88), (bd.LEFT_EYE_IDX, bd.RIGHT_EYE_IDX), eyes):
                            for idx, (u, v) in zip(indices, ((-20,0), (-10,-1), (10,-1),
                                                            (20,0), (10,1), (-10,1))):
                                points[idx] = SimpleNamespace(x=(x+u)/120, y=(40+20*v*value)/80)
                        model.return_value = points
                        _, blinked, elapsed, _ = detector.process_frame(frame, now=i / 30, draw=False)
                        if blinked:
                            events.append((i, elapsed))
                self.assertEqual(events, [(16, 0.)])
                self.assertEqual(detector.blink_count, 1)

    def test_frame_requirement_at_actual_sample_rates_during_gaze_changes(self):
        for hz, closed_samples in ((10, 1), (15, 2), (30, 3), (60, 6)):
            for reverse in (False, True):
                for n, expected in ((closed_samples, 8), (closed_samples + 1, 0)):
                    with self.subTest(hz=hz, reverse=reverse, frames=n):
                        events = trace(hz, (.30, .48), reverse=reverse, duration=300,
                                       swap=True, frames=n)
                        self.assertEqual(sum(hit for _, hit, *_ in events), expected)

    def test_discontinuous_frames_do_not_combine_across_partial_or_invalid_samples(self):
        closed = (.09, .09)
        for interruption in (None, (.15, .15), (.10, .22), CENTER, (.82, .11)):
            with self.subTest(interruption=interruption):
                m = BlinkMotion()
                samples = [CENTER] * 12 + [closed] * 2 + [interruption] + [closed] * 2
                for i, eyes in enumerate(samples + [CENTER] * 8):
                    self.assertFalse(m.sample(i / 30, eyes, .4, 0, 3))

    def test_frame_counter_rejects_gaps_duplicates_and_mode_changes(self):
        closed = (.09, .09)
        for dt, next_frames in ((.30, 2), (0, 2), (.04, 0), (.04, 3)):
            with self.subTest(dt=dt, next_frames=next_frames):
                m = BlinkMotion()
                for i in range(10):
                    m.sample(i / 10, CENTER, .4, 0, 2)
                self.assertFalse(m.sample(1., closed, .4, 0, 2))
                if next_frames:
                    self.assertFalse(m.sample(1. + dt, closed, .4, 0, next_frames))
                self.assertFalse(m.sample(1.05 + dt, CENTER, .4, 0, next_frames))

    def test_single_frame_keeps_depth_guard_and_rest_is_excluded(self):
        m = BlinkMotion()
        closed = (.09, .09)
        # A shallow, asymmetric sample must not qualify even at N=1.
        samples = [CENTER] * 12 + [(.11, .15), CENTER] + [closed] * 80 + [CENTER] * 6
        self.assertEqual([i for i, pair in enumerate(samples)
                          if m.sample(i / 30, pair, .4, 0, 1)], [])

    def test_changed_gaze_during_closure_cannot_suppress_future_blinks(self):
        for threshold in (.4, .6, .8):
            with self.subTest(threshold=threshold):
                motion = BlinkMotion()
                hits = 0
                for i in range(160):
                    eyes = SIDE if i < 60 else SIDE[::-1]
                    if i in (59, 119):
                        eyes = (.05, .04)
                    hits += motion.sample(i / 20, eyes, threshold, 0)
                self.assertTrue(motion.open)
                self.assertEqual(hits, 2)

    def test_side_to_side_and_back(self):
        for hz in RATES:
            for reverse in (False, True):
                with self.subTest(hz=hz, reverse=reverse):
                    events = [int(t) for t, hit, *_ in
                              trace(hz, (.30, .48), reverse=reverse, swap=True) if hit]
                    self.assertEqual(events, list(range(3, 25, 3)))

    def test_partial_dips_and_one_eye_motion_do_not_count(self):
        for hz in RATES:
            for dip in ((.47, .47), (.2, 1.), (1., .2), (1., 1.)):
                with self.subTest(hz=hz, dip=dip):
                    self.assertFalse(any(hit for _, hit, *_ in trace(hz, dip, swap=True)))

    def test_pose_candidate_requires_stable_uninterrupted_evidence(self):
        for interruption in (None, (.18, .42), (.10, .14), CENTER):
            with self.subTest(interruption=interruption):
                m = BlinkMotion()
                samples = [CENTER] * 12 + [SIDE] * 7 + [interruption] + [SIDE] * 7
                for i, eyes in enumerate(samples):
                    m.sample(i / 30, eyes, .4, 0)
                self.assertEqual(m.baselines, CENTER)

    def test_manual_duration_remains_effective_on_both_sides(self):
        for hz in (30, 60):
            for duration, expected in ((60, 8), (120, 0)):
                with self.subTest(hz=hz, duration=duration):
                    self.assertEqual(sum(hit for _, hit, *_ in trace(
                        hz, (.30, .48), duration=duration, swap=True)), expected)

    def test_brief_asymmetric_noise_does_not_change_the_baseline(self):
        motion = BlinkMotion()
        for i in range(300):
            eyes = CENTER if i < 10 or i % 10 else (.11, .15)
            self.assertFalse(motion.sample(i / 30, eyes, .4, 0))
        self.assertEqual(motion.baselines, CENTER)

    def test_blink_resets_real_reminder_clock_and_no_blink_still_escalates(self):
        # Invoke only the reminder state machine. No thread, capture or sound starts.
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DRYLESS_DATA_DIR=tmp):
            import ui
            with patch.multiple(ui.config, NO_BLINK_ALERT_SEC=8, ALERT_INTERVAL_SEC=5):
                for hz in RATES:
                    for reverse in (False, True):
                        for dip, expected in (((.30, .48), (8, [])),
                                              ((1., 1.), (0, [0, 1, 2, 2]))):
                            with self.subTest(hz=hz, reverse=reverse, dip=dip):
                                worker = ui.DetectorWorker()
                                alerts = []
                                worker.alertTriggered.connect(alerts.append)
                                count = 0
                                for t, blink, state in trace(hz, dip, reverse=reverse):
                                    if blink:
                                        count += 1
                                    worker._update_reminders(state, blink, t)
                                self.assertEqual((count, alerts), expected)


if __name__ == "__main__":
    unittest.main()
