"""Voice entry point for NOVA, JARVIS's project coding agent."""
from __future__ import annotations


PLUGIN = {
    "name": "nova",
    "description": (
        "NOVA, the coding agent. Use for building a new project, changing the "
        "user's existing project folder, or checking coding-job status. It "
        "uses JARVIS's chosen coding model and shows progress. For an existing "
        "project use mode='improve'; do not substitute an isolated background task."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "description": {"type": "STRING", "description": "What to build or change, or blank for status"},
            "mode": {"type": "STRING", "enum": ["improve", "build", "status"]},
            "folder": {"type": "STRING", "description": "Optional existing project folder"},
            "language": {"type": "STRING", "description": "Language for a new project"},
            "project_name": {"type": "STRING", "description": "Optional new project name"},
        },
        "required": [],
    },
    "behavior": "NON_BLOCKING",
    "scheduling": "SILENT",
    "tier": "core",
    "brief": "NOVA coding agent: build a project, improve its folder, or report coding-job status.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        from actions.dev_agent import dev_agent
        params = dict(parameters or {})
        if not params.get("mode"):
            params["mode"] = "status" if not params.get("description") else "improve"
        return str(dev_agent(params, player=player, session_memory=session_memory) or "NOVA finished.")
    except Exception as exc:
        return f"NOVA could not start the coding task ({type(exc).__name__}: {str(exc)[:160]})."
