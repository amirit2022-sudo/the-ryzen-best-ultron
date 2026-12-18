"""Open or close JARVIS's built-in Holo Mat hand-control overlay."""

TOOL = {
    "name": "holomat",
    "description": (
        "Open or close Holo Mat, JARVIS's fullscreen webcam hand-control overlay. "
        "Use when the user says 'open Holo Mat' or 'close Holo Mat'; do not use "
        "for the camera preview or screen-view tools."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Open or close Holo Mat.",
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
        return "Sir, choose whether to open or close Holo Mat."
    if player is None:
        return "Sir, Holo Mat is only available while JARVIS is running."
    method = getattr(player, "open_holomat" if action == "open" else "close_holomat", None)
    if not callable(method):
        return "Sir, this JARVIS window does not support Holo Mat."
    method()
    return f"Holo Mat {action} requested. " + (
        "Point with your index finger; pinch thumb and index to grab, release to drop."
        if action == "open" else "The camera and hand controls are stopping."
    )
