"""Open-eye reminder timing with synthetic monotonic timestamps."""
import unittest

from blink_motion import BlinkMotion, EyeState, OpenEyeClock


RATES = (10, 15, 30, 60)
START = 12345.625


class OpenEyeClockTests(unittest.TestCase):
    def one_second_open(self, hz=20):
        clock = OpenEyeClock()
        for i in range(hz + 1):
            clock.sample(START + i / hz, EyeState.OPEN)
            self.assertAlmostEqual(clock.elapsed, i / hz)
        self.assertTrue(clock.running)
        return clock

    def test_repeated_short_interruptions_only_credit_adjacent_open_samples(self):
        for hz in RATES:
            with self.subTest(hz=hz):
                clock = OpenEyeClock()
                # Each cycle has two complete open intervals. The other four
                # touch either an unreliable sample or an unconfirmed dip.
                cycle = (EyeState.OPEN, EyeState.OPEN, EyeState.UNKNOWN,
                         EyeState.OPEN, EyeState.OPEN, EyeState.CLOSED)
                for i in range(120):
                    for j, state in enumerate(cycle):
                        clock.sample(START + (6 * i + j) / hz, state)
                        if state != EyeState.OPEN:
                            self.assertFalse(clock.running)
                    self.assertAlmostEqual(clock.elapsed, 2 * (i + 1) / hz)

    def test_valid_samples_separated_by_capture_stalls(self):
        for gap, expected in ((.25, 1.25), (.251, 1.), (.749, 1.), (.75, 0.), (9., 0.)):
            with self.subTest(gap=gap):
                clock = self.one_second_open()
                now = START + 1 + gap
                clock.sample(now, EyeState.OPEN)
                self.assertAlmostEqual(clock.elapsed, expected)
                clock.sample(now + .05, EyeState.OPEN)
                self.assertAlmostEqual(clock.elapsed, expected + .05)

    def test_tracking_timeout_starts_at_last_valid_sample(self):
        for recovered in (False, True):
            with self.subTest(recovered=recovered):
                clock = self.one_second_open()
                last = START + 1
                for i in range(1, 15):
                    clock.sample(last + i / 20, EyeState.ABSENT)
                    self.assertAlmostEqual(clock.elapsed, 1.)
                    self.assertFalse(clock.running)

                clock.sample(last + .75, EyeState.OPEN if recovered else EyeState.UNKNOWN)
                self.assertEqual(clock.elapsed, 0.)

    def test_confirmed_blink_and_explicit_reset_clear_elapsed(self):
        for event in (dict(blinked=True), dict(reset=True)):
            with self.subTest(event=event):
                clock = self.one_second_open()
                if "blinked" in event:
                    clock.sample(START + 1.05, EyeState.CLOSED)
                    self.assertAlmostEqual(clock.elapsed, 1.)
                clock.sample(START + 1.10, EyeState.OPEN, **event)
                self.assertEqual(clock.elapsed, 0.)

                clock.sample(START + 1.15, EyeState.OPEN)
                self.assertAlmostEqual(clock.elapsed, .05)

    def test_rest_requires_continuous_closure_and_reopening_starts_fresh(self):
        for hz in RATES:
            with self.subTest(hz=hz):
                clock = self.one_second_open(hz)
                closed_at = START + 1 + 1 / hz
                for i in range(hz + 1):
                    resting = i >= round(.8 * hz)
                    clock.sample(closed_at + i / hz, EyeState.RESTING if resting else EyeState.CLOSED)
                    self.assertFalse(clock.running)
                    self.assertAlmostEqual(clock.elapsed, 0. if resting else 1.)
                reopened = closed_at + 1 + 1 / hz
                for i in range(hz + 1):
                    clock.sample(reopened + i / hz, EyeState.OPEN)
                    self.assertAlmostEqual(clock.elapsed, i / hz)
                self.assertTrue(clock.running)

    def test_separate_closures_do_not_combine_into_a_rest(self):
        for interruption in (None, (.30, .30), "stall"):
            with self.subTest(interruption=interruption):
                m = BlinkMotion()
                for i in range(12):
                    m.sample(i / 10, (.30, .30), .60, 0)
                for i in range(15):
                    if interruption == "stall" and 6 <= i <= 8:
                        continue
                    eyes = interruption if i == 7 else (.08, .08)
                    m.sample(1.2 + i / 10, eyes, .60, 0)
                    self.assertNotEqual(m.state, EyeState.RESTING)

    def test_loss_after_closure_expires_progress_without_manufacturing_a_blink(self):
        for state in (EyeState.UNKNOWN, EyeState.ABSENT, EyeState.OPEN):
            clock = self.one_second_open()
            clock.sample(START + 1.1, EyeState.CLOSED)
            clock.sample(START + 1.5 if state == EyeState.OPEN else START + 1.2, state)
            self.assertTrue(clock.restarted)
            self.assertEqual(clock.elapsed, 0.)


if __name__ == "__main__":
    unittest.main()
