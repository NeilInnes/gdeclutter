"""Read and write the config_state table."""

from __future__ import annotations

import sqlite3
from typing import Optional

from gdeclutter.database import db_session, get_connection

DEFAULTS: dict[str, str] = {
    "email": "",
    "app_password": "",
    "pref_index_target": "inbox",
    "pref_index_months": "12",
    "pref_min_emails": "10",
    "pref_analysis_months": "3",
    "state_uid_INBOX": "",
    "state_uid_[Gmail]/All Mail": "",
    "state_uid_[Gmail]/Trash": "",
}

CONFIG_FIELDS = (
    "email",
    "app_password",
    "pref_index_target",
    "pref_index_months",
    "pref_min_emails",
    "pref_analysis_months",
)

INDEX_TARGETS = ("inbox", "archive", "deleted", "all")

FIELD_LABELS = {
    "email": "Email",
    "app_password": "App Password",
    "pref_index_target": "Index target",
    "pref_index_months": "Index months (0 = all time)",
    "pref_min_emails": "Analysis minimum emails",
    "pref_analysis_months": "Analysis months (0 = all time)",
}


def seed_defaults(conn: Optional[sqlite3.Connection] = None) -> None:
    """Insert default config keys without overwriting existing values."""

    def _seed(c: sqlite3.Connection) -> None:
        for key, value in DEFAULTS.items():
            c.execute(
                "INSERT OR IGNORE INTO config_state (key, value) VALUES (?, ?)",
                (key, value),
            )

    if conn is not None:
        _seed(conn)
        return
    with db_session() as session:
        _seed(session)


def get_value(key: str, default: str = "") -> str:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT value FROM config_state WHERE key = ?", (key,)
        ).fetchone()
        if row is None or row["value"] is None:
            return default
        return str(row["value"])
    finally:
        conn.close()


def set_value(key: str, value: str, conn: Optional[sqlite3.Connection] = None) -> None:
    if key == "app_password":
        value = value.replace(" ", "")
    elif key in {"email", "pref_index_target"}:
        value = value.strip()

    def _set(c: sqlite3.Connection) -> None:
        c.execute(
            "INSERT INTO config_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    if conn is not None:
        _set(conn)
        return
    with db_session() as session:
        _set(session)


def get_all() -> dict[str, str]:
    conn = get_connection()
    try:
        rows = conn.execute("SELECT key, value FROM config_state ORDER BY key").fetchall()
        return {row["key"]: (row["value"] if row["value"] is not None else "") for row in rows}
    finally:
        conn.close()


def is_configured() -> bool:
    email = get_value("email").strip()
    password = get_value("app_password").strip()
    return bool(email and password)


def get_login() -> tuple[str, str]:
    """Return (email, app_password) with spaces stripped from the password."""
    email = get_value("email").strip()
    password = get_value("app_password").replace(" ", "").strip()
    return email, password


def uid_key(folder: str) -> str:
    return f"state_uid_{folder}"


def get_uid(folder: str) -> Optional[int]:
    raw = get_value(uid_key(folder), "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def set_uid(folder: str, uid: int, conn: Optional[sqlite3.Connection] = None) -> None:
    set_value(uid_key(folder), str(uid), conn=conn)


def validate_config_value(key: str, value: str) -> Optional[str]:
    """Return an error message if the value is invalid, otherwise None."""
    if key == "app_password":
        value = value.replace(" ", "")
    else:
        value = value.strip()
    if key == "email" and value and "@" not in value:
        return "Enter a valid email address (must contain @)."
    if key == "pref_index_target" and value.lower() not in INDEX_TARGETS:
        return f"Index target must be one of: {', '.join(INDEX_TARGETS)}."
    if key in {"pref_index_months", "pref_min_emails", "pref_analysis_months"}:
        try:
            number = int(value)
        except ValueError:
            return "Enter a whole number (0 or greater)."
        if number < 0:
            return "Enter a whole number (0 or greater)."
    return None


def int_pref(key: str, default: int) -> int:
    raw = get_value(key, str(default)).strip()
    try:
        return int(raw)
    except ValueError:
        return default
