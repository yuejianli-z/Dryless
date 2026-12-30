"""Continuous and abrupt synthetic blinks through the production state machine."""
import math
import unittest

from blink_motion import BlinkMotion


OPEN = (.30, .30)
PARTIAL = (.15, .15)
CLOSED = (.09, .09)


class DurationTests(unittest.TestCase):
    def phases(self, hz, width_ms, *, threshold=.4, side=0, step=False, minimum=60):
        """Count 100 uniformly spaced start phases. Width is bilateral dwell."""
        hits = 0
        for offset in range(100):
            motion = BlinkMotion()
            events = 0
            for i in range(-10, round(hz * .35)):
                t = 2 + (i + offset / 100) / hz
                if step:
                    shut = 0 <= (i + offset / 100) * 1000 / hz < width_ms
                    eyes = (.09, .144) if shut else OPEN
                else:
                    # At side gaze the higher eye is .18 above its partner
                    # but has only .12 extra tolerance. Place its crossing
                    # at the same time as the symmetric trace's crossing.
                    edge = threshold - (.06 if side else 0)
                    distance = max(2 - t, t - (2 + width_ms / 1000))
                    low = min(1, max(.30, edge + distance * (1 - threshold) / .035))
                    high = min(1, low + .18) if side else low
                    eyes = (.30 * low, .30 * high)
                    if side < 0:
                        eyes = eyes[::-1]
                events += motion.sample(t, eyes, threshold, minimum)
            self.assertLessEqual(events, 1)
            hits += events
        return hits

    def test_ramps_across_sampling_rates(self):
        for threshold, side, minimum_hits in (
            (.4, 0, (33, 100, 100)),
            (.4, 1, (29, 62, 100)),
            (.4, -1, (29, 62, 100)),
            (.6, 1, (67, 100, 100)),
        ):
            for hz, expected in zip((15, 30, 60), minimum_hits):
                with self.subTest(hz=hz, threshold=threshold, side=side):
                    for width in (45, 55):
                        self.assertEqual(self.phases(hz, width, threshold=threshold, side=side), 0)
                    self.assertGreaterEqual(self.phases(hz, 85, threshold=threshold, side=side),
                                            expected)

    def test_abrupt_side_blinks_do_not_gain_unobserved_time(self):
        for hz, observed in ((15, 28), (30, 55), (60, 100)):
            with self.subTest(hz=hz):
                self.assertEqual(self.phases(hz, 85, step=True, minimum=0), 100)
                self.assertEqual(self.phases(hz, 85, step=True), observed)
                for width in (45, 55):
                    self.assertEqual(self.phases(hz, width, step=True, threshold=.8), 0)

    def trace(self, samples, ms=60):
        motion = BlinkMotion()
        for i in range(10):
            motion.sample(i / 10, OPEN, .4, ms)
        return [motion.sample(1 + dt / 1000, eyes, .4, ms) for dt, eyes in samples]

    def test_exact_crossing_and_separate_reopening(self):
        # Crossings at 10 and 70 ms. Time spent waiting for a full reopening
        # is excluded, even when the next observations are still partial.
        samples = [(0, PARTIAL), (20, CLOSED), (60, CLOSED), (80, PARTIAL),
                   (120, PARTIAL), (140, OPEN), (160, OPEN)]
        self.assertEqual(self.trace(samples), [False] * 5 + [True, False])
        self.assertFalse(any(self.trace(samples, ms=61)))

    def test_no_bridging_incomplete_or_unreliable_samples(self):
        for invalid in (None, (), (.1,), (math.nan, .10), (.09, .81)):
            with self.subTest(invalid=invalid):
                for t in (10, 40, 70, 90):
                    samples = [(0, PARTIAL), (20, CLOSED), (60, CLOSED),
                               (80, PARTIAL), (100, OPEN), (120, OPEN)]
                    self.assertFalse(any(self.trace(sorted(samples + [(t, invalid)]))))
        self.assertFalse(any(self.trace([(0, PARTIAL), (20, CLOSED), (40, PARTIAL),
                                         (60, CLOSED), (80, PARTIAL), (100, OPEN)])))

    def test_gap_limits_and_conservative_edge_credit(self):
        # An unreliable entry, a slower sampling period inside the closure,
        # and a capture stall before the eventual reopening.
        for start, stop, end, ms in ((120, 160, 180, 60), (20, 140, 160, 140),
                                     (20, 60, 180, 60)):
            samples = [(0, PARTIAL), (start, CLOSED), (stop, CLOSED),
                       (end, PARTIAL), (end + 20, OPEN)]
            self.assertFalse(any(self.trace(samples, ms)))
        almost = (.121, .121)
        # Even two near-threshold neighbors cannot turn a lone 33 ms
        # observation into a 60 ms dwell, or qualify a weak asymmetric dip.
        self.assertFalse(any(self.trace([(0, almost), (33, CLOSED), (66, almost), (90, OPEN)])))
        self.assertFalse(any(self.trace([(0, almost), (67, (.11, .14)), (134, almost),
                                         (150, OPEN)])))


if __name__ == '__main__':
    unittest.main()
