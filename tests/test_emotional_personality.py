import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.avatar_expression import expression_for
from core.emotion_engine import EmotionEngine, validate_response_payload
from core.emotional_voice import delivery_for
from core.personality_engine import (
    PERSONALITY_DEFAULTS,
    build_personality_instruction,
    normalize_personality,
)
from memory import config_manager
from providers.engine_pipeline import _accepts_parameter
from providers.tts_elevenlabs import ElevenLabsTTS


class EmotionPersonalityTests(unittest.TestCase):
    def test_emotion_engine_classifies_distress_achievement_humor_and_neutral(self):
        cases = (
            ("I feel overwhelmed today", "empathetic"),
            ("I finally passed my exam", "proud"),
            ("haha, that was a joke", "playful"),
            ("The package arrived this morning.", "neutral"),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    EmotionEngine().analyze_user(text).current_emotion,
                    expected,
                )

    def test_invalid_response_metadata_falls_back_to_safe_text(self):
        payload = validate_response_payload(
            '{"response": "", "emotion": "unknown", "intensity": 900}',
            fallback_response="Safe spoken response.",
        )

        self.assertEqual(payload["response"], "Safe spoken response.")
        self.assertEqual(payload["emotion"], "neutral")
        self.assertEqual(payload["intensity"], 100)

    def test_personality_settings_persist_without_replacing_other_config(self):
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "api_keys.json"
            with (
                patch.object(config_manager, "CONFIG_DIR", Path(directory)),
                patch.object(config_manager, "CONFIG_FILE", config_file),
            ):
                config_manager.save_api_keys("preserve-this-key")
                saved = config_manager.save_personality_settings(
                    {"friendliness": 24, "unknown": 100}
                )
                config_manager.save_screen_watch_enabled(False)
                config_manager.save_computer_control_enabled(True)
                stored = config_manager.load_api_keys()

        self.assertEqual(saved["friendliness"], 24)
        self.assertEqual(set(saved), set(PERSONALITY_DEFAULTS))
        self.assertEqual(stored["gemini_api_key"], "preserve-this-key")
        self.assertEqual(stored["personality"], saved)
        self.assertFalse(stored["screen_watch_enabled"])
        self.assertTrue(stored["computer_control_enabled"])
        self.assertEqual(
            normalize_personality({"friendliness": 200})["friendliness"],
            100,
        )

    def test_emotion_maps_to_avatar_and_voice_delivery(self):
        expression = expression_for("happy")
        delivery = delivery_for("happy", 80)

        self.assertGreater(expression.smile, 0)
        self.assertEqual(delivery.emotion, "happy")
        self.assertGreater(delivery.style, 0)
        self.assertGreater(delivery.intensity, 0)

    def test_personality_instruction_adapts_spoken_tone_without_forcing_laughter(self):
        instruction = build_personality_instruction({})

        self.assertIn("match the user's pace and emotional energy", instruction)
        self.assertIn("never force laughter", instruction)

    def test_elevenlabs_only_adds_style_when_delivery_requests_it(self):
        tts = ElevenLabsTTS({"stability": 0.5, "similarity": 0.75})

        self.assertEqual(
            tts._payload("hello")["voice_settings"],
            {"stability": 0.5, "similarity_boost": 0.75},
        )
        self.assertEqual(
            tts._payload("hello", {"style": 0.4})["voice_settings"],
            {"stability": 0.5, "similarity_boost": 0.75, "style": 0.4},
        )
        self.assertNotIn(
            "style", tts._payload("hello", {"style": 2})["voice_settings"]
        )
        self.assertTrue(_accepts_parameter(tts.speak, "delivery"))

        async def legacy_speak(text, voice=""):
            yield text

        self.assertFalse(_accepts_parameter(legacy_speak, "delivery"))


if __name__ == "__main__":
    unittest.main()
