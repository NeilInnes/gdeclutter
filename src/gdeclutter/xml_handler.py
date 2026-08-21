"""Parse and generate Gmail filter XML."""

from __future__ import annotations

import pathlib
import re
from datetime import datetime, timezone
from typing import Iterable
from xml.etree import ElementTree as ET

from gdeclutter import GDeclutterError
from gdeclutter.database import (
    db_session,
    list_managed_rules_for_export,
    replace_filters,
)

ATOM_NS = "http://www.w3.org/2005/Atom"
APPS_NS = "http://schemas.google.com/apps/2006"
MANAGED_MARKER = "GDeclutter_Managed"
MAX_CRITERIA_LEN = 1500

DEFAULT_IMPORT_PATH = pathlib.Path("import") / "mailFilters.xml"
DEFAULT_EXPORT_PATH = pathlib.Path("export") / "mailFilters.xml"

ENTRY_RE = re.compile(r"<entry\b[^>]*>.*?</entry>", re.DOTALL | re.IGNORECASE)

ET.register_namespace("", ATOM_NS)
ET.register_namespace("apps", APPS_NS)


def extract_entries(xml_text: str) -> list[str]:
    """Return raw <entry>…</entry> blobs without re-serializing."""
    return ENTRY_RE.findall(xml_text)


def is_managed_entry(raw_entry: str) -> bool:
    return MANAGED_MARKER in raw_entry


def parse_import(xml_text: str) -> list[tuple[str, int]]:
    entries = extract_entries(xml_text)
    return [(entry, 1 if is_managed_entry(entry) else 0) for entry in entries]


def _prop(parent: ET.Element, name: str, value: str) -> None:
    el = ET.SubElement(parent, f"{{{APPS_NS}}}property")
    el.set("name", name)
    el.set("value", value)


def _new_entry(author_email: str) -> ET.Element:
    entry = ET.Element(f"{{{ATOM_NS}}}entry")
    cat = ET.SubElement(entry, f"{{{ATOM_NS}}}category")
    cat.set("term", "filter")
    title = ET.SubElement(entry, f"{{{ATOM_NS}}}title")
    title.text = "Mail Filter"
    ident = ET.SubElement(entry, f"{{{ATOM_NS}}}id")
    ident.text = "tag:mail.google.com,2008:filter:gdeclutter"
    updated = ET.SubElement(entry, f"{{{ATOM_NS}}}updated")
    updated.text = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content = ET.SubElement(entry, f"{{{ATOM_NS}}}content")
    content.text = ""
    return entry


def _entry_xml(entry: ET.Element) -> str:
    raw = ET.tostring(entry, encoding="unicode")
    # ElementTree may emit a default ns prefix; Gmail accepts this Atom form.
    return raw


def _label_for(scope: str, email_address: str, domain: str) -> str:
    if scope == "domain":
        ident = domain or email_address.lstrip("@")
    else:
        ident = email_address
    return f"GDeclutter/{ident}"


def _from_value(scope: str, email_address: str, domain: str) -> str:
    if scope == "domain":
        return domain or email_address.lstrip("@")
    return email_address


def _build_label_entry(from_value: str, label: str, archive: bool, author_email: str) -> str:
    entry = _new_entry(author_email)
    _prop(entry, "from", from_value)
    _prop(entry, "doesNotHaveTheWord", f"{{{MANAGED_MARKER}}}")
    _prop(entry, "label", label)
    if archive:
        _prop(entry, "shouldArchive", "true")
    _prop(entry, "shouldAlways", "true")
    _prop(entry, "sizeOperator", "s_sl")
    _prop(entry, "sizeUnit", "s_smb")
    return _entry_xml(entry)


def batch_from_values(addresses: list[str], extra_len: int = 0) -> list[str]:
    """Split from: addresses into chunks under MAX_CRITERIA_LEN."""
    if not addresses:
        return []
    # Gmail 'from' property holds "a@x.com OR b@y.com"
    overhead = extra_len
    batches: list[list[str]] = []
    current: list[str] = []
    current_len = 0
    for addr in addresses:
        piece = addr if not current else f" OR {addr}"
        if current and current_len + len(piece) + overhead > MAX_CRITERIA_LEN:
            batches.append(current)
            current = [addr]
            current_len = len(addr)
        else:
            current.append(addr)
            current_len += len(piece)
    if current:
        batches.append(current)
    return [" OR ".join(batch) for batch in batches]


