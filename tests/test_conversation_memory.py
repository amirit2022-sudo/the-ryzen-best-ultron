import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from actions import computer_control, search_conversation_history
from core.action_loader import _validate
from core.audio_emotion import VoiceToneAnalyzer
from core.emotion_engine import EmotionEngine
from memory import conversation_store


class ConversationMemoryTests(unittest.TestCase):
    def test_archive_search_returns_relevant_messages_and_can_be_cleared(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "conversations.jsonl"
            with patch.object(conversation_store, "ARCHIVE_PATH", path):
                session = conversation_store.new_session_id()
                conversation_store.append_message(
                    session, "user", "I am building a plant watering reminder."
                )
                conversation_store.append_message(
                    session, "assistant", "We can make it a local reminder."
                )
                conversation_store.append_message(
                    session, "user", "What time is sunset?"
                )

                matches = conversation_store.search_messages("plant watering", 6)
                action_result = search_conversation_history.search_conversation_history(
                    {"query": "plant watering"}
                )
                self.assertEqual(len(matches), 2)
                self.assertIn("plant watering reminder", action_result)
                self.assertIn("local reminder", action_result)

                conversation_store.clear_archive()
                self.assertEqual(conversation_store.recent_messages(), [])

    def test_search_tool_is_discovered(self):
        record = _validate(
            search_conversation_history, "search_conversation_history.py"
        )
        self.assertTrue(record.valid, record.error)

    def test_computer_control_is_blocked_until_mode_is_enabled(self):
        with patch(
            "memory.config_manager.get_computer_control_enabled",
            return_value=False,
        ):
            result = computer_control.computer_control(
                {"action": "press", "key": "enter"}
            )

        self.assertIn("mode is off", result.lower())

    def test_vocal_arousal_calibrates_and_tracks_relative_change(self):
        analyzer = VoiceToneAnalyzer()
        sample_rate = 16000

        def observe_tone(frequency, amplitude):
            for block in range(12):
                start = block * 1024
                positions = np.arange(start, start + 1024, dtype=np.float32)
                pcm = amplitude * np.sin(
                    2 * np.pi * frequency * positions / sample_rate
                )
                analyzer.observe(pcm.astype(np.int16))

        observe_tone(150, 1000)
        baseline = analyzer.consume()
        observe_tone(230, 4000)
        stronger = analyzer.consume()

        self.assertIsNotNone(baseline)
        self.assertIsNotNone(stronger)
        self.assertGreater(stronger["arousal"], baseline["arousal"])
        self.assertGreater(stronger["confidence"], 0.5)

    def test_voice_tone_modulates_detected_emotion_intensity(self):
        plain = EmotionEngine().analyze_user("I finally passed my exam")
        emphasized = EmotionEngine().analyze_user(
            "I finally passed my exam",
            {"arousal": 90, "confidence": 0.8},
        )

        self.assertEqual(plain.current_emotion, "proud")
        self.assertEqual(emphasized.current_emotion, "proud")
        self.assertGreater(
            emphasized.emotion_intensity, plain.emotion_intensity
        )


if __name__ == "__main__":
    unittest.main()
