"""Voice entry point for IRIS's visible, verified browser automation."""
from __future__ import annotations


PLUGIN = {
    "name": "iris",
    "description": (
        "IRIS, the live browser specialist. Automatically use this for the "
        "user's multi-step actions in a visible browser; do not route live "
        "browser clicking through a background research agent. Use it for "
        "multi-step actions in a visible browser, such as navigating, searching, filling ordinary "
        "forms, or managing subscriptions. Requires screen control to be on "
        "and the target browser open. IRIS observes after each action and "
        "verifies the result. Use action=pause, resume, stop, or status to "
        "control a running task. Say resume after a stall or restart; IRIS will "
        "re-read the current screen and continue from its saved verified steps. "
        "It stops for sign-in, CAPTCHA, ambiguity, or "
        "user decisions. Explicitly requested posting, deleting, purchases, "
        "or account changes still follow screen-agent safety rules."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["run", "pause", "resume", "stop", "status"]},
            "goal": {"type": "STRING", "description": "The complete browser task requested by the user"},
            "browser": {"type": "STRING", "description": "Optional browser app name, such as Chrome, Edge, or Firefox"},
        },
        "required": [],
    },
    "behavior": "NON_BLOCKING",
    "scheduling": "SILENT",
    "tier": "core",
    "brief": "IRIS browser agent: navigate and complete a visible browser task, verifying every step.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        from plugins.screen_agent import run as screen_run
        params = dict(parameters or {})
        return screen_run({
            "action": params.get("action") or "run",
            "goal": params.get("goal") or "",
            "app_name": params.get("browser") or "",
            "agent_name": "iris",
        }, player=player, session_memory=session_memory)
    except Exception as exc:
        return f"IRIS could not start browser control ({type(exc).__name__}: {str(exc)[:160]})."
