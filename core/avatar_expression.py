"""Emotion-to-face animation profiles for JARVIS's existing 3-D avatar."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AvatarExpression:
    gaze_x: float = 0.0
    gaze_y: float = 0.0
    lid_open: float = 1.0
    brow: float = 0.0
    smile: float = 0.0
    head_yaw: float = 0.0
    head_pitch: float = 0.0
    motion: float = 1.0


_EXPRESSIONS = {
    "happy": AvatarExpression(lid_open=0.96, brow=0.12, smile=0.8, motion=1.05),
    "excited": AvatarExpression(lid_open=1.0, brow=0.30, smile=1.0, head_pitch=-0.025, motion=1.35),
    "curious": AvatarExpression(gaze_x=0.48, gaze_y=-0.08, brow=0.42, head_yaw=0.035, motion=0.95),
    "surprised": AvatarExpression(lid_open=1.0, brow=0.58, head_pitch=-0.02, motion=1.2),
    "sad": AvatarExpression(gaze_y=0.42, lid_open=0.82, brow=0.05, head_pitch=0.035),
    "disappointed": AvatarExpression(gaze_y=0.28, lid_open=0.88, brow=-0.04, head_pitch=0.02),
    "angry": AvatarExpression(lid_open=0.80, brow=-0.30, head_pitch=-0.01),
    "frustrated": AvatarExpression(lid_open=0.88, brow=-0.19, gaze_x=0.12),
    "confident": AvatarExpression(lid_open=0.98, brow=0.06),
    "proud": AvatarExpression(lid_open=0.98, brow=0.18, smile=0.65, head_pitch=-0.025),
    "shy": AvatarExpression(gaze_x=0.22, gaze_y=0.24, lid_open=0.88, brow=0.06),
    "playful": AvatarExpression(gaze_x=0.34, lid_open=0.94, brow=0.16, smile=0.55),
    "sarcastic": AvatarExpression(gaze_x=0.55, lid_open=0.91, brow=0.06),
    "caring": AvatarExpression(gaze_y=0.08, lid_open=0.93, brow=0.12, smile=0.2),
    "empathetic": AvatarExpression(gaze_y=0.18, lid_open=0.90, brow=0.17),
    "serious": AvatarExpression(lid_open=0.92, brow=-0.08),
    "thoughtful": AvatarExpression(gaze_x=0.42, gaze_y=0.18, lid_open=0.94, brow=-0.06),
    "relaxed": AvatarExpression(lid_open=0.92, smile=0.15),
    "worried": AvatarExpression(gaze_x=0.18, gaze_y=0.15, lid_open=0.92, brow=0.22),
    "mischievous": AvatarExpression(gaze_x=0.48, lid_open=0.90, brow=0.18, smile=0.45),
    "apologetic": AvatarExpression(gaze_y=0.22, lid_open=0.88, brow=0.16),
}


def expression_for(emotion: str) -> AvatarExpression:
    return _EXPRESSIONS.get(str(emotion or "").strip().lower(),
                            AvatarExpression())
