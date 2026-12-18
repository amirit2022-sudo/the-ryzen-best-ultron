"""Teach JARVIS a user-described skill by improving its own project."""

from pathlib import Path


_PROJECT_DIR = Path(__file__).resolve().parent.parent
_MAX_DESCRIPTION_LENGTH = 1200


def learn_skill(parameters: dict, player=None, speak=None) -> str:
    description = str((parameters or {}).get("description") or "").strip()
    if not description:
        return "Describe the skill you want JARVIS to learn."
    if len(description) > _MAX_DESCRIPTION_LENGTH:
        return f"Please keep the skill description under {_MAX_DESCRIPTION_LENGTH} characters."
    if not (_PROJECT_DIR / "main.py").is_file():
        return "I cannot edit my source code in this installation; the JARVIS project files are not available."

    from actions.dev_agent import dev_agent

    instruction = (
        "Implement this explicitly requested new JARVIS skill in the existing "
        "JARVIS project, not as a separate project. Read AGENTS.md and the "
        "relevant code first, reuse existing actions and helpers, and run the "
        "relevant checks. Preserve existing behavior and safety gates. "
        "For irreversible computer actions, keep the existing confirmation "
        "flow except direct computer shutdown, which this user explicitly "
        "requested. Restart still requires confirmation. "
        f"\n\nRequested skill: {description}"
    )
    return dev_agent(
        {
            "description": instruction,
            "mode": "improve",
            "folder": str(_PROJECT_DIR),
        },
        player=player,
        speak=speak,
    )


TOOL = {
    "name": "learn_skill",
    "description": (
        "When the user explicitly asks JARVIS to implement or learn a new "
        "skill/capability in this project (for example, 'learn this skill: ...'), "
        "use this tool rather than merely explaining how to do it. "
        "Do not use for ordinary requests to perform a computer action. "
        "Reuse an existing capability if it already does the job. "
        "The coding agent will improve this JARVIS project in the background "
        "and show progress; the user must restart JARVIS to load new tools. "
        "Before calling, say one short sentence that you are implementing the "
        "requested skill. Preserve required human confirmation for restart "
        "and other irreversible actions; explicit computer shutdown runs directly."
    ),
    "tier": "core",
    "brief": "Implement a new JARVIS skill or capability in this project.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "description": {
                "type": "STRING",
                "description": "The skill or capability the user explicitly asked JARVIS to implement.",
            },
        },
        "required": ["description"],
    },
    "handler": learn_skill,
}
