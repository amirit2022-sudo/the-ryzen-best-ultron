"""Enroll consenting household members for local RYZEN face access."""
from __future__ import annotations

import threading


PLUGIN = {
    "name": "face_access",
    "description": (
        "Enroll an approved person for RYZEN face access or list enrolled "
        "names. Call enroll when the user explicitly says to recognize/add a "
        "person such as 'recognize my sister'. Ask for their name and the "
        "enrollment code. The person must be present and facing the camera. "
        "The code is required; never guess it. Enrollment runs locally and "
        "stores a face crop and embedding only on this computer."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["enroll", "list"]},
            "name": {"type": "STRING", "description": "Name to show on successful recognition."},
            "code": {"type": "STRING", "description": "The local face-enrollment code."},
        },
        "required": ["action"],
    },
    "behavior": "NON_BLOCKING",
    "scheduling": "SILENT",
    "tier": "core",
    "brief": "Enroll a consenting person for local face access (requires name and code), or list enrolled names.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "").strip().lower()
    try:
        from core import face_access
        if action == "list":
            names = face_access.list_profiles()
            return "Enrolled face profiles: " + ", ".join(names) if names else "No face profiles are enrolled yet."
        if action != "enroll":
            return "Choose enroll or list for face access."
        name = " ".join(str(params.get("name") or "").split())[:48]
        code = str(params.get("code") or "")
        if not name or not code:
            return "To enroll a face, provide the person's name and the enrollment code."

        def work():
            result = face_access.enroll(name, code)
            if player:
                try:
                    player.write_log("SYS: " + result)
                    if callable(getattr(player, "request_say", None)):
                        player.request_say(
                            "Report this face-enrollment result briefly, in the "
                            "user's language, without adding claims: " + result
                        )
                except Exception as exc:
                    print(f"[FaceAccess] Could not report enrollment: {exc}", flush=True)

        threading.Thread(target=work, daemon=True, name="face-enrollment").start()
        return f"Face enrollment started for {name}. Have only that person face the camera in good light."
    except Exception as exc:
        return f"Face access is unavailable: {type(exc).__name__}: {exc}"
