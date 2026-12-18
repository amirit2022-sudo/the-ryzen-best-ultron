import unittest
from unittest.mock import patch

import numpy as np

from core.echo import EchoGuard


class EchoGuardTests(unittest.TestCase):
    def test_short_interrupt_is_not_used_to_calibrate_echo_during_warmup(self):
        guard = EchoGuard()
        played = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        spoken_over = np.array([1.0, 0.5, 0.0], dtype=np.float32)

        with patch("core.echo.band_energies", side_effect=[played, spoken_over]):
            guard.note_output(np.zeros(320, dtype=np.int16), 24000, 0.8, when=1.0)
            detected = guard.is_user_speech(
                np.ones(320, dtype=np.int16), 16000, 0.5,
                when=1.05, warmup_threshold=0.24,
            )

        self.assertTrue(detected)
        self.assertEqual(guard._residuals, [])

    def test_echo_tail_keeps_strict_warmup_without_interrupt_override(self):
        guard = EchoGuard()
        played = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        spoken_over = np.array([1.0, 0.5, 0.0], dtype=np.float32)

        with patch("core.echo.band_energies", side_effect=[played, spoken_over]):
            guard.note_output(np.zeros(320, dtype=np.int16), 24000, 0.8, when=1.0)
            detected = guard.is_user_speech(
                np.ones(320, dtype=np.int16), 16000, 0.5, when=1.05)

        self.assertFalse(detected)
        self.assertEqual(len(guard._residuals), 1)


if __name__ == "__main__":
    unittest.main()
