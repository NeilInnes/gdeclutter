"""CLI arguments, flags, and the main menu."""

from __future__ import annotations

import csv
import json
import pathlib
import sys

import click
from rich.console import Console
from rich.table import Table

from gdeclutter import GDeclutterError, __version__
from gdeclutter.config import (
    CONFIG_FIELDS,
    FIELD_LABELS,
    get_all,
    get_value,
    int_pref,
    seed_defaults,
)
from gdeclutter.database import db_session, init_db, list_analysis_rows, reset_db
from gdeclutter.xml_handler import DEFAULT_EXPORT_PATH, DEFAULT_IMPORT_PATH, ensure_io_dirs, export_to_path, import_from_path

CONSOLE = Console()
ERROR_CONSOLE = Console(stderr=True)

LICENSE_TEXT = (
    "License: MIT\n"
    "Copyright (c) 2026 Neil Innes\n"
    "https://opensource.org/licenses/MIT"
)

HELP_EPILOG = f"""
Operating modes (in typical order): config, import, index, analysis, export.

Config must be completed before Index. Import should happen before Analysis so
existing Gmail filters are preserved on export.

{LICENSE_TEXT}
"""


def _ensure_db() -> None:
    init_db()
    seed_defaults()
    ensure_io_dirs()


def _report_error(exc: BaseException) -> None:
    if isinstance(exc, GDeclutterError):
        ERROR_CONSOLE.print(f"[red]{exc.message}[/red]")
        if exc.remedy:
            ERROR_CONSOLE.print(exc.remedy)
        return
    ERROR_CONSOLE.print(f"[red]Unexpected error:[/red] {exc}")
    ERROR_CONSOLE.print("If this keeps happening, run: gdeclutter --help")


def _mask_password(value: str, show_secrets: bool) -> str:
    if show_secrets:
        return value
    if not value:
        return ""
    return "********"


def _config_records(show_secrets: bool) -> list[dict[str, str]]:
    stored = get_all()
    records = []
    for key in CONFIG_FIELDS:
        value = stored.get(key, "")
        if key == "app_password":
            value = _mask_password(value, show_secrets)
        records.append({"key": key, "label": FIELD_LABELS[key], "value": value})
    return records


def _print_config_table(show_secrets: bool = False) -> None:
    table = Table(title="GDeclutter configuration")
    table.add_column("Setting")
    table.add_column("Key")
    table.add_column("Value")
    for row in _config_records(show_secrets):
        table.add_row(row["label"], row["key"], row["value"])
    CONSOLE.print(table)


def _analysis_records(rows: list[dict]) -> list[dict]:
    return [
        {
            "Sender": row["sender"],
            "Last Seen": row["last_seen"],
            "1M": row["count_1m"],
            "3M": row["count_3m"],
            "6M": row["count_6m"],
            "12M": row["count_12m"],
            "All": row["count_all"],
            "Rule": row["rule"],
        }
        for row in rows
    ]


def _print_sender_table(rows: list[dict], title: str) -> None:
    table = Table(title=title)
    for col in ("Sender", "Last Seen", "1M", "3M", "6M", "12M", "All", "Rule"):
        table.add_column(col, justify="right" if col not in {"Sender", "Last Seen", "Rule"} else "left")
    for row in _analysis_records(rows):
        table.add_row(
            str(row["Sender"]),
            str(row["Last Seen"]),
            str(row["1M"]),
            str(row["3M"]),
            str(row["6M"]),
            str(row["12M"]),
            str(row["All"]),
            str(row["Rule"]),
        )
    CONSOLE.print(table)


def _emit_csv(rows: list[dict]) -> None:
    records = _analysis_records(rows)
    if not records:
        return
    writer = csv.DictWriter(sys.stdout, fieldnames=list(records[0].keys()))
    writer.writeheader()
    writer.writerows(records)


def _emit_json(payload) -> None:
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")


