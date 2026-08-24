import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.config import reset_done_message, reset_selection_to_actions


class ResetSelectionTests(unittest.TestCase):
    def test_all_wins(self) -> None:
        self.assertEqual(reset_selection_to_actions(True, True, True), ["all"])
        self.assertEqual(reset_selection_to_actions(False, False, True), ["all"])

    def test_index_and_rules(self) -> None:
        self.assertEqual(reset_selection_to_actions(True, True, False), ["index", "rules"])
        self.assertEqual(reset_selection_to_actions(True, False, False), ["index"])
        self.assertEqual(reset_selection_to_actions(False, True, False), ["rules"])

    def test_requires_at_least_one(self) -> None:
        self.assertEqual(reset_selection_to_actions(False, False, False), [])

    def test_done_messages(self) -> None:
        title, body = reset_done_message(["all"])
        self.assertIn("Reset complete", title)
        self.assertIn("fresh install", body)
        title, body = reset_done_message(["index", "rules"])
        self.assertIn("Index and rules", title)
        self.assertIn("Credentials", body)
