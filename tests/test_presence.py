"""The secondary detector must not run on every frame or infer closed eyes."""
import unittest
from unittest.mock import Mock

from person_presence import PresenceTracker


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock()
        self.model = self.factory.return_value
        self.model.vote.return_value = True
        self.tracker = PresenceTracker(self.factory)
        self.frame = object()

    def sample(self, t, face=False):
        return self.tracker.sample(t, self.frame, face)

    def test_face_and_transient_drop_do_not_load_another_model(self):
        for i in range(1000):
            self.assertEqual(self.sample(i / 15., True), 'face')
        self.assertEqual(self.sample(67), 'checking')
        self.assertEqual(self.sample(67.35), 'checking')
        self.assertEqual(self.sample(67.4, True), 'face')
        self.factory.assert_not_called()

    def test_requires_two_votes_and_throttles_when_stable(self):
        self.model.vote.side_effect = [True, True, False, False, None]
        states = [self.sample(t) for t in (0, .41, .61, .72, 1.4)]
        self.assertEqual(states, ['checking'] * 3 + ['person'] * 2)
        self.assertEqual(self.model.vote.call_count, 2)
        self.assertEqual(self.sample(1.5), 'person')
        self.assertEqual(self.sample(1.82), 'away')
        self.assertEqual(self.sample(2.65), 'checking')
        self.assertEqual(self.sample(2.7, True), 'face')
        self.sample(48, True)
        self.model.close.assert_called_once()

    def test_missing_frame_and_returned_face_break_confirmation(self):
        self.sample(0)
        self.sample(.5)
        self.assertEqual(self.tracker.sample(.6, None, False), 'checking')
        self.sample(.8)
        self.assertEqual(self.sample(1.3), 'checking')
        self.assertEqual(self.sample(1.4, True), 'face')
        self.sample(1.5)
        self.assertEqual(self.sample(2.), 'checking')
        self.assertEqual(self.sample(2.4), 'person')
        self.assertEqual(self.model.vote.call_count, 4)

    def test_failure_does_not_invent_absence_or_interrupt_face_tracking(self):
        self.model.vote.side_effect = [RuntimeError('failed'), False, False]
        for t in (0, .5, .9, 1., 20.):
            self.assertEqual(self.sample(t), 'checking')
        self.model.close.assert_called_once()
        self.model.vote.assert_called_once()
        self.assertEqual(self.sample(21., True), 'face')
        self.assertEqual(self.sample(22.), 'checking')
        self.assertEqual(self.sample(31.), 'checking')
        self.assertEqual(self.sample(31.5), 'away')
        self.assertEqual(self.factory.call_count, 2)
