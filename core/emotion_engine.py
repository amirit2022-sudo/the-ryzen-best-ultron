"""Context-aware response emotion state and validated speech metadata."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from core.fuzzy_logic import prosody_influence


EMOTIONS = frozenset({
    "neutral", "happy", "excited", "curious", "surprised", "sad",
    "disappointed", "angry", "frustrated", "confident", "proud", "shy",
    "playful", "sarcastic", "caring", "empathetic", "serious", "thoughtful",
    "relaxed", "worried", "mischievous", "apologetic",
})

_STYLE = {
    "neutral": ("steady", "neutral", "subtle"),
    "happy": ("warm", "gentle_smile", "gentle"),
    "excited": ("energetic", "bright_smile", "lively"),
    "curious": ("interested", "raised_brows", "inquisitive"),
    "surprised": ("animated", "wide_eyes", "quick_reaction"),
    "sad": ("gentle", "downcast", "slow"),
    "disappointed": ("understanding", "softened_brows", "calm"),
    "angry": ("firm", "narrowed_eyes", "controlled"),
    "frustrated": ("patient", "focused_brows", "steady"),
    "confident": ("assured", "direct_gaze", "clear"),
    "proud": ("warm", "lifted_brows", "bright"),
    "shy": ("gentle", "averted_gaze", "soft"),
    "playful": ("playful", "side_glance", "light"),
    "sarcastic": ("dry", "side_glance", "subtle"),
    "caring": ("reassuring", "soft_gaze", "gentle"),
    "empathetic": ("empathetic", "soft_gaze", "calm"),
    "serious": ("serious", "steady_gaze", "measured"),
    "thoughtful": ("reflective", "looking_aside", "measured"),
    "relaxed": ("relaxed", "soft_gaze", "easy"),
    "worried": ("concerned", "raised_inner_brows", "careful"),
    "mischievous": ("mischievous", "playful_glance", "light"),
    "apologetic": ("sincere", "lowered_gaze", "gentle"),
}

_PATTERNS = (
    ("apologetic", (
        r"\byou (?:made a mistake|are wrong|got that wrong|failed)\b",
        r"\byou(?:'re| are) mistaken\b", r"\bhata yaptın\b",
        r"\byanlış yaptın\b", r"\bte equivocaste\b",
        r"\bdu hast einen fehler gemacht\b",
    ), 78, 0.88),
    ("empathetic", (
        r"\b(terrible|awful|rough|hard|horrible) day\b",
        r"\b(sad|upset|hurt|scared|anxious|worried|lonely|overwhelmed)\b",
        r"\b(failed my exam|lost my job|someone died|i am sick)\b",
        r"\b(kötü|berbat|üzgün|korkmuş|yalnız|endişeli)\b",
        r"\b(triste|mal día|preocupado|preocupada|solo|sola)\b",
        r"\b(schlechter tag|traurig|einsam|besorgt|angst)\b",
    ), 82, 0.84),
    ("caring", (
        r"\bi don't want to talk\b", r"\bi do not want to talk\b",
        r"\bleave me alone\b", r"\bi need a break\b",
        r"\bkonuşmak istemiyorum\b", r"\bno quiero hablar\b",
        r"\bich möchte nicht reden\b",
    ), 78, 0.86),
    ("proud", (
        r"\bi (?:finally )?(?:finished|completed|passed|built|fixed|won)\b",
        r"\bi did it\b", r"\bi made it\b", r"\bbaşardım\b",
        r"\blo logré\b", r"\bgeschafft\b",
    ), 86, 0.86),
    ("excited", (
        r"\b(excited|amazing news|great news|can't wait|cannot wait)\b",
        r"\bçok heyecanlı\b", r"\bestoy emocionad[oa]\b",
        r"\bich bin so aufgeregt\b",
    ), 83, 0.84),
    ("playful", (
        r"\b(haha+|lol|lmao|just kidding|that was a joke)\b",
        r"\bşaka\b", r"\bjajaja\b", r"\bhaha\b",
    ), 65, 0.78),
    ("surprised", (
        r"\b(no way|seriously\?|what\?!|i can't believe|i cannot believe)\b",
        r"\byok artık\b", r"\bno me lo creo\b",
    ), 70, 0.73),
    ("curious", (
        r"\b(why|how|what|when|where|who|which|can you explain)\b",
        r"\b(neden|nasıl|ne zaman|nerede|kim)\b",
        r"\b(por qué|cómo|cuándo|dónde|quién)\b",
        r"\b(warum|wie|wann|wo|wer)\b",
    ), 54, 0.68),
    ("serious", (
        r"\b(urgent|emergency|serious|important|critical|danger)\b",
        r"\b(acil|ciddi|önemli|tehlike)\b",
        r"\b(urgente|emergencia|importante)\b",
        r"\b(notfall|ernst|wichtig|gefahr)\b",
    ), 78, 0.78),
)


@dataclass(frozen=True)
class EmotionState:
    current_emotion: str
    emotion_intensity: int
    confidence: float
    conversation_context: str
    speaking_style: str
    facial_expression: str
    animation_state: str
    previous_emotion: str
    transition_duration: float

    def to_dict(self) -> dict:
        return asdict(self)

    def response_payload(self, response: str) -> dict:
        """Return validated internal metadata; only `response` is speakable."""
        return validate_response_payload({
            "response": response,
            "emotion": self.current_emotion,
            "intensity": self.emotion_intensity,
            "confidence": self.confidence,
            "speaking_style": self.speaking_style,
            "facial_expression": self.facial_expression,
            "animation": self.animation_state,
        }, fallback_response=response)


def _bounded_number(value, low: float, high: float, fallback: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return max(low, min(high, float(value)))


def validate_response_payload(payload, fallback_response: str = "") -> dict:
    """Validate metadata from a model or use a safe transcript fallback."""
    data = payload
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            data = None
    if not isinstance(data, dict):
        data = {}

    response = data.get("response")
    if not isinstance(response, str) or not response.strip():
        response = fallback_response if isinstance(fallback_response, str) else ""
    emotion = str(data.get("emotion") or "neutral").strip().lower()
    if emotion not in EMOTIONS:
        emotion = "neutral"
    style, face, animation = _STYLE[emotion]
    return {
        "response": response.strip(),
        "emotion": emotion,
        "intensity": int(_bounded_number(data.get("intensity"), 0, 100, 25)),
        "confidence": _bounded_number(data.get("confidence"), 0.0, 1.0, 0.0),
        "speaking_style": str(data.get("speaking_style") or style)[:40],
        "facial_expression": str(data.get("facial_expression") or face)[:40],
        "animation": str(data.get("animation") or animation)[:40],
    }


class EmotionEngine:
    """Track conversational tone for the user and JARVIS without an API call."""

    def __init__(self) -> None:
        self._previous = "neutral"

    def analyze_response(self, text: str, user_text: str = "") -> EmotionState:
        """Choose JARVIS's delivery from its reply and the user's situation.

        User sentiment and assistant delivery are different signals: a user can
        be upset while JARVIS responds with care, or ask a question while JARVIS
        answers confidently. Keep this local and deterministic so it never adds
        latency to the live voice turn.
        """
        content = " ".join(str(text or "").split())[:700]
        folded = content.casefold()
        user_folded = " ".join(str(user_text or "").split()).casefold()

        if re.search(r"\b(i'm sorry|i am sorry|my mistake|i got that wrong|you're right,? i)", folded):
            selected, intensity, confidence = "apologetic", 76, 0.88
        elif re.search(r"\b(that sounds|i'm here|i am here|i understand|that must be|i'm sorry you're|i am sorry you)", folded) and re.search(
            r"\b(sad|upset|hurt|scared|anxious|worried|lonely|overwhelmed|rough|terrible|awful)\b",
            user_folded,
        ):
            selected, intensity, confidence = "empathetic", 78, 0.82
        elif re.search(r"\b(well done|you did it|congratulations|that's a real achievement|you should be proud)\b", folded):
            selected, intensity, confidence = "proud", 74, 0.82
        elif re.search(r"\b(i'll take care of|i will take care of|i can help|let's work through|we can solve)\b", folded):
            selected, intensity, confidence = "caring", 62, 0.72
        elif re.search(r"\b(here's what i found|the result is|i've completed|i have completed|done —|done\.)\b", folded):
            selected, intensity, confidence = "confident", 58, 0.68
        elif re.search(r"\b(that's fascinating|that is fascinating|interesting|i'm curious|i am curious)\b", folded):
            selected, intensity, confidence = "curious", 56, 0.66
        elif re.search(r"\b(haha+|that's funny|that is funny|nice one)\b", folded):
            selected, intensity, confidence = "playful", 56, 0.68
        elif re.search(r"\b(urgent|emergency|critical|danger|immediately)\b", user_folded):
            selected, intensity, confidence = "serious", 70, 0.75
        elif content.endswith("?"):
            selected, intensity, confidence = "curious", 46, 0.58
        else:
            selected, intensity, confidence = "neutral", 22, 0.35

        return self._make_state(selected, intensity, confidence, content)

    def _make_state(self, selected: str, intensity: int, confidence: float,
                    content: str) -> EmotionState:
        style, face, animation = _STYLE[selected]
        previous = self._previous
        self._previous = selected
        return EmotionState(
            current_emotion=selected,
            emotion_intensity=intensity,
            confidence=confidence,
            conversation_context=content,
            speaking_style=style,
            facial_expression=face,
            animation_state=animation,
            previous_emotion=previous,
            transition_duration=0.45,
        )

    def analyze_user(self, text: str, voice_tone: dict | None = None) -> EmotionState:
        content = " ".join(str(text or "").split())[:500]
        folded = content.casefold()
        selected = None
        intensity = 24
        confidence = 0.30

        for emotion, patterns, level, certainty in _PATTERNS:
            if any(re.search(pattern, folded, flags=re.IGNORECASE) for pattern in patterns):
                selected = emotion
                intensity = level
                confidence = certainty
                break

        if selected is None and content.endswith("?"):
            selected, intensity, confidence = "curious", 50, 0.62
        elif selected is None and re.search(r"\b(good morning|good news|thank you|thanks)\b", folded):
            selected, intensity, confidence = "happy", 56, 0.65
        elif selected is None and re.search(r"\b(i think|let me think|consider)\b", folded):
            selected, intensity, confidence = "thoughtful", 48, 0.61
        elif selected is None:
            selected = "neutral"

        if selected != "neutral" and isinstance(voice_tone, dict):
            arousal = _bounded_number(voice_tone.get("arousal"), 0, 100, 50)
            tone_confidence = _bounded_number(
                voice_tone.get("confidence"), 0.0, 1.0, 0.0
            )
            # Fuzzy weighting lets uncertain vocal cues contribute gradually;
            # words still determine the emotion category, so loudness alone
            # cannot be mistaken for anger or distress.
            voice_weight = prosody_influence(tone_confidence, arousal)
            if voice_weight > 0:
                intensity = round(intensity * (1.0 - voice_weight)
                                  + arousal * voice_weight)
                confidence = min(0.99, confidence + 0.04 * voice_weight / 0.30)

        return self._make_state(selected, intensity, confidence, content)
