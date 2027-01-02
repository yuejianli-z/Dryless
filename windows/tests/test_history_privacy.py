"""Exercise only disposable profiles and simulated capture boundaries."""
from concurrent.futures import CancelledError, ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch


class HistoryPrivacyTests(unittest.TestCase):
    def setUp(self):
        profile = self.enterContext(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, DRYLESS_DATA_DIR=profile):
            import history_store as store
        self.store = store
        self.root = Path(profile)
        self.legacy = self.root / "blink_data.json"
        self.today = datetime.now().replace(hour=12)
        self.day = self.today.date()
        self.enterContext(patch.multiple(store.config, DATA_DIR=profile, SAVE_HISTORY=True,
                                         HISTORY_RETENTION_DAYS=0))
        self.enterContext(patch.multiple(store, _not_before=0., _saving=True))
        self.addCleanup(store.shutdown)

    def save(self, index, *, age=0, **kwargs):
        return self.store.append_minute_async(index, index, self.today - timedelta(days=age),
                                              60, session_id="live", **kwargs)

    def counts(self):
        return [r[4] for r in self.store.export_rows(self.day - timedelta(days=100), self.day)]

    def policy(self, *, saving=True, days=0):
        self.store.config.SAVE_HISTORY = saving
        self.store.config.HISTORY_RETENTION_DAYS = days
        return self.store.apply_policy_async()

    def test_disabled_profile_does_not_create_database_or_receive_callbacks(self):
        self.policy(saving=False).result(timeout=3)
        self.save(1, on_commit=self.fail, on_error=self.fail).result(timeout=3)
        self.assertEqual(self.store.read_summary(self.day, self.day), ({}, None, 0, False))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_toggle_cancels_queued_and_mixed_minutes_preserving_previous_records(self):
        self.save(1).result(timeout=3)
        blocked = threading.Event()
        self.store._submit(blocked.wait, 3)
        try:
            queued = self.save(2, on_commit=self.fail)
            off = self.policy(saving=False)
            self.save(3, on_commit=self.fail).result(timeout=1)
            partial = time.monotonic() - .5
            on = self.policy()
            mixed = self.save(4, bucket_monotonic=partial, on_commit=self.fail)
            clean = self.save(5, bucket_monotonic=time.monotonic() + 60)
        finally:
            blocked.set()
        for job in (queued, off, on, mixed, clean):
            job.result(timeout=3)
        self.policy(saving=False).result(timeout=3)
        self.assertEqual(self.counts(), [1, 5])

    def test_disable_rolls_back_insert_blocked_on_the_database(self):
        started = threading.Event()
        write = self.store._write

        def entered_write(*args):
            started.set()
            return write(*args)

        with self.store._connect() as (db, _), patch.object(self.store, "_write", entered_write):
            db.execute("BEGIN IMMEDIATE")
            try:
                pending = self.save(1, on_commit=self.fail)
                self.assertTrue(started.wait(2))
                off = self.policy(saving=False)
                on = self.policy()
            finally:
                db.rollback()
            for job in (pending, off, on):
                job.result(timeout=3)
        self.assertEqual(self.counts(), [])

    def test_keep_today_and_preceding_dates_even_with_saving_off(self):
        for age in (90, 89, 30, 29, 0):
            self.save(age, age=age).result(timeout=3)
        self.assertEqual(self.policy().result(timeout=3), 0)
        self.assertEqual(self.counts(), [90, 89, 30, 29, 0])
        self.assertEqual(self.policy(saving=False, days=90).result(timeout=3), 1)
        self.assertEqual(self.counts(), [89, 30, 29, 0])
        self.assertEqual(self.policy(days=30).result(timeout=3), 2)
        self.save(31, age=31, on_commit=self.fail).result(timeout=3)
        self.policy().result(timeout=3)
        self.assertEqual(self.counts(), [29, 0])

    def test_worker_finish_does_not_save_a_minute_held_across_reenable(self):
        from blink_motion import EyeState
        from ui import DetectorWorker, ObservedBlinkWindows
        worker = DetectorWorker()
        worker._session_start = self.today.timestamp()
        worker._session_monotonic = time.monotonic() - 59
        self.policy(saving=False).result(timeout=3)
        live = ObservedBlinkWindows(0)
        for i in range(1200):
            sample = live.sample(i / 20, EyeState.OPEN, i in (100, 200))
        self.assertEqual(sample["blinks"], 2)
        self.policy().result(timeout=3)
        self.assertFalse(live.sample(60, EyeState.CLOSED, False)["completed"])
        held = live.finish()
        self.assertEqual(len(held), 1)
        worker._save_minute("live", held[0])
        self.store.shutdown()
        self.assertEqual(self.counts(), [])

    def test_retention_migrates_verified_rows_and_purges_legacy_snapshots(self):
        self.legacy.write_text(json.dumps({"days": {
            str(self.day): [{"blinks": 12}],
            str(self.day - timedelta(days=30)): [{"blinks": 8}],
        }}))
        self.assertEqual(self.policy(days=30).result(timeout=3), 1)
        self.assertFalse(self.legacy.exists())
        self.assertFalse(list(self.root.glob("*.bak")))
        self.store.shutdown()
        self.policy().result(timeout=3)
        self.assertEqual(self.counts(), [12])

    def test_bad_legacy_fails_retention_and_clear_preserves_unrelated_files(self):
        self.legacy.write_bytes(b"{")
        with self.assertRaises(ValueError):
            self.policy(days=30).result(timeout=3)
        self.assertEqual(self.legacy.read_bytes(), b"{")
        self.assertTrue(list(self.root.glob("*.bak")))
        unrelated = ["config.json", "blink_data.personal.json.bak", "export.csv"]
        for name in unrelated:
            (self.root / name).write_bytes(b"keep")
        (self.root / "blink_data.json.importing").write_bytes(b"old")
        self.store.clear_history_async().result(timeout=3)
        self.assertFalse(self.legacy.exists())
        self.assertFalse((self.root / "blink_data.json.importing").exists())
        self.assertTrue((self.root / ".legacy-imported").exists())
        self.assertEqual([p.name for p in self.root.glob("*.bak")], [unrelated[1]])
        for name in unrelated:
            self.assertEqual((self.root / name).read_bytes(), b"keep")

    def test_retention_will_not_delete_unverified_replacement_of_imported_json(self):
        self.legacy.write_text('{"days":{}}')
        self.save(1).result(timeout=3)
        replacement = json.dumps({"date": str(self.day), "history": [{"blinks": 5}]})
        self.legacy.write_text(replacement)
        with self.assertRaises(ValueError):
            self.policy(days=30).result(timeout=3)
        self.assertEqual(self.legacy.read_text(), replacement)

    def test_partial_legacy_import_does_not_destroy_the_only_copy_of_invalid_rows(self):
        original = json.dumps({"days": {str(self.day): [{"blinks": 8}], "unknown": [{"blinks": 7}]}})
        self.legacy.write_text(original)
        with self.assertRaises(ValueError):
            self.policy(days=30).result(timeout=3)
        self.assertEqual(self.legacy.read_text(), original)
        self.assertEqual(self.counts(), [8])
        self.store.clear_history_async().result(timeout=3)
        self.assertFalse(self.legacy.exists())

    def test_clear_during_capture_shutdown_waits_for_pending_writer(self):
        self.legacy.write_text(json.dumps({"date": str(self.day), "history": [{"blinks": 4}]}))
        entered, release = threading.Event(), threading.Event()
        write = self.store._write

        def slow_write(*args):
            entered.set()
            if not release.wait(4):
                raise TimeoutError("Writer was not released")
            return write(*args)

        with patch.object(self.store, "_write", slow_write), ThreadPoolExecutor(1) as caller:
            try:
                prior = self.save(7)
                self.assertTrue(entered.wait(2))
                shutdown = caller.submit(self.store.shutdown)
                for _ in range(200):
                    if self.store._executor is None:
                        break
                    time.sleep(.005)
                self.assertIsNone(self.store._executor)
                partial = time.monotonic() - 1
                clear = self.store.clear_history_async()
                self.assertFalse(clear.done())
                self.save(8, bucket_monotonic=partial, on_commit=self.fail).result(timeout=1)
            finally:
                release.set()
            prior.result(timeout=3)
            shutdown.result(timeout=3)
            self.assertEqual(clear.result(timeout=3), 1)  # Imported row only. Late insert rolled back.
        self.assertFalse(list(self.root.glob("*.bak")))
        self.assertFalse(self.legacy.exists())
        self.assertEqual(self.counts(), [])
        self.store.shutdown()
        self.save(9, bucket_monotonic=time.monotonic() + 60).result(timeout=3)
        self.assertEqual(self.counts(), [9])

    def test_clear_cancels_csv_publication_even_while_reader_holds_snapshot(self):
        self.save(1).result(timeout=3)
        self.save(2).result(timeout=3)
        target = self.root / "minutes.csv"
        target.write_bytes(b"previous")
        entered, release = threading.Event(), threading.Event()
        export = self.store.export_rows

        def slow_reader(*args, **kwargs):
            for row in export(*args, **kwargs):
                yield row
                entered.set()
                if not release.wait(4):
                    raise TimeoutError("Reader was not released")

        with patch.object(self.store, "export_rows", slow_reader):
            job = self.store.export_csv_async(self.day, self.day, target, threading.Event())
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.store.clear_history_async().result(timeout=2), 2)
            finally:
                release.set()
            with self.assertRaises(CancelledError):
                job.result(timeout=3)
        self.assertEqual(target.read_bytes(), b"previous")
        self.assertFalse(list(self.root.glob(".dryless-export-*")))
        self.assertEqual(self.counts(), [])

    def test_new_csv_requested_during_clear_waits_for_empty_snapshot(self):
        self.save(7).result(timeout=3)
        target = self.root / "minutes.csv"
        release = threading.Event()
        self.store._submit(release.wait, 4)
        try:
            clear = self.store.clear_history_async()
            job = self.store.export_csv_async(self.day, self.day, target, threading.Event())
            self.assertFalse(job.done())
        finally:
            release.set()
        self.assertEqual(clear.result(timeout=3), 1)
        self.assertEqual(job.result(timeout=3), 0)
        self.assertEqual(len(target.read_text(encoding="utf-8-sig").splitlines()), 1)
