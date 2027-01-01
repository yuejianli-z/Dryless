"""Desktop pipeline invariants without a camera or access to user data."""
import os
import tempfile
import unittest
from unittest.mock import patch, Mock

from PyQt6.QtCore import QCoreApplication
from blink_motion import EyeState


class WorkerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])
        cls.profile = tempfile.TemporaryDirectory()
        before = os.environ.get("DRYLESS_DATA_DIR")
        os.environ["DRYLESS_DATA_DIR"] = cls.profile.name
        try:
            import ui
            cls.ui = ui
        finally:
            if before is None:
                os.environ.pop("DRYLESS_DATA_DIR", None)
            else:
                os.environ["DRYLESS_DATA_DIR"] = before

    @classmethod
    def tearDownClass(cls):
        cls.profile.cleanup()

    def setUp(self):
        self.worker = self.ui.DetectorWorker()
        self.worker._alert = Mock()
        self.events = []
        self.worker.alertTriggered.connect(self.events.append)
        self.config = patch.multiple(self.ui.config, NO_BLINK_ALERT_SEC=8, ALERT_INTERVAL_SEC=5)
        self.config.start()
        self.addCleanup(self.config.stop)

    def sample(self, second, valid=True, eye_open=True):
        state = EyeState.OPEN if eye_open else EyeState.CLOSED
        return self.worker._update_reminders(state if valid else EyeState.UNKNOWN, False, second)

    def open_until(self, start, end):
        for i in range(start * 10, end * 10):
            self.sample(i / 10)

    def test_invalid_eyes_cannot_trigger_or_catch_up(self):
        self.open_until(0, 8)
        for i in range(8, 70):
            level, micro = self.sample(i, valid=False)
            self.assertEqual(level, -1)
        self.assertEqual(micro['presence_seconds'], 69)
        self.open_until(70, 78)
        self.assertFalse(self.events)
        self.sample(78)
        self.assertEqual(self.events, [0])

    def test_presence_continues_but_microbreak_stays_quiet_on_unreliable_eyes(self):
        for i in range(1201):
            level, micro = self.sample(i, valid=False)
        self.assertTrue(micro['started'])
        self.worker._alert.play_microbreak.assert_not_called()
        self.assertFalse(self.events)
        self.open_until(1201, 1238)
        self.assertFalse(self.events)
        self.sample(1238)
        self.assertEqual(self.events, [0])

    def test_body_without_face_tracks_presence_but_never_arms_blink_reminders(self):
        for i in range(120):
            level, micro = self.worker._update_reminders(EyeState.ABSENT, False, i / 10, presence='person')
            self.assertEqual(level, -1)
        self.assertAlmostEqual(micro['presence_seconds'], 11.9)
        self.assertEqual(self.worker._reminder_elapsed, 0.)
        for i in range(120, 181):
            _, micro = self.worker._update_reminders(EyeState.ABSENT, False, i / 10, presence='away')
        self.assertEqual(micro['presence_seconds'], 0.)
        self.assertFalse(self.events)

    def test_invalid_frames_do_not_repeatedly_cancel_audio(self):
        self.sample(0)
        self.worker._alert.reset_mock()
        for i in range(1, 101):
            self.sample(i / 30, valid=False)
        self.worker._alert.stop.assert_called_once()
        self.worker._alert.reset.assert_called_once()
        self.assertEqual(self.worker._reminder_elapsed, 0)
        self.assertFalse(self.events)

    def test_pause_and_capture_gap(self):
        self.sample(0)
        self.sample(42)
        self.assertEqual(self.events, [])
        self.worker.setPaused(True)
        self.sample(43)
        self.worker.setPaused(False)
        self.open_until(44, 52)
        self.assertEqual(self.events, [])
        self.sample(52)
        self.assertEqual(self.events,[0])

    def test_no_sound_while_closed(self):
        for i in range(200):
            self.sample(i / 10, eye_open=False)
        self.assertFalse(self.events)
        self.worker._alert.check_and_alert.assert_not_called()

    def test_lost_frames_pause_instead_of_erasing_progress_or_replaying_a_cue(self):
        self.open_until(0, 7)
        self.sample(7)
        self.sample(7.1, valid=False)
        self.sample(7.2)
        self.assertEqual(self.worker._reminder_elapsed, 7)
        for i in range(73, 82):
            self.sample(i / 10)
        self.assertEqual(self.events, [])
        self.sample(8.2)
        self.assertEqual(self.events, [0])
        self.worker._alert.reset_mock()
        self.sample(8.3, valid=False)
        self.sample(8.4)
        self.worker._alert.stop.assert_called_once()
        self.worker._alert.reset.assert_not_called()
        self.assertEqual(self.events, [0])
        for i in range(85, 135):
            self.sample(i / 10)
        self.assertEqual(self.events, [0, 1])

    def test_closure_stops_current_cue_and_rest_rearms_even_if_no_blink_qualifies(self):
        self.open_until(0, 9)
        self.assertEqual(self.events, [0])
        self.worker._alert.reset_mock()
        for i in range(90, 200):
            state = EyeState.CLOSED if i < 98 else EyeState.RESTING
            level, _ = self.worker._update_reminders(state, False, i / 10)
            self.assertEqual(level, -1)
        self.worker._alert.stop.assert_called_once()
        self.worker._alert.check_and_alert.assert_not_called()
        self.assertEqual(self.worker._reminder_elapsed, 0.)
        self.open_until(20, 28)
        self.assertEqual(self.events, [0])
        self.sample(28)
        self.assertEqual(self.events, [0, 0])

    def test_microbreak_is_quiet_if_already_resting(self):
        for i in range(1201):
            _, micro = self.sample(i, eye_open=False)
        self.assertTrue(micro['started'])
        self.worker._alert.play_microbreak.assert_not_called()
        self.assertFalse(self.events)

    def test_microbreak_sound_stops_on_loss_of_open_eyes_and_never_replays(self):
        for state in (EyeState.CLOSED, EyeState.RESTING, EyeState.UNKNOWN, EyeState.ABSENT):
            with self.subTest(state=state):
                worker = self.ui.DetectorWorker()
                worker._alert = Mock()
                for second in range(1201):
                    _, micro = worker._update_reminders(EyeState.OPEN, False, second)
                self.assertTrue(micro['started'])
                worker._alert.play_microbreak.assert_called_once()
                worker._alert.stop.reset_mock()
                for i, sample in enumerate([state, state, EyeState.OPEN], 1):
                    level, micro = worker._update_reminders(sample, False, 1200 + i / 10)
                    self.assertEqual(level, -1)
                    self.assertTrue(micro['active'])
                worker._alert.stop.assert_called_once()
                worker._alert.play_microbreak.assert_called_once()

    def test_directional_blinks_reset_alerts(self):
        from blink_motion import BlinkMotion
        for hz in (10, 15, 30):
            for dip in ((.09, .144), (.144, .09)):
                with self.subTest(rate=hz, dip=dip):
                    worker = self.ui.DetectorWorker()
                    alerts = []
                    worker.alertTriggered.connect(alerts.append)
                    motion = BlinkMotion()
                    count = 0
                    for i in range(25 * hz):
                        now = i / hz
                        eyes = dip if i and i % (3 * hz) == 0 else (.30, .30)
                        blink = motion.sample(now, eyes, .4, 0)
                        if blink:
                            count += 1
                        worker._update_reminders(motion.state, blink, now)
                    self.assertEqual((count, alerts), (8, []))

    def test_reacquiring_closed_eyes_or_uncertain_dips_cannot_trigger_alerts(self):
        from blink_motion import BlinkMotion
        for sequence in ([None] * 20 + [(.08, .08)] * 180,
                         ([(.08, .08)] * 5 + [None]) * 25,
                         [(.11, .165)] * 180):
            motion = BlinkMotion()
            worker = self.ui.DetectorWorker()
            worker.alertTriggered.connect(self.events.append)
            samples = [(.30, .30)] * 125 + sequence + [(.30, .30)] * 20
            for i, eyes in enumerate(samples):
                now = i / 15
                blink = motion.sample(now, eyes, .40, 0)
                self.assertFalse(blink)
                worker._update_reminders(motion.state, blink, now)
            self.assertFalse(self.events)
            self.assertTrue(motion.valid and motion.open)
            self.assertGreater(worker._reminder_elapsed, .5)
            self.assertLess(worker._reminder_elapsed, 1.4)

    def test_reminder_playback_preserves_the_same_minute_as_muted(self):
        """Replay the Mac audio regression with a synthetic 20 Hz clock."""
        from datetime import datetime
        import threading
        import alert
        store = self.ui.history_store
        stamp = datetime(2026, 7, 1, 12)
        with tempfile.TemporaryDirectory() as profile, patch.object(self.ui.config, "DATA_DIR", profile):
            try:
                for sound in (False, True):
                    with self.subTest(sound=sound):
                        worker = self.ui.DetectorWorker()
                        worker._session_start = stamp.timestamp()
                        worker._alert = alert.AlertManager()
                        worker.setSoundEnabled(sound)
                        levels = []
                        worker.alertTriggered.connect(levels.append)
                        window = self.ui.ObservedBlinkWindows(0)
                        starts = threading.Event()
                        played = []

                        def driver(path, flags):
                            if path is not None:
                                played.append(path)
                                starts.set()

                        with patch.object(alert, "AUDIO", alert.AudioChannel()), \
                                patch.object(alert.winsound, "PlaySound", driver):
                            for i in range(1321):
                                now, phase = i / 20, i % 166
                                state = EyeState.CLOSED if phase >= 164 else EyeState.OPEN
                                blinked = i > 0 and phase == 0
                                live = window.sample(now, state, blinked)
                                before = len(levels)
                                worker._update_reminders(state, blinked, now)
                                if sound and len(levels) != before:
                                    # Let the simulated driver start before advancing the clock.
                                    self.assertTrue(starts.wait(2))
                                    starts.clear()
                                for minute in live["completed"]:
                                    worker._save_minute(str(sound), minute)
                            worker._alert.stop()
                        self.assertEqual(levels, [0] * 7)
                        self.assertEqual(len(played), 7 if sound else 0)
                        self.assertEqual(live["blinks"], 7)
                        # As in DetectorWorker.run, drain before releasing the Qt signal owner.
                        store.shutdown()
            finally:
                store.shutdown()
            rows = list(store.export_rows(stamp.date(), stamp.date()))
            self.assertEqual([(r[4], r[5]) for r in rows], [(7, 60), (7, 60)])

    def test_preview_queue_and_privacy(self):
        from types import SimpleNamespace
        w = self.worker
        frames = []
        w.frameReady.connect(lambda: frames.append(True))
        sample = SimpleNamespace(shape=(32, 32, 3), strides=(96, 3, 1), data=bytearray(32 * 96))
        w._publish_frame(sample, 0)
        self.assertIsNone(w.takeFrame())
        w.setPresentation(True, True)
        generation = w._preview_generation
        for i in range(20):
            sample.data[:3] = bytes((5, 25, i))
            w._publish_frame(sample, generation)
        sample.data[:] = b'\xff' * len(sample.data)
        self.assertEqual(len(frames), 1)
        self.assertEqual(w.takeFrame().pixelColor(0,0).getRgb(), (19,25,5,255))
        w._publish_frame(sample, generation)
        w.setPresentation(False, False)
        w.setPresentation(True, True)
        w._publish_frame(sample, generation)
        self.assertIsNone(w.takeFrame())

if __name__ == '__main__':
    unittest.main()
