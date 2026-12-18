"""On-demand aircraft lookup around a user-selected saved place."""
from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from core import outcome


_LOCATION_FILE = Path(__file__).resolve().parent.parent / "memory" / "user_location.json"
_AIRCRAFT_URL = "https://opensky-network.org/api/states/all"
_R_EARTH_KM = 6371.0088

PLUGIN = {
    "name": "location_aircraft",
    "description": (
        "Location-aware aircraft tracker. Use when the user asks whether a "
        "plane or aircraft is near/over their house or asks to set, view, or "
        "clear their saved location. Location is never read automatically. "
        "Ask the user to explicitly save a neighborhood/city or coordinates "
        "first; exact coordinates are stored locally and sent as a small search "
        "area to OpenSky only when checking nearby aircraft. A result is a "
        "single live-data snapshot, not continuous tracking, and receiver "
        "coverage can miss aircraft."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["nearby", "set_location", "show_location", "clear_location"]},
            "place": {"type": "STRING", "description": "Neighborhood or city to geocode/save, or temporary lookup location"},
            "latitude": {"type": "NUMBER", "description": "Optional latitude for setting a precise saved point"},
            "longitude": {"type": "NUMBER", "description": "Optional longitude for setting a precise saved point"},
            "radius_km": {"type": "INTEGER", "description": "Search radius in kilometers, 1-120; defaults to 20"},
        },
        "required": ["action"],
    },
    "behavior": "BLOCKING",
    "scheduling": "SILENT",
    "tier": "core",
    "brief": "Save or clear a local location, or check live aircraft in a small area around it.",
}


def _read_location() -> dict | None:
    try:
        value = json.loads(_LOCATION_FILE.read_text(encoding="utf-8"))
        lat, lon = float(value["latitude"]), float(value["longitude"])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"name": str(value.get("name") or "Saved location")[:120],
                    "latitude": lat, "longitude": lon}
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        pass
    return None


def _save_location(name: str, lat: float, lon: float) -> None:
    _LOCATION_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = _LOCATION_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps({"name": name[:120], "latitude": round(lat, 5),
                                "longitude": round(lon, 5)}, indent=2), encoding="utf-8")
    temp.replace(_LOCATION_FILE)


def _resolve_location(params: dict) -> dict:
    place = " ".join(str(params.get("place") or "").split())[:120]
    lat, lon = params.get("latitude"), params.get("longitude")
    if lat is not None or lon is not None:
        if lat is None or lon is None:
            raise ValueError("provide both latitude and longitude")
        lat, lon = float(lat), float(lon)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("coordinates are outside the valid latitude/longitude range")
        return {"name": place or "Custom coordinates", "latitude": lat, "longitude": lon}
    if place:
        from core.weather_met import place_of
        point = place_of(place)
        return {"name": point["name"], "latitude": float(point["lat"]),
                "longitude": float(point["lon"])}
    saved = _read_location()
    if saved:
        return saved
    raise ValueError(
        "No location is saved. Say ‘remember my location as [neighborhood or city]’ "
        "or provide latitude and longitude. JARVIS does not read laptop location automatically.")


def _get_aircraft(location: dict, radius_km: int) -> tuple[int, list]:
    lat, lon = location["latitude"], location["longitude"]
    dlat = radius_km / 110.574
    dlon = min(180.0, radius_km / (111.320 * max(0.05, abs(math.cos(math.radians(lat))))))
    bounds = {
        "lamin": max(-90.0, lat - dlat), "lamax": min(90.0, lat + dlat),
        "lomin": max(-180.0, lon - dlon), "lomax": min(180.0, lon + dlon),
    }
    url = _AIRCRAFT_URL + "?" + urllib.parse.urlencode(bounds)
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "JARVIS-desktop-aircraft-lookup/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            data = json.loads(response.read(4_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError("OpenSky is rate-limiting aircraft lookups; try again later") from None
        raise RuntimeError(f"OpenSky returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not reach live aircraft data: {getattr(exc, 'reason', exc)}") from None
    if not isinstance(data, dict):
        raise RuntimeError("OpenSky returned an unexpected response")
    return int(data.get("time") or time.time()), data.get("states") or []


