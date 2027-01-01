from enum import Enum
import math
import unittest
from blink_motion import BlinkMotion, EyeState
from live_metrics import BlinkWindows, Minute, ObservedBlinkWindows, frequency


class LiveMetricsTests(unittest.TestCase):
    def test_non_integer_edge_does_not_stall_or_misplace_blink(self):
        for start in (4.0200000000000005, 19.1, 345672.24):
            with self.subTest(start=start):
                w = BlinkWindows(start)
                edge = start + 60
                w.sample(edge - .5, True, False)
                self.assertFalse(w.sample(math.nextafter(edge, -math.inf), True, True)['completed'])
                previous, = w.sample(edge, True, True)['completed']
                self.assertEqual(previous.blinks, 1)
                self.assertAlmostEqual(previous.valid_seconds, .5)
                w.sample(edge + .25, True, False)
                self.assertEqual(w.buckets, {1: [1, .25]})

    def test_straddling_sample_preserves_fractional_exposure(self):
        w = BlinkWindows(4.0200000000000005)
        edge = w.start + 60
        w.sample(edge - .25, True, False)
        previous, = w.sample(edge + .5, True, True)['completed']
        self.assertAlmostEqual(previous.valid_seconds, .25)
        self.assertEqual(w.buckets, {1: [1, .5]})

    def test_continuous_samples_merge_but_tracking_gaps_do_not(self):
        w = BlinkWindows(0)
        for i in range(3601):
            result = w.sample(i / 60, not 900 <= i <= 1200, False)
        self.assertEqual(len(w.spans), 2)
        self.assertAlmostEqual(result['valid_seconds'], 60 - 302/60)
        self.assertEqual(result['rate'], 0)

    def test_startup_missing_and_real_zero_are_distinct(self):
        w = BlinkWindows(0)
        for second in range(30):
            self.assertIsNone(w.sample(second, True, False)['rate'])
        self.assertEqual(w.sample(30, True, False)['rate'], 0)
        for second in range(31, 92):
            result = w.sample(second, False, False)
        self.assertIsNone(result['rate'])
        self.assertEqual(result['valid_seconds'], 0)

    def test_sliding_expiry_and_no_thirty_cap(self):
        w = BlinkWindows(0)
        for second in range(61):
            result = w.sample(second, True, 0 < second <= 45)
        self.assertEqual(result['rate'], 45)
        self.assertEqual(result['completed'][0].blinks, 45)
        self.assertEqual(result['completed'][0].valid_seconds, 60)
        for second in range(61, 76):
            result = w.sample(second, True, False)
        self.assertEqual(result['rate'], 30)
        for second in range(76, 121):
            result = w.sample(second, True, False)
        self.assertEqual(result['rate'], 0)

    def test_effective_exposure_matches_completed_minute(self):
        w = BlinkWindows(0)
        for second in range(61):
            result = w.sample(second, second <= 30, 0 < second <= 10)
        minute = result['completed'][0]
        self.assertEqual(minute.valid_seconds, 30)
        self.assertEqual(result['rate'], 20)
        self.assertEqual(result['rate'], frequency(minute.blinks, minute.valid_seconds))

    def test_gap_is_not_counted_and_invalid_events_are_ignored(self):
        w = BlinkWindows(0)
        w.sample(0, True, False)
        result = w.sample(59, True, False)
        self.assertEqual(result['valid_seconds'], 0)
        result = w.sample(60, False, True)
        self.assertEqual(result['blinks'], 0)
        self.assertEqual(result['completed'][0].valid_seconds, 0)

    def test_boundary_blink_goes_to_new_minute_without_losing_first(self):
        w = BlinkWindows(0)
        for second in range(61):
            result = w.sample(second, True, second in (1, 60))
        self.assertEqual(result['completed'][0].blinks, 1)
        for second in range(61, 121):
            result = w.sample(second, True, False)
        self.assertEqual(result['completed'][0].blinks, 1)

    def test_fractional_spans_are_clipped_at_window_boundary(self):
        w = BlinkWindows(0)
        for i in range(241):
            result = w.sample(i*.25, True, i % 12 == 1)
        result = w.sample(60.6, True, False)
        self.assertAlmostEqual(result['valid_seconds'], 60)
        self.assertEqual(result['blinks'], 19)

    def test_empty_minutes_preserve_gaps_and_dont_pollute_next_minute(self):
        w = BlinkWindows(100.123)
        w.sample(100.123, True, False)
        result = w.sample(281.123, True, True)
        self.assertEqual([m.index for m in result['completed']], [0, 1, 2])
        self.assertTrue(all(m.valid_seconds == 0 and m.blinks == 0 for m in result['completed']))
        self.assertEqual(result['blinks'], 0)

    def test_events_after_reacquisition_share_the_exposure_gate(self):
        w = BlinkWindows(0)
        w.sample(0, True, False)
        for second in range(1, 31):
            w.sample(second, True, second <= 10)
        w.sample(31, False, True)
        result = w.sample(32, True, True)
        self.assertEqual(result['blinks'], 10)
        self.assertEqual(result['valid_seconds'], 30)
        self.assertEqual(result['rate'], 20)
        result = w.sample(33, True, True)
        self.assertEqual(result['blinks'], 11)
        self.assertEqual(result['valid_seconds'], 31)

    def test_event_at_duplicate_timestamp_is_not_counted_twice(self):
        w = BlinkWindows(0)
        w.sample(0, True, False)
        w.sample(1, True, True)
        self.assertEqual(w.sample(1, True, True)['blinks'], 1)

    def test_monotonic_order_required(self):
        w = BlinkWindows(0)
        w.sample(5, True, False)
        with self.assertRaises(ValueError):
            w.sample(4, True, False)
        with self.assertRaises(ValueError):
            w.sample(float('nan'), True, False)


