"""IMAP connection, mailbox traversal, and indexing."""

from __future__ import annotations

import imaplib
import re
import ssl
import certifi
from datetime import date, datetime, timezone
from email.header import decode_header, make_header
from email.parser import HeaderParser
from email.utils import parseaddr, parsedate_to_datetime
from typing import Callable, Iterable, Optional

from gdeclutter import GDeclutterError
from gdeclutter.config import get_login, get_uid, set_uid
from gdeclutter.database import db_session, record_message, _shift_month

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
IMAP_TIMEOUT = 60
BATCH_COMMIT = 50
# UIDs per IMAP FETCH. 100 is conservative for Gmail; try 200–500 if you want more speed.
FETCH_BATCH_SIZE = 100

ProgressFn = Callable[[str, int, int], None]
CancelFn = Callable[[], bool]


class IndexCancelled(GDeclutterError):
    """Raised when the user stops an in-progress index."""

ALL_MAIL_CANDIDATES = ("[Gmail]/All Mail", "[Google Mail]/All Mail")
TRASH_CANDIDATES = ("[Gmail]/Trash", "[Gmail]/Bin", "[Google Mail]/Trash", "[Google Mail]/Bin")


def decode_header_value(value: str) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def parse_from_header(from_value: str) -> tuple[str, str]:
    """Return (email_address, domain) from a From header. Empty strings if unusable."""
    _, addr = parseaddr(decode_header_value(from_value))
    addr = addr.lower().strip()
    if "@" not in addr or addr.startswith("@"):
        return "", ""
    domain = addr.split("@", 1)[1]
    if not domain:
        return "", ""
    return addr, domain


def parse_date_header(date_value: str) -> Optional[datetime]:
    """Parse a Date header. Returns None if missing or unusable."""
    if not date_value or not date_value.strip():
        return None
    try:
        dt = parsedate_to_datetime(date_value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError):
        return None


def since_imap_date(months: int, today: Optional[date] = None) -> Optional[str]:
    """IMAP SINCE date (e.g. 01-Jan-2025) for an N-month window. None if all time."""
    if not months:
        return None
    today = today or date.today()
    start = _shift_month(today.replace(day=1), -(months - 1))
    return start.strftime("%d-%b-%Y")


def resolve_folder_names(listed: Iterable[str], archive: bool, deleted: bool) -> list[str]:
    """Pick IMAP folders to scan. All Mail replaces INBOX to avoid double-counting."""
    names = list(listed)
    folders: list[str] = []

    if archive:
        all_mail = _first_match(names, ALL_MAIL_CANDIDATES)
        if all_mail is None:
            raise GDeclutterError(
                "Could not find Gmail's All Mail folder.",
                "Enable IMAP in Gmail settings (See all settings → Forwarding and POP/IMAP) and try again.",
            )
        folders.append(all_mail)
    else:
        folders.append("INBOX")

    if deleted:
        trash = _first_match(names, TRASH_CANDIDATES)
        if trash is None:
            raise GDeclutterError(
                "Could not find Gmail's Trash/Bin folder.",
                "Enable IMAP in Gmail settings and confirm Deleted Mail is visible to IMAP.",
            )
        folders.append(trash)

    return folders


def _first_match(listed: list[str], candidates: tuple[str, ...]) -> Optional[str]:
    listed_lower = {name.lower(): name for name in listed}
    for candidate in candidates:
        if candidate.lower() in listed_lower:
            return listed_lower[candidate.lower()]
        for name in listed:
            if candidate.split("/")[-1].lower() == name.split("/")[-1].lower() and "gmail" in name.lower():
                return name
    return None


def parse_list_folders(imap: imaplib.IMAP4) -> list[str]:
    typ, data = imap.list()
    if typ != "OK" or not data:
        raise GDeclutterError(
            "Could not list IMAP folders.",
            "Check your connection, then confirm IMAP is enabled in Gmail settings.",
        )
    folders: list[str] = []
    for raw in data:
        if raw is None:
            continue
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        quoted = re.findall(r'"((?:\\.|[^"\\])*)"', line)
        if quoted:
            folders.append(quoted[-1].replace(r"\"", '"'))
        else:
            parts = line.split()
            if parts:
                folders.append(parts[-1])
    return folders


