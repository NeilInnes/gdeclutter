"""Textual main menu."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from gdeclutter import __version__
from gdeclutter.config import (
    NO_RULES_BODY,
    NO_RULES_TITLE,
    RESET_ALL_BODY,
    RESET_ALL_TITLE,
    RESET_INDEX_BODY,
    RESET_INDEX_TITLE,
    RESET_RULES_BODY,
    RESET_RULES_TITLE,
    int_pref,
    is_configured,
    seed_defaults,
)
from gdeclutter.database import has_indexed, has_rules, init_db, reset_db, reset_index, reset_rules
from gdeclutter.tui.common import CSS_PATH
from gdeclutter.tui.config_app import ConfigScreen
from gdeclutter.tui.dialogs import AlertScreen, ConfirmScreen
from gdeclutter.tui.app import SenderTableScreen
from gdeclutter.tui.modes import ExportScreen, ImportScreen, IndexScreen

LOGO = (
    "     ▗▄▄▖    ▗▄▄▄ ▗▄▄▄▖ ▗▄▄▖▗▖   ▗▖ ▗▖▗▄▄▄▖▗▄▄▄▖▗▄▄▄▖▗▄▄▖     \n"
    "    ▐▌       ▐▌  █▐▌   ▐▌   ▐▌   ▐▌ ▐▌  █    █  ▐▌   ▐▌ ▐▌    \n"
    "    ▐▌▝▜▌    ▐▌  █▐▛▀▀▘▐▌   ▐▌   ▐▌ ▐▌  █    █  ▐▛▀▀▘▐▛▀▚▖    \n"
    "    ▝▚▄▞▘    ▐▙▄▄▀▐▙▄▄▖▝▚▄▄▖▐▙▄▄▖▝▚▄▞▘  █    █  ▐▙▄▄▖▐▌ ▐▌    "
)

MENU_ITEMS = (
    ("config", "Config"),
    ("import", "Import"),
    ("index", "Index"),
    ("analysis", "Analysis"),
    ("rules", "Rules"),
    ("export", "Export"),
    ("reset-index", "Reset index"),
    ("reset-rules", "Reset rules"),
    ("reset", "Reset all"),
    ("exit", "Exit"),
)


class MenuScreen(Screen):
    BINDINGS = [
        Binding("1", "pick('config')", "Config", show=False, priority=True),
        Binding("2", "pick('import')", "Import", show=False, priority=True),
        Binding("3", "pick('index')", "Index", show=False, priority=True),
        Binding("4", "pick('analysis')", "Analysis", show=False, priority=True),
        Binding("5", "pick('rules')", "Rules", show=False, priority=True),
        Binding("6", "pick('export')", "Export", show=False, priority=True),
        Binding("7", "pick('reset-index')", "Reset index", show=False, priority=True),
        Binding("8", "pick('reset-rules')", "Reset rules", show=False, priority=True),
        Binding("9", "pick('reset')", "Reset all", show=False, priority=True),
        Binding("q", "pick('exit')", "Exit", show=False, priority=True),
        Binding("escape", "pick('exit')", "Exit", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="menu-body"):
            with Vertical(id="menu-panel"):
                yield Static(LOGO, id="logo")
                yield Static(f"v{__version__}", id="version")
                yield OptionList(
                    *[
                        Option(f"  {index}  {label}", id=command)
                        for index, (command, label) in enumerate(MENU_ITEMS, start=1)
                    ],
                    id="menu-choices",
                )
                yield Static("↑↓  Enter  ·  1–9 shortcut  ·  Esc quit", id="menu-hint")
        yield Static(
            "Neil Innes  ·  MIT License  ·  Copyright (c) 2026",
            id="legal-footer",
        )

    def on_mount(self) -> None:
        self.query_one("#menu-choices", OptionList).focus()

    def action_pick(self, choice: str) -> None:
        self._open(choice)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        choice = event.option.id
        if choice:
            self._open(choice)

    def _open(self, choice: str) -> None:
        if choice == "exit":
            self.app.exit()
            return
        if choice == "config":
            self.app.push_screen(ConfigScreen())
            return
        if choice == "import":
            self.app.push_screen(ImportScreen())
            return
        if choice == "index":
            if not is_configured():
                self.app.push_screen(
                    AlertScreen(
                        "Email and App Password are not set.",
                        "Enter them in Config before indexing.\n"
                        "Create an App Password at https://myaccount.google.com/apppasswords",
                    ),
                    self._after_index_config_alert,
                )
                return
            self.app.push_screen(IndexScreen())
            return
        if choice == "analysis":
            if not has_indexed():
                self.app.push_screen(
                    AlertScreen(
                        "No indexed mail yet.",
                        "Run Index first so Analysis has senders to show.",
                    )
                )
                return
            self.app.push_screen(
                SenderTableScreen(
                    view="primary",
                    minimum=int_pref("pref_min_emails", 10),
                    months=int_pref("pref_analysis_months", 3),
                )
            )
            return
        if choice == "rules":
            if not has_indexed() and not has_rules():
                self.app.push_screen(AlertScreen(NO_RULES_TITLE, NO_RULES_BODY))
                return
            self.app.push_screen(
                SenderTableScreen(rules_only=True, view="all", minimum=0, months=0)
            )
            return
        if choice == "export":
            if not has_rules():
                self.app.push_screen(AlertScreen(NO_RULES_TITLE, NO_RULES_BODY))
                return
            self.app.push_screen(ExportScreen())
            return
        if choice == "reset-index":
            self.app.push_screen(
                ConfirmScreen(
                    RESET_INDEX_TITLE,
                    RESET_INDEX_BODY,
                    ok_label="Reset index",
                ),
                self._after_reset_index_confirm,
            )
            return
        if choice == "reset-rules":
            self.app.push_screen(
                ConfirmScreen(
                    RESET_RULES_TITLE,
                    RESET_RULES_BODY,
                    ok_label="Reset rules",
                ),
                self._after_reset_rules_confirm,
            )
            return
        if choice == "reset":
            self.app.push_screen(
                ConfirmScreen(
                    RESET_ALL_TITLE,
                    RESET_ALL_BODY,
                    ok_label="Reset",
                ),
                self._after_reset_confirm,
            )

    def _after_index_config_alert(self, confirmed: bool) -> None:
        if confirmed:
            self.app.push_screen(ConfigScreen())

    def _after_reset_index_confirm(self, confirmed: bool) -> None:
        if not confirmed:
            return
        reset_index()
        seed_defaults()
        self.app.push_screen(
            AlertScreen(
                "Index reset",
                "Indexed senders and counts were cleared. Rules and config are unchanged. Run Index again.",
            )
        )

    def _after_reset_rules_confirm(self, confirmed: bool) -> None:
        if not confirmed:
            return
        reset_rules()
        self.app.push_screen(
            AlertScreen(
                "Rules reset",
                "Rules and imported filters were cleared. Indexed mail and config are unchanged.",
            )
        )

    def _after_reset_confirm(self, confirmed: bool) -> None:
        if not confirmed:
            return
        reset_db()
        init_db()
        seed_defaults()
        self.app.push_screen(
            AlertScreen(
                "Reset complete",
                "GDeclutter is back to a fresh install.",
            )
        )


class MenuApp(App):
    CSS_PATH = CSS_PATH

    def on_mount(self) -> None:
        self.title = "GDeclutter"

    def get_default_screen(self) -> Screen:
        return MenuScreen()
