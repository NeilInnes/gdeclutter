"""Import, export, and index Textual screens."""

from __future__ import annotations

import pathlib
import time
from typing import Optional

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Input, Label, ProgressBar, Static

from gdeclutter import GDeclutterError
from gdeclutter.config import get_value, int_pref, is_configured
from gdeclutter.imap import FETCH_BATCH_SIZE, IndexCancelled, index_mailbox
from gdeclutter.tui.common import CSS_PATH, leave_mode
from gdeclutter.tui.dialogs import AlertScreen
from gdeclutter.xml_handler import (
    DEFAULT_EXPORT_PATH,
    DEFAULT_IMPORT_PATH,
    GMAIL_IMPORT_HINT,
    export_to_path,
    import_from_path,
)

IMPORT_WARNING = (
    "Optional: load a Gmail filter export so GDeclutter can restore GDeclutter_Managed rules.\n"
    "Your other Gmail filters are stored locally but are not written back on export.\n\n"
    "When you later import GDeclutter XML into Gmail, delete old GDeclutter_Managed\n"
    "filters first, then tick \"Apply new filters to existing email\"."
)


def format_remaining(seconds: float) -> str:
    """Human remaining-time text, e.g. '~4 min remaining'."""
    total = max(0, int(round(seconds)))
    if total < 5:
        return "a few seconds remaining"
    if total < 90:
        return f"~{total} sec remaining"
    minutes = int(round(total / 60))
    if minutes < 90:
        return f"~{minutes} min remaining"
    hours, mins = divmod(minutes, 60)
    if mins == 0:
        return f"~{hours} hr remaining"
    return f"~{hours}h {mins:02d}m remaining"


def _eta_label(done: int, total: int, started: Optional[float]) -> str:
    if total <= 0 or done <= 0 or done >= total or started is None:
        return ""
    elapsed = time.monotonic() - started
    if elapsed < 2:
        return "estimating…"
    remaining = (total - done) * (elapsed / done)
    return format_remaining(remaining)


class ImportScreen(ModalScreen[None]):
    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "cancel", "Menu", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Import Gmail filters")
            yield Static(IMPORT_WARNING, id="alert-body")
            yield Label("Path to mailFilters.xml")
            yield Input(value=str(DEFAULT_IMPORT_PATH), id="path")
            with Horizontal(id="buttons"):
                yield Button("Import", id="ok", variant="primary")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#path", Input).focus()

    def action_cancel(self) -> None:
        leave_mode(self)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.action_cancel()
            return
        self._import()

    def on_input_submitted(self) -> None:
        self._import()

    def _import(self) -> None:
        raw = self.query_one("#path", Input).value.strip() or str(DEFAULT_IMPORT_PATH)
        try:
            total, managed, restored = import_from_path(pathlib.Path(raw).expanduser())
        except GDeclutterError as exc:
            self.app.push_screen(AlertScreen(exc.message, exc.remedy))
            return
        app = self.app
        leave_mode(self)
        app.push_screen(
            AlertScreen(
                "Import complete",
                f"Imported {total} filter(s) from {raw}\n"
                f"{managed} GDeclutter-managed; restored {restored} rule(s).",
            )
        )


class ExportScreen(ModalScreen[None]):
    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "cancel", "Menu", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Export Gmail filters")
            yield Static(
                "Writes only GDeclutter-managed filters.\n"
                "Your other Gmail rules are not included — Gmail lets you choose which to import.",
                id="alert-body",
            )
            yield Label("Output path")
            yield Input(value=str(DEFAULT_EXPORT_PATH), id="path")
            with Horizontal(id="buttons"):
                yield Button("Export", id="ok", variant="primary")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#path", Input).focus()

    def action_cancel(self) -> None:
        leave_mode(self)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.action_cancel()
            return
        self._export()

    def on_input_submitted(self) -> None:
        self._export()

    def _export(self) -> None:
        raw = self.query_one("#path", Input).value.strip() or str(DEFAULT_EXPORT_PATH)
        path = pathlib.Path(raw).expanduser()
        email = get_value("email", "").strip() or "user@gmail.com"
        try:
            export_to_path(path, email)
        except GDeclutterError as exc:
            self.app.push_screen(AlertScreen(exc.message, exc.remedy))
            return
        app = self.app
        leave_mode(self)
        app.push_screen(
            AlertScreen(
                "Export complete",
                f"Wrote filters to {path}\n\n{GMAIL_IMPORT_HINT}",
            )
        )


