"""Synthetic profiles only. Exercise the same writer, queries and export as the GUI."""
import csv
from datetime import date, datetime, timedelta
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from stats_data import aggregate_periods, normalize_history


class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.root = Path(profile.name)
        self.source = self.root / "blink_data.json"
        with patch.dict(os.environ, DRYLESS_DATA_DIR=profile.name):
            import history_store
        self.hs = history_store
        directory = patch.object(history_store.config, "DATA_DIR", profile.name)
        directory.start()
        self.addCleanup(directory.stop)
        self.addCleanup(history_store.shutdown)
        self.start = datetime(2026, 9, 14, 23, 58, 22)
        self.day = self.start.date()
        self.tomorrow = self.day + timedelta(days=1)

    def save(self, count, index, exposure, session="A", **kwargs):
        return self.hs.append_minute_async(count, index, self.start + timedelta(minutes=index),
                                           exposure, session_id=session, **kwargs)

    def rows(self):
        return list(self.hs.export_rows(self.day, self.tomorrow))

    def test_async_queue_callback_order_shutdown_and_restart(self):
        results = []
        for i in range(6):
            self.save(i, i, 60, on_commit=lambda i=i: results.append((i,threading.get_ident())))
        self.hs.shutdown()
        self.assertEqual([r[0] for r in results], list(range(6)))
        self.assertTrue(all(tid != threading.get_ident() for _, tid in results))
        self.save(6, 6, 60).result()
        self.assertEqual(len(self.rows()), 7)

    def test_deduplicate_per_session_and_report_errors(self):
        self.save(1, 1, 60).result()
        self.save(1, 1, 60).result()
        self.save(2, 1, 60, session="B").result()
        errors = []
        self.save(0, 5, float("nan"), on_error=errors.append).result()
        self.assertTrue(errors)
        self.assertEqual([r[4] for r in self.rows()], [1, 2])

    def test_local_bucket_start_crosses_midnight(self):
        self.save(10, 0, 30)
        self.save(0, 1, 0)
        self.save(0, 2, 60)
        self.save(9, 3, 29.999)
        days, earliest, skipped, warning = self.hs.summary_async(self.day, self.tomorrow, False).result()
        self.assertEqual((earliest, skipped, warning), (self.day, 0, False))
        points, _ = aggregate_periods(days, self.day, self.tomorrow, "day")
        self.assertEqual([p["minutes"] for p in points], [0.5, 1.0])
        self.assertEqual([p["average"] for p in points], [20, 0])
        self.assertEqual([p["missing"] for p in points], [1, 1])
        for grain in ("week", "month"):
            grouped, _ = aggregate_periods(days, self.day, self.tomorrow, grain)
            self.assertAlmostEqual(grouped[0]["average"], 10 / 1.5)
        rows = self.rows()
        self.assertEqual([r[3] for r in rows], ["23:58", "23:59", "00:00", "00:01"])
        self.assertEqual([r[1] for r in rows], [1, 2, 1, 2])
        self.assertEqual([r[4] for r in rows], [10, None, 0, None])
        self.assertEqual(rows[1][6], "insufficient_tracking")
        self.assertEqual(rows[0][-1], self.start.isoformat())
        self.assertEqual(len(list(self.hs.export_rows(self.day, self.day))), 2)

    def test_away_only_is_missing_not_zero(self):
        self.save(0, 2, 0).result()
        days, *_ = self.hs.read_summary(self.tomorrow, self.tomorrow)
        for grain in ("hour", "day"):
            points, _ = aggregate_periods(days, self.tomorrow, self.tomorrow, grain)
            self.assertEqual(points[0]["missing"], 1)
            self.assertIsNone(points[0]["total"])
            self.assertIsNone(points[0]["average"])

    def test_legacy_both_formats_integrity_unknown_seconds_and_formula_safe_csv(self):
        initial = json.dumps({"date": self.day.isoformat(), "history": [
            {"time":"07:15", "minute":0, "blinks":6}, {"blinks":-1},
            {"time":"=2+3","minute":" +cmd","blinks":5}]}).encode()
        self.source.write_bytes(initial)
        self.save(10, 0, 30).result()
        self.assertEqual(self.source.read_bytes(), initial)
        self.assertEqual(next(self.root.glob("*.bak")).read_bytes(), initial)
        for _ in range(2):
            days, _, skipped, warning = self.hs.read_summary(self.day, self.day)
            self.assertEqual((skipped, warning), (1, False))
            points, unplaced = aggregate_periods(days, self.day, self.day, "hour")
            self.assertEqual(unplaced, 1)
            self.assertEqual(points[7]["average"], 6)
            self.assertEqual(points[23]["average"], 20)
            rows = self.rows()
            self.assertEqual([r[1] for r in rows], [1, 3, 4])
            self.assertIsNone(rows[0][5])
            self.assertEqual(rows[1][2:4], ("' +cmd", "'=2+3"))

    def test_malformed_json_does_not_block_new_writes_and_can_be_repaired(self):
        raw = b'{"days":'
        self.source.write_bytes(raw)
        self.save(12, 0, 60).result()
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertTrue(self.hs.read_summary(self.day, self.day)[-1])
        self.assertEqual(len(self.rows()), 1)
        self.source.write_text(json.dumps({"days": {self.day.isoformat(): [{"blinks":13}]}}))
        days, _, _, warning = self.hs.read_summary(self.day, self.day)
        self.assertFalse(warning)
        self.assertEqual(sum(r["blinks"] for r in days[self.day]), 25)

    def test_unavailable_profile_reports_write_failure(self):
        block = self.root / "block"
        block.write_bytes(b"untouched")
        errors = []
        with patch.object(self.hs.config, "DATA_DIR", str(block)):
            self.save(12, 0, 60, on_error=errors.append).result()
        self.assertTrue(errors)
        self.assertEqual(block.read_bytes(), b"untouched")

    def test_csv_stream_uses_one_snapshot_without_blocking_writer_or_summary(self):
        self.save(10, 0, 30).result()
        self.save(0, 1, 0).result()
        self.save(15, 2, 60).result()  # Tomorrow is outside the selection.
        target = self.root / "minutes.csv"
        target.write_bytes(b"previous")
        paused, resume = threading.Event(), threading.Event()
        rows = self.hs.export_rows

        def hold_open(*args, **kwargs):
            for row in rows(*args, **kwargs):
                yield row
                paused.set()
                if not resume.wait(5):
                    raise TimeoutError("Export not released")

        with patch.object(self.hs, "export_rows", hold_open):
            job = self.hs.export_csv_async(self.day, self.day, target, threading.Event())
            try:
                self.assertTrue(paused.wait(3))
                self.assertEqual(target.read_bytes(), b"previous")
                self.save(20, 1, 60, session="B").result(timeout=2)
                days, *_ = self.hs.summary_async(self.day, self.day, False).result(timeout=2)
                self.assertEqual(days[self.day][0]["records"], 3)
                self.hs.shutdown()  # Stopping capture must not stop the CSV reader.
                self.assertFalse(job.done())
            finally:
                resume.set()
            self.assertEqual(job.result(timeout=3), 2)
        self.assertTrue(target.read_bytes().startswith(b"\xef\xbb\xbf"))
        with target.open(encoding="utf-8-sig", newline="") as stream:
            header, first, second = csv.reader(stream)
        self.assertEqual(tuple(header), self.hs.CSV_FIELDS)
        self.assertEqual(first, [self.day.isoformat(), "1", "0", "23:58", "10", "30.0", "", self.start.isoformat()])
        self.assertEqual(second[1:7], ["2", "1", "23:59", "", "0.0", "insufficient_tracking"])
        self.assertFalse(list(self.root.glob(".dryless-export-*")))

    def test_csv_error_keeps_previous_file_and_removes_partial_output(self):
        self.save(10, 0, 60).result()
        target = self.root / "existing.csv"
        target.write_bytes(b"previous")

        def broken_rows(*args, **kwargs):
            yield ("partial",)
            raise sqlite3.DatabaseError("Interrupted read")

        for error, failure in (
            (sqlite3.DatabaseError, patch.object(self.hs, "export_rows", broken_rows)),
            (PermissionError, patch.object(self.hs.os, "replace", side_effect=PermissionError)),
        ):
            with self.subTest(error=error), failure:
                job = self.hs.export_csv_async(self.day, self.day, target, threading.Event())
                with self.assertRaises(error):
                    job.result(timeout=3)
                self.assertEqual(target.read_bytes(), b"previous")
                self.assertFalse(list(self.root.glob(".dryless-export-*")))

    def test_csv_reader_cannot_recreate_missing_history_or_trigger_migration(self):
        self.source.write_text('{"days":{}}', encoding="utf-8")
        target = self.root / "minutes.csv"
        job = self.hs.export_csv_async(self.day, self.day, target, threading.Event())
        with self.assertRaises(sqlite3.OperationalError):
            job.result(timeout=3)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_normalize_exposure_null_zero_and_invalid(self):
        days, skipped = normalize_history({"days":{self.day.isoformat():[
            {"blinks":0, "valid_seconds":30}, {"blinks":None, "valid_seconds":10},
            {"blinks":7, "valid_seconds":29}, {"blinks":8, "valid_seconds":61},
            {"blinks":10, "valid_seconds":30}]}})
        points, _ = aggregate_periods(days, self.day, self.day, "day")
        self.assertEqual(skipped, 1)
        self.assertEqual(points[0]["total"], 10)
        self.assertEqual(points[0]["minutes"], 1)
        self.assertEqual(points[0]["missing"], 2)

    def test_exposure_boundary_legacy_import_and_new_writes(self):
        lower, upper = 30. - 1e-8, 30. + 1e-8
        below, above = math.nextafter(lower, -math.inf), math.nextafter(upper, math.inf)
        legacy = [(3, lower), (0, upper), (None, lower), (7, below), (1, above)]
        invalid = [(8, 61), (9, -1), (True, lower), (None, 30), (-1, lower)]
        rows = [{"blinks": b, "valid_seconds": s} for b, s in legacy + invalid]
        self.source.write_text(json.dumps({"days": {self.day.isoformat(): rows}}), encoding="utf-8")
        days, _, skipped, warning = self.hs.read_summary(self.day, self.day)
        self.assertEqual((skipped, warning), (len(invalid), False))
        expected = [(3, 30.), (0, 30.), (None, lower), (None, below), (1, above)]
        self.assertEqual([row[4:6] for row in self.rows()], expected)
        points, _ = aggregate_periods(days, self.day, self.day, "day")
        self.assertEqual((points[0]["missing"], points[0]["total"]), (2, 4))
        self.assertAlmostEqual(points[0]["minutes"], (60 + above) / 60, places=12)
        for index, (count, seconds) in enumerate(legacy):
            if count is not None:
                self.save(count, index + 2, seconds).result()
        self.assertEqual([row[4:6] for row in self.rows()[len(legacy):]], expected[:2] + expected[3:])


if __name__ == "__main__":
    unittest.main()
