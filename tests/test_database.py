import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.config import (
    get_value,
    index_recount_required,
    is_configured,
    remember_index_run,
    seed_defaults,
    set_value,
)
from gdeclutter.database import (
    cutoff_year_month,
    db_session,
    has_indexed,
    init_db,
    list_analysis_rows,
    record_message,
    replace_filters,
    reset_db,
    reset_index_counts,
    set_rule,
)
import gdeclutter.database as database


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "data.db"
        self._orig_db = database.DB_PATH
        database.DB_PATH = self.db_path
        init_db()
        seed_defaults()

    def tearDown(self) -> None:
        database.DB_PATH = self._orig_db
        self.tmp.cleanup()

    def test_seed_defaults_do_not_overwrite(self) -> None:
        set_value("email", "user@gmail.com")
        seed_defaults()
        self.assertEqual(get_value("email"), "user@gmail.com")
        self.assertEqual(get_value("pref_index_months"), "12")
        self.assertFalse(is_configured())
        set_value("app_password", "abcd efgh ijkl mnop")
        self.assertEqual(get_value("app_password"), "abcdefghijklmnop")
        self.assertTrue(is_configured())

    def test_record_and_aggregate(self) -> None:
        now = datetime.now().replace(microsecond=0)
        old = now - timedelta(days=400)
        with db_session() as conn:
            record_message(conn, "news@shop.com", "shop.com", now)
            record_message(conn, "news@shop.com", "shop.com", now)
            record_message(conn, "deals@shop.com", "shop.com", now)
            record_message(conn, "rare@other.com", "other.com", old)

        with db_session() as conn:
            emails = list_analysis_rows(conn, domain_view=False, minimum=1, months=1)
            senders = {row["sender"]: row for row in emails}
            self.assertEqual(senders["news@shop.com"]["count_1m"], 2)
            self.assertEqual(senders["news@shop.com"]["count_all"], 2)
            self.assertNotIn("rare@other.com", senders)

            all_time = list_analysis_rows(conn, domain_view=False, minimum=1, months=0)
            senders = {row["sender"]: row for row in all_time}
            self.assertEqual(senders["rare@other.com"]["count_all"], 1)

            domains = list_analysis_rows(conn, domain_view=True, minimum=1, months=1)
            by_domain = {row["sender"]: row for row in domains}
            self.assertEqual(by_domain["shop.com"]["count_1m"], 3)

    def test_email_and_domain_rules(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "a@shop.com", "shop.com", now)
            set_rule(conn, scope="email", identifier="a@shop.com", action="L")
            set_rule(conn, scope="domain", identifier="shop.com", action="D")
            emails = list_analysis_rows(conn, domain_view=False, minimum=1, months=0)
            domains = list_analysis_rows(conn, domain_view=True, minimum=1, months=0)
            self.assertEqual(emails[0]["rule"], "L")
            self.assertEqual(domains[0]["rule"], "D")
            set_rule(conn, scope="email", identifier="a@shop.com", action="-")
            emails = list_analysis_rows(conn, domain_view=False, minimum=1, months=0)
            self.assertEqual(emails[0]["rule"], "-")
            rules_only = list_analysis_rows(conn, domain_view=True, minimum=0, months=0, rules_only=True)
            self.assertEqual(len(rules_only), 1)
            self.assertEqual(rules_only[0]["rule"], "D")

    def test_replace_filters(self) -> None:
        with db_session() as conn:
            replace_filters(conn, [("<entry>keep</entry>", 0), ("<entry>managed</entry>", 1)])
            replace_filters(conn, [("<entry>only</entry>", 0)])
            rows = conn.execute("SELECT raw_xml_entry, is_gdeclutter FROM filters").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["raw_xml_entry"], "<entry>only</entry>")

    def test_cutoff_year_month(self) -> None:
        from datetime import date

        self.assertEqual(cutoff_year_month(1, date(2026, 8, 21)), "2026-08")
        self.assertEqual(cutoff_year_month(3, date(2026, 8, 21)), "2026-06")
        self.assertEqual(cutoff_year_month(12, date(2026, 8, 21)), "2025-09")
        self.assertIsNone(cutoff_year_month(0))

    def test_reset_index_keeps_config(self) -> None:
        from gdeclutter.config import set_uid
        from gdeclutter.database import count_rules, count_senders, reset_index

        set_value("email", "user@gmail.com")
        set_value("app_password", "secretpass")
        set_value("pref_min_emails", "3")
        set_uid("INBOX", 99)
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "news@shop.com", "shop.com", now)
            set_rule(conn, scope="email", identifier="news@shop.com", action="L")
            replace_filters(conn, [("<entry>keep</entry>", 0)])
            self.assertGreater(count_senders(conn), 0)
            self.assertGreater(count_rules(conn), 0)

        reset_index()
        seed_defaults()

        self.assertEqual(get_value("email"), "user@gmail.com")
        self.assertEqual(get_value("app_password"), "secretpass")
        self.assertEqual(get_value("pref_min_emails"), "3")
        self.assertEqual(get_value("state_uid_INBOX"), "")
        with db_session() as conn:
            self.assertEqual(count_senders(conn), 0)
            self.assertEqual(count_rules(conn), 0)
            rows = conn.execute("SELECT raw_xml_entry FROM filters").fetchall()
            self.assertEqual(len(rows), 0)

    def test_reset_db(self) -> None:
        self.assertTrue(self.db_path.exists())
        self.assertTrue(reset_db())
        self.assertFalse(self.db_path.exists())
        self.assertFalse(reset_db())

    def test_has_indexed_uses_monthly_stats(self) -> None:
        self.assertFalse(has_indexed())
        with db_session() as conn:
            set_rule(conn, scope="email", identifier="only@rule.com", action="L")
        self.assertFalse(has_indexed())
        with db_session() as conn:
            record_message(conn, "news@shop.com", "shop.com", datetime.now())
        self.assertTrue(has_indexed())

    def test_analysis_includes_rule_rows_below_minimum(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "rare@x.com", "x.com", now)
            set_rule(conn, scope="email", identifier="rare@x.com", action="L")
            rows = list_analysis_rows(conn, domain_view=False, minimum=10, months=0)
        senders = {row["sender"]: row["rule"] for row in rows}
        self.assertEqual(senders["rare@x.com"], "L")

    def test_index_recount_required(self) -> None:
        self.assertFalse(index_recount_required(12, "inbox"))
        remember_index_run(3, "inbox")
        self.assertFalse(index_recount_required(3, "inbox"))
        self.assertFalse(index_recount_required(1, "inbox"))
        self.assertTrue(index_recount_required(12, "inbox"))
        self.assertTrue(index_recount_required(0, "inbox"))
        self.assertTrue(index_recount_required(3, "archive"))

    def test_reset_index_counts_keeps_rules(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "news@shop.com", "shop.com", now)
            set_rule(conn, scope="email", identifier="news@shop.com", action="A")
        reset_index_counts()
        self.assertFalse(has_indexed())
        with db_session() as conn:
            rows = list_analysis_rows(conn, domain_view=False, minimum=0, months=0, rules_only=True)
        self.assertEqual(rows[0]["sender"], "news@shop.com")
        self.assertEqual(rows[0]["rule"], "A")

    def test_password_spaces_stripped(self) -> None:
        set_value("app_password", "abcd efgh ijkl mnop")
        self.assertEqual(get_value("app_password"), "abcdefghijklmnop")


if __name__ == "__main__":
    unittest.main()
