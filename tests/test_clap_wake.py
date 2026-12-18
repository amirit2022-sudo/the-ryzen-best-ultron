import unittest
from unittest.mock import MagicMock

import numpy as np

from core.clap_wake import DoubleClapDetector


class DoubleClapDetectorTests(unittest.TestCase):
    @staticmethod
    def clap_frame():
        frame = np.zeros(320, dtype=np.int16)
        burst = np.random.default_rng(42).normal(0, 14000, 80)
        frame[:80] = np.clip(burst, -30000, 30000).astype(np.int16)
        return frame

    @staticmethod
    def voiced_burst():
        frame = np.zeros(320, dtype=np.int16)
        samples = np.arange(80)
        frame[:80] = (22000 * np.sin(2 * np.pi * 180 * samples / 16000)).astype(np.int16)
        return frame

    def test_two_claps_in_window_trigger_once(self):
        detections = []
        detector = DoubleClapDetector(lambda: detections.append(True))

        self.assertFalse(detector.feed(self.clap_frame(), now=1.0))
        self.assertTrue(detector.feed(self.clap_frame(), now=1.5))
        self.assertEqual(len(detections), 1)

    def test_single_clap_does_not_trigger(self):
        detections = []
        detector = DoubleClapDetector(lambda: detections.append(True))

        self.assertFalse(detector.feed(self.clap_frame(), now=1.0))
        self.assertEqual(detections, [])

    def test_steady_loud_sound_is_not_a_clap(self):
        detections = []
        detector = DoubleClapDetector(lambda: detections.append(True))
        steady_sound = np.full(320, 12000, dtype=np.int16)

        self.assertFalse(detector.feed(steady_sound, now=1.0))
        self.assertFalse(detector.feed(steady_sound, now=1.5))
        self.assertEqual(detections, [])

    def test_voiced_speech_bursts_are_not_counted_as_claps(self):
        detections = []
        detector = DoubleClapDetector(lambda: detections.append(True))
        speech = self.voiced_burst()

        self.assertFalse(detector.feed(speech, now=1.0))
        self.assertFalse(detector.feed(speech, now=1.4))
        self.assertEqual(detections, [])

    def test_claps_outside_window_do_not_trigger(self):
        detections = []
        detector = DoubleClapDetector(lambda: detections.append(True))
        frame = self.clap_frame()

        self.assertFalse(detector.feed(frame, now=1.0))
        self.assertFalse(detector.feed(frame, now=2.1))
        self.assertEqual(detections, [])

    def test_double_clap_triggers_open_window_workflow(self):
        mock_ui = MagicMock()
        detector = DoubleClapDetector(mock_ui.open_window)

        self.assertFalse(detector.feed(self.clap_frame(), now=1.0))
        self.assertTrue(detector.feed(self.clap_frame(), now=1.4))
        mock_ui.open_window.assert_called_once()


if __name__ == "__main__":
    unittest.main()