def _load_analysis_rows(*, domain_view: bool, minimum: int, months: int, rules_only: bool) -> list[dict]:
    with db_session() as conn:
        return list_analysis_rows(
            conn,
            domain_view=domain_view,
            minimum=minimum,
            months=months,
            rules_only=rules_only,
        )


def show_main_menu() -> None:
    """Display the Textual menu when no command is passed."""
    from gdeclutter.tui.menu import MenuApp

    MenuApp().run()


@click.group(
    invoke_without_command=True,
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog=HELP_EPILOG,
)
@click.version_option(
    version=__version__,
    prog_name="GDeclutter",
    message="%(prog)s %(version)s\nA local CLI tool to index and declutter Gmail inboxes using IMAP and XML filters.\n\n"
    + LICENSE_TEXT,
)
@click.pass_context
def main(ctx: click.Context) -> None:
    """GDeclutter — a local CLI tool to index and declutter Gmail inboxes.

    \b
    Modes and flags:
      config   [--print] [--json] [--show-secrets]
               Set Gmail credentials and analysis defaults
      import   [PATH]
               Import a Gmail mailFilters.xml export (default: import/mailFilters.xml)
      index    [--months N] [--archive] [--deleted] [--all]
               Count senders via IMAP (resumable)
      analysis [--email] [--minimum N] [--months N] [--csv] [--json]
               Review senders and assign Label/Archive/Delete rules (domains by default)
      rules    [--email] [--print] [--csv] [--json]
               View and change existing rules (domains by default)
      export   [--output PATH]
               Write Gmail-compatible filter XML (default: export/mailFilters.xml)
      reset
               Wipe local data and start fresh
    """
    try:
        _ensure_db()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)
    if ctx.invoked_subcommand is None:
        show_main_menu()


@main.command()
@click.option("--json", "as_json", is_flag=True, help="Print configuration as JSON (non-interactive).")
@click.option("--print", "as_table", is_flag=True, help="Print configuration as a table (non-interactive).")
@click.option("--show-secrets", is_flag=True, help="Include the App Password in non-interactive output.")
def config(as_json: bool, as_table: bool, show_secrets: bool) -> None:
    """Configure your Gmail address, App Password, and defaults."""
    try:
        if as_json:
            payload = {row["key"]: row["value"] for row in _config_records(show_secrets)}
            _emit_json(payload)
            return
        if as_table:
            _print_config_table(show_secrets)
            return
        from gdeclutter.tui.config_app import ConfigApp

        ConfigApp().run()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command(name="import")
@click.argument(
    "xml_path",
    required=False,
    default=None,
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
)
def import_filters(xml_path: pathlib.Path | None) -> None:
    """Import your current filters from a Gmail XML export."""
    try:
        click.secho(
            "WARNING: Import stores a local copy of your filters.\n"
            "Non-GDeclutter filters are preserved exactly on export.\n"
            "GDeclutter-managed filters are regenerated from your rules on export.\n"
            "Skip import and you may wipe Gmail filters you have not stored here.",
            fg="yellow",
        )
        path = xml_path if xml_path is not None else DEFAULT_IMPORT_PATH
        total, managed = import_from_path(path)
        click.echo(
            f"Imported {total} filter(s) from {path} "
            f"({managed} already managed by GDeclutter)."
        )
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option(
    "--months",
    type=int,
    default=None,
    help="Months to index (0 = all time). Defaults to saved preference.",
)
@click.option("--archive", is_flag=True, help="Index All Mail (inbox + archived) instead of Inbox only.")
@click.option("--deleted", is_flag=True, help="Also index deleted mail in a separate pass.")
@click.option("--all", "index_all", is_flag=True, help="Shortcut for --archive and --deleted.")
def index(months: int | None, archive: bool, deleted: bool, index_all: bool) -> None:
    """Parse your Google mailbox and count received emails/domains."""
    try:
        from gdeclutter.tui.modes import IndexApp

        IndexApp(
            months=months,
            archive=archive,
            deleted=deleted,
            index_all=index_all,
        ).run()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option("--email", "email_view", is_flag=True, help="Show individual email addresses instead of domains.")
