"""Import, export, and index Textual screens."""

from __future__ import annotations

import math
import pathlib
import statistics
import time
from collections import deque
from typing import Optional

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Input, Label, ProgressBar, Static

from gdeclutter import GDeclutterError
from gdeclutter.config import (
    IMPORT_REPLACE_BODY,
    IMPORT_REPLACE_TITLE,
    INDEX_RECOUNT_BODY,
    INDEX_RECOUNT_TITLE,
    SAVE_PATH_TITLE,
    get_value,
    index_recount_required,
    is_configured,
    remember_index_run,
    resolve_index_flags,
)
from gdeclutter.database import has_rules, reset_index_counts
from gdeclutter.imap import FETCH_BATCH_SIZE, IndexCancelled, index_mailbox
from gdeclutter.tui.common import CSS, leave_mode
from gdeclutter.tui.dialogs import AlertScreen, ConfirmScreen
from gdeclutter.xml_handler import (
    GMAIL_IMPORT_HINT,
    export_to_path,
    import_from_path,
    io_path_needs_save,
    remembered_io_path,
    save_io_path,
)

IMPORT_WARNING = (
    "Optional: load a Gmail filter export so GDeclutter can restore GDeclutter_Managed rules.\n"
    "Your other Gmail filters are stored locally but are not written back on export.\n\n"
    "When you later import GDeclutter XML into Gmail, delete old GDeclutter_Managed\n"
    "filters first, then tick \"Apply new filters to existing email\"."
)


def format_remaining(seconds: float) -> str:
    """Human remaining-time text, e.g. '~4 min remaining'."""
    total = max(0, math.ceil(seconds))
    if total < 5:
        return "a few seconds remaining"
    if total < 90:
        return f"~{total} sec remaining"
    minutes = int(round(total / 60))
    minutes = math.ceil(total / 60)
    if minutes < 90:
        return f"~{minutes} min remaining"
    hours, mins = divmod(minutes, 60)
    if mins == 0:
        return f"~{hours} hr remaining"
    return f"~{hours}h {mins:02d}m remaining"


class ETACalculator:
    """Calculates ETA using a rolling median with a blend of recent trends."""
    def __init__(
        self,
        window_size: int = 250,
        min_samples: int = 50,
        recent_window: int = 25,
        recent_bias: float = 0.1
    ):
        self.window_size = window_size
        self.min_samples = min_samples
        self.recent_window = recent_window
        self.recent_bias = recent_bias

        self._rates: deque[float] = deque(maxlen=window_size)
        self._last_time: float = 0.0
        self._last_done: int = 0

    def start(self) -> None:
        """Reset the timer for a new folder."""
        self._last_time = time.monotonic()
        self._last_done = 0
        self._rates.clear()

    def get_eta(self, done: int, total: int) -> str:
        if total <= 0 or done <= 0 or done >= total:
            return ""

        now = time.monotonic()
        delta_done = done - self._last_done
        delta_time = now - self._last_time

        # Only record a new rate if we actually processed a batch
        if delta_done > 0:
            rate = delta_time / delta_done
            self._rates.append(rate)
            self._last_done = done
            self._last_time = now

        # Warmup: Wait until we have enough batches to form a reliable median
        if len(self._rates) < self.min_samples:
            return "estimating…"

        # 1. Calculate the stable, long-term median
        base_median = statistics.median(self._rates)

        # 2. If we have enough samples, calculate the short-term trend and blend them
        if len(self._rates) >= self.recent_window:
            recent_rates = list(self._rates)[-self.recent_window:]
            trend_median = statistics.median(recent_rates)

            # Blend: 70% long-term stability, 30% short-term reality (by default)
            effective_rate = (base_median * (1.0 - self.recent_bias)) + (trend_median * self.recent_bias)
        else:
            effective_rate = base_median

        remaining_messages = total - done
        remaining_seconds = remaining_messages * effective_rate

        return format_remaining(remaining_seconds)