class ObservedBlinkTests(unittest.TestCase):
    def test_exposure_tolerance_includes_only_the_closed_interval(self):
        lower, upper = 30. - 1e-8, 30. + 1e-8
        below, above = math.nextafter(lower, -math.inf), math.nextafter(upper, math.inf)
        for seconds, expected in ((below, below), (lower, 30.), (upper, 30.), (above, above)):
            with self.subTest(seconds=seconds):
                w = ObservedBlinkWindows(0.)
                for step in range(240):
                    w.sample(step / 8, 'open', step == 80)
                live = w.sample(seconds, 'open', False)
                rate = 60 / expected if expected >= 30 else None
                self.assertEqual(frequency(1, seconds), rate)
                self.assertEqual((live['valid_seconds'], live['rate']), (expected, rate))
                minute, = w.sample(60., 'resting', False)['completed']
                self.assertEqual(minute, Minute(0, 1, expected))

    def test_valid_time_boundary_matches_rolling_and_saved_minutes(self):
        # Crossing a power of two changes the precision of monotonic timestamps.
        for start in (0., 131061.11, 262140.33):
            for tracked in (29.999, 30., 30.001):
                with self.subTest(start=start, tracked=tracked):
                    w = ObservedBlinkWindows(start)
                    for frame in range(600):
                        w.sample(start + frame / 20, 'open', frame > 0 and frame % 60 == 0)
                    live = w.sample(start + tracked, 'open', True)
                    final = w.sample(start + 60, 'absent', False)
                    minute, = final['completed']
                    self.assertEqual(minute.blinks, 10)
                    self.assertAlmostEqual(minute.valid_seconds, tracked, places=8)
                    for sample in (live, final):
                        self.assertAlmostEqual(sample['valid_seconds'], tracked, places=8)
                        self.assertEqual(sample['rate'], frequency(minute.blinks, minute.valid_seconds))
                        if tracked < 30:
                            self.assertIsNone(sample['rate'])
                        elif tracked == 30:
                            self.assertEqual(sample['rate'], 20.)
                        else:
                            self.assertLess(sample['rate'], 20.)
                    self.assertIsNone(w.sample(start + 60.01, 'absent', False)['rate'])

    def test_short_closures_preserve_observation_time_and_use_confirmed_events(self):
        class State(str, Enum):
            OPEN = 'open'
            CLOSED = 'closed'

        w = ObservedBlinkWindows(0)
        for i in range(3601):
            # Two short closures per second, one passes the detector's gate.
            state = State.CLOSED if i % 30 in (10, 11, 12) else State.OPEN
            live = w.sample(i / 60, state, i % 60 == 13)
        self.assertEqual(live['completed'], [Minute(0, 60, 60.)])
        self.assertEqual((live['valid_seconds'], live['rate']), (60., 60.))
        self.assertEqual(len(w.spans), 1)

    def test_reopening_at_or_after_minute_edge_splits_time_but_counts_once(self):
        for delay in (0., .125):
            with self.subTest(delay=delay):
                w = ObservedBlinkWindows(345672.24)
                edge = w.start + 60
                w.sample(edge - .5, 'open', False)
                w.sample(edge - .25, 'closed', False)
                if delay:
                    self.assertEqual(w.sample(edge, 'closed', False)['completed'], [])
                live = w.sample(edge + delay, 'open', True)
                self.assertEqual(live['completed'], [Minute(0, 0, .5)])
                self.assertEqual(live['valid_seconds'], .5 + delay)
                self.assertEqual(w.sample(edge + delay, 'open', True)['blinks'], 1)
                self.assertEqual(w.sample(edge + 60, 'absent', False)['completed'],
                                 [Minute(1, 1, delay)])

    def test_rest_including_threshold_on_reopening_discards_whole_closure(self):
        for outcome in ('resting', 'open', 'closed'):
            with self.subTest(outcome=outcome):
                w = ObservedBlinkWindows(0)
                w.sample(59.375, 'open', False)
                w.sample(59.5, 'open', False)
                for i in range(4):
                    pending = w.sample(59.625 + i / 5, 'closed', False)
                    self.assertEqual(pending['completed'], [])
                    self.assertEqual(pending['valid_seconds'], .125)
                live = w.sample(59.625 + .8, outcome, False)
                self.assertEqual(live['completed'], [Minute(0, 0, .125)])
                self.assertEqual(live['valid_seconds'], .125)
                if outcome != 'open':
                    w.sample(60.5, 'open', False)
                self.assertEqual(w.sample(120., 'unknown', False)['completed'],
                                 [Minute(1, 0, 0.)])

    def test_tracking_loss_during_closure_discards_both_sides_of_minute_edge(self):
        for missing in ('absent', 'calibrating', 'unknown'):
            with self.subTest(missing=missing):
                w = ObservedBlinkWindows(0)
                w.sample(59.75, 'open', False)
                self.assertFalse(w.sample(60., 'closed', False)['completed'])
                self.assertEqual(w.sample(60.125, missing, True)['completed'],
                                 [Minute(0, 0, 0.)])
                w.sample(60.25, 'open', False)
                live = w.sample(60.5, 'open', False)
                self.assertEqual((live['valid_seconds'], live['blinks']), (.25, 0))

    def test_confirmed_gaze_change_counts_event_without_missing_time(self):
        w = ObservedBlinkWindows(0)
        w.sample(59.75, 'open', False)
        w.sample(59.875, 'unknown', False)
        live = w.sample(60., 'open', True)
        self.assertEqual((live['blinks'], live['valid_seconds']), (1, 0.))
        self.assertEqual(live['completed'], [Minute(0, 0, 0.)])
        w.sample(60.25, 'open', False)
        self.assertEqual(w.sample(120., 'absent', False)['completed'], [Minute(1, 1, .25)])

    def test_confirmed_blink_after_uncertain_closing_slope_counts_without_exposure(self):
        motion = BlinkMotion()
        w = ObservedBlinkWindows(0)
        states = []
        for i, level in enumerate([.30] * 10 + [.125, .05, .30]):
            now = 58.5 + i * .125
            blinked = motion.sample(now, (level, level), .4, 0)
            states.append(motion.state)
            live = w.sample(now, motion.state, blinked)
        self.assertEqual(states[-4:], [EyeState.OPEN, EyeState.UNKNOWN, EyeState.CLOSED, EyeState.OPEN])
        self.assertTrue(blinked)
        self.assertEqual((live['blinks'], live['valid_seconds']), (1, .25))
        self.assertEqual(live['completed'], [Minute(0, 0, .25)])
        self.assertEqual(w.sample(120., 'absent', False)['completed'], [Minute(1, 1, 0.)])

    def test_unknown_does_not_arm_blinks_after_startup_loss_or_rest(self):
        for prefix in ([], ['open', 'absent'], ['open', 'calibrating'], ['open', 'resting']):
            for tail in (['unknown'], ['unknown', 'closed']):
                with self.subTest(prefix=prefix, tail=tail):
                    w = ObservedBlinkWindows(0)
                    states = prefix + tail
                    for i, state in enumerate(states):
                        w.sample(i / 8, state, False)
                    live = w.sample(len(states) / 8, 'open', True)
                    self.assertEqual((live['blinks'], live['valid_seconds']), (0, 0.))
        w = ObservedBlinkWindows(0)
        w.sample(0., 'open', False)
        w.sample(.125, 'unknown', False)
        for i in range(4):
            w.sample(.25 + .2 * i, 'closed', False)
        self.assertEqual(w.sample(1.05, 'open', True)['blinks'], 0)

    def test_capture_stall_and_unanchored_closure_never_bridge_a_gap(self):
        for state in ('open', 'closed', 'unknown'):
            with self.subTest(state=state):
                w = ObservedBlinkWindows(0)
                w.sample(0, 'closed', False)
                w.sample(.125, 'open', False)
                w.sample(.375, 'open', False)
                w.sample(.5, state, False)
                live = w.sample(.751, 'open', True)
                self.assertEqual(live['blinks'], 0)
                self.assertEqual(live['valid_seconds'], .375 if state == 'open' else .25)

    def test_pending_closure_expires_old_events_and_flushes_empty_minutes_once(self):
        w = ObservedBlinkWindows(0)
        w.sample(0, 'open', False)
        w.sample(.125, 'open', True)
        w.sample(59.75, 'open', False)
        self.assertEqual(w.sample(60., 'closed', False)['blinks'], 1)
        pending = w.sample(60.125, 'closed', False)
        self.assertEqual((pending['blinks'], pending['valid_seconds']), (0, 0.))
        self.assertEqual(w.sample(180., 'open', False)['completed'],
                         [Minute(0, 1, .125), Minute(1, 0, 0.), Minute(2, 0, 0.)])
        self.assertEqual(w.sample(180.125, 'open', False)['completed'], [])

    def test_finish_releases_only_elapsed_pending_minute_once(self):
        for offset in (0., .125):
            with self.subTest(offset=offset):
                w = ObservedBlinkWindows(345672.24)
                edge = w.start + 60
                w.sample(edge - .375, 'open', False)
                w.sample(edge - .25, 'open', True)
                w.sample(edge - .125, 'closed', False)
                self.assertEqual(w.sample(edge + offset, 'closed', False)['completed'], [])
                self.assertEqual(w.finish(), [Minute(0, 1, .125)])
                self.assertEqual(w.finish(), [])
                self.assertEqual(w.buckets, {})

    def test_finish_skips_empty_partial_and_already_completed_minutes(self):
        w = ObservedBlinkWindows(0)
        self.assertEqual(w.finish(), [])
        w.sample(59.75, 'open', False)
        w.sample(59.875, 'closed', False)
        self.assertEqual(w.finish(), [])
        self.assertEqual(w.sample(60., 'open', True)['completed'], [Minute(0, 0, 0.)])
        self.assertEqual(w.finish(), [])

    def test_monotonic_validation_includes_pending_samples(self):
        w = ObservedBlinkWindows(0)
        w.sample(0., 'open', False)
        w.sample(.125, 'closed', False)
        for invalid in (.05, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                w.sample(invalid, 'open', True)
        live = w.sample(.25, 'open', True)
        self.assertEqual((live['blinks'], live['valid_seconds']), (1, .25))


if __name__ == '__main__':
    unittest.main()