def _build_delete_entry(from_value: str, author_email: str) -> str:
    entry = _new_entry(author_email)
    _prop(entry, "from", from_value)
    _prop(entry, "doesNotHaveTheWord", f"{{{MANAGED_MARKER}}}")
    _prop(entry, "shouldTrash", "true")
    _prop(entry, "shouldAlways", "true")
    _prop(entry, "sizeOperator", "s_sl")
    _prop(entry, "sizeUnit", "s_smb")
    return _entry_xml(entry)


def generate_managed_entries(rules: list[dict], author_email: str) -> list[str]:
    entries: list[str] = []
    delete_from: list[str] = []

    for rule in rules:
        action = rule["action"]
        scope = rule["rule_scope"]
        email_address = rule["email_address"]
        domain = rule["domain"]
        from_value = _from_value(scope, email_address, domain)
        label = _label_for(scope, email_address, domain)
        if action == "L":
            entries.append(_build_label_entry(from_value, label, archive=False, author_email=author_email))
        elif action == "A":
            entries.append(_build_label_entry(from_value, label, archive=True, author_email=author_email))
        elif action == "D":
            delete_from.append(from_value)

    marker_overhead = len(f"doesNotHaveTheWord={{{MANAGED_MARKER}}}")
    for chunk in batch_from_values(delete_from, extra_len=marker_overhead):
        entries.append(_build_delete_entry(chunk, author_email))
    return entries


def wrap_feed(entry_xmls: Iterable[str], author_email: str, author_name: str = "GDeclutter") -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = "\n".join(entry_xmls)
    return (
        "<?xml version='1.0' encoding='UTF-8'?>\n"
        f"<feed xmlns='{ATOM_NS}' xmlns:apps='{APPS_NS}'>\n"
        "  <title>Mail Filters</title>\n"
        "  <id>tag:mail.google.com,2008:filters:gdeclutter</id>\n"
        f"  <updated>{now}</updated>\n"
        "  <author>\n"
        f"    <name>{_xml_escape(author_name)}</name>\n"
        f"    <email>{_xml_escape(author_email)}</email>\n"
        "  </author>\n"
        f"{body}\n"
        "</feed>\n"
    )


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("'", "&apos;")
        .replace('"', "&quot;")
    )


def build_export_xml(conn, author_email: str) -> str:
    """Build a Gmail filter XML containing only GDeclutter-managed rules."""
    rules = list_managed_rules_for_export(conn)
    managed = generate_managed_entries(rules, author_email)
    return wrap_feed(managed, author_email)


GMAIL_IMPORT_HINT = (
    "In Gmail, delete any existing filters that mention {GDeclutter_Managed}, then:\n"
    "See all settings → Filters and Blocked Addresses → Import filters.\n"
    "Select the GDeclutter filters, and tick \"Apply new filters to existing email\" "
    "(recommended so current mail is labelled, archived, or deleted too)."
)


def ensure_io_dirs() -> None:
    """Create the import/ and export/ folders next to where GDeclutter is run."""
    DEFAULT_IMPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_EXPORT_PATH.parent.mkdir(parents=True, exist_ok=True)


def import_from_path(path: pathlib.Path) -> tuple[int, int]:
    """Import a Gmail filter XML file. Returns (total_entries, managed_count)."""
    if not path.is_file():
        raise GDeclutterError(
            f"Could not find filter export {path}.",
            "Place the Gmail XML export at import/mailFilters.xml, or enter another path.\n"
            "In Gmail: See all settings → Filters and Blocked Addresses → Export.",
        )
    try:
        xml_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GDeclutterError(
            f"Could not read {path}.",
            "Check the path and file permissions, then try again.",
        ) from exc
    entries = parse_import(xml_text)
    if not entries:
        raise GDeclutterError(
            "No filter entries were found in that file.",
            "In Gmail: See all settings → Filters and Blocked Addresses → Export, then pass that XML file.",
        )
    with db_session() as conn:
        replace_filters(conn, entries)
    managed = sum(flag for _, flag in entries)
    return len(entries), managed


def export_to_path(path: pathlib.Path, author_email: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with db_session() as conn:
        xml_text = build_export_xml(conn, author_email)
    try:
        path.write_text(xml_text, encoding="utf-8")
    except OSError as exc:
        raise GDeclutterError(
            f"Could not write {path}.",
            "Choose a writable path and try again.",
        ) from exc
