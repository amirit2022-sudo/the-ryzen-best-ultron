"""Small fuzzy inference helpers for uncertain local prosody signals.

This is a bounded heuristic, not a replacement for language reasoning. It lets
the emotion layer use vocal arousal gently when the acoustic confidence is
ambiguous, while keeping the user's words as the primary signal.
"""
from __future__ import annotations

import math


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    value = float(value)
    if not math.isfinite(value):
        return low
    return max(low, min(high, value))


def _ramp(value: float, start: float, end: float) -> float:
    if end <= start:
        return float(value >= end)
    return _clamp((value - start) / (end - start))


def _triangle(value: float, left: float, peak: float, right: float) -> float:
    if value <= left or value >= right:
        return 0.0
    if value == peak:
        return 1.0
    if value < peak:
        return _ramp(value, left, peak)
    return 1.0 - _ramp(value, peak, right)


def prosody_influence(confidence: float, arousal: float) -> float:
    """Return a conservative 0..0.30 blend for voice-derived intensity.

    Fuzzy rules activate smoothly instead of flipping at a single confidence
    threshold. Low-confidence audio has almost no influence; clear, elevated
    prosody can adjust delivery intensity but never changes the emotion label.
    """
    c = _clamp(confidence)
    a = _clamp(arousal / 100.0)
    conf_low = 1.0 - _ramp(c, 0.25, 0.72)
    conf_mid = _triangle(c, 0.22, 0.52, 0.84)
    conf_high = _ramp(c, 0.52, 0.88)
    arousal_mid = _triangle(a, 0.22, 0.52, 0.80)
    arousal_high = _ramp(a, 0.58, 0.86)

    rules = (
        (min(conf_mid, arousal_mid), 0.06),
        (min(conf_mid, arousal_high), 0.13),
        (min(conf_high, arousal_mid), 0.16),
        (min(conf_high, arousal_high), 0.30),
        (min(conf_low, arousal_high), 0.015),
    )
    strength = sum(firing for firing, _ in rules)
    if strength <= 1e-9:
        return 0.0
    return _clamp(sum(firing * output for firing, output in rules) / strength,
                  0.0, 0.30)
