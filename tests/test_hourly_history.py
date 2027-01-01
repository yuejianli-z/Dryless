"""Exercise local time, SQLite, CSV and hourly charts without changing the OS clock."""
from datetime import date, datetime, timedelta
import os
import tempfile
import unittest
from unittest.mock import patch

from PyQt6.QtCore import QTimeZone

from stats_data import aggregate_periods, local_bucket_start


class HourlyHistoryTests(unittest.TestCase):
    def setUp(self):
        zone = QTimeZone(b"America/Los_Angeles")
        self.assertTrue(zone.isValid())
        self.enterContext(patch.object(QTimeZone, "systemTimeZone", return_value=zone))

    def test_local_midnights_and_distinct_last_hour(self):
        for day, hours in ((date(2026, 3, 8), 23), (date(2026, 7, 1), 24), (date(2026, 11, 1), 25)):
            with self.subTest(day=day):
                tomorrow = day + timedelta(days=1)
                days = {day: [{"blinks": 8, "time": "23:59"}],
                        tomorrow: [{"blinks": 100, "time": "00:00"}]}
                points, skipped = aggregate_periods(days, day, day, "hour")
                self.assertEqual((len(points), skipped), (hours, 0))
                self.assertEqual(points[-1]["end"].date(), tomorrow)
                self.assertEqual(points[-1]["total"], 8)
                self.assertEqual(sum(p["total"] or 0 for p in points), 8)
                self.assertTrue(all(p["end"] - p["start"] == timedelta(hours=1) for p in points))
                clocks = [p["start"].hour for p in points]
                self.assertEqual(clocks.count(1), 2 if hours == 25 else 1)
                self.assertEqual(clocks.count(2), 0 if hours == 23 else 1)

    def test_repeated_hour_survives_writer_summary_and_csv(self):
        profile = self.enterContext(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, DRYLESS_DATA_DIR=profile):
            import history_store as store
            from widgets.time_bubble_chart import TimeBubbleChart
        self.enterContext(patch.object(store.config, "DATA_DIR", profile))
        self.addCleanup(store.shutdown)
        day = date(2026, 11, 1)
        for i, utc in enumerate(("08:30", "09:30")):
            stamp = local_bucket_start(datetime.fromisoformat(f"{day}T{utc}+00:00").timestamp())
            store.append_minute_async(10 + i, i, stamp, 30, session_id="fold").result()
        days, *_ = store.read_summary(day, day)
        points, skipped = aggregate_periods(days, day, day, "hour")
        self.assertEqual(skipped, 0)
        self.assertEqual([p["average"] for p in points[1:3]], [20, 22])
        self.assertEqual(aggregate_periods(days, day, day, "day")[0][0]["total"], 21)
        rows = list(store.export_rows(day, day))
        self.assertEqual([r[-1] for r in rows], [f"{day}T01:30:00-07:00", f"{day}T01:30:00-08:00"])
        chart = type("Chart", (), {"_grain": "hour"})
        for i, offset in enumerate(("-07:00", "-08:00")):
            self.assertIn(f"UTC{offset}", TimeBubbleChart._period_label(chart, points[i + 1]))

    def test_unknown_legacy_offset_counts_once_and_travelling_records_keep_wall_time(self):
        day = date(2026, 11, 1)
        legacy = {"time": "01:15", "blinks": 3}
        points, _ = aggregate_periods({day: [legacy]}, day, day, "hour")
        self.assertEqual([p["total"] for p in points[1:3]], [3, None])
        day = date(2026, 3, 8)
        away = {"time": "02:15", "blinks": 7, "utc_offset": "+08:00"}
        points, skipped = aggregate_periods({day: [away]}, day, day, "hour")
        self.assertEqual((len(points), skipped, points[2]["total"]), (24, 0, 7))
