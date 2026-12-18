"""Google Maps search and directions without requiring an API key."""
from __future__ import annotations

import webbrowser
from urllib.parse import urlencode

from core import outcome


def run(parameters: dict) -> str:
    params = parameters or {}
    query = str(params.get("query") or "").strip()[:300]
    origin = str(params.get("origin") or "").strip()[:200]
    destination = str(params.get("destination") or "").strip()[:200]
    travel_mode = str(params.get("travel_mode") or "driving").strip().lower()

    if travel_mode not in {"driving", "walking", "bicycling", "transit", "two-wheeler"}:
        return "Choose a supported travel mode: driving, walking, bicycling, transit, or two-wheeler."
    if destination:
        params_for_url = {"api": "1", "destination": destination, "travelmode": travel_mode}
        if origin:
            params_for_url["origin"] = origin
        url = "https://www.google.com/maps/dir/?" + urlencode(params_for_url)
        description = f"directions to {destination}"
    elif query:
        url = "https://www.google.com/maps/search/?" + urlencode({"api": "1", "query": query})
        description = f"search for {query}"
    else:
        return "Provide a place to search for or a destination for directions."

    try:
        opened = webbrowser.open(url, new=2)
    except Exception as exc:
        return outcome.failed("google_maps", f"Google Maps could not be opened ({exc})")
    if not opened:
        return outcome.failed("google_maps", "the browser did not accept the Maps URL")
    return outcome.unverified(
        "google_maps",
        "the browser accepted an open request, but the Maps page was not read back",
        request=description,
        url=url,
    )


PLUGIN = {
    "name": "google_maps",
    "description": (
        "Searches Google Maps for a place or opens directions between an origin "
        "and destination. Does not provide verified live traffic or arrival times."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {"type": "STRING", "description": "Place or business to find"},
            "origin": {"type": "STRING", "description": "Starting place for directions"},
            "destination": {"type": "STRING", "description": "Destination for directions"},
            "travel_mode": {
                "type": "STRING",
                "description": "driving | walking | bicycling | transit | two-wheeler",
            },
        },
        "required": [],
    },
}