@click.option("--domain", "domain_flag", is_flag=True, help="Show domains (default).")
@click.option("--minimum", type=int, default=None, help="Minimum emails in the selected window. Defaults to saved preference.")
@click.option("--months", type=int, default=None, help="Time window in months (0 = all time). Defaults to saved preference.")
@click.option("--csv", "as_csv", is_flag=True, help="Output rows as CSV (non-interactive).")
@click.option("--json", "as_json", is_flag=True, help="Output rows as JSON (non-interactive).")
def analysis(
    email_view: bool,
    domain_flag: bool,
    minimum: int | None,
    months: int | None,
    as_csv: bool,
    as_json: bool,
) -> None:
    """Analyze indexed senders and create Label, Archive, or Delete rules."""
    try:
        if minimum is None:
            minimum = int_pref("pref_min_emails", 10)
        if months is None:
            months = int_pref("pref_analysis_months", 3)
        domain_view = not email_view
        if as_csv or as_json:
            rows = _load_analysis_rows(
                domain_view=domain_view,
                minimum=minimum,
                months=months,
                rules_only=False,
            )
            if as_json:
                _emit_json(_analysis_records(rows))
            else:
                _emit_csv(rows)
            return
        from gdeclutter.tui.app import AnalysisApp

        AnalysisApp(domain_view=domain_view, minimum=minimum, months=months).run()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option("--csv", "as_csv", is_flag=True, help="Output rules as CSV (non-interactive).")
@click.option("--json", "as_json", is_flag=True, help="Output rules as JSON (non-interactive).")
@click.option("--print", "as_table", is_flag=True, help="Print rules as a table (non-interactive).")
@click.option("--email", "email_view", is_flag=True, help="Show email rules instead of domain rules.")
@click.option("--domain", "domain_flag", is_flag=True, help="Show domain rules (default).")
def rules(as_csv: bool, as_json: bool, as_table: bool, email_view: bool, domain_flag: bool) -> None:
    """View and modify currently configured rules."""
    try:
        domain_view = not email_view
        if as_csv or as_json or as_table:
            rows = _load_analysis_rows(
                domain_view=domain_view,
                minimum=0,
                months=0,
                rules_only=True,
            )
            if as_json:
                _emit_json(_analysis_records(rows))
            elif as_csv:
                _emit_csv(rows)
            else:
                _print_sender_table(rows, "GDeclutter rules")
            return
        from gdeclutter.tui.app import RulesApp

        RulesApp(domain_view=domain_view).run()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option(
    "--output",
    "output_path",
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
    default=DEFAULT_EXPORT_PATH,
    show_default=True,
    help="Where to write the Gmail filter XML.",
)
def export(output_path: pathlib.Path) -> None:
    """Export filters into Gmail's XML import format."""
    try:
        email = get_value("email", "").strip() or "user@gmail.com"
        export_to_path(output_path, email)
        click.echo(f"Wrote filters to {output_path}")
        click.echo("In Gmail: See all settings → Filters and Blocked Addresses → Import filters.")
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
def reset() -> None:
    """Reset the database and clear all keys/passwords."""
    try:
        from textual.app import App
        from gdeclutter.tui.common import CSS_PATH
        from gdeclutter.tui.dialogs import ConfirmScreen

        class ResetApp(App[bool]):
            CSS_PATH = CSS_PATH

            def on_mount(self) -> None:
                self.push_screen(
                    ConfirmScreen(
                        "Reset GDeclutter?",
                        "This wipes the local database, including credentials, index data, and rules.",
                        ok_label="Reset",
                    ),
                    self.exit,
                )

        if not ResetApp().run():
            return
        reset_db()
        init_db()
        seed_defaults()
        click.echo("Database reset. GDeclutter is back to a fresh install.")
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
