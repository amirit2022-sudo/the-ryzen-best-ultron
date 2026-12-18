"""
Houseplant Tracker and Watering Reminders for JARVIS.

Tracks houseplants, watering frequencies, hydration status, and sets local
JARVIS reminders / background checks without smart devices.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from core import outcome


def _plants_path() -> Path:
    from memory.memory_manager import MEMORY_PATH
    return MEMORY_PATH.parent / "houseplants.json"


def _load_plants() -> dict[str, Any]:
    path = _plants_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_plants(plants: dict[str, Any]) -> None:
    path = _plants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plants, indent=2, ensure_ascii=False), encoding="utf-8")


def _slug(name: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "_", name.lower().strip()).strip("_") or "plant"


def _parse_days(value: Any) -> int:
    try:
        days = int(value)
        return max(1, days)
    except (TypeError, ValueError):
        return 7


def houseplants_action(parameters: dict[str, Any], player: Any = None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "list").strip().lower()
    plants = _load_plants()
    now = datetime.now()

    try:
        if action == "list":
            if not plants:
                return "You are not tracking any houseplants yet. Add one by saying 'add a houseplant named Fern'."
            
            rows = []
            for key, data in plants.items():
                name = data.get("name", key)
                freq = int(data.get("watering_frequency_days", 7))
                last = data.get("last_watered", "")
                
                status_text = "Never watered"
                due_in = "Unknown"
                if last:
                    try:
                        last_dt = datetime.fromisoformat(last)
                        next_dt = last_dt + timedelta(days=freq)
                        diff = (next_dt - now).total_seconds() / 86400.0
                        if diff < 0:
                            status_text = f"Needs watering (overdue by {abs(diff):.1f} days)"
                            due_in = "Overdue"
                        elif diff <= 1.0:
                            status_text = "Needs watering soon"
                            due_in = "Due today/tomorrow"
                        else:
                            status_text = f"Hydrated (due in {diff:.1f} days)"
                            due_in = f"In {int(diff)} days"
                    except ValueError:
                        pass
                rows.append(f"- {name}: every {freq} days, last watered {last or 'never'} — {status_text}")
            
            return "Tracked houseplants:\n" + "\n".join(rows)

        if action == "add":
            name = str(params.get("name") or "").strip()
            if not name:
                return outcome.failed("houseplants", "Please provide a name for the houseplant.")
            
            freq = _parse_days(params.get("watering_frequency_days"))
            slug = _slug(name)
            
            plants[slug] = {
                "name": name,
                "watering_frequency_days": freq,
                "last_watered": params.get("last_watered") or now.isoformat(timespec="seconds"),
                "notes": str(params.get("notes") or "").strip(),
            }
            _save_plants(plants)
            return outcome.done("houseplants", name=name, watering_frequency_days=freq, status="added")

        if action == "water":
            name = str(params.get("name") or "").strip()
            if not name:
                return outcome.failed("houseplants", "Please specify which houseplant you watered.")
            
            slug = _slug(name)
            found_key = None
            if slug in plants:
                found_key = slug
            else:
                for k, v in plants.items():
                    if name.lower() in v.get("name", "").lower():
                        found_key = k
                        break
            
            if not found_key:
                return outcome.failed("houseplants", f"Houseplant '{name}' was not found.")
            
            plants[found_key]["last_watered"] = now.isoformat(timespec="seconds")
            _save_plants(plants)
            
            plant_name = plants[found_key].get("name", name)
            
            # Set local JARVIS reminder if requested or as part of skill behavior
            reminder_text = f"Water houseplant: {plant_name}"
            freq = int(plants[found_key].get("watering_frequency_days", 7))
            due_ts = (now + timedelta(days=freq)).timestamp()
            
            try:
                from core.routines import desktop as routines_desktop
                eng = routines_desktop.engine()
                if eng is not None:
                    eng.add(
                        name=reminder_text,
                        kind="say",
                        text=f"Sir, {plant_name} needs watering today.",
                        trigger={"type": "time", "rule": {"type": "once", "at_ts": due_ts}},
                        deliver="voice",
                    )
            except Exception:
                pass

            return outcome.done("houseplants", name=plant_name, last_watered=plants[found_key]["last_watered"], reminder_set_in_days=freq)

        if action == "remove":
            name = str(params.get("name") or "").strip()
            if not name:
                return outcome.failed("houseplants", "Please specify which houseplant to remove.")
            
            slug = _slug(name)
            found_key = None
            if slug in plants:
                found_key = slug
            else:
                for k, v in plants.items():
                    if name.lower() in v.get("name", "").lower():
                        found_key = k
                        break
            
            if not found_key:
                return outcome.failed("houseplants", f"Houseplant '{name}' was not found.")
            
            removed_name = plants.pop(found_key).get("name", name)
            _save_plants(plants)
            return outcome.done("houseplants", removed=removed_name)

        return outcome.failed("houseplants", f"Unknown action '{action}'")

    except Exception as exc:
        return outcome.failed("houseplants", str(exc))


TOOL = {
    "name": "houseplants",
    "description": (
        "Track houseplants and remind you when each one needs watering using local JARVIS reminders. "
        "Actions: list (show all plants and hydration status), add (add a plant with name and watering frequency in days), "
        "water (record that a plant was watered and schedule its next reminder), remove (stop tracking a plant)."
    ),
    "brief": "Track houseplants, watering frequencies, hydration status, and local reminders.",
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["list", "add", "water", "remove"],
                "description": "The action to perform: list, add, water, or remove.",
            },
            "name": {
                "type": "STRING",
                "description": "Name of the houseplant.",
            },
            "watering_frequency_days": {
                "type": "INTEGER",
                "description": "How often the plant needs watering, in days (default 7).",
            },
            "last_watered": {
                "type": "STRING",
                "description": "Optional ISO timestamp when it was last watered.",
            },
            "notes": {
                "type": "STRING",
                "description": "Optional care notes for the houseplant.",
            },
        },
        "required": ["action"],
    },
    "handler": houseplants_action,
}
