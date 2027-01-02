"""Offscreen CSV interaction checks with synthetic minutes and no capture worker."""
from concurrent.futures import CancelledError
import csv
from datetime import datetime, timedelta
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from PyQt6.QtCore import QCoreApplication, QEvent, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QStackedWidget, QVBoxLayout, QWidget


class ExportScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as profile, patch.dict(
                os.environ, DRYLESS_DATA_DIR=profile, QT_QPA_PLATFORM="offscreen"):
            import ui
            cls.ui = ui
            cls.app = QApplication.instance() or QApplication([])
            ui.load_bundled_fonts()
            cls.app.setFont(ui.fnt(13))

    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.root = Path(profile.name)
        settings = patch.multiple(self.ui.config, DATA_DIR=profile.name, LANGUAGE="en",
                                  _CONFIG_FILE=str(self.root / "config.json"))
        settings.start()
        self.addCleanup(settings.stop)
        self.hs = self.ui.history_store
        self.addCleanup(self.hs.shutdown)
        stamp = datetime.now().replace(hour=12)
        for index, day in enumerate((stamp - timedelta(days=40), stamp)):
            self.hs.append_minute_async(10, index, day, 60).result(timeout=3)
        self.window = QStackedWidget()
        self.addCleanup(self.dispose)
        self.window.resize(854, 650)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.page = self.ui.StatsScreen()
        layout.addWidget(self.page.page_header)
        layout.addWidget(self.page)
        self.window.addWidget(panel)
        self.window.addWidget(QWidget())
        self.window.show()
        self.page.update_stats()
        self.until(lambda: self.page._pending is None)
        self.target = self.root / "minutes.csv"

    def dispose(self):
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
            self.page = None
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

    def until(self, condition):
        for _ in range(300):
            QTest.qWait(10)
            if condition():
                return
        self.fail("Timed out waiting for the background operation")

    def test_export_keeps_dialog_snapshot_while_refreshing_switching_and_translating(self):
        page = self.page
        start, end = page._start, page._end
        paused, resume, ticked = threading.Event(), threading.Event(), threading.Event()
        rows = self.hs.export_rows

        def hold(*args, **kwargs):
            paused.set()
            if not resume.wait(5):
                raise TimeoutError("CSV reader not released")
            yield from rows(*args, **kwargs)

        def choose(*args):
            page._range_changed("all")  # A nested event while the dialog is open.
            page._export_csv()
            return str(self.target.with_suffix("")), ""

        button = page._export_button
        with patch.object(QFileDialog, "getSaveFileName", side_effect=choose) as dialog, \
                patch.object(self.hs, "export_rows", hold):
            try:
                button.click()
                self.assertTrue(paused.wait(2))
                QTimer.singleShot(0, ticked.set)
                self.until(lambda: ticked.is_set() and page._pending is None)
                self.assertLess(page._start, start)
                before = button.geometry(), page._chart.geometry()
                self.ui.config.LANGUAGE = "zh"
                page.retranslate()
                self.assertEqual(button.text(), "导出中…")
                self.assertFalse(button.isEnabled())
                button.click()
                page._export_csv()
                dialog.assert_called_once()
                self.window.setCurrentIndex(1)
            finally:
                resume.set()
            self.until(lambda: not page._export_busy)
        self.window.setCurrentIndex(0)
        page.update_stats()
        self.until(lambda: page._pending is None)
        self.assertEqual(before, (button.geometry(), page._chart.geometry()))
        self.assertTrue(button.isEnabled())
        self.assertIn("已导出 1 条", page._status.text())
        self.assertIn(str(start), page._status.text())
        self.assertIn(str(end), page._status.text())
        self.assertNotIn(str(self.root), page._status.accessibleDescription())
        self.assertFalse(page._status.geometry().intersects(page._range_label.geometry()))
        self.ui.config.LANGUAGE = "en"
        page.retranslate()
        self.assertIn("Exported 1", page._status.text())
        with self.target.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual([row["date"] for row in csv.DictReader(stream)], [end.isoformat()])

    def test_all_time_cannot_export_previous_range_while_query_is_pending(self):
        page = self.page
        release = threading.Event()
        read = self.hs.read_summary

        def delayed_read(*args):
            if not release.wait(5):
                raise TimeoutError("Summary query was not released")
            return read(*args)

        with patch.object(self.hs, "read_summary", delayed_read), \
                patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.target), "")) as dialog:
            try:
                page._range_changed("all")
                self.assertFalse(page._export_button.isEnabled())
                page._export_csv()
                dialog.assert_not_called()
            finally:
                release.set()
            self.until(lambda: page._pending is None)
            page._export_button.click()
            self.until(lambda: not page._export_busy)
            dialog.assert_called_once()
        with self.target.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual([row["date"] for row in csv.DictReader(stream)],
                             [page._start.isoformat(), page._end.isoformat()])

    def test_clear_discards_stale_summary_and_open_dialog(self):
        page = self.page
        stale, resume = threading.Event(), threading.Event()
        read = self.hs.read_summary

        def delayed(*args):
            snapshot = read(*args)
            stale.set()
            if not resume.wait(4):
                raise TimeoutError("Snapshot was not released")
            return snapshot

        def choose(*args):
            page.update_stats()
            self.assertTrue(stale.wait(2))
            self.hs.clear_history_async()
            page.history_changed()
            self.assertFalse(page._days)
            self.assertFalse(page._export_button.isEnabled())
            resume.set()
            return str(self.target), ""

        with patch.object(QFileDialog, "getSaveFileName", side_effect=choose), \
                patch.object(self.hs, "read_summary", delayed), patch.object(self.hs, "export_csv_async") as start:
            try:
                page._export_csv()
                self.until(lambda: page._pending is None)
                start.assert_not_called()
            finally:
                resume.set()
        self.assertFalse(page._days)
        self.assertFalse(page._export_busy)
        self.assertFalse(page._export_button.isEnabled())
        self.assertTrue(all(row["total"] is None for row in page._chart._points))

    def test_saving_off_explains_existing_records_and_no_new_records(self):
        with patch.object(self.ui.config, "SAVE_HISTORY", False):
            self.hs.apply_policy_async().result(timeout=3)
            self.page.history_changed()
            self.until(lambda: self.page._pending is None)
            self.assertTrue(self.page._export_button.isEnabled())
            self.assertIn("Saving is off", self.page._status.text())
            self.ui.config.LANGUAGE = "zh"
            self.page.retranslate()
            self.assertIn("已关闭历史保存", self.page._status.text())
        self.hs.apply_policy_async().result(timeout=3)

    def test_live_window_leaves_history_range_bubbles_and_export_unchanged(self):
        page = self.page
        page._range_changed("all")
        self.until(lambda: page._pending is None)
        page._grain_changed(page._grain_combo.findData("day"))
        snapshot, summary = page._snapshot(), page._chart.grab().toImage()

        def export():
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.target), "")):
                page._export_button.click()
                self.until(lambda: not page._export_busy)
            contents = self.target.read_bytes()
            self.target.unlink()
            return contents

        original = export()
        self.assertEqual(len(original.decode("utf-8-sig").splitlines()), 3)
        session = page.rhythm.session
        with patch.object(self.hs, "summary_async", side_effect=AssertionError("unexpected query")):
            session.update(dict(minute_history=(0,) * 30 + (10,) * 15 + (5,) * 15,
                                minute_valid_seconds=(60,) * 60))
            for window, mean in [(15, "5.0"), (30, "7.5"), (60, "3.8"), (None, "3.8")]:
                page.rhythm.buttons[window].click()
                self.app.processEvents()
                self.assertEqual(page.rhythm.mean.text(), mean)
                self.assertEqual(page._snapshot(), snapshot)
                self.assertEqual(page._chart.grab().toImage(), summary)
        self.assertEqual(export(), original)

    def test_cancel_failure_and_retry(self):
        page = self.page
        self.target.write_bytes(b"original")
        with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")), \
                patch.object(self.hs, "export_csv_async") as start:
            page._export_button.click()
            start.assert_not_called()
        self.assertTrue(page._export_button.isEnabled())
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.target), "")):
            with patch.object(self.hs.os, "replace", side_effect=PermissionError(str(self.target))):
                page._export_button.click()
                self.until(lambda: not page._export_busy)
            self.assertIn("Export failed", page._status.text())
            self.assertNotIn(str(self.root), page._status.accessibleDescription())
            self.assertEqual(self.target.read_bytes(), b"original")
            page._export_button.click()
            self.until(lambda: not page._export_busy)
            self.assertIn("Exported 1", page._status.text())

    def test_dispose_cancels_incomplete_export_and_releases_file(self):
        self.target.write_bytes(b"original")
        paused, resume = threading.Event(), threading.Event()
        jobs = []
        submit = self.hs.export_csv_async

        def capture(*args):
            jobs.append(submit(*args))
            return jobs[-1]

        def hold(*args, **kwargs):
            yield ("partial",)
            paused.set()
            if not resume.wait(5):
                raise TimeoutError("CSV reader not released")

        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.target), "")), \
                patch.object(self.hs, "export_csv_async", capture), patch.object(self.hs, "export_rows", hold):
            try:
                self.page._export_button.click()
                self.assertTrue(paused.wait(2))
                self.dispose()
            finally:
                resume.set()
            with self.assertRaises(CancelledError):
                jobs[0].result(timeout=3)
        self.assertEqual(self.target.read_bytes(), b"original")
        self.assertFalse(list(self.root.glob(".dryless-export-*")))
