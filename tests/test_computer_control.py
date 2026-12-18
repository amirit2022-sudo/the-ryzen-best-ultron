import unittest

from actions import computer_control, computer_settings
from core.action_loader import _validate


class ComputerControlTests(unittest.TestCase):
    def test_visible_app_actions_are_available_in_the_tool_schema(self):
        record = _validate(computer_control, "computer_control.py")
        self.assertTrue(record.valid, record.error)

        properties = computer_control.TOOL["parameters"]["properties"]
        actions = properties["action"]["description"]
        self.assertIn("screen_click", actions)
        self.assertIn("drag", actions)
        self.assertTrue({"x1", "y1", "x2", "y2"}.issubset(properties))
        self.assertIn("clear_first", properties)

    def test_system_control_routes_app_specific_ui_to_computer_control(self):
        record = _validate(computer_settings, "computer_settings.py")
        self.assertTrue(record.valid, record.error)
        self.assertIn("Use computer_control", record.description)


if __name__ == "__main__":
    unittest.main()
