"""Synthetic camera timeouts. No camera, UI window, audio or shared profile."""
import os
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from camera_access import open_capture


class DisconnectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as path, patch.dict(
                os.environ, DRYLESS_DATA_DIR=path, QT_QPA_PLATFORM="offscreen"):
            import ui
            cls.ui = ui
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        profile = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, DRYLESS_DATA_DIR=profile))
        self.enterContext(patch.object(self.ui.config, "DATA_DIR", profile))
        self.now = 100.
        self.enterContext(patch.object(self.ui, "time", SimpleNamespace(
            time=time.time, monotonic=lambda: self.now)))
        self.cap = Mock()
        self.frame = SimpleNamespace(size=12, shape=(2, 2, 3), ndim=3)
        self.denied = self.enterContext(patch("camera_access.access_denied", return_value=False))
        self.enterContext(patch("camera_access.camera_interfaces", return_value=True))
        self.enterContext(patch("camera_access.open_capture", return_value=(self.cap, self.frame)))
        fake = Mock(blink_count=0, needs_fast_sample=True, _ratio=.9)

        def process(frame, **kwargs):
            fake.eye_state = self.ui.EyeState.OPEN
            return frame, False, .1, None

        fake.process_frame.side_effect = process
        fake.tracking_lost.side_effect = lambda now: setattr(fake, "eye_state", self.ui.EyeState.ABSENT)
        # The shared Qt tests run without OpenCV. Keep capture forbidden even
        # when the full Windows build has the real module installed.
        cv = SimpleNamespace(error=RuntimeError,
                             VideoCapture=Mock(side_effect=AssertionError("Real camera")))
        policy = Mock(sample_hz=None)
        policy.should_detect.return_value = True
        self.enterContext(patch.dict(
            sys.modules, cv2=cv,
            capture_policy=SimpleNamespace(CapturePolicy=lambda: policy, limit_opencv_threads=lambda: None),
            blink_detector=SimpleNamespace(BlinkDetector=lambda: fake)))
        self.alert = self.enterContext(patch.object(self.ui, "AlertManager")).return_value
        self.worker = self.ui.DetectorWorker()
        self.errors, self.samples = [], []
        self.worker.errorReported.connect(self.errors.append)
        self.worker.stats.connect(self.samples.append)

    def advance(self, seconds):
        self.now += seconds
        return False

    def test_fast_failure_retries_past_90_and_slow_driver_does_not_wait_90_reads(self):
        for delay in (0., .37):
            with self.subTest(delay=delay):
                self.now = 100.
                self.errors.clear()
                self.cap.reset_mock()
                def read():
                    self.advance(delay)
                    return False, None
                self.cap.read.side_effect = read
                with patch.object(self.worker._stop_requested, "wait", side_effect=self.advance) as wait:
                    self.worker.run()
                self.assertEqual(self.errors, ["camera:disconnected"])
                self.assertGreaterEqual(self.now, 103.)
                self.assertLess(self.now, 103. + delay + .04)
                self.assertEqual(self.cap.read.call_count > 90, delay == 0.)
                self.assertTrue(wait.called)
                self.assertTrue(all(0 < call.args[0] <= .03 for call in wait.call_args_list))
                self.cap.release.assert_called_once()

    def test_recovery_restarts_deadline_and_failed_measurement_stops_clock(self):
        def read():
            self.now, ok = next(sequence)
            return ok, self.frame if ok else None
        sequence = iter([(100.1, True), (100.15, False), (102.99, True),
                         (103.1, False), (105.99, False)])
        self.cap.read.side_effect = read
        with patch.object(self.worker._stop_requested, "wait", side_effect=self.advance):
            self.worker.run()
        self.assertEqual(self.errors, ["camera:disconnected"])
        self.assertEqual(self.now, 105.99)
        lost = next(sample for sample in self.samples if not sample["face"])
        self.assertEqual(lost["sample_time"], 100.15)
        self.assertFalse(lost["clock_running"])
        self.assertFalse(lost["measurement_valid"])
        self.assertAlmostEqual(self.samples[-1]["rolling_valid_seconds"], .1)
        self.assertTrue(any(s["clock_running"] and s["sample_time"] == 102.99 for s in self.samples))

    def test_late_frame_after_block_is_discarded_even_if_timer_was_delayed(self):
        def read():
            self.assertEqual(self.cap.read.call_count, 1)
            self.advance(3.)
            self.denied.return_value = True
            return True, self.frame
        self.cap.read.side_effect = read
        self.worker.run()
        self.assertEqual(self.errors, ["camera:denied"])
        self.assertFalse(self.samples[-1]["clock_running"])
        self.cap.release.assert_called_once()

    def test_short_final_read_cannot_revive_three_seconds_of_failures(self):
        def read():
            if self.now < 102.95:
                return False, None
            self.assertLess(self.now, 103.)
            self.now = 103.05
            return True, self.frame

        self.cap.read.side_effect = read
        with patch.object(self.worker._stop_requested, "wait", side_effect=self.advance):
            self.worker.run()
        self.assertGreater(self.cap.read.call_count, 90)
        self.assertEqual(self.errors, ["camera:disconnected"])
        self.assertEqual(sum(s["measurement_valid"] for s in self.samples), 1)

    def test_slow_inference_is_not_a_camera_timeout(self):
        detector = sys.modules["blink_detector"].BlinkDetector()
        process = detector.process_frame.side_effect

        def slow(frame, **kwargs):
            self.advance(4.)
            self.worker._check_read()
            if detector.process_frame.call_count == 2:
                self.worker.request_stop()
            return process(frame, **kwargs)

        self.cap.read.return_value = True, self.frame
        detector.process_frame.side_effect = slow
        self.worker.run()
        self.assertFalse(self.errors)
        self.assertEqual(detector.process_frame.call_count, 2)
        self.cap.release.assert_called_once()

    def test_startup_late_frame_cannot_reset_deadline_and_fallback_still_works(self):
        fallback = Mock()
        fallback.read.return_value = True, self.frame
        cv = SimpleNamespace(CAP_MSMF=1, CAP_DSHOW=2, CAP_PROP_FRAME_WIDTH=3,
                             CAP_PROP_FRAME_HEIGHT=4, error=RuntimeError,
                             VideoCapture=Mock(side_effect=[self.cap, fallback]))

        def read():
            if self.now < 102.95:
                return False, None
            self.now = 103.05
            return True, self.frame

        self.cap.read.side_effect = read
        stop = self.worker._stop_requested
        with patch("camera_access.time", self.ui.time), patch("camera_access.sys.platform", "win32"), \
                patch.object(stop, "wait", side_effect=self.advance):
            result = open_capture(cv, 0, 640, 480, stop, True, read_frame=self.worker._read_frame)
        self.assertEqual(result, (fallback, self.frame))
        self.cap.release.assert_called_once()
        fallback.read.assert_called_once()

    def test_timeout_does_not_release_or_reuse_a_blocked_driver(self):
        gate, entered = threading.Event(), threading.Event()
        owners = []
        def blocked():
            owners.append(threading.get_ident())
            entered.set()
            gate.wait(5)
            return True, self.frame
        self.cap.read.side_effect = blocked
        self.cap.release.side_effect = lambda: owners.append(threading.get_ident())
        self.worker.start()
        try:
            self.assertTrue(entered.wait(3))
            self.app.processEvents()
            self.assertTrue(self.worker._read_watchdog.isActive())
            self.advance(.26)
            self.worker._check_read()
            self.alert.stop.assert_called_once()
            self.now = 102.99
            self.worker._check_read()
            self.assertFalse(self.errors)
            self.now = 103.
            self.worker._check_read()
            self.worker._check_read()
            self.assertEqual(self.errors, ["camera:disconnected"])
            self.cap.release.assert_not_called()
            self.assertTrue(self.worker.isRunning())
        finally:
            gate.set()
            self.assertTrue(self.worker.wait(3000))
            self.app.processEvents()
        self.assertFalse(self.worker._read_watchdog.isActive())
        self.assertEqual(len(self.samples), 1)
        self.assertEqual(len(owners), 2)
        self.assertEqual(owners[0], owners[1])
        self.assertNotEqual(owners[0], threading.get_ident())

    def test_stop_supersedes_an_in_flight_read_and_cancels_its_timeout(self):
        def read():
            self.worker.request_stop()
            self.advance(4.)
            self.worker._check_read()
            return False, None
        self.cap.read.side_effect = read
        self.worker.run()
        self.worker._check_read()
        self.assertFalse(self.errors)
        self.cap.release.assert_called_once()

    def test_first_read_stall_uses_actual_qt_timer_and_no_second_camera(self):
        gate, entered = threading.Event(), threading.Event()

        def blocked():
            entered.set()
            gate.wait(5)
            return True, self.frame

        def probe(*args, read_frame):
            try:
                deadline = self.now + 3.
                self.advance(2.95)
                read_frame(self.cap, deadline, opening=True)
                return None, None
            finally:
                self.cap.release()

        self.cap.read.side_effect = blocked
        with patch("camera_access.open_capture", side_effect=probe) as connect:
            self.worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.worker.setPresentation(False, False)
                self.now = 103.
                deadline = time.monotonic() + 1
                while not self.errors and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertEqual(self.errors, ["camera:no-frame"])
                self.cap.release.assert_not_called()
                self.assertTrue(self.worker._stop_requested.is_set())
            finally:
                gate.set()
                self.assertTrue(self.worker.wait(3000))
                self.app.processEvents()
            connect.assert_called_once()
        self.cap.release.assert_called_once()
        self.assertFalse(self.worker._read_watchdog.isActive())
        self.assertFalse(self.samples)
