import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.table_sort import (
    default_descending,
    default_sort_column,
    header_label,
    sort_rows,
)


def _row(sender: str, **kwargs) -> dict:
    row = {
        "sender": sender,
        "type": "Email",
        "last_seen": "",
        "count_1m": 0,
        "count_3m": 0,
        "count_6m": 0,
        "count_12m": 0,
        "count_all": 0,
        "rule": "-",
        "has_child_rules": False,
    }
    row.update(kwargs)
    return row


class TableSortTests(unittest.TestCase):
    def test_default_sort_column_matches_window(self) -> None:
        self.assertEqual(default_sort_column(3), "3M")
        self.assertEqual(default_sort_column(0), "All")
        self.assertEqual(default_sort_column(12), "12M")
        self.assertTrue(default_descending("3M"))
        self.assertFalse(default_descending("Sender"))
        self.assertFalse(default_descending("Rule"))

    def test_numeric_column_sorts_as_numbers(self) -> None:
        rows = [
            _row("b@x.com", count_3m=2),
            _row("a@x.com", count_3m=10),
            _row("c@x.com", count_3m=2),
        ]
        descending = [row["sender"] for row in sort_rows(rows, "3M", True)]
        self.assertEqual(descending, ["a@x.com", "b@x.com", "c@x.com"])
        ascending = [row["sender"] for row in sort_rows(rows, "3M", False)]
        self.assertEqual(ascending, ["b@x.com", "c@x.com", "a@x.com"])

    def test_text_column_and_direction_flip(self) -> None:
        rows = [
            _row("zeta@x.com", rule="L"),
            _row("alpha@x.com", rule="D"),
            _row("mid@x.com", rule="A"),
        ]
        senders = [row["sender"] for row in sort_rows(rows, "Sender", False)]
        self.assertEqual(senders, ["alpha@x.com", "mid@x.com", "zeta@x.com"])
        flipped = [row["sender"] for row in sort_rows(rows, "Sender", True)]
        self.assertEqual(flipped, ["zeta@x.com", "mid@x.com", "alpha@x.com"])
        rules = [row["rule"] for row in sort_rows(rows, "Rule", False)]
        self.assertEqual(rules, ["A", "D", "L"])

    def test_header_label_marks_active_column(self) -> None:
        self.assertEqual(header_label("All", "All", True), "All ▼")
        self.assertEqual(header_label("All", "All", False), "All ▲")
        self.assertEqual(header_label("Sender", "All", True), "Sender")
