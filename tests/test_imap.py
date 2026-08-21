import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter import GDeclutterError
from gdeclutter.imap import (
    FETCH_BATCH_SIZE,
    _parse_fetch_headers,
    parse_date_header,
    parse_from_header,
    parse_list_folders,
    resolve_folder_names,
    since_imap_date,
)


class ImapTests(unittest.TestCase):
    def test_parse_from_header(self) -> None:
        addr, domain = parse_from_header("Shop News <News@Shop.COM>")
        self.assertEqual(addr, "news@shop.com")
        self.assertEqual(domain, "shop.com")
        addr, domain = parse_from_header("not-an-email")
        self.assertEqual(addr, "")
        self.assertEqual(domain, "")

    def test_parse_date_header(self) -> None:
        dt = parse_date_header("Fri, 21 Aug 2026 12:00:00 +0000")
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.month, 8)
        self.assertEqual(dt.day, 21)
        self.assertIsNone(parse_date_header("not a date"))
        self.assertIsNone(parse_date_header(""))

    def test_since_imap_date(self) -> None:
        self.assertEqual(since_imap_date(3, date(2026, 8, 21)), "01-Jun-2026")
        self.assertEqual(since_imap_date(1, date(2026, 8, 21)), "01-Aug-2026")
        self.assertIsNone(since_imap_date(0, date(2026, 8, 21)))

    def test_resolve_folder_names(self) -> None:
        listed = ["INBOX", "[Gmail]/All Mail", "[Gmail]/Trash"]
        self.assertEqual(resolve_folder_names(listed, archive=False, deleted=False), ["INBOX"])
        self.assertEqual(resolve_folder_names(listed, archive=True, deleted=False), ["[Gmail]/All Mail"])
        self.assertEqual(
            resolve_folder_names(listed, archive=True, deleted=True),
            ["[Gmail]/All Mail", "[Gmail]/Trash"],
        )
        bin_listed = ["INBOX", "[Gmail]/Bin"]
        self.assertEqual(
            resolve_folder_names(bin_listed, archive=False, deleted=True),
            ["INBOX", "[Gmail]/Bin"],
        )

    def test_missing_all_mail(self) -> None:
        with self.assertRaises(GDeclutterError):
            resolve_folder_names(["INBOX"], archive=True, deleted=False)

    def test_parse_list_folders(self) -> None:
        imap = SimpleNamespace(
            list=lambda: (
                "OK",
                [
                    b'(\\HasNoChildren) "/" "INBOX"',
                    b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"',
                    b'(\\Trash \\HasNoChildren) "/" "[Gmail]/Trash"',
                ],
            )
        )
        folders = parse_list_folders(imap)
        self.assertEqual(folders, ["INBOX", "[Gmail]/All Mail", "[Gmail]/Trash"])

    def test_batch_size_default(self) -> None:
        self.assertEqual(FETCH_BATCH_SIZE, 100)

    def test_parse_fetch_headers_batch(self) -> None:
        data = [
            (
                b"1 (UID 101 BODY[HEADER.FIELDS (FROM DATE)] {40}",
                b"From: News <news@shop.com>\r\nDate: Fri, 21 Aug 2026 12:00:00 +0000\r\n\r\n",
            ),
            b")",
            (
                b"2 (UID 102 BODY[HEADER.FIELDS (FROM DATE)] {28}",
                b"From: deals@shop.com\r\n\r\n",
            ),
            b")",
        ]
        parsed = _parse_fetch_headers(data)
        self.assertEqual(parsed[101][0], "News <news@shop.com>")
        self.assertIn("21 Aug 2026", parsed[101][1])
        self.assertEqual(parsed[102][0], "deals@shop.com")
        self.assertEqual(parsed[102][1], "")

    def test_batch_retries_missing_uids(self) -> None:
        from gdeclutter.imap import _fetch_headers_batch

        calls: list[str] = []

        def uid(cmd, uid_set, _spec):
            calls.append(uid_set)
            if "," in uid_set:
                return (
                    "OK",
                    [
                        (
                            b"1 (UID 101 BODY[HEADER.FIELDS (FROM DATE)] {20}",
                            b"From: a@x.com\r\n\r\n",
                        )
                    ],
                )
            return (
                "OK",
                [
                    (
                        f"1 (UID {uid_set} BODY[HEADER.FIELDS (FROM DATE)] {{20}}".encode(),
                        b"From: b@y.com\r\n\r\n",
                    )
                ],
            )

        imap = SimpleNamespace(uid=uid)
        result = _fetch_headers_batch(imap, [101, 102])
        self.assertEqual(result[101][0], "a@x.com")
        self.assertEqual(result[102][0], "b@y.com")
        self.assertIn("102", calls)


if __name__ == "__main__":
    unittest.main()
