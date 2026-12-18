"""
Screen recording plugin wrapper for JARVIS.

Exposes screen recording capabilities (start, stop, status) to the assistant.
"""
from __future__ import annotations

from typing import Any

from actions import screen_recorder
from core import outcome

PLUGIN = {
    "name": "screen_recorder",
    "description": (
        "Record the computer screen to an MP4 video file saved in Pictures/JARVIS_Recordings. "
        "Actions: start (begin recording in the background), stop (stop recording and return file path), "
        "status (check whether recording is active). "
        "Use 'start' for capturing screen activity for tutorials or review."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["start", "stop", "status"],
                "description": "Action to perform: start, stop, or status.",
            },
            "fps": {
                "type": "INTEGER",
                "description": "Frames per second for recording (default 15, max 30).",
                "minimum": 1,
                "maximum": 30,
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict[str, Any] | None = None, player: Any = None, session_memory: Any = None) -> str:
    """
    Plugin wrapper for the screen_recorder action.
    Safely delegates start, stop, and status actions to actions.screen_recorder
    with player feedback and error handling.
    """
    params = parameters or {}
    try:
        return screen_recorder.screen_recorder(params, player=player)
    except Exception as exc:
        if player:
            try:
                player.write_log(f"ERR: Screen recording failed — {exc}")
            except Exception:
                pass
        return outcome.failed("screen_recorder", str(exc))
