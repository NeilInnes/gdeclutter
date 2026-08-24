"""Sort Analysis / Rules table rows by a named column."""

from __future__ import annotations

from typing import Any

COLUMN_FIELDS = {
    "Type": "type",
    "Sender": "sender",
    "Last Seen": "last_seen",
    "1M": "count_1m",
    "3M": "count_3m",
    "6M": "count_6m",
    "12M": "count_12m",
    "All": "count_all",
    "Rule": "rule",
    "*": "has_child_rules",
}

NUMERIC_COLUMNS = {"1M", "3M", "6M", "12M", "All", "*"}
DATE_COLUMNS = {"Last Seen"}


def default_sort_column(months: int) -> str:
    """Column that matches the analysis window (period_count)."""
    return {0: "All", 1: "1M", 3: "3M", 6: "6M", 12: "12M"}.get(months, "All")


def default_descending(column: str) -> bool:
    return column in NUMERIC_COLUMNS or column in DATE_COLUMNS


def sort_value(row: dict[str, Any], column: str) -> Any:
    field = COLUMN_FIELDS.get(column, "sender")
    raw = row.get(field)
    if column in NUMERIC_COLUMNS:
        if raw is True:
            return 1
        if raw is False or raw is None or raw == "":
            return 0
        try:
            return int(raw)
        except (TypeError, ValueError):
            try:
                return float(raw)
            except (TypeError, ValueError):
                return 0
    if column == "Rule":
        return str(raw or "-").upper()
    return str(raw or "").lower()


def sort_rows(rows: list[dict[str, Any]], column: str, descending: bool) -> list[dict[str, Any]]:
    """Sort rows by column. Sender is a stable tiebreaker (same direction)."""
    if column not in COLUMN_FIELDS:
        column = "Sender"

    # Sender first so it stays an ascending tiebreaker when the column is flipped.
    ordered = sorted(rows, key=lambda row: str(row.get("sender") or "").lower())
    return sorted(ordered, key=lambda row: sort_value(row, column), reverse=descending)


def header_label(column: str, sort_column: str, descending: bool) -> str:
    if column != sort_column:
        return column
    return f"{column} {'▼' if descending else '▲'}"
