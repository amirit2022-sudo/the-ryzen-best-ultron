"""Local clock information and opening the computer's Clock app."""
from __future__ import annotations

from datetime import datetime


def run(parameters: dict, player=None) -> str:
    action = str((parameters or {}).get("action") or "now").strip().lower()
    if action in {"now", "time", "date"}:
        local_now = datetime.now().astimezone()
        zone = local_now.tzname() or str(local_now.tzinfo)
        offset = local_now.strftime("%z")
        if len(offset) == 5:
            offset = f"{offset[:3]}:{offset[3:]}"
        return (
            f"Local date and time: {local_now.strftime('%A, %B %d, %Y at %I:%M:%S %p')}; "
            f"time zone: {zone} (UTC{offset})."
        )
    if action == "open":
        from actions.open_app import open_app

        return open_app({"app_name": "Clock"}, player=player)
    return "Choose action now or open. Use the existing reminder tool to set an alarm."


PLUGIN = {
    "name": "clock",
    "description": (
        "Reports the computer's current local date, time, and time zone, or opens "
        "the installed Clock app. Use the reminder tool to schedule an alarm."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "now | open (default: now)",
            },
        },
        "required": [],
    },
}
