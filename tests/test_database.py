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
    list_overlapping_rules,
    record_message,
    replace_filters,
    reset_db,
    reset_index,
    reset_index_counts,
    reset_rules,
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
            emails = list_analysis_rows(conn, view="email", minimum=1, months=1)
            senders = {row["sender"]: row for row in emails}
            self.assertEqual(senders["news@shop.com"]["count_1m"], 2)
            self.assertEqual(senders["news@shop.com"]["count_all"], 2)
            self.assertNotIn("rare@other.com", senders)

            all_time = list_analysis_rows(conn, view="email", minimum=1, months=0)
            senders = {row["sender"]: row for row in all_time}
            self.assertEqual(senders["rare@other.com"]["count_all"], 1)

            actuals = list_analysis_rows(conn, view="actual", minimum=1, months=1)
            by_actual = {row["sender"]: row for row in actuals}
            self.assertEqual(by_actual["shop.com"]["count_1m"], 3)

            primaries = list_analysis_rows(conn, view="primary", minimum=1, months=1)
            by_primary = {row["sender"]: row for row in primaries}
            self.assertEqual(by_primary["shop.com"]["count_1m"], 3)

    def test_email_and_primary_rules(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "a@shop.com", "shop.com", now)
            set_rule(conn, scope="email", identifier="a@shop.com", action="L")
            emails = list_analysis_rows(conn, view="email", minimum=1, months=0)
            self.assertEqual(emails[0]["rule"], "L")
            self.assertFalse(emails[0]["covered"])
            set_rule(conn, scope="email", identifier="a@shop.com", action="-")
            emails = list_analysis_rows(conn, view="email", minimum=1, months=0)
            self.assertEqual(emails[0]["rule"], "-")
            set_rule(conn, scope="primary", identifier="shop.com", action="D")
            primaries = list_analysis_rows(conn, view="primary", minimum=1, months=0)
            emails = list_analysis_rows(conn, view="email", minimum=1, months=0)
            self.assertEqual(primaries[0]["rule"], "D")
            self.assertTrue(emails[0]["covered"])
            rules_only = list_analysis_rows(conn, view="primary", minimum=0, months=0, rules_only=True)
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

    def test_reset_index_keeps_rules_and_config(self) -> None:
        from gdeclutter.config import set_uid
        from gdeclutter.database import count_filters, count_rules

        set_value("email", "user@gmail.com")
        set_value("app_password", "secretpass")
        set_value("pref_min_emails", "3")
        set_uid("INBOX", 99)
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "news@shop.com", "shop.com", now)
            set_rule(conn, scope="email", identifier="news@shop.com", action="L")
            replace_filters(conn, [("<entry>keep</entry>", 0)])
            self.assertGreater(count_rules(conn), 0)

        reset_index()
        seed_defaults()

        self.assertEqual(get_value("email"), "user@gmail.com")
        self.assertEqual(get_value("app_password"), "secretpass")
        self.assertEqual(get_value("pref_min_emails"), "3")
        self.assertEqual(get_value("state_uid_INBOX"), "")
        self.assertFalse(has_indexed())
        with db_session() as conn:
            self.assertEqual(count_rules(conn), 1)
            total, _ = count_filters(conn)
            self.assertEqual(total, 1)
            rows = list_analysis_rows(conn, view="email", minimum=0, months=0, rules_only=True)
            self.assertEqual(rows[0]["sender"], "news@shop.com")
            self.assertEqual(rows[0]["rule"], "L")

    def test_reset_rules_keeps_index_and_config(self) -> None:
        from gdeclutter.config import set_uid
        from gdeclutter.database import count_filters, count_rules, count_senders

        set_value("email", "user@gmail.com")
        set_uid("INBOX", 99)
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "news@shop.com", "shop.com", now)
            set_rule(conn, scope="email", identifier="news@shop.com", action="L")
            replace_filters(conn, [("<entry>keep</entry>", 0)])

        reset_rules()

        self.assertEqual(get_value("email"), "user@gmail.com")
        self.assertEqual(get_value("state_uid_INBOX"), "99")
        self.assertTrue(has_indexed())
        with db_session() as conn:
            self.assertEqual(count_rules(conn), 0)
            total, _ = count_filters(conn)
            self.assertEqual(total, 0)
            self.assertGreater(count_senders(conn), 0)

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
            rows = list_analysis_rows(conn, view="email", minimum=10, months=0)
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
            rows = list_analysis_rows(conn, view="email", minimum=0, months=0, rules_only=True)
        self.assertEqual(rows[0]["sender"], "news@shop.com")
        self.assertEqual(rows[0]["rule"], "A")

    def test_password_spaces_stripped(self) -> None:
        set_value("app_password", "abcd efgh ijkl mnop")
        self.assertEqual(get_value("app_password"), "abcdefghijklmnop")

    def test_subdomain_views_and_coverage(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "a@mail.shop.com", "mail.shop.com", now)
            record_message(conn, "b@spam.mail.shop.com", "spam.mail.shop.com", now)
            set_rule(conn, scope="primary", identifier="shop.com", action="L")
            primaries = list_analysis_rows(conn, view="primary", minimum=1, months=0)
            actuals = list_analysis_rows(conn, view="actual", minimum=1, months=0)
            emails = list_analysis_rows(conn, view="email", minimum=1, months=0)
        self.assertEqual(primaries[0]["sender"], "shop.com")
        self.assertEqual(primaries[0]["count_all"], 2)
        self.assertTrue(all(row["covered"] for row in actuals))
        self.assertTrue(all(row["covered"] for row in emails))
        self.assertEqual({row["sender"] for row in actuals}, {"mail.shop.com", "spam.mail.shop.com"})

    def test_has_child_rules_flag(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "a@mail.shop.com", "mail.shop.com", now)
            record_message(conn, "b@other.com", "other.com", now)
            set_rule(conn, scope="email", identifier="a@mail.shop.com", action="L")
            primaries = {row["sender"]: row for row in list_analysis_rows(conn, view="primary", minimum=1, months=0)}
            actuals = {row["sender"]: row for row in list_analysis_rows(conn, view="actual", minimum=1, months=0)}
        self.assertTrue(primaries["shop.com"]["has_child_rules"])
        self.assertFalse(primaries["other.com"]["has_child_rules"])
        self.assertTrue(actuals["mail.shop.com"]["has_child_rules"])
        self.assertFalse(actuals["other.com"]["has_child_rules"])

    def test_primary_rule_deletes_child_rules(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "a@mail.shop.com", "mail.shop.com", now)
            set_rule(conn, scope="actual", identifier="mail.shop.com", action="A")
            set_rule(conn, scope="email", identifier="a@mail.shop.com", action="D")
            overlaps = list_overlapping_rules(conn, "primary", "shop.com")
            self.assertEqual({item["scope"] for item in overlaps}, {"actual", "email"})
            set_rule(conn, scope="primary", identifier="shop.com", action="L")
            all_rules = list_analysis_rows(conn, view="all", minimum=0, months=0, rules_only=True)
        self.assertEqual([(row["scope"], row["sender"], row["rule"]) for row in all_rules], [
            ("primary", "shop.com", "L"),
        ])

    def test_actual_rule_deletes_email_rules(self) -> None:
        now = datetime.now()
        with db_session() as conn:
            record_message(conn, "a@mail.shop.com", "mail.shop.com", now)
            set_rule(conn, scope="email", identifier="a@mail.shop.com", action="D")
            set_rule(conn, scope="actual", identifier="mail.shop.com", action="A")
            emails = list_analysis_rows(conn, view="email", minimum=0, months=0)
            actuals = list_analysis_rows(conn, view="actual", minimum=0, months=0, rules_only=True)
        self.assertEqual(emails[0]["rule"], "-")
        self.assertTrue(emails[0]["covered"])
        self.assertEqual(actuals[0]["rule"], "A")

    def test_migrates_old_domain_rules(self) -> None:
        import sqlite3

        reset_db()
        conn = sqlite3.connect(self.db_path)
        conn.executescript(
            """
            CREATE TABLE senders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email_address TEXT UNIQUE NOT NULL,
                domain TEXT NOT NULL,
                last_seen DATETIME
            );
            CREATE TABLE rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                rule_scope TEXT CHECK(rule_scope IN ('email', 'domain')) NOT NULL,
                action TEXT CHECK(action IN ('L', 'A', 'D')) NOT NULL,
                FOREIGN KEY (sender_id) REFERENCES senders(id) ON DELETE CASCADE
            );
            CREATE TABLE monthly_stats (
                sender_id INTEGER NOT NULL,
                year_month TEXT NOT NULL,
                email_count INTEGER DEFAULT 1,
                PRIMARY KEY (sender_id, year_month)
            );
            CREATE TABLE config_state (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE filters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                raw_xml_entry TEXT NOT NULL,
                is_gdeclutter INTEGER CHECK(is_gdeclutter IN (0, 1)) NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO senders (email_address, domain) VALUES (?, ?)",
            ("a@mail.shop.com", "mail.shop.com"),
        )
        conn.execute(
            "INSERT INTO senders (email_address, domain) VALUES (?, ?)",
            ("@mail.shop.com", "mail.shop.com"),
        )
        conn.execute(
            "INSERT INTO senders (email_address, domain) VALUES (?, ?)",
            ("@other.com", "other.com"),
        )
        mail_id = conn.execute(
            "SELECT id FROM senders WHERE email_address = '@mail.shop.com'"
        ).fetchone()[0]
        other_id = conn.execute(
            "SELECT id FROM senders WHERE email_address = '@other.com'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO rules (sender_id, rule_scope, action) VALUES (?, 'domain', 'A')",
            (mail_id,),
        )
        conn.execute(
            "INSERT INTO rules (sender_id, rule_scope, action) VALUES (?, 'domain', 'L')",
            (other_id,),
        )
        conn.commit()
        conn.close()

        init_db()
        with db_session() as conn:
            rows = list_analysis_rows(conn, view="all", minimum=0, months=0, rules_only=True)
            by_key = {(row["scope"], row["sender"]): row["rule"] for row in rows}
        self.assertEqual(by_key[("actual", "mail.shop.com")], "A")
        self.assertEqual(by_key[("primary", "other.com")], "L")


if __name__ == "__main__":
    unittest.main()