def connect(email_address: str, app_password: str) -> imaplib.IMAP4_SSL:
    try:
        context = ssl.create_default_context(cafile=certifi.where())
        imap = imaplib.IMAP4_SSL(
            IMAP_HOST, IMAP_PORT, ssl_context=context, timeout=IMAP_TIMEOUT
        )
        imap.login(email_address, app_password)
        return imap
    except TimeoutError as e:
        raise GDeclutterError(
            "Timed out connecting to imap.gmail.com.",
            f"Gmail did not respond within {IMAP_TIMEOUT} seconds. Check your network and try again.",
        ) from e
    except imaplib.IMAP4.error as e:
        raise GDeclutterError(
            "Gmail login failed.",
            "Use your Gmail address and a Google App Password (not your normal password).\n"
            "Google only issues App Passwords if 2-Step Verification is on.\n"
            "Create one at https://myaccount.google.com/apppasswords\n"
            "Also enable IMAP: Gmail → See all settings → Forwarding and POP/IMAP.",
        ) from e
    except (OSError, ssl.SSLError) as e:
        raise GDeclutterError(
            "Could not connect to imap.gmail.com.",
            "Check your internet connection and that nothing is blocking port 993.",
        ) from e


def _select_folder(imap: imaplib.IMAP4, folder: str) -> int:
    quoted = f'"{folder}"'
    typ, data = imap.select(quoted, readonly=True)
    if typ != "OK":
        typ, data = imap.select(folder, readonly=True)
    if typ != "OK":
        raise GDeclutterError(
            f"Could not open IMAP folder {folder}.",
            "Enable IMAP in Gmail and confirm the folder is not hidden from IMAP.",
        )
    try:
        return int(data[0])
    except (TypeError, ValueError, IndexError):
        return 0


def _search_uids(imap: imaplib.IMAP4, last_uid: Optional[int], months: int) -> list[int]:
    criteria: list[str] = []
    if last_uid:
        criteria.extend(["UID", f"{last_uid + 1}:*"])
    since = since_imap_date(months)
    if since:
        criteria.extend(["SINCE", since])
    if not criteria:
        criteria = ["ALL"]

    typ, data = imap.uid("SEARCH", *criteria)
    if typ != "OK":
        # Fallback: ALL, then filter UIDs locally
        typ, data = imap.uid("SEARCH", "ALL")
        if typ != "OK":
            return []
    if not data or not data[0]:
        return []
    uids = [int(part) for part in data[0].split() if part.isdigit()]
    if last_uid:
        uids = [uid for uid in uids if uid > last_uid]
    return uids


_UID_IN_FETCH = re.compile(rb"\bUID\s+(\d+)\b", re.IGNORECASE)


def _chunks(values: list[int], size: int) -> Iterable[list[int]]:
    size = max(int(size), 1)
    for i in range(0, len(values), size):
        yield values[i : i + size]


def _headers_from_raw(raw: object) -> tuple[str, str]:
    if isinstance(raw, (bytes, bytearray)):
        text = bytes(raw).decode("utf-8", errors="replace")
    else:
        text = str(raw)
    parsed = HeaderParser().parsestr(text)
    return parsed.get("From", ""), parsed.get("Date", "")


def _parse_fetch_headers(
    data,
    expected_uids: Optional[list[int]] = None,
) -> dict[int, tuple[str, str]]:
    """Parse imaplib UID FETCH data into {uid: (From, Date)}."""
    results: dict[int, tuple[str, str]] = {}
    ordered: list[tuple[str, str]] = []
    if not data:
        return results
    for item in data:
        if not isinstance(item, tuple) or len(item) < 2:
            continue
        meta, raw = item[0], item[1]
        if raw in (None, b"", ""):
            continue
        if isinstance(meta, (bytes, bytearray)):
            meta_bytes = bytes(meta)
        else:
            meta_bytes = str(meta).encode("utf-8", errors="replace")
        headers = _headers_from_raw(raw)
        match = _UID_IN_FETCH.search(meta_bytes)
        if match:
            results[int(match.group(1))] = headers
        else:
            ordered.append(headers)
    if expected_uids and not results and ordered:
        for uid, headers in zip(expected_uids, ordered):
            results[uid] = headers
    return results


def _imap_fetch(imap: imaplib.IMAP4, uid_set: str) -> tuple[str, object]:
    try:
        typ, data = imap.uid(
            "FETCH",
            uid_set,
            "(BODY.PEEK[HEADER.FIELDS (FROM DATE)])",
        )
        return typ, data
    except Exception:
        return "NO", None


