"""One synthetic timeline drives detection, reminder time and recorded minutes."""
import unittest

from blink_motion import BlinkMotion, EyeState, MonitorStatus, OpenEyeClock
from live_metrics import ObservedBlinkWindows


OPEN = (.30, .30)
CLOSED = (.08, .08)


class Timeline:
    def __init__(self, threshold=.60, hz=15):
        self.motion = BlinkMotion()
        self.clock = OpenEyeClock()
        self.windows = ObservedBlinkWindows(0.)
        self.threshold, self.hz = threshold, hz
        self.frames = self.blinks = 0
        self.minutes = []

    def feed(self, pair, count=1, face=True):
        for _ in range(count):
            now = self.frames / self.hz
            self.frames += 1
            hit = self.motion.sample(now, pair, self.threshold, 0, face_present=face)
            self.blinks += hit
            state = self.motion.state
            self.clock.sample(now, state, hit)
            self.live = self.windows.sample(now, state, hit)
            self.minutes.extend(self.live['completed'])
        return state


class UserStateTests(unittest.TestCase):
    def test_visible_eyelids_reopening_are_not_a_tracking_failure(self):
        t = Timeline(.75, hz=20)
        t.feed(OPEN, 40)
        before = t.live['valid_seconds']
        self.assertEqual(t.feed(CLOSED, 2), EyeState.CLOSED)
        self.assertEqual(t.feed((.24, .25), 3), EyeState.OPENING)
        self.assertFalse(t.clock.running)
        self.assertEqual(t.feed(OPEN), EyeState.OPEN)
        self.assertEqual((t.blinks, t.live['blinks'], t.clock.elapsed), (1, 1, 0.))
        self.assertAlmostEqual(t.live['valid_seconds'], before + .30)

    def test_eyelid_recovery_does_not_bypass_manual_frame_requirement(self):
        m = BlinkMotion()
        samples = [OPEN] * 30 + [CLOSED] + [(.24, .25)] * 3 + [OPEN]
        self.assertFalse(any(m.sample(i / 20, v, .75, 0, 2) for i, v in enumerate(samples)))
        self.assertEqual(m.state, EyeState.OPEN)

    def test_short_gaps_hold_the_label_only_and_never_arm_a_reminder(self):
        for previous in (EyeState.OPEN, EyeState.RESTING):
            for loss in (EyeState.ABSENT, EyeState.UNKNOWN):
                with self.subTest(previous=previous, loss=loss):
                    disp, clock = MonitorStatus(), OpenEyeClock()
                    disp.sample(0, previous)
                    clock.sample(0, previous)
                    for ts in (.06, .20, .38, .5, .74):
                        clock.sample(ts, loss)
                        self.assertFalse(clock.running)
                        self.assertEqual(disp.sample(ts, loss), previous)
                    self.assertEqual(disp.sample(.75, loss), loss)
                    self.assertEqual(disp.sample(.80, EyeState.OPEN), EyeState.OPEN)

    def test_rapid_loss_and_reacquisition_do_not_flash_calibration(self):
        disp = MonitorStatus()
        disp.sample(0, EyeState.OPEN)
        for i in range(1, 8):
            gap = EyeState.UNKNOWN if i % 2 else EyeState.ABSENT
            self.assertEqual(disp.sample(i / 10, gap), EyeState.OPEN)
        self.assertEqual(disp.sample(.8, EyeState.ABSENT), EyeState.ABSENT)
        self.assertEqual(disp.sample(.9, EyeState.CALIBRATING), EyeState.ABSENT)
        self.assertEqual(disp.sample(1., EyeState.ABSENT), EyeState.ABSENT)
        self.assertEqual(disp.sample(1.1, EyeState.OPEN), EyeState.OPEN)

    def test_cold_start_closed_with_noise_never_establishes_an_open_baseline(self):
        t = Timeline()
        for pair in (CLOSED, (.079, .081), (.02, .02), (.08, .25), OPEN):
            t.feed(CLOSED, 60)
            t.feed(pair)
            self.assertEqual(t.feed(CLOSED, 10), EyeState.CALIBRATING)
            self.assertFalse(t.clock.running)
            self.assertEqual((t.blinks, t.live['valid_seconds']), (0, 0.))
        self.assertEqual(t.feed(OPEN, 8), EyeState.OPEN)
        self.assertEqual(t.clock.elapsed, 0.)
        t.feed(OPEN, 120)
        self.assertAlmostEqual(t.clock.elapsed, 8.)

    def test_losing_the_reopening_resets_the_timer_without_inventing_a_blink(self):
        for face in (True, False):
            t = Timeline()
            t.feed(OPEN, 126)
            self.assertGreater(t.clock.elapsed, 7.8)
            before = t.live['valid_seconds']
            self.assertEqual(t.feed(CLOSED, 3), EyeState.CLOSED)
            self.assertFalse(t.clock.running)
            state = t.feed(None, face=face)
            self.assertEqual(state, EyeState.UNKNOWN if face else EyeState.ABSENT)
            t.feed(OPEN, 4)
            self.assertEqual((t.blinks, t.live['blinks']), (0, 0))
            self.assertAlmostEqual(t.clock.elapsed, .2)
            self.assertAlmostEqual(t.live['valid_seconds'], before + .2)

    def test_an_ordinary_dropout_freezes_both_clocks_without_clearing_them(self):
        t = Timeline()
        t.feed(OPEN, 88)
        before = t.clock.elapsed
        self.assertEqual(t.feed(None, 3, face=False), EyeState.ABSENT)
        t.feed(OPEN)
        self.assertEqual(t.clock.elapsed, before)
        self.assertEqual(t.live['valid_seconds'], before)
        t.feed(None, 15, face=False)
        self.assertEqual(t.clock.elapsed, 0.)
        self.assertEqual(t.feed(CLOSED, 30), EyeState.CALIBRATING)
        self.assertEqual(t.feed(OPEN, 8), EyeState.OPEN)
        self.assertEqual((t.blinks, t.clock.elapsed), (0, 0.))

    def test_rest_excludes_entire_closure_even_in_a_complete_minute(self):
        t = Timeline()
        t.feed(OPEN, 75)
        before = t.live['valid_seconds']
        self.assertEqual(t.feed(CLOSED), EyeState.CLOSED)
        self.assertFalse(t.clock.running)
        self.assertEqual(t.feed(CLOSED, 120 * 15), EyeState.RESTING)
        self.assertEqual(t.clock.elapsed, 0.)
        self.assertEqual(t.live['valid_seconds'], 0.)
        self.assertIsNone(t.live['rate'])
        self.assertAlmostEqual(t.minutes[0].valid_seconds, before)
        self.assertEqual(t.minutes[1].valid_seconds, 0.)
        t.feed(OPEN)
        self.assertEqual((t.blinks, t.clock.elapsed), (0, 0.))
        t.feed(CLOSED, 2)
        t.feed(OPEN)
        self.assertEqual((t.blinks, t.live['blinks']), (1, 1))

    def test_reopening_exactly_at_rest_cutoff(self):
        for hz in (10, 15, 30, 60):
            t = Timeline(hz=hz)
            t.feed(OPEN, 5 * hz)
            before = t.live['valid_seconds']
            self.assertEqual(t.feed(CLOSED, round(.8 * hz)), EyeState.CLOSED)
            self.assertEqual(t.feed(OPEN), EyeState.OPEN)
            self.assertEqual((t.blinks, t.clock.elapsed), (0, 0.))
            self.assertEqual(t.live['valid_seconds'], before)

    def test_rest_requires_two_full_seconds_of_deep_bilateral_closure(self):
        for hz in (10, 15, 30, 60):
            with self.subTest(hz=hz):
                t = Timeline(hz=hz)
                t.feed(OPEN, hz)
                # The first closed sample starts the interval at zero.
                for _ in range(2 * hz):
                    self.assertEqual(t.feed(CLOSED), EyeState.CLOSED)
                self.assertEqual(t.feed(CLOSED), EyeState.RESTING)
                self.assertEqual(t.feed(OPEN), EyeState.OPEN)
                self.assertEqual((t.blinks, t.live['blinks'], t.clock.elapsed), (0, 0, 0.))

    def test_unreliable_or_partial_closure_cannot_accumulate_rest_or_a_blink(self):
        # Both shallow and asymmetric readings can pass the ordinary blink
        # threshold. Neither is sufficient evidence for sustained closure.
        for pair, flags in (((.16, .16), {}), ((.08, .19), {}), ((.19, .08), {}),
                            (None, {}), (None, dict(face_present=False)),
                            (CLOSED, dict(reliable_view=False))):
            for intermittent in (False, True):
                with self.subTest(pair=pair, flags=flags, intermittent=intermittent):
                    motion = BlinkMotion()
                    for i in range(20):
                        self.assertFalse(motion.sample(i/20, OPEN, .60, 0))
                    self.assertEqual(motion.state, EyeState.OPEN)
                    for i in range(80):
                        # Include a single bad observation just before two
                        # seconds, then another uninterrupted 1.95 s.
                        bad = not intermittent or i == 39
                        hit = motion.sample(1 + i/20, pair if bad else CLOSED, .60, 0,
                                            **(flags if bad else {}))
                        self.assertFalse(hit)
                        self.assertNotEqual(motion.state, EyeState.RESTING)
                    for i in range(10):
                        self.assertFalse(motion.sample(5 + i/20, OPEN, .60, 0))
                    self.assertEqual(motion.state, EyeState.OPEN)

    def test_asymmetric_or_occluded_eye_is_not_proof_of_rest(self):
        for threshold in (.4, .6, .8):
            for pair in ((.08, .22), (.30, .08)):
                t = Timeline(threshold)
                t.feed(OPEN, 30)
                t.feed(CLOSED, 2)
                self.assertEqual(t.feed(pair, 165), EyeState.UNKNOWN)
                self.assertFalse(t.clock.running)
                t.feed(OPEN)
                self.assertEqual((t.blinks, t.live['blinks'], t.clock.elapsed), (0, 0, 0.))

    def test_noisy_reopening_at_a_new_angle_needs_both_eyes_and_two_stable_samples(self):
        for pair, expected in (((.068, .185), 1), ((.068, .36), 0), ((.102, .19), 0)):
            for flip in (1, -1):
                t = Timeline(.4)
                t.feed((.31, .31), 35)
                t.feed((.229, .363)[::flip])
                t.feed(pair[::flip])
                t.feed((.207, .379)[::flip])
                self.assertEqual(t.blinks, 0)
                t.feed((.216, .38)[::flip])
                self.assertEqual((t.blinks, t.live['blinks']), (expected, expected))

    def test_blink_while_switching_sides_then_repeated_blinks(self):
        for threshold in (.4, .6, .8):
            for flip in (1, -1):
                with self.subTest(threshold=threshold, flip=flip):
                    t = Timeline(threshold)
                    t.feed(OPEN, 30)
                    t.feed((.216, .375)[::flip], 30)
                    for n in range(1, 5):
                        t.feed(CLOSED, 2)
                        self.assertEqual(t.feed((.357, .198)[::flip], 43), EyeState.OPEN)
                        self.assertEqual((t.blinks, t.live['blinks']), (n, n))
                    self.assertEqual(t.feed(OPEN, 30), EyeState.OPEN)
                    self.assertEqual(t.blinks, 4)
                    self.assertLess(t.clock.elapsed, 5.)
