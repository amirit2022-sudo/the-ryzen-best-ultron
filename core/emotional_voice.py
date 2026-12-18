"""Modular, backend-aware voice delivery guidance."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VoiceDelivery:
    emotion: str
    intensity: float
    style: float
    emphasis: float
    pause_ms: int
    pitch_hint: str

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "emotion": self.emotion,
            "intensity": self.intensity,
            "style": self.style,
            "emphasis": self.emphasis,
            "pause_ms": self.pause_ms,
            "pitch_hint": self.pitch_hint,
        }


_STYLE = {
    "neutral": (0.0, 0.15, 140, "steady"),
    "happy": (0.38, 0.35, 160, "warm"),
    "excited": (0.68, 0.58, 110, "bright and animated"),
    "curious": (0.30, 0.34, 180, "interested"),
    "surprised": (0.48, 0.42, 100, "briefly lifted"),
    "sad": (0.16, 0.18, 240, "gentle"),
    "disappointed": (0.14, 0.22, 210, "soft and measured"),
    "angry": (0.12, 0.25, 180, "firm but controlled"),
    "frustrated": (0.12, 0.22, 190, "patient and steady"),
    "confident": (0.24, 0.32, 150, "clear and assured"),
    "proud": (0.38, 0.35, 170, "warm"),
    "shy": (0.18, 0.20, 200, "soft"),
    "playful": (0.40, 0.39, 130, "light"),
    "sarcastic": (0.20, 0.25, 170, "dry and subtle"),
    "caring": (0.18, 0.22, 220, "reassuring"),
    "empathetic": (0.16, 0.22, 230, "calm and compassionate"),
    "serious": (0.08, 0.28, 180, "steady and clear"),
    "thoughtful": (0.12, 0.24, 200, "reflective"),
    "relaxed": (0.12, 0.18, 190, "easy"),
    "worried": (0.14, 0.24, 190, "careful and warm"),
    "mischievous": (0.42, 0.38, 130, "playfully restrained"),
    "apologetic": (0.12, 0.24, 220, "sincere"),
}


def delivery_for(emotion: str, intensity: int = 50) -> VoiceDelivery:
    name = str(emotion or "neutral").strip().lower()
    style, emphasis, pause, pitch = _STYLE.get(name, _STYLE["neutral"])
    strength = max(0.0, min(1.0, float(intensity) / 100.0))
    return VoiceDelivery(name, strength, style * strength,
                         emphasis * strength, pause, pitch)
