"""One synthetic timeline drives detection, reminder time and recorded minutes."""
import unittest

from blink_motion import BlinkMotion, EyeState, OpenEyeClock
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
