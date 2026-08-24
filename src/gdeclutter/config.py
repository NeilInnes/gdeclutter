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
    "state_index_months": "",
    "state_index_target": "",
    "pref_import_path": "",
    "pref_export_path": "",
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


def index_target_name(archive: bool, deleted: bool) -> str:
    if archive and deleted:
        return "all"
    if archive:
        return "archive"
    if deleted:
        return "deleted"
    return "inbox"


def resolve_index_flags(
    months: Optional[int],
    archive: bool,
    deleted: bool,
    index_all: bool,
) -> tuple[int, bool, bool, str]:
    """Apply config defaults and return (months, archive, deleted, target_name)."""
    if months is None:
        months = int_pref("pref_index_months", 12)
    if index_all:
        archive = True
        deleted = True
    if not archive and not deleted:
        target = get_value("pref_index_target", "inbox").strip().lower()
        if target == "archive":
            archive = True
        elif target == "deleted":
            deleted = True
        elif target == "all":
            archive = True
            deleted = True
    return months, archive, deleted, index_target_name(archive, deleted)


def index_recount_required(months: int, target: str) -> bool:
    """True if a previous index cannot be resumed for this window/target."""
    prev_target = get_value("state_index_target", "").strip()
    prev_months_raw = get_value("state_index_months", "").strip()
    if not prev_target and not prev_months_raw:
        return False
    if prev_target and prev_target != target:
        return True
    if not prev_months_raw:
        return False
    try:
        prev_months = int(prev_months_raw)
    except ValueError:
        return True
    if prev_months == 0:
        return False
    return months == 0 or months > prev_months


def saved_index_recount_required() -> bool:
    """True when the saved Index defaults need the same recount as opening Index."""
    months, _, _, target = resolve_index_flags(None, False, False, False)
    return index_recount_required(months, target)


def remember_index_run(months: int, target: str, conn: Optional[sqlite3.Connection] = None) -> None:
    set_value("state_index_months", str(months), conn=conn)
    set_value("state_index_target", target, conn=conn)


def clear_index_run_state(conn: Optional[sqlite3.Connection] = None) -> None:
    set_value("state_index_months", "", conn=conn)
    set_value("state_index_target", "", conn=conn)


INDEX_RECOUNT_TITLE = "Re-index required"
INDEX_RECOUNT_BODY = (
    "The index window is wider or the Index target changed.\n"
    "Indexed senders, counts, and resume position will be cleared so mail can be counted again.\n"
    "Your Label / Archive / Delete rules are kept."
)
IMPORT_REPLACE_TITLE = "Replace existing rules?"
IMPORT_REPLACE_BODY = (
    "This import will replace your current GDeclutter rules with the GDeclutter_Managed "
    "filters in the XML file."
)
NO_RULES_TITLE = "No rules yet."
NO_RULES_BODY = (
    "Run Index, then create rules in Analysis — or Import a Gmail filter export first."
)
RESET_INDEX_TITLE = "Reset index?"
RESET_INDEX_BODY = (
    "Clears indexed senders, counts, and resume position.\n"
    "Rules, imported filters, credentials, and settings are kept."
)
RESET_RULES_TITLE = "Reset rules?"
RESET_RULES_BODY = (
    "Clears Label / Archive / Delete rules and imported filters.\n"
    "Indexed senders, counts, credentials, and settings are kept."
)
RESET_ALL_TITLE = "Reset GDeclutter?"
RESET_ALL_BODY = (
    "This wipes the local database, including credentials, index data, and rules."
)
RESET_TITLE = "Reset?"
RESET_BODY = (
    "Index clears senders, counts, and resume position.\n"
    "Rules clears Label / Archive / Delete rules and imported filters.\n"
    "All wipes the database, including credentials."
)
SAVE_PATH_TITLE = "Save this path for next time?"


def reset_selection_to_actions(index: bool, rules: bool, wipe_all: bool) -> list[str]:
    """Turn Reset checkboxes into apply steps. All wins over Index and Rules."""
    if wipe_all:
        return ["all"]
    actions: list[str] = []
    if index:
        actions.append("index")
    if rules:
        actions.append("rules")
    return actions


def reset_done_message(actions: list[str]) -> tuple[str, str]:
    if "all" in actions:
        return "Reset complete", "GDeclutter is back to a fresh install."
    if actions == ["index", "rules"]:
        return (
            "Index and rules reset",
            "Indexed senders, counts, rules, and imported filters were cleared. "
            "Credentials and settings are unchanged.",
        )
    if "index" in actions:
        return (
            "Index reset",
            "Indexed senders and counts were cleared. Rules and config are unchanged. Run Index again.",
        )
    return (
        "Rules reset",
        "Rules and imported filters were cleared. Indexed mail and config are unchanged.",
    )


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
