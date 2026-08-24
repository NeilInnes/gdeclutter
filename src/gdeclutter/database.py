"""SQLite connection, schema creation, and queries."""

from __future__ import annotations

import sqlite3
import pathlib
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Iterator, Optional

from gdeclutter import GDeclutterError
from gdeclutter.domains import actual_domain, primary_domain

APP_DIR = pathlib.Path.home() / ".gdeclutter"
DB_PATH = APP_DIR / "data.db"

ANALYSIS_VIEWS = ("primary", "actual", "email")
RULES_VIEWS = ("all", "primary", "actual", "email")
RULE_SCOPES = ("email", "actual", "primary")
SCOPE_ORDER = {"primary": 0, "actual": 1, "email": 2}

SCHEMA = """
CREATE TABLE IF NOT EXISTS config_state (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS senders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_address TEXT UNIQUE NOT NULL,
    domain TEXT NOT NULL,
    primary_domain TEXT NOT NULL,
    last_seen DATETIME
);

CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL,
    rule_scope TEXT CHECK(rule_scope IN ('email', 'actual', 'primary')) NOT NULL,
    action TEXT CHECK(action IN ('L', 'A', 'D')) NOT NULL,
    FOREIGN KEY (sender_id) REFERENCES senders(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS monthly_stats (
    sender_id INTEGER NOT NULL,
    year_month TEXT NOT NULL,
    email_count INTEGER DEFAULT 1,
    PRIMARY KEY (sender_id, year_month),
    FOREIGN KEY (sender_id) REFERENCES senders(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS filters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_xml_entry TEXT NOT NULL,
    is_gdeclutter INTEGER CHECK(is_gdeclutter IN (0, 1)) NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_rules_sender_scope ON rules(sender_id, rule_scope);
CREATE INDEX IF NOT EXISTS idx_senders_domain ON senders(domain);
CREATE INDEX IF NOT EXISTS idx_monthly_stats_ym ON monthly_stats(year_month);
"""

RULES_NEW_SQL = """
CREATE TABLE rules_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL,
    rule_scope TEXT CHECK(rule_scope IN ('email', 'actual', 'primary')) NOT NULL,
    action TEXT CHECK(action IN ('L', 'A', 'D')) NOT NULL,
    FOREIGN KEY (sender_id) REFERENCES senders(id) ON DELETE CASCADE
)
"""


def _shift_month(d: date, delta: int) -> date:
    """Shift a date by `delta` calendar months, clamped to day 1."""
    month_index = d.year * 12 + (d.month - 1) + delta
    year, month = divmod(month_index, 12)
    return date(year, month + 1, 1)


def cutoff_year_month(months: int, today: Optional[date] = None) -> Optional[str]:
    """YYYY-MM of the oldest calendar month in an N-month window (current month inclusive).

    months=1 -> current month only; months=0 -> no cutoff (all time).
    """
    if not months:
        return None
    today = today or date.today()
    start = _shift_month(today.replace(day=1), -(months - 1))
    return start.strftime("%Y-%m")


def get_connection(db_path: Optional[pathlib.Path] = None) -> sqlite3.Connection:
    """Create and return a connection to the SQLite database."""
    path = db_path or DB_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn
    except OSError as e:
        raise GDeclutterError(
            f"Unable to create or open the database at {path}.",
            "Check that the directory is writable, then try again.",
        ) from e
    except sqlite3.Error as e:
        raise GDeclutterError(
            f"Database error: unable to connect to {path}.",
            "Delete ~/.gdeclutter/data.db and run GDeclutter again, or check disk space.",
        ) from e