def _fetch_one(imap: imaplib.IMAP4, uid: int) -> Optional[tuple[str, str]]:
    """FETCH one UID. None means the IMAP command failed; empty headers are success."""
    typ, data = _imap_fetch(imap, str(uid))
    if typ != "OK":
        return None
    parsed = _parse_fetch_headers(data, expected_uids=[uid])
    return parsed.get(uid, ("", ""))


def _fetch_headers_batch(
    imap: imaplib.IMAP4, uids: list[int]
) -> dict[int, Optional[tuple[str, str]]]:
    """FETCH From/Date for many UIDs. Missing UIDs are retried one-by-one.

    Values are (From, Date) on success, or None if IMAP failed after retry.
    """
    results: dict[int, Optional[tuple[str, str]]] = {}
    if not uids:
        return results
    uid_set = ",".join(str(uid) for uid in uids)
    typ, data = _imap_fetch(imap, uid_set)
    parsed: dict[int, tuple[str, str]] = {}
    if typ == "OK":
        parsed = _parse_fetch_headers(data, expected_uids=uids)
    for uid in uids:
        if uid in parsed:
            results[uid] = parsed[uid]
            continue
        results[uid] = _fetch_one(imap, uid)
    return results


def index_mailbox(
    *,
    months: int,
    archive: bool,
    deleted: bool,
    progress: Optional[ProgressFn] = None,
    should_cancel: Optional[CancelFn] = None,
) -> dict[str, int]:
    """Index configured folders. Returns counts per folder."""
    email_address, app_password = get_login()
    if not email_address or not app_password:
        raise GDeclutterError(
            "Email and App Password are not configured.",
            "Run: gdeclutter config",
        )

    imap = connect(email_address, app_password)
    totals: dict[str, int] = {}
    try:
        listed = parse_list_folders(imap)
        folders = resolve_folder_names(listed, archive=archive, deleted=deleted)
        for folder in folders:
            totals[folder] = _index_folder(
                imap,
                folder=folder,
                months=months,
                user_email=email_address.lower(),
                progress=progress,
                should_cancel=should_cancel,
            )
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    return totals


def _index_folder(
    imap: imaplib.IMAP4,
    *,
    folder: str,
    months: int,
    user_email: str,
    progress: Optional[ProgressFn],
    should_cancel: Optional[CancelFn] = None,
) -> int:
    _select_folder(imap, folder)
    last_uid = get_uid(folder)
    uids = _search_uids(imap, last_uid, months)
    total = len(uids)
    processed = 0
    cutoff = since_imap_date(months)
    cutoff_dt: Optional[datetime] = None
    if cutoff:
        cutoff_dt = datetime.strptime(cutoff, "%d-%b-%Y")

    if progress:
        progress(folder, 0, total)

    with db_session() as conn:
        try:
            for batch in _chunks(uids, FETCH_BATCH_SIZE):
                if should_cancel and should_cancel():
                    conn.commit()
                    raise IndexCancelled(
                        f"Indexing stopped after {processed} message(s) in {folder}. Progress was saved.",
                        "Run Index again to resume from the last UID.",
                    )
                headers = _fetch_headers_batch(imap, batch)
                for uid in batch:
                    if should_cancel and should_cancel():
                        conn.commit()
                        raise IndexCancelled(
                            f"Indexing stopped after {processed} message(s) in {folder}. Progress was saved.",
                            "Run Index again to resume from the last UID.",
                        )
                    fetched = headers.get(uid)
                    if fetched is None:
                        conn.commit()
                        raise GDeclutterError(
                            f"Could not fetch headers for UID {uid} in {folder}. Progress was saved.",
                            "Run Index again to retry from the last successful UID.",
                        )
                    from_raw, date_raw = fetched
                    addr, domain = parse_from_header(from_raw)
                    msg_dt = parse_date_header(date_raw)
                    if msg_dt is not None and not (cutoff_dt and msg_dt.date() < cutoff_dt.date()):
                        if addr and addr != user_email:
                            record_message(conn, addr, domain, msg_dt)
                    set_uid(folder, uid, conn=conn)
                    processed += 1
                    if processed % BATCH_COMMIT == 0:
                        conn.commit()
                    if progress:
                        progress(folder, processed, total)
        except KeyboardInterrupt:
            conn.commit()
            raise GDeclutterError(
                f"Indexing cancelled after {processed} message(s) in {folder}. Progress was saved.",
                "Run gdeclutter index again to resume from the last UID.",
            )
    return processed
