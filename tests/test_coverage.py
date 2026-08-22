import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.tui.app import row_is_covered


def _email_row(*, covered: bool = True, primary: str = "L", actual: str | None = None) -> dict:
    return {
        "scope": "email",
        "sender": "a@mail.shop.com",
        "domain": "mail.shop.com",
        "primary_domain": "shop.com",
        "covered": covered,
        "parent_primary_rule": primary,
        "parent_actual_rule": actual,
    }


def _actual_row(*, covered: bool = True, primary: str = "L") -> dict:
    return {
        "scope": "actual",
        "sender": "mail.shop.com",
        "domain": "mail.shop.com",
        "primary_domain": "shop.com",
        "covered": covered,
        "parent_primary_rule": primary,
    }


class CoverageTests(unittest.TestCase):
    def test_saved_primary_covers_email_and_actual(self) -> None:
        self.assertTrue(row_is_covered(_email_row()))
        self.assertTrue(row_is_covered(_actual_row()))

    def test_clearing_primary_uncovers_email_before_save(self) -> None:
        pending = {("primary", "shop.com"): "-"}
        self.assertFalse(row_is_covered(_email_row(), pending))
        self.assertFalse(row_is_covered(_actual_row(), pending))

    def test_clearing_primary_still_covered_by_actual(self) -> None:
        pending = {("primary", "shop.com"): "-"}
        row = _email_row(actual="A")
        self.assertTrue(row_is_covered(row, pending))

    def test_pending_primary_covers_email(self) -> None:
        pending = {("primary", "shop.com"): "L"}
        row = _email_row(covered=False, primary=None)
        self.assertTrue(row_is_covered(row, pending))


if __name__ == "__main__":
    unittest.main()
