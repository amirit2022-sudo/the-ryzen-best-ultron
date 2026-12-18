"""Recent earthquake reports from the USGS public GeoJSON API."""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

_USGS_QUERY = "https://earthquake.usgs.gov/fdsnws/event/1/query"

PLUGIN = {
    "name": "earth_watch",
    "description": (
        "Use for recent earthquake activity anywhere on Earth from the USGS, "
        "including the latest global events, magnitude, place, and time. "
        "Do not use this for weather, maps, or general Earth science questions."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "days": {
                "type": "INTEGER",
                "description": "How many recent days to search (1 to 30; default 7).",
                "minimum": 1,
                "maximum": 30,
            },
            "minimum_magnitude": {
                "type": "NUMBER",
                "description": "Minimum earthquake magnitude (0 to 9.9; default 4.5).",
                "minimum": 0,
                "maximum": 9.9,
            },
            "limit": {
                "type": "INTEGER",
                "description": "Maximum events to report (1 to 10; default 5).",
                "minimum": 1,
                "maximum": 10,
            },
        },
        "required": [],
    },
}


def _bounded_int(value, name: str, default: int, low: int, high: int) -> int:
    if value is None or value == "":
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} must be a whole number from {low} to {high}.") from None
    if not math.isfinite(number) or not number.is_integer() or not low <= number <= high:
        raise ValueError(f"{name} must be a whole number from {low} to {high}.")
    return int(number)


def _bounded_magnitude(value) -> float:
    if value is None or value == "":
        return 4.5
    try:
        magnitude = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Minimum magnitude must be a number from 0 to 9.9.") from None
    if not math.isfinite(magnitude) or not 0 <= magnitude <= 9.9:
        raise ValueError("Minimum magnitude must be a number from 0 to 9.9.")
    return magnitude


def _fetch_events(days: int, minimum_magnitude: float, limit: int) -> dict:
    start = datetime.now(timezone.utc) - timedelta(days=days)
    params = urllib.parse.urlencode({
        "format": "geojson",
        "orderby": "time",
        "limit": limit,
        "minmagnitude": minimum_magnitude,
        "starttime": start.isoformat(timespec="seconds").replace("+00:00", "Z"),
    })
    request = urllib.request.Request(
        f"{_USGS_QUERY}?{params}",
        headers={
            "Accept": "application/geo+json, application/json",
            "User-Agent": "JARVIS Earth Watch",
        },
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        document = json.loads(response.read().decode("utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise ValueError("USGS returned an unexpected response.")
    return document


def _event_summary(feature: dict) -> str | None:
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        return None
    try:
        magnitude = float(properties["mag"])
        if not math.isfinite(magnitude):
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

    place = str(properties.get("place") or "location unavailable").strip()
    timestamp = properties.get("time")
    try:
        occurred = datetime.fromtimestamp(float(timestamp) / 1000, timezone.utc)
        when = occurred.strftime("%Y-%m-%d %H:%M UTC")
    except (TypeError, ValueError, OverflowError, OSError):
        when = "time unavailable"

    url = str(properties.get("url") or "").strip()
    link = f" ({url})" if url.startswith("https://") else ""
    return f"Magnitude {magnitude:.1f}, {place}, {when}{link}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        days = _bounded_int(parameters.get("days"), "Days", 7, 1, 30)
        minimum_magnitude = _bounded_magnitude(parameters.get("minimum_magnitude"))
        limit = _bounded_int(parameters.get("limit"), "Limit", 5, 1, 10)
    except ValueError as exc:
        return f"Sir, {exc}"

    try:
        document = _fetch_events(days, minimum_magnitude, limit)
    except urllib.error.HTTPError as exc:
        return f"Sir, the USGS earthquake service returned HTTP {exc.code}."
    except urllib.error.URLError:
        return "Sir, I couldn't reach the USGS earthquake service. Please try again later."
    except (TimeoutError, OSError):
        return "Sir, I couldn't reach the USGS earthquake service. Please try again later."
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return "Sir, the USGS earthquake service returned data I couldn't read."

    events = [
        summary
        for feature in document["features"]
        if isinstance(feature, dict)
        for summary in [_event_summary(feature)]
        if summary
    ]
    if not events:
        result = (
            f"No earthquakes of magnitude {minimum_magnitude:g} or higher were "
            f"reported by the USGS in the last {days} day(s)."
        )
    else:
        result = (
            f"USGS reports {len(events)} recent earthquake(s), magnitude "
            f"{minimum_magnitude:g} or higher, from the last {days} day(s): "
            + "; ".join(events)
        )
    return result
