"""Open or close JARVIS's fullscreen, camera-backed Holo Desk."""

TOOL = {
    "name": "holodesk",
    "description": (
        "Open or close the JARVIS Holo Desk: a fullscreen live-camera workspace "
        "with holographic widgets, hand-gesture panel movement, and voice access "
        "to JARVIS. Use only when the user asks for Holo Desk."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Open or close Holo Desk.",
                "enum": ["open", "close"],
            },
        },
        "required": ["action"],
    },
    "handler": lambda parameters, player=None: run(parameters, player),
}


def run(parameters: dict, player=None) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    if action not in ("open", "close"):
        return "Sir, choose whether to open or close Holo Desk."
    if player is None:
        return "Sir, Holo Desk is only available while JARVIS is running."
    method = getattr(player, f"{action}_holodesk", None)
    if not callable(method):
        return "Sir, this JARVIS window does not support Holo Desk."
    method()
    return f"Holo Desk {action} requested."
