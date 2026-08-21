import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.domains import actual_domain, primary_domain


class DomainTests(unittest.TestCase):
    def test_actual_and_primary_from_email(self) -> None:
        addr = "someone@spam.mail.mydomain.com"
        self.assertEqual(actual_domain(addr), "spam.mail.mydomain.com")
        self.assertEqual(primary_domain(addr), "mydomain.com")

    def test_third_and_fourth_level_hosts(self) -> None:
        self.assertEqual(actual_domain("mail.mydomain.com"), "mail.mydomain.com")
        self.assertEqual(primary_domain("mail.mydomain.com"), "mydomain.com")
        self.assertEqual(primary_domain("spam.mail.mydomain.com"), "mydomain.com")

    def test_public_suffix(self) -> None:
        self.assertEqual(primary_domain("foo.bar.co.uk"), "bar.co.uk")
        self.assertEqual(actual_domain("foo.bar.co.uk"), "foo.bar.co.uk")

    def test_normalizes_case_and_host(self) -> None:
        self.assertEqual(actual_domain("FOO@Mail.Example.COM"), "mail.example.com")
        self.assertEqual(primary_domain("FOO@Mail.Example.COM"), "example.com")

    def test_root_host_is_its_own_primary(self) -> None:
        self.assertEqual(primary_domain("mydomain.com"), "mydomain.com")
        self.assertEqual(primary_domain("someone@mydomain.com"), "mydomain.com")

    def test_ip_and_empty_fallback(self) -> None:
        self.assertEqual(primary_domain("1.2.3.4"), "1.2.3.4")
        self.assertEqual(actual_domain(""), "")
        self.assertEqual(primary_domain(""), "")


if __name__ == "__main__":
    unittest.main()
