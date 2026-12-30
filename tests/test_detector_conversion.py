"""Exercise the sparse landmark result path without a camera or native input."""
import ctypes
from importlib.util import find_spec
import os
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(all(find_spec(name) for name in ('cv2', 'numpy', 'mediapipe')),
                     'Camera dependencies optional on shared CI')
class ConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DRYLESS_DATA_DIR=tmp):
            import blink_detector as bd
            cls.bd = bd

    def setUp(self):
        with patch.object(self.bd.mp_vision.FaceLandmarker, "create_from_options"):
            self.det = self.bd.BlinkDetector()
        self.addCleanup(self.det.release)
        self.stock = self.det.landmarker.detect_for_video
        self.stock.return_value = SimpleNamespace(face_landmarks=[['stock']])
        self.image = SimpleNamespace(_image_ptr=None)

    def set_adapter(self):
        self.close = Mock()
        self.detect = Mock()
        self.full = Mock(return_value=SimpleNamespace(face_landmarks=[['full']]))
        self.det._adapter = (ctypes.c_int, None, self.full, self.detect, self.close, None)

    def test_unknown_wheel_or_task_does_not_use_private_bindings(self):
        self.assertIsNone(self.det._adapter)
        with patch.object(self.bd.mp, "__version__", "0.10.99", create=True):
            self.assertIsNone(self.bd._sparse_adapter(self.det.landmarker))
        self.assertEqual(self.det._detect(self.image), ['stock'])

    def test_only_converts_tracked_indexes_and_preserves_empty_vs_no_face(self):
        convert = Mock(side_effect=lambda item: item)
        source = SimpleNamespace(face_landmarks_count=0)
        self.assertIsNone(self.bd._eye_points(source, convert))
        face = SimpleNamespace(landmarks_count=0)
        source.face_landmarks_count = 1
        source.face_landmarks = [face]
        self.assertEqual(self.bd._eye_points(source, convert), [])
        convert.assert_not_called()
        face.landmarks = list(range(478))
        face.landmarks_count = len(face.landmarks)
        points = self.bd._eye_points(source, convert)
        self.assertEqual(convert.call_count, 12)
        for index in self.bd.LEFT_EYE_IDX + self.bd.RIGHT_EYE_IDX:
            self.assertEqual(points[index], index)

    def test_result_closed_on_success_without_extra_inference(self):
        self.set_adapter()
        with patch.object(self.bd, "_eye_points", return_value=['sparse']):
            self.assertEqual(self.det._detect(self.image), ['sparse'])
        self.close.assert_called_once()
        self.detect.assert_called_once()
        self.stock.assert_not_called()
        self.full.assert_not_called()

    def test_converter_failure_keeps_frame_and_disables_adapter(self):
        self.set_adapter()
        with patch.object(self.bd, "_eye_points", side_effect=AttributeError()):
            self.assertEqual(self.det._detect(self.image), ['full'])
        self.close.assert_called_once()
        self.full.assert_called_once()
        self.stock.assert_not_called()
        self.assertIsNone(self.det._adapter)
        self.assertEqual(self.det._detect(self.image), ['stock'])
        self.detect.assert_called_once()

    def test_result_closed_even_if_both_converters_fail(self):
        self.set_adapter()
        self.full.side_effect = ValueError("fixture")
        with patch.object(self.bd, "_eye_points", side_effect=AttributeError()):
            with self.assertRaises(ValueError):
                self.det._detect(self.image)
        self.close.assert_called_once()
        self.assertIsNone(self.det._adapter)

    def test_incompatible_call_falls_back_once_with_newer_timestamp(self):
        self.set_adapter()
        self.det._last_ms = 30
        self.detect.side_effect = ctypes.ArgumentError()
        self.assertEqual(self.det._detect(self.image), ['stock'])
        self.assertIsNone(self.det._adapter)
        self.close.assert_not_called()
        self.stock.assert_called_once_with(self.image, 31)

    def test_buffer_reused_resized_and_freed_without_aliasing_input(self):
        self.stock.return_value = SimpleNamespace(face_landmarks=[])
        frame = self.bd.np.full((16, 32, 3), (33, 28, 12), dtype='uint8')
        self.det.process_frame(frame)
        rgb = self.det._rgb
        self.det.process_frame(frame)
        self.assertIs(self.det._rgb, rgb)
        self.assertEqual(tuple(rgb[0,0]), (12, 28, 33))
        self.assertEqual(tuple(frame[0,0]), (33, 28, 12))
        self.det.process_frame(frame[:8])
        self.assertEqual(self.det._rgb.shape, (8, 32, 3))
        self.det.release()
        self.assertIsNone(self.det._rgb)
        self.assertIsNone(self.det._adapter)
