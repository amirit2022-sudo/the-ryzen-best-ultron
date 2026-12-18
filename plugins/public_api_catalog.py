"""Search the bundled public-apis directory; it does not contain API keys."""
from __future__ import annotations

import json
import re
from functools import lru_cache


@lru_cache(maxsize=1)
def _catalog() -> dict:
    from core.paths import resource

    path = resource("data", "public_apis.json")
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError("the bundled API catalog has an invalid format")
    return data


def _clean(value, limit: int = 260) -> str:
    return " ".join(str(value or "").split())[:limit]


def run(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters if isinstance(parameters, dict) else {}
    action = str(params.get("action") or "search").strip().lower()
    try:
        data = _catalog()
        entries = data["entries"]
        if action == "categories":
            names = sorted({str(row.get("category") or "") for row in entries if row.get("category")})
            return "API directory categories: " + ", ".join(names)

        if action != "search":
            return "Choose action search or categories."
        query = _clean(params.get("query"), 180).casefold()
        category = _clean(params.get("category"), 80).casefold()
        auth_filter = _clean(params.get("auth"), 40).casefold()
        stop_words = {"api", "apis", "find", "for", "the", "with", "please", "free"}
        words = [word for word in re.findall(r"[\w+-]+", query)
                 if len(word) > 1 and word not in stop_words]
        matches = []
        for row in entries:
            if category and category not in str(row.get("category", "")).casefold():
                continue
            auth = str(row.get("auth") or "Unknown").casefold()
            if auth_filter and auth_filter not in auth:
                continue
            haystack = " ".join(str(row.get(key, "")) for key in ("name", "description", "category")).casefold()
            if words and not all(word in haystack for word in words):
                continue
            matches.append(row)

        if not matches:
            return "No directory entries matched. Try fewer keywords or another category."
        total = len(matches)
        matches = matches[:min(10, max(1, int(params.get("limit") or 6)))]
        lines = [f"Showing {len(matches)} of {total} match(es) in a {data.get('count', len(entries))}-entry catalog:"]
        for row in matches:
            lines.append(
                f"- {row.get('name')} [{row.get('category')}; auth: {row.get('auth')}; "
                f"HTTPS: {row.get('https')}; CORS: {row.get('cors')}]: "
                f"{_clean(row.get('description'), 180)} — {_clean(row.get('url'), 220)}"
            )
        lines.append("Directory listings only; JARVIS has not connected to these services or supplied credentials.")
        return "\n".join(lines)
    except Exception as exc:
        return f"I could not load the API directory: {type(exc).__name__}."


PLUGIN = {
    "name": "public_api_catalog",
    "description": (
        "Search JARVIS's bundled directory of public API listings by name, topic, "
        "category, or authentication type. This finds documentation and signup "
        "links; it does not call the service or provide API keys."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["search", "categories"]},
            "query": {"type": "STRING", "description": "Keywords such as weather, books, or maps."},
            "category": {"type": "STRING", "description": "Optional category filter."},
            "auth": {"type": "STRING", "description": "Optional auth filter such as No, apiKey, or OAuth."},
            "limit": {"type": "INTEGER", "description": "Number of matches to show, 1–10."},
        },
        "required": [],
    },
}