@contextmanager
def db_session(db_path: Optional[pathlib.Path] = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _table_sql(conn: sqlite3.Connection, table: str) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return str(row[0]) if row and row[0] else ""


def _resolved_primary(email_address: str, domain: str) -> str:
    host = (domain or actual_domain(email_address) or "").lower().strip()
    return primary_domain(host) or host


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Upgrade older databases to primary/actual scopes and primary_domain."""
    cols = _table_columns(conn, "senders")
    if cols and "primary_domain" not in cols:
        conn.execute("ALTER TABLE senders ADD COLUMN primary_domain TEXT")
    for row in conn.execute(
        "SELECT id, email_address, domain, primary_domain FROM senders"
    ).fetchall():
        current = (row["primary_domain"] or "").strip()
        if current:
            continue
        resolved = _resolved_primary(row["email_address"], row["domain"])
        conn.execute(
            "UPDATE senders SET primary_domain = ? WHERE id = ?",
            (resolved, row["id"]),
        )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_senders_primary_domain ON senders(primary_domain)")

    rules_sql = _table_sql(conn, "rules")
    if rules_sql and "'domain'" in rules_sql:
        _migrate_rules_table(conn)
    delete_overlapping_rules(conn)


def _migrate_rules_table(conn: sqlite3.Connection) -> None:
    conn.execute(RULES_NEW_SQL)
    old_rules = conn.execute(
        """
        SELECT r.sender_id, r.rule_scope, r.action, s.email_address, s.domain, s.primary_domain
        FROM rules r
        JOIN senders s ON s.id = r.sender_id
        """
    ).fetchall()
    for row in old_rules:
        scope = row["rule_scope"]
        sender_id = int(row["sender_id"])
        if scope == "domain":
            domain = (row["domain"] or "").lower()
            primary = (row["primary_domain"] or primary_domain(domain) or domain).lower()
            if domain == primary:
                scope = "primary"
                sender_id = ensure_primary_sender(conn, primary)
            else:
                scope = "actual"
        conn.execute(
            "INSERT INTO rules_new (sender_id, rule_scope, action) VALUES (?, ?, ?)",
            (sender_id, scope, row["action"]),
        )
    conn.execute("DROP TABLE rules")
    conn.execute("ALTER TABLE rules_new RENAME TO rules")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_rules_sender_scope ON rules(sender_id, rule_scope)")


def init_db(db_path: Optional[pathlib.Path] = None) -> None:
    """Initialize the database schema if it does not already exist."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.executescript(SCHEMA)
            _migrate_schema(conn)
    except sqlite3.Error as e:
        raise GDeclutterError(
            "Failed to initialize the database schema.",
            "Check that ~/.gdeclutter/data.db is writable and run GDeclutter again.",
        ) from e
    finally:
        conn.close()


def reset_db(db_path: Optional[pathlib.Path] = None) -> bool:
    """Delete the database file. Returns True if a file was removed."""
    path = db_path or DB_PATH
    if path.exists():
        try:
            path.unlink()
        except OSError as e:
            raise GDeclutterError(
                f"Could not delete the database at {path}.",
                "Close any other GDeclutter process and try again.",
            ) from e
        return True
    return False


def reset_index(db_path: Optional[pathlib.Path] = None) -> None:
    """Clear monthly stats, senders, and resume UIDs. Keep rules, filters, and config."""
    with db_session(db_path) as conn:
        saved = list_managed_rules_for_export(conn)
        conn.execute("DELETE FROM monthly_stats")
        conn.execute("DELETE FROM rules")
        conn.execute("DELETE FROM senders")
        conn.execute("DELETE FROM config_state WHERE key LIKE 'state_uid_%'")
        conn.execute(
            "DELETE FROM config_state WHERE key IN ('state_index_months', 'state_index_target')"
        )
        for row in saved:
            scope = row["rule_scope"]
            if scope == "primary":
                identifier = str(row["primary_domain"] or row["email_address"]).lstrip("@")
            elif scope == "actual":
                identifier = str(row["domain"] or row["email_address"]).lstrip("@")
            else:
                identifier = str(row["email_address"])
            set_rule(conn, scope=scope, identifier=identifier, action=row["action"])


def reset_index_counts(db_path: Optional[pathlib.Path] = None) -> None:
    """Clear indexed counts and resume UIDs. Keep rules, filters, and config."""
    reset_index(db_path)


def reset_rules(db_path: Optional[pathlib.Path] = None) -> None:
    """Clear rules and imported filters. Keep indexed senders, counts, and config."""
    with db_session(db_path) as conn:
        conn.execute("DELETE FROM rules")
        conn.execute("DELETE FROM filters")
        conn.execute(
            """
            DELETE FROM senders
            WHERE id NOT IN (SELECT sender_id FROM monthly_stats)
            """
        )


def apply_reset_actions(actions: list[str]) -> None:
    """Apply Reset dialog / CLI selections. All wipes everything."""
    from gdeclutter.config import seed_defaults

    if "all" in actions:
        reset_db()
        init_db()
        seed_defaults()
        return
    if "index" in actions:
        reset_index()
        seed_defaults()
    if "rules" in actions:
        reset_rules()


def actual_placeholder(domain: str) -> str:
    return f"@{domain.lower()}"


def primary_placeholder(domain: str) -> str:
    return f"@@{domain.lower()}"


def domain_placeholder(domain: str) -> str:
    """Backward-compatible alias for an actual-domain placeholder."""
    return actual_placeholder(domain)


def upsert_sender(
    conn: sqlite3.Connection,
    email_address: str,
    domain: str,
    last_seen: Optional[str] = None,
    primary: Optional[str] = None,
) -> int:
    """Insert or update a sender; return its id."""
    email_address = email_address.lower().strip()
    domain = domain.lower().strip()
    primary = (primary or primary_domain(domain) or domain).lower().strip()
    conn.execute(
        """
        INSERT INTO senders (email_address, domain, primary_domain, last_seen)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(email_address) DO UPDATE SET
            domain = excluded.domain,
            primary_domain = excluded.primary_domain,
            last_seen = CASE
                WHEN excluded.last_seen IS NOT NULL
                     AND (senders.last_seen IS NULL OR excluded.last_seen > senders.last_seen)
                THEN excluded.last_seen
                ELSE senders.last_seen
            END
        """,
        (email_address, domain, primary, last_seen),
    )
    row = conn.execute(
        "SELECT id FROM senders WHERE email_address = ?", (email_address,)
    ).fetchone()
    return int(row["id"])


def ensure_actual_sender(conn: sqlite3.Connection, domain: str) -> int:
    """Canonical sender row used to attach actual-domain rules."""
    domain = domain.lower().strip()
    return upsert_sender(conn, actual_placeholder(domain), domain, last_seen=None)


def ensure_primary_sender(conn: sqlite3.Connection, domain: str) -> int:
    """Canonical sender row used to attach primary-domain rules."""
    domain = domain.lower().strip()
    return upsert_sender(
        conn,
        primary_placeholder(domain),
        domain,
        last_seen=None,
        primary=domain,
    )


def ensure_domain_sender(conn: sqlite3.Connection, domain: str) -> int:
    """Backward-compatible alias for ensure_actual_sender."""
    return ensure_actual_sender(conn, domain)


def record_message(
    conn: sqlite3.Connection,
    email_address: str,
    domain: str,
    message_dt: datetime,
) -> int:
    """Count one message against a sender for its calendar month. Returns sender id."""
    last_seen = message_dt.strftime("%Y-%m-%d %H:%M:%S")
    year_month = message_dt.strftime("%Y-%m")
    sender_id = upsert_sender(conn, email_address, domain, last_seen)
    conn.execute(
        """
        INSERT INTO monthly_stats (sender_id, year_month, email_count)
        VALUES (?, ?, 1)
        ON CONFLICT(sender_id, year_month) DO UPDATE SET
            email_count = email_count + 1
        """,
        (sender_id, year_month),
    )
    return sender_id


def _period_count_sql(alias: str = "m") -> str:
    return f"""
        COALESCE(SUM(CASE WHEN :p1 IS NULL OR {alias}.year_month >= :p1 THEN {alias}.email_count ELSE 0 END), 0) AS count_1m,
        COALESCE(SUM(CASE WHEN :p3 IS NULL OR {alias}.year_month >= :p3 THEN {alias}.email_count ELSE 0 END), 0) AS count_3m,
        COALESCE(SUM(CASE WHEN :p6 IS NULL OR {alias}.year_month >= :p6 THEN {alias}.email_count ELSE 0 END), 0) AS count_6m,
        COALESCE(SUM(CASE WHEN :p12 IS NULL OR {alias}.year_month >= :p12 THEN {alias}.email_count ELSE 0 END), 0) AS count_12m,
        COALESCE(SUM({alias}.email_count), 0) AS count_all,
        COALESCE(SUM(CASE WHEN :period IS NULL OR {alias}.year_month >= :period THEN {alias}.email_count ELSE 0 END), 0) AS period_count
    """


def _window_params(months: int) -> dict[str, Optional[str]]:
    return {
        "p1": cutoff_year_month(1),
        "p3": cutoff_year_month(3),
        "p6": cutoff_year_month(6),
        "p12": cutoff_year_month(12),
        "period": cutoff_year_month(months),
        "minimum": None,  # filled by caller
    }


def _normalize_view(view: str, *, domain_view: Optional[bool] = None) -> str:
    if domain_view is not None:
        return "actual" if domain_view else "email"
    if view not in RULES_VIEWS:
        raise GDeclutterError(f"Unknown analysis view: {view}.")
    return view


def _scope_label(scope: str) -> str:
    return {"primary": "Primary", "actual": "Actual", "email": "Email"}.get(scope, scope)


def _finalize_rows(rows: list[sqlite3.Row], *, view: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["rule"] = item.get("rule") or "-"
        last_seen = item.get("last_seen")
        if last_seen:
            item["last_seen"] = str(last_seen)[:10]
        else:
            item["last_seen"] = ""
        item["scope"] = item.get("scope") or view
        item["type"] = _scope_label(item["scope"])
        parent_primary = item.pop("parent_primary_rule", None)
        parent_actual = item.pop("parent_actual_rule", None)
        item["parent_primary_rule"] = parent_primary or None
        item["parent_actual_rule"] = parent_actual or None
        if item["scope"] == "actual":
            item["covered"] = bool(parent_primary)
        elif item["scope"] == "email":
            item["covered"] = bool(parent_primary or parent_actual)
        else:
            item["covered"] = False
        item["has_child_rules"] = bool(item.get("has_child_rules"))
        results.append(item)
    return results


def list_analysis_rows(
    conn: sqlite3.Connection,
    *,
    view: str = "primary",
    domain_view: Optional[bool] = None,
    minimum: int = 10,
    months: int = 3,
    rules_only: bool = False,
) -> list[dict[str, Any]]:
    """Return sender/domain rows with rolling counts and the current rule."""
    view = _normalize_view(view, domain_view=domain_view)
    if view == "all":
        rows: list[dict[str, Any]] = []
        for part in ANALYSIS_VIEWS:
            rows.extend(
                list_analysis_rows(
                    conn,
                    view=part,
                    minimum=0,
                    months=months,
                    rules_only=True,
                )
            )
        rows.sort(
            key=lambda item: (
                -int(item.get("period_count") or item.get("count_all") or 0),
                SCOPE_ORDER.get(item["scope"], 9),
                str(item["sender"]).lower(),
            )
        )
        return rows

    params = _window_params(months)
    params["minimum"] = minimum
    having_rule = "" if rules_only else " OR rule IS NOT NULL"

    if view == "primary":
        sql = f"""
        SELECT
            s.primary_domain AS sender,
            MAX(s.last_seen) AS last_seen,
            s.primary_domain AS domain,
            s.primary_domain AS primary_domain,
            'primary' AS scope,
            {_period_count_sql("m")},
            (
                SELECT r.action FROM senders ps
                JOIN rules r ON r.sender_id = ps.id AND r.rule_scope = 'primary'
                WHERE ps.email_address = '@@' || s.primary_domain
            ) AS rule,
            (
                SELECT 1 FROM rules r
                JOIN senders cs ON cs.id = r.sender_id
                WHERE cs.primary_domain = s.primary_domain
                  AND (
                    r.rule_scope = 'actual'
                    OR (r.rule_scope = 'email' AND cs.email_address NOT LIKE '@%')
                  )
                LIMIT 1
            ) AS has_child_rules
        FROM senders s
        LEFT JOIN monthly_stats m ON m.sender_id = s.id
        WHERE s.primary_domain IS NOT NULL AND s.primary_domain != ''
        GROUP BY s.primary_domain
        HAVING period_count >= :minimum{having_rule}
        ORDER BY period_count DESC, sender COLLATE NOCASE ASC
        """
    elif view == "actual":
        sql = f"""
        SELECT
            s.domain AS sender,
            MAX(s.last_seen) AS last_seen,
            s.domain AS domain,
            s.primary_domain AS primary_domain,
            'actual' AS scope,
            {_period_count_sql("m")},
            (
                SELECT r.action FROM senders ds
                JOIN rules r ON r.sender_id = ds.id AND r.rule_scope = 'actual'
                WHERE ds.email_address = '@' || s.domain
            ) AS rule,
            (
                SELECT r.action FROM senders ps
                JOIN rules r ON r.sender_id = ps.id AND r.rule_scope = 'primary'
                WHERE ps.email_address = '@@' || s.primary_domain
            ) AS parent_primary_rule,
            (
                SELECT 1 FROM rules r
                JOIN senders cs ON cs.id = r.sender_id
                WHERE r.rule_scope = 'email'
                  AND cs.domain = s.domain
                  AND cs.email_address NOT LIKE '@%'
                LIMIT 1
            ) AS has_child_rules
        FROM senders s
        LEFT JOIN monthly_stats m ON m.sender_id = s.id
        WHERE s.email_address NOT LIKE '@@%'
        GROUP BY s.domain
        HAVING period_count >= :minimum{having_rule}
        ORDER BY period_count DESC, sender COLLATE NOCASE ASC
        """
    else:
        sql = f"""
        SELECT
            s.id AS sender_id,
            s.email_address AS sender,
            s.last_seen AS last_seen,
            s.domain AS domain,
            s.primary_domain AS primary_domain,
            'email' AS scope,
            {_period_count_sql("m")},
            (
                SELECT r.action FROM rules r
                WHERE r.sender_id = s.id AND r.rule_scope = 'email'
            ) AS rule,
            (
                SELECT r.action FROM senders ds
                JOIN rules r ON r.sender_id = ds.id AND r.rule_scope = 'actual'
                WHERE ds.email_address = '@' || s.domain
            ) AS parent_actual_rule,
            (
                SELECT r.action FROM senders ps
                JOIN rules r ON r.sender_id = ps.id AND r.rule_scope = 'primary'
                WHERE ps.email_address = '@@' || s.primary_domain
            ) AS parent_primary_rule
        FROM senders s
        LEFT JOIN monthly_stats m ON m.sender_id = s.id
        WHERE s.email_address NOT LIKE '@%'
        GROUP BY s.id
        HAVING period_count >= :minimum{having_rule}
        ORDER BY period_count DESC, sender COLLATE NOCASE ASC
        """

    fetched = conn.execute(sql, params).fetchall()
    results = _finalize_rows(fetched, view=view)
    if rules_only:
        results = [item for item in results if item["rule"] != "-"]
    return results


def list_overlapping_rules(
    conn: sqlite3.Connection,
    scope: str,
    identifier: str,
) -> list[dict[str, Any]]:
    """Return child rules that a parent rule at (scope, identifier) would replace."""
    identifier = identifier.lower().strip()
    if scope == "primary":
        rows = conn.execute(
            """
            SELECT r.rule_scope AS scope,
                   CASE
                     WHEN r.rule_scope = 'actual' THEN s.domain
                     ELSE s.email_address
                   END AS identifier,
                   r.action AS action
            FROM rules r
            JOIN senders s ON s.id = r.sender_id
            WHERE s.primary_domain = ?
              AND (
                r.rule_scope = 'actual'
                OR (r.rule_scope = 'email' AND s.email_address NOT LIKE '@%')
              )
            """,
            (identifier,),
        ).fetchall()
        return [dict(row) for row in rows]
    if scope == "actual":
        rows = conn.execute(
            """
            SELECT 'email' AS scope, s.email_address AS identifier, r.action AS action
            FROM rules r
            JOIN senders s ON s.id = r.sender_id
            WHERE r.rule_scope = 'email'
              AND s.domain = ?
              AND s.email_address NOT LIKE '@%'
            """,
            (identifier,),
        ).fetchall()
        return [dict(row) for row in rows]
    return []


def list_child_rules(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Actual-domain and email rules with their parent domain keys."""
    rows = conn.execute(
        """
        SELECT r.rule_scope AS scope,
               CASE
                 WHEN r.rule_scope = 'actual' THEN s.domain
                 ELSE s.email_address
               END AS identifier,
               s.domain AS domain,
               s.primary_domain AS primary_domain
        FROM rules r
        JOIN senders s ON s.id = r.sender_id
        WHERE r.rule_scope IN ('actual', 'email')
          AND (r.rule_scope = 'actual' OR s.email_address NOT LIKE '@%')
        """
    ).fetchall()
    return [dict(row) for row in rows]


def delete_child_rules(conn: sqlite3.Connection, scope: str, identifier: str) -> None:
    """Delete narrower rules covered by a primary or actual-domain rule."""
    identifier = identifier.lower().strip()
    if scope == "primary":
        conn.execute(
            """
            DELETE FROM rules
            WHERE id IN (
                SELECT r.id FROM rules r
                JOIN senders s ON s.id = r.sender_id
                WHERE s.primary_domain = ?
                  AND (
                    r.rule_scope = 'actual'
                    OR (r.rule_scope = 'email' AND s.email_address NOT LIKE '@%')
                  )
            )
            """,
            (identifier,),
        )
        return
    if scope == "actual":
        conn.execute(
            """
            DELETE FROM rules
            WHERE id IN (
                SELECT r.id FROM rules r
                JOIN senders s ON s.id = r.sender_id
                WHERE r.rule_scope = 'email'
                  AND s.domain = ?
                  AND s.email_address NOT LIKE '@%'
            )
            """,
            (identifier,),
        )


def delete_overlapping_rules(conn: sqlite3.Connection) -> None:
    """Remove child rules that a stored parent rule already covers."""
    primaries = conn.execute(
        """
        SELECT s.primary_domain AS identifier
        FROM rules r
        JOIN senders s ON s.id = r.sender_id
        WHERE r.rule_scope = 'primary'
        """
    ).fetchall()
    for row in primaries:
        delete_child_rules(conn, "primary", row["identifier"])
    actuals = conn.execute(
        """
        SELECT s.domain AS identifier
        FROM rules r
        JOIN senders s ON s.id = r.sender_id
        WHERE r.rule_scope = 'actual'
        """
    ).fetchall()
    for row in actuals:
        delete_child_rules(conn, "actual", row["identifier"])


def set_rule(
    conn: sqlite3.Connection,
    *,
    scope: str,
    identifier: str,
    action: Optional[str],
) -> None:
    """Create, update, or clear a rule.

    scope='email' uses the real sender address.
    scope='actual' uses the canonical @domain sender.
    scope='primary' uses the canonical @@domain sender.
    action=None or '-' clears the rule.
    """
    identifier = identifier.lower().strip()
    if scope == "domain":
        scope = "actual" if actual_domain(identifier) != primary_domain(identifier) else "primary"
    if scope == "primary":
        sender_id = ensure_primary_sender(conn, identifier.lstrip("@"))
    elif scope == "actual":
        sender_id = ensure_actual_sender(conn, identifier.lstrip("@"))
    elif scope == "email":
        row = conn.execute(
            "SELECT id FROM senders WHERE email_address = ?", (identifier,)
        ).fetchone()
        if row is None:
            domain = actual_domain(identifier) or identifier
            sender_id = upsert_sender(conn, identifier, domain)
        else:
            sender_id = int(row["id"])
    else:
        raise GDeclutterError(f"Unknown rule scope: {scope}.")

    conn.execute(
        "DELETE FROM rules WHERE sender_id = ? AND rule_scope = ?",
        (sender_id, scope),
    )
    if action and action != "-":
        conn.execute(
            "INSERT INTO rules (sender_id, rule_scope, action) VALUES (?, ?, ?)",
            (sender_id, scope, action),
        )
        delete_child_rules(conn, scope, identifier.lstrip("@"))


def save_pending_rules(
    conn: sqlite3.Connection,
    pending: dict[tuple[str, str], str],
    *,
    scope: str = "email",
) -> None:
    """Persist in-memory rule edits. Parent scopes are applied first so children stay deleted."""
    items: list[tuple[str, str, str]] = []
    for key, action in pending.items():
        if isinstance(key, tuple):
            rule_scope, identifier = key
        else:
            rule_scope, identifier = scope, key
        items.append((rule_scope, identifier, action))
    items.sort(key=lambda item: SCOPE_ORDER.get(item[0], 9))

    applying_parents = {
        (rule_scope, identifier.lower().strip())
        for rule_scope, identifier, action in items
        if action and action != "-" and rule_scope in ("primary", "actual")
    }

    def _covered_by_pending_parent(rule_scope: str, identifier: str) -> bool:
        ident = identifier.lower().strip()
        if rule_scope == "email":
            host = actual_domain(ident)
            root = primary_domain(ident)
            return ("actual", host) in applying_parents or ("primary", root) in applying_parents
        if rule_scope == "actual":
            return ("primary", primary_domain(ident) or ident) in applying_parents
        return False

    for rule_scope, identifier, action in items:
        if action and action != "-" and _covered_by_pending_parent(rule_scope, identifier):
            continue
        set_rule(conn, scope=rule_scope, identifier=identifier, action=action)


def replace_filters(conn: sqlite3.Connection, entries: list[tuple[str, int]]) -> None:
    conn.execute("DELETE FROM filters")
    conn.executemany(
        "INSERT INTO filters (raw_xml_entry, is_gdeclutter) VALUES (?, ?)",
        entries,
    )


def list_unmanaged_filters(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT raw_xml_entry FROM filters WHERE is_gdeclutter = 0 ORDER BY id"
    ).fetchall()
    return [row["raw_xml_entry"] for row in rows]


def list_managed_rules_for_export(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Rules joined to their sender identifier for XML generation."""
    rows = conn.execute(
        """
        SELECT r.action, r.rule_scope, s.email_address, s.domain, s.primary_domain
        FROM rules r
        JOIN senders s ON s.id = r.sender_id
        ORDER BY r.action, s.email_address
        """
    ).fetchall()
    return [dict(row) for row in rows]


def count_filters(conn: sqlite3.Connection) -> tuple[int, int]:
    total = conn.execute("SELECT COUNT(*) AS n FROM filters").fetchone()["n"]
    managed = conn.execute(
        "SELECT COUNT(*) AS n FROM filters WHERE is_gdeclutter = 1"
    ).fetchone()["n"]
    return int(total), int(managed)


def count_senders(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM senders WHERE email_address NOT LIKE '@%'"
    ).fetchone()
    return int(row["n"])


def count_rules(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) AS n FROM rules").fetchone()["n"])


def has_indexed() -> bool:
    conn = get_connection()
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM monthly_stats").fetchone()
        return int(row["n"]) > 0
    finally:
        conn.close()


def has_rules() -> bool:
    conn = get_connection()
    try:
        return count_rules(conn) > 0
    finally:
        conn.close()


def has_imported_filters() -> bool:
    conn = get_connection()
    try:
        total, _ = count_filters(conn)
        return total > 0
    finally:
        conn.close()
