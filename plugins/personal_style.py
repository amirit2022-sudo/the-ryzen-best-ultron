"""Voice controls for JARVIS's bounded, local communication preferences."""
from __future__ import annotations

from core import user_style


_PROPERTIES = {
    "action": {"type": "STRING", "enum": ["show", "set", "reset", "learn"],
               "description": "show current settings, set explicit preferences, reset to brief defaults, or resume automatic learning"},
}
for _key, _choices in user_style.CHOICES.items():
    _PROPERTIES[_key] = {
        "type": "STRING", "enum": sorted(_choices),
        "description": f"Optional communication preference for {_key}",
    }

PLUGIN = {
    "name": "personal_style",
    "description": (
        "Manage JARVIS's local communication style profile. Use when the user "
        "asks how JARVIS has learned to speak, asks to change/reset a style "
        "preference, or asks it to resume learning. Explicitly set fields are "
        "kept safe from automatic end-of-session learning. This stores only "
        "bounded style choices, not raw conversation or personal facts."
    ),
    "parameters": {"type": "OBJECT", "properties": _PROPERTIES, "required": ["action"]},
    "behavior": "BLOCKING",
    "scheduling": "SILENT",
    "tier": "core",
    "brief": "Show, change, reset, or resume learning JARVIS's local speaking-style preferences.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters if isinstance(parameters, dict) else {}
    action = str(params.get("action") or "show").strip().lower()
    if action == "show":
        profile, pinned = user_style.load_state()
        fields = ", ".join(f"{key}: {value}" for key, value in profile.items())
        return f"Your JARVIS style profile is: {fields}. {len(pinned)} settings manually pinned."
    if action == "set":
        fields = {key: params[key] for key in user_style.CHOICES if key in params}
        if not fields:
            return "Tell me a preference to change, such as ‘verbosity: brief’ or ‘feedback: candid’."
        profile = user_style.set_fields(fields)
        changed = ", ".join(f"{key}: {profile[key]}" for key in fields if key in profile)
        return f"Updated your JARVIS style: {changed}. I’ll keep those settings when learning."
    if action == "reset":
        user_style.reset()
        return "Reset your style profile to brief, casual, direct defaults. Automatic learning can still update it."
    if action == "learn":
        user_style.resume_learning()
        return "Automatic style learning is on again. I’ll learn only bounded speaking preferences at session end."
    return "Choose show, set, reset, or learn for your JARVIS style profile."
