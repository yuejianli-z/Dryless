"""Exercise slow audio and disk without a camera, real sound or a user profile."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import os
import tempfile
import threading
import unittest
from unittest.mock import patch


class RuntimeNonblockingTests(unittest.TestCase):
    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        with patch.dict(os.environ, DRYLESS_DATA_DIR=profile.name):
            import alert
            import history_store
        self.alert = alert
        self.store = history_store
        directory = patch.object(history_store.config, "DATA_DIR", profile.name)
        directory.start()
        self.addCleanup(directory.stop)
        self.addCleanup(history_store.shutdown)

    def test_cancel_and_preempt_during_slow_audio_start_or_stop(self):
        channel = self.alert.AudioChannel()
        entered, release = threading.Event(), threading.Event()
        stopping, finish = threading.Event(), threading.Event()
        played, stages, errors = [], [], []
        next_stage, done = threading.Event(), threading.Event()
        blink = self.alert.sound_file(0)
        rest = self.alert.MICROBREAK_SOUND

        def driver(path, flags):
            played.append(path)
            if path == str(blink):
                entered.set()
                release.wait(5)
            elif path is None and not stopping.is_set():
                stopping.set()
                finish.wait(5)

        with patch.object(self.alert.winsound, "PlaySound", driver), ThreadPoolExecutor(1) as caller:
            try:
                channel.play([blink], "blink", on_error=errors.append,
                             on_stage=lambda *args: stages.append(args))
                self.assertTrue(entered.wait(3))
                # Closing the eyes while the driver is starting must return immediately.
                caller.submit(channel.stop, "blink").result(timeout=1)
                self.assertIsNone(channel.current)
                release.set()
                self.assertTrue(stopping.wait(3))
                # Neither a new preview nor a higher priority break waits for driver teardown.
                preview = caller.submit(channel.play, [blink], "preview", priority=2).result(timeout=1)
                token = caller.submit(channel.play, [rest], "rest", priority=3, on_error=errors.append,
                                      on_stage=lambda *_: next_stage.set(),
                                      on_finished=lambda _: done.set()).result(timeout=1)
                self.assertGreater(token, preview)
                self.assertIsNone(channel.play([blink], "blink"))
                self.assertFalse(next_stage.is_set())
                finish.set()
                self.assertTrue(next_stage.wait(3))
                channel.stop("rest")
                self.assertTrue(done.wait(3))
                self.assertEqual(played, [str(blink), None, str(rest), None])
                self.assertEqual(stages, [])
                self.assertEqual(errors, [])
            finally:
                release.set()
                finish.set()
                channel.stop()

    def test_wav_metadata_io_does_not_block_capture_or_play_a_cancelled_cue(self):
        channel = self.alert.AudioChannel()
        entered, release, done = threading.Event(), threading.Event(), threading.Event()
        read = self.alert.wave.open

        def slow_read(*args):
            entered.set()
            release.wait(5)
            return read(*args)

        with patch.object(self.alert.wave, "open", slow_read), \
                patch.object(self.alert.winsound, "PlaySound") as driver, ThreadPoolExecutor(1) as caller:
            try:
                request = caller.submit(channel.play, [self.alert.sound_file(0)], "blink",
                                        on_finished=lambda _: done.set())
                self.assertTrue(entered.wait(3))
                self.assertIsNotNone(request.result(timeout=1))
                channel.stop("blink")
            finally:
                release.set()
            self.assertTrue(done.wait(3))
            driver.assert_not_called()

    def test_background_wav_error_is_reported_and_releases_channel(self):
        channel = self.alert.AudioChannel()
        errors, finished = [], []
        done = threading.Event()

        def on_finished(token):
            finished.append(token)
            done.set()

        with patch.object(self.alert.wave, "open", side_effect=OSError("read failed")), \
                patch.object(self.alert.winsound, "PlaySound") as driver:
            token = channel.play([self.alert.sound_file(0)], "blink",
                                 on_finished=on_finished, on_error=errors.append)
            self.assertTrue(done.wait(3))
            driver.assert_not_called()
        self.assertIsNone(channel.current)
        self.assertEqual(finished, [token])
        self.assertEqual(errors, ["read failed"])

    def test_large_history_locked_writer_does_not_block_capture_and_drains_on_shutdown(self):
        now = datetime(2026, 7, 1, 12)
        with self.store._connect() as (db, _), ThreadPoolExecutor(1) as caller:
            with db:
                db.execute("""
                    WITH RECURSIVE seq(n) AS (VALUES(0) UNION ALL SELECT n+1 FROM seq WHERE n<86399)
                    INSERT INTO minutes(day, clock, session, minute, blinks, valid_seconds)
                    SELECT date('2026-01-01', n || ' minutes'), strftime('%H:%M', '00:00', n || ' minutes'),
                           'seed', n, 1, 60 FROM seq
                """)
            db.execute("BEGIN IMMEDIATE")
            try:
                # Simulate a busy disk. Capture must be able to queue both observations.
                writes = [caller.submit(self.store.append_minute_async, count, i,
                                        now + timedelta(minutes=i), 60, session_id="live").result(timeout=1)
                          for i, count in enumerate((7, 9))]
                self.assertFalse(any(job.done() for job in writes))
            finally:
                db.rollback()
            self.store.shutdown()
            for job in writes:
                job.result(timeout=1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM minutes").fetchone(), (86402,))
            saved = db.execute("SELECT blinks FROM minutes WHERE session='live' ORDER BY rowid")
            self.assertEqual(saved.fetchall(), [(7,), (9,)])