class ImportScreen(ModalScreen[None]):
    CSS = CSS
    BINDINGS = [
        Binding("escape", "cancel", "Menu", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Import Gmail filters")
            yield Static(IMPORT_WARNING, id="alert-body")
            yield Label("Path to mailFilters.xml")
            yield Input(value=str(remembered_io_path("import")), id="path")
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
        if has_rules():
            self.app.push_screen(
                ConfirmScreen(
                    IMPORT_REPLACE_TITLE,
                    IMPORT_REPLACE_BODY,
                    ok_label="Replace rules",
                ),
                self._after_replace_confirm,
            )
            return
        self._do_import()

    def _after_replace_confirm(self, confirmed: bool) -> None:
        if confirmed:
            self._do_import()

    def _do_import(self) -> None:
        raw = self.query_one("#path", Input).value.strip() or str(remembered_io_path("import"))
        path = pathlib.Path(raw).expanduser()
        try:
            total, managed, restored = import_from_path(path)
        except GDeclutterError as exc:
            self.app.push_screen(AlertScreen(exc.message, exc.remedy))
            return
        _offer_saved_path_then_leave(
            self,
            "import",
            path,
            "Import complete",
            f"Imported {total} filter(s) from {path}\n"
            f"{managed} GDeclutter-managed; restored {restored} rule(s).",
        )


class ExportScreen(ModalScreen[None]):
    CSS = CSS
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
            yield Input(value=str(remembered_io_path("export")), id="path")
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
        raw = self.query_one("#path", Input).value.strip() or str(remembered_io_path("export"))
        path = pathlib.Path(raw).expanduser()
        email = get_value("email", "").strip() or "user@gmail.com"
        try:
            export_to_path(path, email)
        except GDeclutterError as exc:
            self.app.push_screen(AlertScreen(exc.message, exc.remedy))
            return
        _offer_saved_path_then_leave(
            self,
            "export",
            path,
            "Export complete",
            f"Wrote filters to {path}\n\n{GMAIL_IMPORT_HINT}",
        )


def _offer_saved_path_then_leave(screen, kind: str, path: pathlib.Path, title: str, body: str) -> None:
    """Ask to remember a new path, then return to the menu with a completion alert."""

    def finish() -> None:
        app = screen.app
        leave_mode(screen)
        app.push_screen(AlertScreen(title, body))

    def after_save(confirmed: bool) -> None:
        if confirmed:
            save_io_path(kind, path)
        finish()

    if not io_path_needs_save(kind, path):
        finish()
        return

    def ask() -> None:
        screen.app.push_screen(
            ConfirmScreen(SAVE_PATH_TITLE, str(path), ok_label="Save", focus_ok=True),
            after_save,
        )

    screen.app.call_after_refresh(ask)


class IndexScreen(Screen):
    CSS = CSS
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
        self._eta_calc = ETACalculator()
        self._eta_text = ""
        self._resolved: tuple[int, bool, bool, str] = (12, False, False, "inbox")

    def compose(self) -> ComposeResult:
        with Vertical(id="mode-body"):
            with Vertical(id="index-panel"):
                yield Static("GDeclutter  ·  Index", id="mode-title")
                yield Static("Counting senders over IMAP", id="mode-subtitle")
                yield Static("Connecting…", id="index-status")
                yield ProgressBar(id="index-progress", show_eta=False)
                yield Static("", id="index-counts")
                yield Static("Progress is saved\n\n[bold white]S[/bold white] stop  ·  [bold white]Esc[/bold white] menu", id="mode-keys")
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
        months, archive, deleted, target = resolve_index_flags(
            self._months, self._archive, self._deleted, self._index_all
        )
        self._resolved = (months, archive, deleted, target)
        if index_recount_required(months, target):
            self.app.push_screen(
                ConfirmScreen(
                    INDEX_RECOUNT_TITLE,
                    INDEX_RECOUNT_BODY,
                    ok_label="Re-index",
                ),
                self._after_recount_confirm,
            )
            return
        self._begin_index()

    def _after_recount_confirm(self, confirmed: bool) -> None:
        if not confirmed:
            leave_mode(self)
            return
        reset_index_counts()
        self._begin_index()

    def _begin_index(self) -> None:
        months, archive, deleted, target = self._resolved
        remember_index_run(months, target)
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
            self._eta_calc.start()
            self._eta_text = ""

        self.query_one("#index-status", Static).update(f"Indexing {folder}")
        bar = self.query_one("#index-progress", ProgressBar)
        bar.update(total=max(total, 1), progress=done)

        if done == 0:
            self._eta_text = ""
        elif done >= total or done % FETCH_BATCH_SIZE == 0:
            self._eta_text = self._eta_calc.get_eta(done, total)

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
    CSS = CSS

    def __init__(self, **kwargs) -> None:
        self._index_kwargs = kwargs
        super().__init__()

    def get_default_screen(self) -> Screen:
        return IndexScreen(**self._index_kwargs)