def _distance_bearing(lat1, lon1, lat2, lon2) -> tuple[float, float]:
    a1, a2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = a2 - a1, math.radians(lon2 - lon1)
    h = math.sin(dlat / 2) ** 2 + math.cos(a1) * math.cos(a2) * math.sin(dlon / 2) ** 2
    distance = 2 * _R_EARTH_KM * math.asin(min(1.0, math.sqrt(h)))
    y = math.sin(dlon) * math.cos(a2)
    x = math.cos(a1) * math.sin(a2) - math.sin(a1) * math.cos(a2) * math.cos(dlon)
    bearing = (math.degrees(math.atan2(y, x)) + 360) % 360
    return distance, bearing


def _compass(degrees: float) -> str:
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[round(degrees / 45) % 8]


def _nearby(params: dict) -> str:
    try:
        radius = max(1, min(120, int(params.get("radius_km") or 20)))
        location = _resolve_location(params)
        sampled_at, states = _get_aircraft(location, radius)
    except (ValueError, RuntimeError) as exc:
        return str(exc)
    except Exception as exc:
        return f"Aircraft lookup failed ({type(exc).__name__}: {str(exc)[:150]})."

    results = []
    now = int(time.time())
    for state in states:
        try:
            if not isinstance(state, list) or len(state) < 12 or state[8] is True:
                continue
            lat, lon = state[6], state[5]
            if lat is None or lon is None:
                continue
            distance, bearing = _distance_bearing(location["latitude"], location["longitude"],
                                                  float(lat), float(lon))
            if distance > radius:
                continue
            position_time = state[3]
            age = max(0, now - int(position_time)) if position_time else max(0, now - int(state[4] or now))
            if age > 90:
                continue
            results.append((distance, bearing, age, state))
        except (TypeError, ValueError, IndexError):
            continue
    results.sort(key=lambda row: row[0])
    when = time.strftime("%H:%M:%S", time.localtime(sampled_at))
    if not results:
        return (f"OpenSky reported no aircraft within {radius} km of {location['name']} at {when}. "
                "That does not rule out a plane: receiver coverage and transponder data can be incomplete.")

    lines = [f"{len(results)} aircraft reported within {radius} km of {location['name']} at {when}:"]
    for distance, bearing, age, state in results[:6]:
        call = (str(state[1] or "").strip() or str(state[0] or "unknown")).strip()
        altitude = state[7]
        altitude_text = f"{float(altitude):.0f} m" if altitude is not None else "altitude unknown"
        vertical = state[11]
        motion = ("climbing" if vertical is not None and float(vertical) > 1.0 else
                  "descending" if vertical is not None and float(vertical) < -1.0 else
                  "level/unknown")
        speed = state[9]
        speed_text = f", {float(speed) * 3.6:.0f} km/h" if speed is not None else ""
        direction = _compass(bearing)
        lines.append(f"{call}: {distance:.1f} km {direction}, {altitude_text}, {motion}{speed_text}, seen {age}s ago")
    lines.append(f"Live map: https://map.opensky-network.org/?lat={location['latitude']:.4f}&lon={location['longitude']:.4f}&zoom=9")
    return "\n".join(lines)


def run(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters if isinstance(parameters, dict) else {}
    action = str(params.get("action") or "nearby").strip().lower()
    try:
        if action == "set_location":
            location = _resolve_location(params)
            _save_location(location["name"], location["latitude"], location["longitude"])
            return (f"Saved {location['name']} as your local aircraft-check location. "
                    "JARVIS will only send its small search area to OpenSky when you ask for a check.")
        if action == "show_location":
            location = _read_location()
            return (f"Saved location: {location['name']}. Exact coordinates stay on this computer."
                    if location else "No saved location. Tell me a neighborhood/city or coordinates to save.")
        if action == "clear_location":
            try:
                _LOCATION_FILE.unlink()
            except FileNotFoundError:
                pass
            return "Cleared JARVIS’s saved location from this computer."
        if action == "nearby":
            return _nearby(params)
        return "Choose nearby, set_location, show_location, or clear_location."
    except Exception as exc:
        return f"Location action failed ({type(exc).__name__}: {str(exc)[:150]})."
