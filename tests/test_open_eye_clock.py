"""Open-eye reminder timing with synthetic monotonic timestamps."""
import unittest

from blink_motion import OpenEyeClock


RATES = (10, 15, 30, 60)
START = 12345.625


class OpenEyeClockTests(unittest.TestCase):
    def one_second_open(self, hz=20):
        clock = OpenEyeClock()
        for i in range(hz + 1):
            clock.sample(START + i / hz, True, True)
            self.assertAlmostEqual(clock.elapsed, i / hz)
        self.assertTrue(clock.running)
        self.assertFalse(clock.resting)
        return clock

    def test_repeated_short_interruptions_only_credit_adjacent_open_samples(self):
        for hz in RATES:
            with self.subTest(hz=hz):
                clock = OpenEyeClock()
                # Each cycle has two complete open intervals. The other four
                # touch either an unreliable sample or an unconfirmed dip.
                cycle = ((True, True), (True, True), (False, True),
                         (True, True), (True, True), (True, False))
                for i in range(120):
                    for j, (valid, opened) in enumerate(cycle):
                        clock.sample(START + (6 * i + j) / hz, valid, opened)
                        if not valid or not opened:
                            self.assertFalse(clock.running)
                            self.assertFalse(clock.resting)
                    self.assertAlmostEqual(clock.elapsed, 2 * (i + 1) / hz)

    def test_valid_samples_separated_by_capture_stalls(self):
        for gap, expected in ((.25, 1.25), (.251, 1.), (.749, 1.), (.75, 0.), (9., 0.)):
            with self.subTest(gap=gap):
                clock = self.one_second_open()
                now = START + 1 + gap
                clock.sample(now, True, True)
                self.assertAlmostEqual(clock.elapsed, expected)
                clock.sample(now + .05, True, True)
                self.assertAlmostEqual(clock.elapsed, expected + .05)

    def test_tracking_timeout_starts_at_last_valid_sample(self):
        for recovered in (False, True):
            with self.subTest(recovered=recovered):
                clock = self.one_second_open()
                last = START + 1
                for i in range(1, 15):
                    clock.sample(last + i / 20, False, False)
                    self.assertAlmostEqual(clock.elapsed, 1.)
                    self.assertFalse(clock.running)
                    self.assertFalse(clock.resting)
                clock.sample(last + .75, recovered, recovered)
                self.assertEqual(clock.elapsed, 0.)
                self.assertFalse(clock.resting)

    def test_confirmed_blink_and_explicit_reset_clear_elapsed(self):
        for event in (dict(blinked=True), dict(reset=True)):
            with self.subTest(event=event):
                clock = self.one_second_open()
                if "blinked" in event:
                    clock.sample(START + 1.05, True, False)
                    self.assertAlmostEqual(clock.elapsed, 1.)
                clock.sample(START + 1.10, True, True, **event)
                self.assertEqual(clock.elapsed, 0.)
                self.assertFalse(clock.resting)
                clock.sample(START + 1.15, True, True)
                self.assertAlmostEqual(clock.elapsed, .05)

    def test_rest_requires_continuous_closure_and_reopening_starts_fresh(self):
        for hz in RATES:
            with self.subTest(hz=hz):
                clock = self.one_second_open(hz)
                closed_at = START + 1 + 1 / hz
                for i in range(hz + 1):
                    clock.sample(closed_at + i / hz, True, False)
                    resting = i >= round(.8 * hz)
                    self.assertEqual(clock.resting, resting)
                    self.assertFalse(clock.running)
                    self.assertAlmostEqual(clock.elapsed, 0. if resting else 1.)
                reopened = closed_at + 1 + 1 / hz
                for i in range(hz + 1):
                    clock.sample(reopened + i / hz, True, True)
                    self.assertFalse(clock.resting)
                    self.assertAlmostEqual(clock.elapsed, i / hz)
                self.assertTrue(clock.running)

    def test_separate_closures_do_not_combine_into_a_rest(self):
        for interruption in ((False, False), (True, True), None):
            with self.subTest(interruption=interruption):
                clock = self.one_second_open()
                for i in range(15):
                    if interruption is None and 6 <= i <= 8:
                        continue  # A capture stall interrupts the observed closure.
                    sample = interruption if i == 7 else (True, False)
                    clock.sample(START + 1.1 + i / 10, *sample)
                    self.assertFalse(clock.resting)
                    self.assertAlmostEqual(clock.elapsed, 1.)


if __name__ == "__main__":
    unittest.main()
