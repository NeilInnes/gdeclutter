import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter import GDeclutterError
from gdeclutter.database import db_session, init_db, list_analysis_rows, replace_filters, set_rule
from gdeclutter.xml_handler import (
    DEFAULT_EXPORT_PATH,
    DEFAULT_IMPORT_PATH,
    MANAGED_MARKER,
    batch_from_values,
    build_export_xml,
    ensure_io_dirs,
    extract_entries,
    export_to_path,
    generate_managed_entries,
    import_from_path,
    is_managed_entry,
    parse_import,
    rules_from_managed_entries,
)
import gdeclutter.database as database

UNMANAGED = (
    "<entry>\n"
    "    <category term='filter'></category>\n"
    "    <apps:property name='from' value='keep@example.com'/>\n"
    "    <apps:property name='label' value='KeepMe'/>\n"
    "  </entry>"
)

MANAGED = (
    "<entry>"
    "<apps:property name='from' value='spam@x.com'/>"
    f"<apps:property name='doesNotHaveTheWord' value='{{{MANAGED_MARKER}}}'/>"
    "<apps:property name='shouldTrash' value='true'/>"
    "</entry>"
)

SAMPLE_XML = f"""<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns='http://www.w3.org/2005/Atom' xmlns:apps='http://schemas.google.com/apps/2006'>
  <title>Mail Filters</title>
  {UNMANAGED}
  {MANAGED}
</feed>
"""


