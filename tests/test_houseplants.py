import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from actions import houseplants
from core.action_loader import _validate


class HouseplantTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())
        self.plants_file = self.tmp_dir / "houseplants.json"

    def tearDown(self):
        shutil.rmtree(self.tmp_dir)

    def test_action_is_discovered(self):
        record = _validate(houseplants, "houseplants.py")
        self.assertTrue(record.valid, record.error)

    @patch("actions.houseplants._plants_path")
    def test_add_plant(self, mock_path):
        mock_path.return_value = self.plants_file
        params = {
            "action": "add",
            "name": "Snake Plant",
            "watering_frequency_days": 10,
            "notes": "Low light"
        }
        res = houseplants.houseplants_action(params)
        self.assertIn("status=done", res)
        self.assertIn('name="Snake Plant"', res)
        self.assertIn("added", res)

        data = json.loads(self.plants_file.read_text(encoding="utf-8"))
        self.assertIn("snake_plant", data)
        self.assertEqual(data["snake_plant"]["watering_frequency_days"], 10)

    @patch("actions.houseplants._plants_path")
    def test_list_empty(self, mock_path):
        mock_path.return_value = self.plants_file
        res = houseplants.houseplants_action({"action": "list"})
        self.assertIn("not tracking any houseplants yet", res)

    @patch("actions.houseplants._plants_path")
    @patch("actions.houseplants.datetime")
    def test_list_hydration_status(self, mock_dt, mock_path):
        mock_path.return_value = self.plants_file
        now = datetime(2025, 1, 10, 12, 0, 0)
        mock_dt.now.return_value = now
        mock_dt.fromisoformat = datetime.fromisoformat

        # Setup plants: one hydrated, one overdue, one never watered
        data = {
            "fern": {
                "name": "Fern",
                "watering_frequency_days": 7,
                "last_watered": (now - timedelta(days=2)).isoformat(timespec="seconds")
            },
            "cactus": {
                "name": "Cactus",
                "watering_frequency_days": 7,
                "last_watered": (now - timedelta(days=10)).isoformat(timespec="seconds")
            },
            "lily": {
                "name": "Lily",
                "watering_frequency_days": 3,
                "last_watered": ""
            }
        }
        self.plants_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

        res = houseplants.houseplants_action({"action": "list"})
        self.assertIn("- Fern: every 7 days", res)
        self.assertIn("Hydrated (due in 5.0 days)", res)
        self.assertIn("- Cactus: every 7 days", res)
        self.assertIn("Needs watering (overdue by 3.0 days)", res)
        self.assertIn("- Lily: every 3 days", res)
        self.assertIn("Never watered", res)

    @patch("actions.houseplants._plants_path")
    @patch("actions.houseplants.datetime")
    @patch("core.routines.desktop.engine")
    def test_water_updates_and_reminds(self, mock_engine, mock_dt, mock_path):
        mock_path.return_value = self.plants_file
        now = datetime(2025, 1, 1, 10, 0, 0)
        mock_dt.now.return_value = now
        mock_dt.fromisoformat = datetime.fromisoformat

        mock_eng_inst = MagicMock()
        mock_engine.return_value = mock_eng_inst

        data = {
            "pothos": {
                "name": "Golden Pothos",
                "watering_frequency_days": 5,
                "last_watered": (now - timedelta(days=6)).isoformat(timespec="seconds")
            }
        }
        self.plants_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

        # Water by partial name
        res = houseplants.houseplants_action({"action": "water", "name": "Golden"})
        self.assertIn("status=done", res)
        self.assertIn('name="Golden Pothos"', res)

        # Check JSON updated
        updated_data = json.loads(self.plants_file.read_text(encoding="utf-8"))
        self.assertEqual(updated_data["pothos"]["last_watered"], now.isoformat(timespec="seconds"))

        # Check reminder scheduled
        due_ts = (now + timedelta(days=5)).timestamp()
        mock_eng_inst.add.assert_called_once()
        _, kwargs = mock_eng_inst.add.call_args
        self.assertEqual(kwargs["name"], "Water houseplant: Golden Pothos")
        self.assertEqual(kwargs["trigger"]["rule"]["at_ts"], due_ts)

    @patch("actions.houseplants._plants_path")
    def test_remove_plant(self, mock_path):
        mock_path.return_value = self.plants_file
        self.plants_file.write_text(json.dumps({"basil": {"name": "Basil"}}), encoding="utf-8")

        res = houseplants.houseplants_action({"action": "remove", "name": "basil"})
        self.assertIn("status=done", res)
        self.assertIn("removed=Basil", res)

        data = json.loads(self.plants_file.read_text(encoding="utf-8"))
        self.assertEqual(data, {})

    @patch("actions.houseplants._plants_path")
    def test_invalid_action_and_missing_name(self, mock_path):
        mock_path.return_value = self.plants_file

        res_no_action = houseplants.houseplants_action({"action": "invalid"})
        self.assertIn("status=failed", res_no_action)
        self.assertIn("Unknown action 'invalid'", res_no_action)

        res_add_no_name = houseplants.houseplants_action({"action": "add"})
        self.assertIn("status=failed", res_add_no_name)
        self.assertIn("provide a name", res_add_no_name)


if __name__ == "__main__":
    unittest.main()
