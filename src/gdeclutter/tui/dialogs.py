"""Centered alert and confirm dialogs."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Static

from gdeclutter.config import (
    RESET_ALL_BODY,
    RESET_ALL_TITLE,
    RESET_INDEX_BODY,
    RESET_INDEX_TITLE,
    RESET_RULES_BODY,
    RESET_RULES_TITLE,
)
from gdeclutter.tui.common import CSS_PATH


class AlertScreen(ModalScreen[bool]):
    """A single-OK dialog. Escape returns to the previous screen without OK."""

    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "cancel", "Back", show=False, priority=True),
        Binding("enter", "ok", "OK", show=False, priority=True),
    ]

    def __init__(self, title: str, body: str = "") -> None:
        super().__init__()
        self._title = title
        self._body = body

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self._title, id="alert-title")
            if self._body:
                yield Static(self._body, id="alert-body")
            with Horizontal(id="buttons"):
                yield Button("OK", id="ok", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#ok", Button).focus()

    def action_ok(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self.action_ok()


class ConfirmScreen(ModalScreen[bool]):
    """OK / Cancel dialog. Escape cancels."""

    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False, priority=True),
        Binding("enter", "confirm_focused", "Confirm", show=False, priority=True),
    ]

    def __init__(self, title: str, body: str = "", *, ok_label: str = "OK") -> None:
        super().__init__()
        self._title = title
        self._body = body
        self._ok_label = ok_label

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self._title, id="alert-title")
            if self._body:
                yield Static(self._body, id="alert-body")
            with Horizontal(id="buttons"):
                yield Button(self._ok_label, id="ok", variant="error")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def action_ok(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)

    def action_confirm_focused(self) -> None:
        focused = self.focused
        if isinstance(focused, Button):
            self.dismiss(focused.id == "ok")
            return
        self.action_cancel()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "ok")


class ResetApp(App[bool]):
    """Standalone confirmation when `gdeclutter reset` is run from the shell."""

    CSS_PATH = CSS_PATH

    def __init__(self, *, mode: str = "index") -> None:
        super().__init__()
        self._mode = mode

    def on_mount(self) -> None:
        if self._mode == "index":
            self.push_screen(
                ConfirmScreen(RESET_INDEX_TITLE, RESET_INDEX_BODY, ok_label="Reset index"),
                self.exit,
            )
            return
        if self._mode == "rules":
            self.push_screen(
                ConfirmScreen(RESET_RULES_TITLE, RESET_RULES_BODY, ok_label="Reset rules"),
                self.exit,
            )
            return
        self.push_screen(
            ConfirmScreen(RESET_ALL_TITLE, RESET_ALL_BODY, ok_label="Reset"),
            self.exit,
        )
