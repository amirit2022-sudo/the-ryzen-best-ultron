import json
import unittest
from unittest.mock import MagicMock, patch

from core.plugin_loader import _validate
from plugins import earth_watch


class EarthWatchTests(unittest.TestCase):
    def test_plugin_matches_jarvis_loader_contract(self):
        record = _validate(earth_watch, "earth_watch.py")
        self.assertTrue(record.valid, record.error)

    def test_run_reports_earthquake_data(self):
        payload = {
            "features": [{
                "properties": {
                    "mag": 5.2,
                    "place": "12 km north of Example City",
                    "time": 1_800_000_000_000,
                    "url": "https://earthquake.usgs.gov/example",
                }
            }]
        }
        with patch.object(earth_watch, "_fetch_events", return_value=payload) as fetch:
            result = earth_watch.run({"days": 3, "minimum_magnitude": 5, "limit": 2})

        fetch.assert_called_once_with(3, 5.0, 2)
        self.assertIn("USGS reports 1 recent earthquake", result)
        self.assertIn("Magnitude 5.2, 12 km north of Example City", result)
        self.assertIn("https://earthquake.usgs.gov/example", result)

    def test_rejects_invalid_range_without_fetching(self):
        with patch.object(earth_watch, "_fetch_events") as fetch:
            result = earth_watch.run({"days": 31})

        self.assertIn("Days must be a whole number from 1 to 30", result)
        fetch.assert_not_called()

    def test_fetch_uses_usgs_query_and_timeout(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"features": []}).encode()
        with patch("urllib.request.urlopen", return_value=response) as urlopen:
            result = earth_watch._fetch_events(2, 4.5, 3)

        self.assertEqual(result, {"features": []})
        request = urlopen.call_args.args[0]
        self.assertIn("format=geojson", request.full_url)
        self.assertIn("limit=3", request.full_url)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 12)


if __name__ == "__main__":
    unittest.main()
