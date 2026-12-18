import unittest
from unittest.mock import patch

from actions import learn_skill
from core.action_loader import _validate
from providers.schema import budget


class LearnSkillTests(unittest.TestCase):
    def test_action_is_discovered(self):
        record = _validate(learn_skill, "learn_skill.py")
        self.assertTrue(record.valid, record.error)
        self.assertEqual(record.tier, "core")

    def test_skill_learning_survives_a_tight_tool_budget(self):
        declarations = [
            {"name": "unrelated_tool", "description": "Unrelated"},
            {
                "name": learn_skill.TOOL["name"],
                "description": learn_skill.TOOL["description"],
                "parameters": learn_skill.TOOL["parameters"],
                "tier": learn_skill.TOOL["tier"],
                "brief": learn_skill.TOOL["brief"],
            },
        ]

        selected = budget(declarations, max_tools=1)

        self.assertEqual([tool["name"] for tool in selected], ["learn_skill"])

    def test_explicit_skill_request_uses_project_coding_agent(self):
        with patch("actions.dev_agent.dev_agent", return_value="started") as agent:
            result = learn_skill.learn_skill(
                {"description": "Add a safe custom reminder skill"},
                player=object(),
            )

        self.assertEqual(result, "started")
        args, kwargs = agent.call_args
        self.assertEqual(args[0]["mode"], "improve")
        self.assertEqual(args[0]["folder"], str(learn_skill._PROJECT_DIR))
        self.assertIn("Add a safe custom reminder skill", args[0]["description"])
        self.assertIn("human confirmation flow", args[0]["description"])
        self.assertIsNotNone(kwargs["player"])

    def test_empty_request_is_not_sent_to_the_coding_agent(self):
        with patch("actions.dev_agent.dev_agent") as agent:
            result = learn_skill.learn_skill({"description": "  "})

        self.assertIn("Describe the skill", result)
        agent.assert_not_called()


if __name__ == "__main__":
    unittest.main()
