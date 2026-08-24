"""Analysis and Rules Textual screens."""

from __future__ import annotations

from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import DataTable, Static

from gdeclutter.database import (
    ANALYSIS_VIEWS,
    RULES_VIEWS,
    db_session,
    list_analysis_rows,
    list_child_rules,
    list_overlapping_rules,
    save_pending_rules,
)
from gdeclutter.domains import actual_domain, primary_domain
from gdeclutter.table_sort import (
    default_descending,
    default_sort_column,
    header_label,
    sort_rows,
)
from gdeclutter.tui.common import CSS, leave_mode
from gdeclutter.tui.dialogs import ConfirmScreen

STYLE_MAP = {
    "-": ("white on #333333", "white on #444444"),
    "L": ("white on #1b5e20", "white on #2e7d32"),
    "A": ("black on #f57f17", "black on #f9a825"),
    "D": ("white on #b71c1c", "white on #c62828"),
}
COVERED_STYLE = ("black on #e64a19", "black on #ff5722")

BASE_COLUMNS = ("Sender", "Last Seen", "1M", "3M", "6M", "12M", "All", "Rule")
ALL_COLUMNS = ("Type",) + BASE_COLUMNS

VIEW_LABELS = {
    "all": "All rules",
    "primary": "Primary domains",
    "actual": "Actual domains",
    "email": "Emails",
}

SCOPE_LABELS = {"primary": "Primary", "actual": "Actual", "email": "Email"}


def _row_key(scope: str, sender: str) -> str:
    return f"{scope}:{sender}"


def _parse_row_key(key: str) -> tuple[str, str]:
    scope, sender = str(key).split(":", 1)
    return scope, sender


def _pending_parent_rule(pending: dict[tuple[str, str], str], scope: str, identifier: str) -> str | None:
    """Return the pending action for a parent, or None if that parent was not edited."""
    if not identifier:
        return None
    if (scope, identifier) not in pending:
        return None
    return pending[(scope, identifier)]


def row_is_covered(row: dict[str, Any], pending: dict[tuple[str, str], str] | None = None) -> bool:
    """True when a broader pending or saved rule already covers this row."""
    pending = pending or {}
    scope = row.get("scope") or ""
    if scope == "primary":
        return False

    def parent_covers(parent_scope: str, identifier: str, saved: Any) -> bool:
        action = _pending_parent_rule(pending, parent_scope, identifier)
        if action is not None:
            return action not in ("-", "", None)
        return bool(saved)

    if scope == "actual":
        return parent_covers("primary", row.get("primary_domain") or "", row.get("parent_primary_rule") or row.get("covered"))
    return parent_covers(
        "primary",
        row.get("primary_domain") or "",
        row.get("parent_primary_rule"),
    ) or parent_covers(
        "actual",
        row.get("domain") or "",
        row.get("parent_actual_rule"),
    )


def overlap_confirm_text(actual_count: int, email_count: int) -> str:
    parts: list[str] = []
    if actual_count:
        noun = "actual domain rule" if actual_count == 1 else "actual domain rules"
        parts.append(f"{actual_count} {noun}")
    if email_count:
        noun = "email address rule" if email_count == 1 else "email address rules"
        parts.append(f"{email_count} {noun}")
    joined = " and ".join(parts)
    return f"{joined} will be deleted so they do not overlap this broader rule."


