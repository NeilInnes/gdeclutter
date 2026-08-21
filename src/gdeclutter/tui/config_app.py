"""Textual configuration form."""

from __future__ import annotations

from typing import Any, Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Input, Label, OptionList, Static
from textual.widgets.option_list import Option

from gdeclutter.config import (
    CONFIG_FIELDS,
    FIELD_LABELS,
    INDEX_TARGETS,
    get_all,
    set_value,
)
from gdeclutter.tui.common import CSS_PATH, leave_mode


def _display_value(key: str, value: str) -> str:
    if key == "app_password":
        if not value:
            return "(not set)"
        return "•" * min(len(value.replace(" ", "")), 16)
    if not value:
        return "(not set)"
    return value


def _option_prompt(key: str, value: str) -> str:
    return f"{FIELD_LABELS[key]:<34} {_display_value(key, value)}"


class EditValueScreen(ModalScreen[Optional[str]]):
    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False, priority=True),
    ]

    def __init__(self, title: str, value: str, *, password: bool = False) -> None:
        super().__init__()
        self._title = title
        self._value = value
        self._password = password

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self._title)
            yield Input(
                value=self._value,
                password=self._password,
                id="value",
            )
            with Horizontal(id="buttons"):
                yield Button("OK", id="ok", variant="primary")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#value", Input).focus()

    def _read_value(self) -> str:
        value = self.query_one("#value", Input).value
        if self._password:
            return value.replace(" ", "")
        return value

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(self._read_value())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self.dismiss(self._read_value())
        else:
            self.dismiss(None)


class ChoiceScreen(ModalScreen[Optional[str]]):
    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False, priority=True),
    ]

    def __init__(self, title: str, options: tuple[str, ...], current: str) -> None:
        super().__init__()
        self._title = title
        self._options = options
        self._current = current

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self._title)
            yield OptionList(
                *[Option(opt, id=opt) for opt in self._options],
                id="choices",
            )
            with Horizontal(id="buttons"):
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        options = self.query_one("#choices", OptionList)
        try:
            idx = self._options.index(self._current)
            options.highlighted = idx
        except ValueError:
            pass
        options.focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.prompt))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)


class ConfigScreen(Screen):
    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("e", "edit", "Edit", show=False, priority=True),
        Binding("s", "save_and_exit", "Save", show=False, priority=True),
        Binding("q", "back", "Menu", show=False, priority=True),
        Binding("escape", "back", "Menu", show=False, priority=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        stored = get_all()
        self.values: dict[str, str] = {key: stored.get(key, "") for key in CONFIG_FIELDS}

    def compose(self) -> ComposeResult:
        with Vertical(id="mode-body"):
            with Vertical(id="config-panel"):
                yield Static("GDeclutter  ·  Config", id="mode-title")
                yield Static("Gmail credentials and analysis defaults", id="mode-subtitle")
                yield OptionList(id="settings")
                yield Static("Enter edit  ·  S save  ·  Esc menu", id="mode-keys")
        yield Static(
            "Neil Innes  ·  MIT License  ·  Copyright (c) 2026",
            id="legal-footer",
        )

    def on_mount(self) -> None:
        self._refresh_list()
        self.query_one("#settings", OptionList).focus()

    def _refresh_list(self) -> None:
        options = self.query_one("#settings", OptionList)
        highlighted = options.highlighted
        options.clear_options()
        options.add_options(
            [
                Option(_option_prompt(key, self.values.get(key, "")), id=key)
                for key in CONFIG_FIELDS
            ]
        )
        if highlighted is not None and highlighted < len(CONFIG_FIELDS):
            options.highlighted = highlighted

    def action_edit(self) -> None:
        options = self.query_one("#settings", OptionList)
        highlighted = options.highlighted
        if highlighted is None:
            return
        option = options.get_option_at_index(highlighted)
        if option.id:
            self._edit_key(option.id)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        key = event.option.id
        if key:
            self._edit_key(key)

    def _edit_key(self, key: str) -> None:
        label = FIELD_LABELS.get(key, key)
        current = self.values.get(key, "")
        if key == "pref_index_target":
            self.app.push_screen(
                ChoiceScreen("Index target", INDEX_TARGETS, current or "inbox"),
                lambda value: self._apply_edit(key, value),
            )
            return
        self.app.push_screen(
            EditValueScreen(label, current, password=(key == "app_password")),
            lambda value: self._apply_edit(key, value),
        )

    def _apply_edit(self, key: str, value: Optional[str]) -> None:
        if value is None:
            return
        error = _validate(key, value)
        if error:
            self.notify(error, severity="error")
            return
        if key == "app_password":
            self.values[key] = value.replace(" ", "")
        elif key == "pref_index_target":
            self.values[key] = value.strip().lower()
        else:
            self.values[key] = value.strip()
        self._refresh_list()

    def action_save_and_exit(self) -> None:
        error = _validate("email", self.values.get("email", ""))
        if error and self.values.get("email", "").strip():
            self.notify(error, severity="error")
            return
        for key in CONFIG_FIELDS:
            set_value(key, self.values.get(key, ""))
        leave_mode(self, True)

    def action_back(self) -> None:
        leave_mode(self, False)


class ConfigApp(App[bool]):
    CSS_PATH = CSS_PATH

    def get_default_screen(self) -> Screen:
        return ConfigScreen()


def _validate(key: str, value: str) -> Optional[str]:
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
