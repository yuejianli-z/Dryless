"""Frame-level fallback and privacy behavior with simulated Windows drivers."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import camera_access as ca


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(ca.sys, 'platform', 'win32'))
        self.denied = self.enterContext(patch.object(ca, 'access_denied', return_value=False))
        self.stop = threading.Event()
        self.frame = SimpleNamespace(size=12, ndim=3, shape=(2, 2, 3))
        self.first, self.second = Mock(), Mock()
        for c in (self.first, self.second):
            c.isOpened.return_value = True
            c.read.return_value = (True, self.frame)
        self.cv = SimpleNamespace(CAP_MSMF=1400, CAP_DSHOW=700, CAP_PROP_FRAME_WIDTH=3,
                                  CAP_PROP_FRAME_HEIGHT=4, error=RuntimeError,
                                  VideoCapture=Mock(side_effect=[self.first, self.second]))

    def start(self, interfaces=True):
        return ca.open_capture(self.cv, 7, 640, 480, self.stop, interfaces)

    def test_wrong_frame_shape_then_valid_same_index(self):
        self.first.read.return_value = (True, SimpleNamespace(size=4, ndim=2))
        with patch.object(ca.time, 'monotonic', side_effect=[0., 3., 4.]):
            self.assertEqual(self.start(), (self.second, self.frame))
        self.assertEqual([c.args for c in self.cv.VideoCapture.call_args_list], [(7, 1400), (7, 700)])
        self.first.release.assert_called_once()
        self.second.release.assert_not_called()

    def test_virtual_source_is_tried_when_enumeration_empty(self):
        self.assertEqual(self.start(False), (self.first, self.frame))
        self.cv.VideoCapture.assert_called_once()

    def test_driver_denied_never_retries(self):
        self.first.read.side_effect = PermissionError()
        with self.assertRaisesRegex(ca.CameraUnavailable, 'camera:denied'):
            self.start()
        self.first.release.assert_called_once()
        self.cv.VideoCapture.assert_called_once()

    def test_closed_during_first_read(self):
        def cancel():
            self.stop.set()
            return True, self.frame
        self.first.read.side_effect = cancel
        self.assertEqual(self.start(), (None, None))
        self.first.release.assert_called_once()
        self.cv.VideoCapture.assert_called_once()

    def test_both_reads_fail(self):
        for c in (self.first, self.second):
            c.read.side_effect = RuntimeError()
        with self.assertRaisesRegex(ca.CameraUnavailable, 'camera:no-frame'):
            self.start()
        for c in (self.first, self.second):
            c.release.assert_called_once()

    def test_unknown_interfaces_not_reported_missing(self):
        for c in (self.first, self.second):
            c.isOpened.return_value = False
        with self.assertRaisesRegex(ca.CameraUnavailable, 'camera:open'):
            self.start(None)

    def test_consent_changed_while_opening(self):
        for c in (self.first, self.second):
            c.isOpened.return_value = False
        self.denied.return_value = True
        with self.assertRaisesRegex(ca.CameraUnavailable, 'camera:denied'):
            self.start(False)
