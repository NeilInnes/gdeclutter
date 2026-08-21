"""Analysis and Rules Textual screens."""

from __future__ import annotations

from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import DataTable, Static

from gdeclutter.database import db_session, list_analysis_rows, save_pending_rules
from gdeclutter.tui.common import CSS_PATH, leave_mode
from gdeclutter.tui.dialogs import ConfirmScreen

STYLE_MAP = {
    "-": ("white on #333333", "white on #444444"),
    "L": ("white on #1b5e20", "white on #2e7d32"),
    "A": ("black on #f57f17", "black on #f9a825"),
    "D": ("white on #b71c1c", "white on #c62828"),
}

COLUMNS = ("Sender", "Last Seen", "1M", "3M", "6M", "12M", "All", "Rule")


class SenderTableScreen(Screen):
    """Shared Analysis / Rules table with L/A/D/C rule editing."""

    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("l", "set_rule('L')", "Label", show=False, priority=True),
        Binding("a", "set_rule('A')", "Archive", show=False, priority=True),
        Binding("d", "set_rule('D')", "Delete", show=False, priority=True),
        Binding("c", "set_rule('-')", "Clear", show=False, priority=True),
        Binding("tab", "toggle_view", "Toggle", show=False, priority=True),
        Binding("s", "save_and_exit", "Save", show=False, priority=True),
        Binding("q", "back", "Menu", show=False, priority=True),
        Binding("escape", "back", "Menu", show=False, priority=True),
    ]

    def __init__(
        self,
        *,
        domain_view: bool = True,
        minimum: int = 10,
        months: int = 3,
        rules_only: bool = False,
    ) -> None:
        super().__init__()
        self.domain_view = domain_view
        self.minimum = minimum
        self.months = months
        self.rules_only = rules_only
        self.pending: dict[tuple[str, str], str] = {}
        self._rows: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="mode-frame"):
            yield Static(id="mode-title")
            yield Static(id="mode-subtitle")
            with Vertical(id="table-panel"):
                yield DataTable(cursor_type="row", id="senders")
            yield Static(
                "L label  ·  A archive  ·  D delete  ·  C clear  ·  Tab domains/emails  ·  S save  ·  Esc menu",
                id="mode-keys",
            )
        yield Static(
            "Neil Innes  ·  MIT License  ·  Copyright (c) 2026",
            id="legal-footer",
        )

    def on_mount(self) -> None:
        title = "GDeclutter  ·  Rules" if self.rules_only else "GDeclutter  ·  Analysis"
        self.query_one("#mode-title", Static).update(title)
        table = self.query_one("#senders", DataTable)
        table.add_columns(*COLUMNS)
        self._reload()
        table.focus()

    def _scope(self) -> str:
        return "domain" if self.domain_view else "email"

    def _subtitle(self) -> str:
        kind = "Domains" if self.domain_view else "Emails"
        if self.months:
            window = f"in last {self.months} month" + ("s" if self.months != 1 else "")
        else:
            window = "all time"
        prefix = "Rules  ·  " if self.rules_only else ""
        return f"{prefix}{kind}  ·  minimum {self.minimum}  ·  {window}"

    def _reload(self) -> None:
        self.query_one("#mode-subtitle", Static).update(self._subtitle())
        with db_session() as conn:
            rows = list_analysis_rows(
                conn,
                domain_view=self.domain_view,
                minimum=self.minimum,
                months=self.months,
                rules_only=self.rules_only,
            )
        scope = self._scope()
        for row in rows:
            key = (scope, row["sender"])
            if key in self.pending:
                row["rule"] = self.pending[key]
        if self.rules_only:
            rows = [row for row in rows if row["rule"] != "-"]
        self._rows = rows
        table = self.query_one("#senders", DataTable)
        table.clear()
        for i, row in enumerate(rows):
            self._add_styled_row(table, row, i)

    def _row_tuple(self, row: dict[str, Any]) -> tuple:
        return (
            row["sender"],
            row["last_seen"],
            row["count_1m"],
            row["count_3m"],
            row["count_6m"],
            row["count_12m"],
            row["count_all"],
            row["rule"],
        )

    def _add_styled_row(self, table: DataTable, row: dict[str, Any], row_index: int) -> None:
        row_data = self._row_tuple(row)
        rule = row_data[7]
        style = STYLE_MAP.get(rule, STYLE_MAP["-"])[row_index % 2]
        display_rule = f"[ {rule} ]" if rule != "-" else "[ - ]"
        styled_cells = [
            Text(str(cell), style=style, justify="left" if idx < 2 else "center")
            for idx, cell in enumerate(row_data[:-1])
        ]
        styled_cells.append(Text(display_rule, style=style, justify="center"))
        table.add_row(*styled_cells, key=row["sender"])

    def action_set_rule(self, rule: str) -> None:
        table = self.query_one("#senders", DataTable)
        if not self._rows:
            return
        try:
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
        except Exception:
            return
        sender = str(row_key.value)
        self.pending[(self._scope(), sender)] = rule
        row_index = table.cursor_coordinate.row
        current_row = table.get_row(row_key)
        raw_values = [cell.plain for cell in current_row]
        raw_values[7] = rule
        style = STYLE_MAP.get(rule, STYLE_MAP["-"])[row_index % 2]
        display_rule = f"[ {rule} ]" if rule != "-" else "[ - ]"
        columns = table.ordered_columns
        for col_idx, val in enumerate(raw_values[:-1]):
            justify = "left" if col_idx < 2 else "center"
            table.update_cell(
                row_key,
                columns[col_idx].key,
                Text(val, style=style, justify=justify),
            )
        table.update_cell(
            row_key,
            columns[7].key,
            Text(display_rule, style=style, justify="center"),
        )
        for row in self._rows:
            if row["sender"] == sender:
                row["rule"] = rule
                break
        table.action_cursor_down()

    def action_toggle_view(self) -> None:
        self.domain_view = not self.domain_view
        self._reload()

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
    CSS_PATH = CSS_PATH

    def __init__(self, **kwargs: Any) -> None:
        self._table_kwargs = kwargs
        super().__init__()

    def get_default_screen(self) -> Screen:
        return SenderTableScreen(**self._table_kwargs)


class AnalysisApp(SenderTableApp):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("rules_only", False)
        kwargs.setdefault("domain_view", True)
        super().__init__(**kwargs)


class RulesApp(SenderTableApp):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("rules_only", True)
        kwargs.setdefault("minimum", 0)
        kwargs.setdefault("months", 0)
        kwargs.setdefault("domain_view", True)
        super().__init__(**kwargs)