class SenderTableScreen(Screen):
    """Shared Analysis / Rules table with L/A/D/C rule editing."""

    CSS = CSS
    BINDINGS = [
        Binding("l", "set_rule('L')", "Label", show=False, priority=True),
        Binding("a", "set_rule('A')", "Archive", show=False, priority=True),
        Binding("d", "set_rule('D')", "Delete", show=False, priority=True),
        Binding("c", "set_rule('-')", "Clear", show=False, priority=True),
        Binding("backspace", "set_rule('-')", "Clear", show=False, priority=True),
        Binding("tab", "toggle_view", "Toggle", show=False, priority=True),
        Binding("x", "toggle_covered", "Covered", show=False, priority=True),
        Binding("left_square_bracket", "sort_prev", "Sort col", show=False, priority=True),
        Binding("right_square_bracket", "sort_next", "Sort col", show=False, priority=True),
        Binding("o", "sort_flip", "Order", show=False, priority=True),
        Binding("s", "save_and_exit", "Save", show=False, priority=True),
        Binding("q", "back", "Menu", show=False, priority=True),
        Binding("escape", "back", "Menu", show=False, priority=True),
    ]

    def __init__(
        self,
        *,
        view: str | None = None,
        domain_view: bool | None = None,
        minimum: int = 10,
        months: int = 3,
        rules_only: bool = False,
    ) -> None:
        super().__init__()
        if view is None:
            if domain_view is False:
                view = "email"
            elif domain_view is True:
                view = "actual"
            else:
                view = "all" if rules_only else "primary"
        self.view = view
        self.minimum = minimum
        self.months = months
        self.rules_only = rules_only
        self.hide_covered = not rules_only
        self.sort_column = default_sort_column(months)
        self.sort_desc = default_descending(self.sort_column)
        self.pending: dict[tuple[str, str], str] = {}
        self._rows: list[dict[str, Any]] = []
        self._pending_action: tuple[str, str, str] | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="mode-frame"):
            yield Static(id="mode-title")
            yield Static(id="mode-subtitle")
            with Vertical(id="table-panel"):
                yield DataTable(cursor_type="row", id="senders")
            yield Static(self._keys_help(), id="mode-keys")
        yield Static(
            "Neil Innes  ·  MIT License  ·  Copyright (c) 2026",
            id="legal-footer",
        )

    def on_mount(self) -> None:
        title = "GDeclutter  ·  Rules" if self.rules_only else "GDeclutter  ·  Analysis"
        self.query_one("#mode-title", Static).update(title)
        self._reload()
        self.query_one("#senders", DataTable).focus()

    def _views(self) -> tuple[str, ...]:
        return RULES_VIEWS if self.rules_only else ANALYSIS_VIEWS

    def _keys_help(self) -> str:
        tab = "[bold white]Tab[/bold white] change grouping" if self.rules_only else "[bold white]Tab[/bold white] change grouping"
        keys = f"[bold white]L[/bold white] set to label only  ·  [bold white]A[/bold white] set to archive  ·  [bold white]D[/bold white] set to delete  ·  [bold white]C[/bold white] clear rule"
        keys = f"{keys}\n{tab}  ·  [bold white]\[[/bold white] & [bold white]][/bold white]  change sort  ·  [bold white]O[/bold white]  change order"
        if not self.rules_only:
            covered = "[bold white]X[/bold white] show covered by wider rules" if self.hide_covered else "[bold white]X[/bold white] hide covered by wider rules"
            #keys = f"{keys}  ·  {covered}"
            keys = f"{keys}\n{covered}  ·  [bold white]*[/bold white] indicates narrower rule exists"
        keys = f"{keys}\n[bold white]S[/bold white]  save rules  ·  [bold white]Esc[/bold white]  menu"

        return f"{keys}"

    def _show_type(self) -> bool:
        return self.rules_only and self.view == "all"

    def _columns(self) -> tuple[str, ...]:
        return ALL_COLUMNS if self._show_type() else BASE_COLUMNS

    def _scope(self) -> str:
        if self.view == "all":
            return "all"
        return self.view

    def _subtitle(self) -> str:
        kind = VIEW_LABELS.get(self.view, self.view)
        direction = "desc" if self.sort_desc else "asc"
        sorted_by = f"sorted by {self.sort_column} {direction}"
        if self.rules_only:
            return f"Rules  ·  {kind}  ·  {sorted_by}"
        if self.months:
            window = f"in last {self.months} month" + ("s" if self.months != 1 else "")
        else:
            window = "all time"
        covered = "covered hidden" if self.hide_covered else "covered shown"
        return f"{kind}  ·  minimum {self.minimum}  ·  {window}  ·  {covered}  ·  {sorted_by}"

    def _row_is_covered(self, row: dict[str, Any]) -> bool:
        return row_is_covered(row, self.pending)

    def _apply_pending(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for row in rows:
            key = (row["scope"], row["sender"])
            if key in self.pending:
                row["rule"] = self.pending[key]
        existing = {(row["scope"], row["sender"]) for row in rows}
        for (scope, ident), action in self.pending.items():
            if action in ("-", "", None) or (scope, ident) in existing:
                continue
            if self.view not in ("all", scope):
                continue
            rows.append(
                {
                    "sender": ident,
                    "scope": scope,
                    "type": SCOPE_LABELS.get(scope, scope),
                    "rule": action,
                    "last_seen": "",
                    "count_1m": 0,
                    "count_3m": 0,
                    "count_6m": 0,
                    "count_12m": 0,
                    "count_all": 0,
                    "period_count": 0,
                    "domain": ident if scope != "email" else actual_domain(ident),
                    "primary_domain": ident if scope == "primary" else primary_domain(ident),
                    "covered": False,
                    "has_child_rules": False,
                    "parent_primary_rule": None,
                    "parent_actual_rule": None,
                }
            )
        if self.rules_only:
            rows = [row for row in rows if row["rule"] != "-"]
        return rows

    def _apply_child_flags(self, rows: list[dict[str, Any]], child_rules: list[dict[str, Any]]) -> None:
        children: dict[tuple[str, str], dict[str, Any]] = {
            (item["scope"], item["identifier"]): item for item in child_rules
        }
        for (scope, ident), action in self.pending.items():
            if scope == "primary":
                continue
            if action in ("-", "", None):
                children.pop((scope, ident), None)
                continue
            children[(scope, ident)] = {
                "scope": scope,
                "identifier": ident,
                "domain": ident if scope == "actual" else actual_domain(ident),
                "primary_domain": primary_domain(ident),
            }
        primaries = {item["primary_domain"] for item in children.values() if item.get("primary_domain")}
        actuals = {
            item["domain"]
            for item in children.values()
            if item["scope"] == "email" and item.get("domain")
        }
        for row in rows:
            scope = row.get("scope")
            if scope == "primary":
                row["has_child_rules"] = row["sender"] in primaries
            elif scope == "actual":
                row["has_child_rules"] = row["sender"] in actuals
            else:
                row["has_child_rules"] = False

    def _reload(self) -> None:
        self.query_one("#mode-subtitle", Static).update(self._subtitle())
        self.query_one("#mode-keys", Static).update(self._keys_help())
        with db_session() as conn:
            rows = list_analysis_rows(
                conn,
                view=self.view,
                minimum=self.minimum,
                months=self.months,
                rules_only=self.rules_only,
            )
            child_rules = list_child_rules(conn)
        rows = self._apply_pending(rows)
        self._apply_child_flags(rows, child_rules)
        if not self.rules_only and self.hide_covered:
            rows = [row for row in rows if not self._row_is_covered(row)]
        columns = self._columns()
        if self.sort_column not in columns:
            self.sort_column = default_sort_column(self.months)
            self.sort_desc = default_descending(self.sort_column)
        rows = sort_rows(rows, self.sort_column, self.sort_desc)
        self._rows = rows
        table = self.query_one("#senders", DataTable)
        table.clear(columns=True)
        for name in columns:
            table.add_column(header_label(name, self.sort_column, self.sort_desc), key=name)
        for i, row in enumerate(rows):
            self._add_styled_row(table, row, i)

    def _row_values(self, row: dict[str, Any], *, covered: bool) -> list[str]:
        rule = "-" if covered else row["rule"]
        values = [
            row["sender"],
            row["last_seen"],
            row["count_1m"],
            row["count_3m"],
            row["count_6m"],
            row["count_12m"],
            row["count_all"],
            rule,
        ]
        if self._show_type():
            values.insert(0, row.get("type") or SCOPE_LABELS.get(row.get("scope", ""), ""))
        return values

    def _add_styled_row(self, table: DataTable, row: dict[str, Any], row_index: int) -> None:
        covered = self._row_is_covered(row)
        values = self._row_values(row, covered=covered)
        rule = values[-1]
        if covered:
            style = COVERED_STYLE[row_index % 2]
        else:
            style = STYLE_MAP.get(rule, STYLE_MAP["-"])[row_index % 2]
        if rule == "-" and row.get("has_child_rules"):
            rule = "*"
        display_rule = f" [ {rule} ] " if rule != "-" else f" [ - ] "
        styled_cells = [
            Text(str(cell), style=style, justify="left" if idx < (2 if not self._show_type() else 3) else "center")
            for idx, cell in enumerate(values[:-1])
        ]
        styled_cells.append(Text(display_rule, style=style, justify="center"))
        table.add_row(*styled_cells, key=_row_key(row["scope"], row["sender"]))

    def _collect_overlaps(self, scope: str, sender: str) -> list[tuple[str, str]]:
        found: dict[tuple[str, str], str] = {}
        with db_session() as conn:
            for item in list_overlapping_rules(conn, scope, sender):
                found[(item["scope"], item["identifier"])] = item["action"]
        for (child_scope, ident), action in self.pending.items():
            if action in ("-", "", None):
                found.pop((child_scope, ident), None)
                continue
            if scope == "primary":
                if child_scope == "actual" and primary_domain(ident) == sender:
                    found[(child_scope, ident)] = action
                elif child_scope == "email" and primary_domain(ident) == sender:
                    found[(child_scope, ident)] = action
            elif scope == "actual" and child_scope == "email" and actual_domain(ident) == sender:
                found[(child_scope, ident)] = action
        return list(found.keys())

    def action_set_rule(self, rule: str) -> None:
        table = self.query_one("#senders", DataTable)
        if not self._rows:
            return
        try:
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
        except Exception:
            return
        scope, sender = _parse_row_key(str(row_key.value))
        current = next((row for row in self._rows if row["sender"] == sender and row["scope"] == scope), None)
        if current is not None and self._row_is_covered(current):
            return
        if rule and rule != "-":
            overlaps = self._collect_overlaps(scope, sender)
            if overlaps:
                actual_n = sum(1 for child_scope, _ in overlaps if child_scope == "actual")
                email_n = sum(1 for child_scope, _ in overlaps if child_scope == "email")
                self._pending_action = (scope, sender, rule)
                self.app.push_screen(
                    ConfirmScreen(
                        "Replace overlapping rules?",
                        overlap_confirm_text(actual_n, email_n),
                        ok_label="Replace",
                    ),
                    self._after_overlap_confirm,
                )
                return
        self._apply_rule(scope, sender, rule)

    def _after_overlap_confirm(self, confirmed: bool) -> None:
        pending = self._pending_action
        self._pending_action = None
        if not confirmed or pending is None:
            return
        scope, sender, rule = pending
        for child_scope, ident in self._collect_overlaps(scope, sender):
            self.pending[(child_scope, ident)] = "-"
        self._apply_rule(scope, sender, rule)

    def _apply_rule(self, scope: str, sender: str, rule: str) -> None:
        self.pending[(scope, sender)] = rule
        key = _row_key(scope, sender)
        self._reload()
        table = self.query_one("#senders", DataTable)
        if not table.row_count:
            return
        try:
            table.move_cursor(row=table.get_row_index(key))
            table.action_cursor_down()
        except Exception:
            pass

    def action_toggle_view(self) -> None:
        cycle = self._views()
        try:
            index = cycle.index(self.view)
        except ValueError:
            index = 0
        self.view = cycle[(index + 1) % len(cycle)]
        self._reload()

    def action_toggle_covered(self) -> None:
        if self.rules_only:
            return
        self.hide_covered = not self.hide_covered
        self._reload()

    def _set_sort(self, column: str, descending: bool | None = None) -> None:
        if descending is None:
            if column == self.sort_column:
                descending = not self.sort_desc
            else:
                descending = default_descending(column)
        self.sort_column = column
        self.sort_desc = descending
        self._reload()

    def action_sort_prev(self) -> None:
        columns = self._columns()
        try:
            index = columns.index(self.sort_column)
        except ValueError:
            index = 0
        self._set_sort(columns[(index - 1) % len(columns)])

    def action_sort_next(self) -> None:
        columns = self._columns()
        try:
            index = columns.index(self.sort_column)
        except ValueError:
            index = -1
        self._set_sort(columns[(index + 1) % len(columns)])

    def action_sort_flip(self) -> None:
        self._set_sort(self.sort_column, not self.sort_desc)

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        column = getattr(event.column_key, "value", None) or str(event.column_key)
        if column in self._columns():
            self._set_sort(column)

    def action_save_and_exit(self) -> None:
        if self.pending:
            with db_session() as conn:
                save_pending_rules(conn, self.pending, scope=self._scope())
        leave_mode(self)

    def action_back(self) -> None:
        if self.pending:
            self.app.push_screen(
                ConfirmScreen(
                    "Discard unsaved changes?",
                    "Label / Archive / Delete edits that have not been saved will be lost.",
                    ok_label="Discard",
                ),
                self._after_discard_confirm,
            )
            return
        leave_mode(self)

    def _after_discard_confirm(self, confirmed: bool) -> None:
        if confirmed:
            leave_mode(self)


class SenderTableApp(App):
    CSS = CSS

    def __init__(self, **kwargs: Any) -> None:
        self._table_kwargs = kwargs
        super().__init__()

    def get_default_screen(self) -> Screen:
        return SenderTableScreen(**self._table_kwargs)


class AnalysisApp(SenderTableApp):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("rules_only", False)
        kwargs.setdefault("view", "primary")
        super().__init__(**kwargs)


class RulesApp(SenderTableApp):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("rules_only", True)
        kwargs.setdefault("minimum", 0)
        kwargs.setdefault("months", 0)
        kwargs.setdefault("view", "all")
        super().__init__(**kwargs)
