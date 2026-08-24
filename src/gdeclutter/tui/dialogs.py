"""Centered alert and confirm dialogs."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Label, Static

from gdeclutter.config import RESET_BODY, RESET_TITLE, reset_selection_to_actions
from gdeclutter.tui.common import CSS


class AlertScreen(ModalScreen[bool]):
    """A single-OK dialog. Escape returns to the previous screen without OK."""

    CSS = CSS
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

    CSS = CSS
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False, priority=True),
        Binding("enter", "confirm_focused", "Confirm", show=False, priority=True),
    ]

    def __init__(
        self,
        title: str,
        body: str = "",
        *,
        ok_label: str = "OK",
        focus_ok: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        self._body = body
        self._ok_label = ok_label
        self._focus_ok = focus_ok

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self._title, id="alert-title")
            if self._body:
                yield Static(self._body, id="alert-body")
            with Horizontal(id="buttons"):
                yield Button(self._ok_label, id="ok", variant="primary" if self._focus_ok else "error")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#ok" if self._focus_ok else "#cancel", Button).focus()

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


class ResetScreen(ModalScreen[list[str] | None]):
    """Checkbox Reset dialog: Index, Rules, and All (full wipe)."""

    CSS = CSS
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False, priority=True),
        Binding("enter", "confirm_focused", "Confirm", show=False, priority=True),
    ]

    def __init__(self, *, index: bool = False, rules: bool = False, wipe_all: bool = False) -> None:
        super().__init__()
        self._index = index or wipe_all
        self._rules = rules or wipe_all
        self._wipe_all = wipe_all

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(RESET_TITLE, id="alert-title")
            yield Static(RESET_BODY, id="alert-body")
            yield Checkbox("Index", value=self._index, id="reset-index", disabled=self._wipe_all)
            yield Checkbox("Rules", value=self._rules, id="reset-rules", disabled=self._wipe_all)
            yield Checkbox("All", value=self._wipe_all, id="reset-all")
            with Horizontal(id="buttons"):
                yield Button("Reset", id="ok", variant="error")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def _lock_partial(self, locked: bool) -> None:
        index = self.query_one("#reset-index", Checkbox)
        rules = self.query_one("#reset-rules", Checkbox)
        if locked:
            index.value = True
            rules.value = True
        index.disabled = locked
        rules.disabled = locked

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if event.checkbox.id == "reset-all":
            self._lock_partial(event.value)

    def _actions(self) -> list[str]:
        return reset_selection_to_actions(
            self.query_one("#reset-index", Checkbox).value,
            self.query_one("#reset-rules", Checkbox).value,
            self.query_one("#reset-all", Checkbox).value,
        )

    def action_ok(self) -> None:
        actions = self._actions()
        if not actions:
            return
        self.dismiss(actions)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_confirm_focused(self) -> None:
        focused = self.focused
        if isinstance(focused, Button) and focused.id == "cancel":
            self.action_cancel()
            return
        self.action_ok()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self.action_ok()
            return
        self.action_cancel()


class ResetApp(App[list[str] | None]):
    """Standalone Reset dialog when `gdeclutter reset` is run from the shell."""

    CSS = CSS

    def __init__(self, *, index: bool = True, rules: bool = False, wipe_all: bool = False) -> None:
        super().__init__()
        self._index = index
        self._rules = rules
        self._wipe_all = wipe_all

    def on_mount(self) -> None:
        self.push_screen(
            ResetScreen(index=self._index, rules=self._rules, wipe_all=self._wipe_all),
            self.exit,
        )
