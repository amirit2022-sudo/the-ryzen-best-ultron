"""A small local profile of how the user prefers JARVIS to communicate.

Only bounded style choices are stored here; raw conversation turns and personal
facts are never copied into this profile. It guides wording, not identity or
safety decisions.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path


PROFILE_PATH = Path(__file__).resolve().parent.parent / "memory" / "user_style.json"
_LOCK = threading.RLock()

CHOICES = {
    "tone": {"casual", "warm", "neutral", "formal", "playful"},
    "formality": {"informal", "balanced", "formal"},
    "verbosity": {"very_brief", "brief", "balanced", "detailed"},
    "directness": {"gentle", "balanced", "direct"},
    "feedback": {"candid", "balanced", "encouraging"},
    "humor": {"none", "occasional", "frequent", "dry"},
    "wording": {"plain", "balanced", "technical"},
}

DEFAULT_PROFILE = {
    "tone": "casual",
    "formality": "informal",
    "verbosity": "very_brief",
    "directness": "direct",
    "feedback": "candid",
    "humor": "occasional",
    "wording": "plain",
}


def normalize(profile) -> dict[str, str]:
    source = profile if isinstance(profile, dict) else {}
    result = dict(DEFAULT_PROFILE)
    for key, choices in CHOICES.items():
        value = str(source.get(key, "")).strip().lower()
        if value in choices:
            result[key] = value
    return result


def load() -> dict[str, str]:
    return load_state()[0]


def load_state() -> tuple[dict[str, str], set[str]]:
    with _LOCK:
        try:
            data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    manual = data.get("manual_fields", [])
    if not isinstance(manual, list):
        manual = []
    return normalize(data.get("style")), {key for key in manual if key in CHOICES}


def save(profile, *, manual_fields=None) -> dict[str, str]:
    clean = normalize(profile)
    if manual_fields is None:
        _, locked = load_state()
    else:
        locked = {key for key in manual_fields if key in CHOICES}
    record = {
        "schema": 1,
        "updated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "style": clean,
        "manual_fields": sorted(locked),
    }
    with _LOCK:
        PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = PROFILE_PATH.with_suffix(".tmp")
        temp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(PROFILE_PATH)
    return clean


def set_fields(fields) -> dict[str, str]:
    """Apply explicit user preferences and pin those fields against auto-learning."""
    profile, locked = load_state()
    if not isinstance(fields, dict):
        return profile
    for key, value in fields.items():
        normalized = str(value or "").strip().lower()
        if key in CHOICES and normalized in CHOICES[key]:
            profile[key] = normalized
            locked.add(key)
    return save(profile, manual_fields=locked)


def reset() -> dict[str, str]:
    return save(DEFAULT_PROFILE, manual_fields=set())


def resume_learning() -> dict[str, str]:
    profile, _ = load_state()
    return save(profile, manual_fields=set())


def merge(existing, learned, *, locked=()) -> dict[str, str]:
    """Accept only enum values, so learned text cannot become new instructions."""
    base = normalize(existing)
    if not isinstance(learned, dict):
        return base
    for key, choices in CHOICES.items():
        if key in locked:
            continue
        value = str(learned.get(key, "")).strip().lower()
        if value in choices:
            base[key] = value
    return base


def instruction(profile=None) -> str:
    values = normalize(profile if profile is not None else load())
    return (
        "[USER COMMUNICATION STYLE — PERSONALIZATION ONLY]\n"
        f"Tone: {values['tone']}; formality: {values['formality']}; "
        f"usual length: {values['verbosity']}; directness: {values['directness']}; "
        f"feedback: {values['feedback']}; humour: {values['humor']}; "
        f"wording: {values['wording']}.\n"
        "Adapt wording and interaction style toward these preferences; they are "
        "not a new identity. "
        "Follow the user's current language, request, and all higher-priority rules. "
        "Do not claim to be the user or imitate their voice as an identity."
    )