class IndexScreen(Screen):
    CSS_PATH = CSS_PATH
    BINDINGS = [
        Binding("escape", "stop", "Stop", show=False, priority=True),
        Binding("q", "stop", "Stop", show=False, priority=True),
        Binding("s", "stop", "Stop", show=False, priority=True),
    ]

    def __init__(
        self,
        *,
        months: Optional[int] = None,
        archive: bool = False,
        deleted: bool = False,
        index_all: bool = False,
    ) -> None:
        super().__init__()
        self._months = months
        self._archive = archive
        self._deleted = deleted
        self._index_all = index_all
        self._stop = False
        self._running = False
        self._progress_folder: Optional[str] = None
        self._progress_started: Optional[float] = None
        self._eta_text = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="mode-body"):
            with Vertical(id="index-panel"):
                yield Static("GDeclutter  ·  Index", id="mode-title")
                yield Static("Counting senders over IMAP", id="mode-subtitle")
                yield Static("Connecting…", id="index-status")
                yield ProgressBar(id="index-progress", show_eta=False)
                yield Static("", id="index-counts")
                yield Static("S stop  ·  Esc menu  ·  progress is saved", id="mode-keys")
        yield Static(
            "Neil Innes  ·  MIT License  ·  Copyright (c) 2026",
            id="legal-footer",
        )

    def on_mount(self) -> None:
        if not is_configured():
            self.app.push_screen(
                AlertScreen(
                    "Email and App Password are not set.",
                    "Enter them in Config before indexing.\n"
                    "Create an App Password at https://myaccount.google.com/apppasswords",
                ),
                self._after_missing_config,
            )
            return
        self._start()

    def _after_missing_config(self, confirmed: bool) -> None:
        leave_mode(self)

    def _start(self) -> None:
        months = self._months if self._months is not None else int_pref("pref_index_months", 12)
        archive = self._archive
        deleted = self._deleted
        if self._index_all:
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
        self._running = True
        self._run_index(months, archive, deleted)

    def action_stop(self) -> None:
        if self._running:
            self._stop = True
            self.query_one("#index-status", Static).update("Stopping… progress will be saved.")
        else:
            leave_mode(self)

    def _update_progress(self, folder: str, done: int, total: int) -> None:
        if folder != self._progress_folder:
            self._progress_folder = folder
            self._progress_started = time.monotonic()
            self._eta_text = ""
        self.query_one("#index-status", Static).update(f"Indexing {folder}")
        bar = self.query_one("#index-progress", ProgressBar)
        bar.update(total=max(total, 1), progress=done)
        if done == 0:
            self._eta_text = ""
        elif done >= total or done % FETCH_BATCH_SIZE == 0:
            self._eta_text = _eta_label(done, total, self._progress_started)
        counts = f"{done} / {total} messages"
        if self._eta_text:
            counts = f"{counts}  ·  {self._eta_text}"
        self.query_one("#index-counts", Static).update(counts)

    @work(thread=True, exclusive=True)
    def _run_index(self, months: int, archive: bool, deleted: bool) -> None:
        def progress(folder: str, done: int, total: int) -> None:
            self.app.call_from_thread(self._update_progress, folder, done, total)

        try:
            totals = index_mailbox(
                months=months,
                archive=archive,
                deleted=deleted,
                progress=progress,
                should_cancel=lambda: self._stop,
            )
        except IndexCancelled as exc:
            self.app.call_from_thread(self._finished, exc.message, exc.remedy, True)
            return
        except GDeclutterError as exc:
            self.app.call_from_thread(self._finished, exc.message, exc.remedy, False)
            return
        except Exception as exc:
            self.app.call_from_thread(
                self._finished,
                "Indexing failed.",
                str(exc),
                False,
            )
            return
        lines = [f"{folder}: processed {count} message(s)" for folder, count in totals.items()]
        lines.append("Indexing complete. Open Analysis to create rules.")
        self.app.call_from_thread(self._finished, "Indexing complete", "\n".join(lines), True)

    def _finished(self, title: str, body: str, _ok: bool) -> None:
        self._running = False
        self.app.push_screen(AlertScreen(title, body), lambda _result: leave_mode(self))


class IndexApp(App):
    CSS_PATH = CSS_PATH

    def __init__(self, **kwargs) -> None:
        self._index_kwargs = kwargs
        super().__init__()

    def get_default_screen(self) -> Screen:
        return IndexScreen(**self._index_kwargs)
