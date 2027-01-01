"""Offline crop and DNN checks. No camera, UI or profile required."""
from importlib.util import find_spec
import math
import unittest
from unittest.mock import Mock


def eye(x, y, span=20., roll=0.):
    dx, dy = span * math.cos(roll) / 2, span * math.sin(roll) / 2
    return .25, span, [(x - dx, y - dy), None, None, (x + dx, y + dy)]


@unittest.skipUnless(find_spec('cv2') and find_spec('numpy'), 'OpenCV and NumPy optional on shared CI')
class ClassifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np
        from eye_classifier import EyeClassifier
        cls.np = np
        cls.classifier = EyeClassifier()

    def setUp(self):
        self.frame = self.np.zeros((160, 240, 3), dtype='uint8')
        self.frame[:, 120:] = 127

    def test_pinned_dnn_batch_order_normalization_and_repeatability(self):
        # Regression fingerprint for the pinned network, not a visibility test.
        a, b = eye(80, 80), eye(160, 80)
        original = self.frame.copy()
        p, q = self.classifier.predict(self.frame, a, b)
        self.assertGreater(p, .99)
        self.assertLess(q, .01)
        self.np.testing.assert_allclose(self.classifier.predict(self.frame, b, a), (q, p), atol=1e-5)
        self.np.testing.assert_array_equal(original, self.frame)

    def test_one_incomplete_crop_rejects_entire_pair_without_inference(self):
        valid = eye(50, 70)
        net = Mock()
        with unittest.mock.patch.object(self.classifier, '_net', net):
            for bad in (None, eye(45, 70), eye(13, 70), eye(218, 10), eye(232, 87),
                        eye(120, 151), eye(110, 90, 7), eye(math.nan, 80), eye(120, 80, math.inf)):
                self.assertIsNone(self.classifier.predict(self.frame, valid, bad))
                self.assertIsNone(self.classifier.predict(self.frame, bad, valid))
            net.setInput.assert_not_called()

    def test_crop_orientation_and_channel_order_for_both_roll_directions(self):
        net = Mock()
        net.forward.return_value = self.np.array([[[[.85]], [[.15]]], [[[.06]], [[.94]]]])
        yy, xx = self.np.indices(self.frame.shape[:2])
        with unittest.mock.patch.object(self.classifier, '_net', net):
            for angle in (-.45, 0., .45):
                sine, cosine = math.sin(angle), math.cos(angle)
                vertical = (yy - 80) * cosine - (xx - 120) * sine
                self.frame[:] = (127, 127, 127)
                self.frame[vertical < 0] = (255, 127, 0)
                a = eye(120 - 40*cosine, 80 - 40*sine, roll=angle)
                b = eye(120 + 40*cosine, 80 + 40*sine, roll=angle)
                self.assertEqual(self.classifier.predict(self.frame, a, b), (.15, .94))
                batch = net.setInput.call_args.args[0]
                self.assertEqual(batch.shape, (2, 3, 32, 32))
                self.assertTrue((batch[:, 0, :14] > .49).all())
                self.assertTrue((batch[:, 2, :14] < -.49).all())
                self.assertTrue((batch[:, :, 18:] == 0).all())

    def test_invalid_output_never_fakes_a_decision(self):
        net = Mock()
        with unittest.mock.patch.object(self.classifier, '_net', net):
            for invalid in (math.nan, math.inf, -.01, 1.1):
                net.forward.return_value = self.np.array([[.6, .4], [.4, invalid]])
                self.assertIsNone(self.classifier.predict(self.frame, eye(80, 80), eye(160, 80)))