class XmlTests(unittest.TestCase):
    def test_extract_and_detect(self) -> None:
        entries = extract_entries(SAMPLE_XML)
        self.assertEqual(len(entries), 2)
        parsed = parse_import(SAMPLE_XML)
        self.assertEqual(parsed[0][1], 0)
        self.assertEqual(parsed[1][1], 1)
        self.assertTrue(is_managed_entry(MANAGED))
        self.assertFalse(is_managed_entry(UNMANAGED))
        self.assertIn("keep@example.com", parsed[0][0])

    def test_export_requires_rules(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "data.db"
        orig = database.DB_PATH
        database.DB_PATH = db_path
        self.addCleanup(lambda: setattr(database, "DB_PATH", orig))
        init_db()
        out = Path(tmp.name) / "mailFilters.xml"
        with self.assertRaises(GDeclutterError) as raised:
            export_to_path(out, "user@gmail.com")
        self.assertIn("No rules yet", str(raised.exception))
        self.assertFalse(out.exists())

    def test_export_only_managed_rules(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "data.db"
        orig = database.DB_PATH
        database.DB_PATH = db_path
        self.addCleanup(lambda: setattr(database, "DB_PATH", orig))
        init_db()
        with db_session() as conn:
            replace_filters(conn, parse_import(SAMPLE_XML))
            set_rule(conn, scope="email", identifier="news@shop.com", action="L")
            xml = build_export_xml(conn, "user@gmail.com")
        self.assertNotIn("keep@example.com", xml)
        self.assertNotIn(UNMANAGED, xml)
        self.assertIn("GDeclutter/news@shop.com", xml)
        self.assertIn(MANAGED_MARKER, xml)
        self.assertIn("shouldAlways", xml)
        self.assertNotIn("spam@x.com", xml)

    def test_label_archive_delete_generation(self) -> None:
        rules = [
            {"action": "L", "rule_scope": "email", "email_address": "a@x.com", "domain": "x.com"},
            {"action": "A", "rule_scope": "primary", "email_address": "@@y.com", "domain": "y.com", "primary_domain": "y.com"},
            {"action": "D", "rule_scope": "email", "email_address": "d1@z.com", "domain": "z.com"},
            {"action": "D", "rule_scope": "email", "email_address": "d2@z.com", "domain": "z.com"},
        ]
        entries = generate_managed_entries(rules, "user@gmail.com")
        joined = "\n".join(entries)
        self.assertIn("GDeclutter/a@x.com", joined)
        self.assertIn("GDeclutter/y.com", joined)
        self.assertIn('name="shouldArchive"', joined)
        self.assertIn('name="shouldTrash"', joined)
        self.assertIn("d1@z.com OR d2@z.com", joined)
        self.assertIn(f"{{{MANAGED_MARKER}}}", joined)
        ids = re.findall(r"filter:gdeclutter:([a-f0-9]+)", joined)
        self.assertGreaterEqual(len(ids), 2)
        self.assertEqual(len(ids), len(set(ids)))

    def test_export_escapes_ampersand(self) -> None:
        rules = [
            {
                "action": "L",
                "rule_scope": "email",
                "email_address": "a&b@x.com",
                "domain": "x.com",
            }
        ]
        joined = "\n".join(generate_managed_entries(rules, "user@gmail.com"))
        self.assertIn("a&amp;b@x.com", joined)
        self.assertNotIn('value="a&b@x.com"', joined)

    def test_rules_from_managed_entries(self) -> None:
        rules = [
            {"action": "L", "rule_scope": "email", "email_address": "a@x.com", "domain": "x.com"},
            {"action": "A", "rule_scope": "primary", "email_address": "@@y.com", "domain": "y.com", "primary_domain": "y.com"},
            {"action": "D", "rule_scope": "email", "email_address": "d1@z.com", "domain": "z.com"},
            {"action": "D", "rule_scope": "email", "email_address": "d2@z.com", "domain": "z.com"},
        ]
        entries = generate_managed_entries(rules, "user@gmail.com")
        restored = {(scope, ident, action) for scope, ident, action in rules_from_managed_entries(entries)}
        self.assertIn(("email", "a@x.com", "L"), restored)
        self.assertIn(("primary", "y.com", "A"), restored)
        self.assertIn(("email", "d1@z.com", "D"), restored)
        self.assertIn(("email", "d2@z.com", "D"), restored)
        self.assertEqual(len(restored), 4)

    def test_import_populates_rules(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "data.db"
        orig = database.DB_PATH
        database.DB_PATH = db_path
        self.addCleanup(lambda: setattr(database, "DB_PATH", orig))
        init_db()
        xml_path = Path(tmp.name) / "mailFilters.xml"
        rules = [
            {"action": "L", "rule_scope": "email", "email_address": "news@shop.com", "domain": "shop.com"},
            {"action": "D", "rule_scope": "email", "email_address": "spam@x.com", "domain": "x.com"},
        ]
        xml_path.write_text(
            f"<?xml version='1.0' encoding='UTF-8'?>\n"
            f"<feed xmlns='http://www.w3.org/2005/Atom' xmlns:apps='http://schemas.google.com/apps/2006'>\n"
            f"{UNMANAGED}\n"
            + "\n".join(generate_managed_entries(rules, "user@gmail.com"))
            + "\n</feed>\n",
            encoding="utf-8",
        )
        total, managed, restored = import_from_path(xml_path)
        self.assertEqual(total, 3)
        self.assertEqual(managed, 2)
        self.assertEqual(restored, 2)
        with db_session() as conn:
            rows = list_analysis_rows(conn, view="email", minimum=0, months=0, rules_only=True)
            by_sender = {row["sender"]: row["rule"] for row in rows}
            self.assertEqual(by_sender["news@shop.com"], "L")
            self.assertEqual(by_sender["spam@x.com"], "D")

    def test_import_replaces_stale_rules(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "data.db"
        orig = database.DB_PATH
        database.DB_PATH = db_path
        self.addCleanup(lambda: setattr(database, "DB_PATH", orig))
        init_db()

        def write_rules(path: Path, rules: list[dict]) -> None:
            path.write_text(
                "<?xml version='1.0' encoding='UTF-8'?>\n"
                "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:apps='http://schemas.google.com/apps/2006'>\n"
                + "\n".join(generate_managed_entries(rules, "user@gmail.com"))
                + "\n</feed>\n",
                encoding="utf-8",
            )

        first = Path(tmp.name) / "first.xml"
        second = Path(tmp.name) / "second.xml"
        write_rules(
            first,
            [
                {"action": "L", "rule_scope": "email", "email_address": "keep@x.com", "domain": "x.com"},
                {"action": "D", "rule_scope": "email", "email_address": "gone@x.com", "domain": "x.com"},
            ],
        )
        write_rules(
            second,
            [
                {"action": "A", "rule_scope": "email", "email_address": "keep@x.com", "domain": "x.com"},
            ],
        )
        import_from_path(first)
        import_from_path(second)
        with db_session() as conn:
            rows = list_analysis_rows(conn, view="email", minimum=0, months=0, rules_only=True)
            by_sender = {row["sender"]: row["rule"] for row in rows}
        self.assertEqual(by_sender, {"keep@x.com": "A"})

    def test_primary_and_actual_roundtrip(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "data.db"
        orig = database.DB_PATH
        database.DB_PATH = db_path
        self.addCleanup(lambda: setattr(database, "DB_PATH", orig))
        init_db()
        rules = [
            {
                "action": "L",
                "rule_scope": "primary",
                "email_address": "@@shop.com",
                "domain": "shop.com",
                "primary_domain": "shop.com",
            },
            {
                "action": "A",
                "rule_scope": "actual",
                "email_address": "@mail.other.com",
                "domain": "mail.other.com",
                "primary_domain": "other.com",
            },
            {
                "action": "D",
                "rule_scope": "email",
                "email_address": "spam@x.com",
                "domain": "x.com",
                "primary_domain": "x.com",
            },
        ]
        entries = generate_managed_entries(rules, "user@gmail.com")
        joined = "\n".join(entries)
        self.assertIn('name="from" value="shop.com"', joined)
        self.assertIn('name="from" value="mail.other.com"', joined)
        restored = set(rules_from_managed_entries(entries))
        self.assertIn(("primary", "shop.com", "L"), restored)
        self.assertIn(("actual", "mail.other.com", "A"), restored)
        self.assertIn(("email", "spam@x.com", "D"), restored)

        xml_path = Path(tmp.name) / "mailFilters.xml"
        xml_path.write_text(
            "<?xml version='1.0' encoding='UTF-8'?>\n"
            "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:apps='http://schemas.google.com/apps/2006'>\n"
            + "\n".join(entries)
            + "\n</feed>\n",
            encoding="utf-8",
        )
        import_from_path(xml_path)
        with db_session() as conn:
            rows = list_analysis_rows(conn, view="all", minimum=0, months=0, rules_only=True)
            by_key = {(row["scope"], row["sender"]): row["rule"] for row in rows}
        self.assertEqual(by_key[("primary", "shop.com")], "L")
        self.assertEqual(by_key[("actual", "mail.other.com")], "A")
        self.assertEqual(by_key[("email", "spam@x.com")], "D")

    def test_gmail_style_managed_delete(self) -> None:
        restored = rules_from_managed_entries([MANAGED])
        self.assertEqual(restored, [("email", "spam@x.com", "D")])

    def test_delete_batching(self) -> None:
        addresses = [f"user{i}@verylong-example-domain-{i}.com" for i in range(80)]
        batches = batch_from_values(addresses, extra_len=40)
        self.assertGreater(len(batches), 1)
        for batch in batches:
            self.assertLessEqual(len(batch) + 40, 1500)
            self.assertIn(" OR ", batch)

    def test_default_io_paths(self) -> None:
        self.assertEqual(DEFAULT_IMPORT_PATH, Path("import") / "mailFilters.xml")
        self.assertEqual(DEFAULT_EXPORT_PATH, Path("export") / "mailFilters.xml")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        original = Path.cwd()
        try:
            os.chdir(tmp.name)
            ensure_io_dirs()
            self.assertTrue((Path(tmp.name) / "import").is_dir())
            self.assertTrue((Path(tmp.name) / "export").is_dir())
        finally:
            os.chdir(original)


if __name__ == "__main__":
    unittest.main()
