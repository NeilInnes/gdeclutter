"""CLI arguments, flags, and the main menu."""

from __future__ import annotations

import csv
import json
import pathlib
import sys

import click
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from gdeclutter import GDeclutterError, __version__
from gdeclutter.config import (
    CONFIG_FIELDS,
    FIELD_LABELS,
    IMPORT_REPLACE_BODY,
    IMPORT_REPLACE_TITLE,
    INDEX_RECOUNT_BODY,
    INDEX_RECOUNT_TITLE,
    RESET_ALL_BODY,
    RESET_ALL_TITLE,
    RESET_INDEX_BODY,
    RESET_INDEX_TITLE,
    RESET_RULES_BODY,
    RESET_RULES_TITLE,
    SAVE_PATH_TITLE,
    reset_done_message,
    INDEX_TARGETS,
    get_all,
    get_value,
    index_recount_required,
    saved_index_recount_required,
    int_pref,
    is_configured,
    remember_index_run,
    resolve_index_flags,
    seed_defaults,
    set_value,
    validate_config_value,
)
from gdeclutter.database import (
    db_session,
    has_rules,
    init_db,
    list_analysis_rows,
    apply_reset_actions,
    reset_index_counts,
)
from gdeclutter.xml_handler import (
    GMAIL_IMPORT_HINT,
    ensure_io_dirs,
    export_to_path,
    import_from_path,
    io_path_needs_save,
    remembered_io_path,
    save_io_path,
)

CONSOLE = Console()
ERROR_CONSOLE = Console(stderr=True)

LICENSE_TEXT = (
    "License: MIT\n"
    "Copyright (c) 2026 Neil Innes\n"
    "https://opensource.org/licenses/MIT"
)

HELP_EPILOG = f"""
Operating modes (in typical order): config, index, analysis, export.

Config must be completed before Index. Export writes only GDeclutter-managed
filters; import those into Gmail after deleting any existing GDeclutter_Managed
filters, and tick "Apply new filters to existing email".

Pass --no-tui on the command (or after gdeclutter) to use plain terminal output.

{LICENSE_TEXT}
"""

NO_TUI_HELP = "Disable the Textual UI and use plain terminal prompts/output."


def _no_tui(local: bool = False) -> bool:
    if local:
        return True
    ctx = click.get_current_context(silent=True)
    if ctx is None:
        return False
    obj = ctx.find_root().obj
    return bool(obj and obj.get("no_tui"))


def _ensure_db() -> None:
    init_db()
    seed_defaults()
    ensure_io_dirs()


def _maybe_remember_io_path(kind: str, path: pathlib.Path, assume_yes: bool) -> None:
    if assume_yes or not io_path_needs_save(kind, path):
        return
    if click.confirm(SAVE_PATH_TITLE, default=True):
        save_io_path(kind, path)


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


def _analysis_records(rows: list[dict], *, include_type: bool = False) -> list[dict]:
    records = []
    for row in rows:
        record = {}
        if include_type:
            record["Type"] = row.get("type") or row.get("scope") or ""
        if row["rule"] == "-" and row.get("has_child_rules"):
            row["rule"] = "*"
        record.update(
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
        )
        records.append(record)
    return records


def _print_sender_table(rows: list[dict], title: str, *, include_type: bool = False) -> None:
    table = Table(title=title)
    columns = (("Type",) if include_type else ()) + (
        "Sender",
        "Last Seen",
        "1M",
        "3M",
        "6M",
        "12M",
        "All",
        "Rule",
    )
    left = {"Type", "Sender", "Last Seen", "Rule"}
    for col in columns:
        table.add_column(col, justify="left" if col in left else "right")
    for row in _analysis_records(rows, include_type=include_type):
        table.add_row(*(str(row[col]) for col in columns))
    CONSOLE.print(table)


def _emit_csv(rows: list[dict], *, include_type: bool = False) -> None:
    records = _analysis_records(rows, include_type=include_type)
    if not records:
        return
    writer = csv.DictWriter(sys.stdout, fieldnames=list(records[0].keys()))
    writer.writeheader()
    writer.writerows(records)


def _emit_json(payload) -> None:
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")


def _load_analysis_rows(*, view: str, minimum: int, months: int, rules_only: bool) -> list[dict]:
    with db_session() as conn:
        return list_analysis_rows(
            conn,
            view=view,
            minimum=minimum,
            months=months,
            rules_only=rules_only,
        )


def _maybe_index_after_config(*, use_tui: bool) -> None:
    if not is_configured() or not saved_index_recount_required():
        return
    _start_index(use_tui=use_tui)


def _start_index(*, use_tui: bool) -> None:
    if use_tui:
        from gdeclutter.tui.modes import IndexApp

        IndexApp().run()
        return
    _index_cli(None, False, False, False)


def _index_cli(
    months: int | None,
    archive: bool,
    deleted: bool,
    index_all: bool,
) -> None:
    if not is_configured():
        raise GDeclutterError(
            "Email and App Password are not set.",
            "Run: gdeclutter --no-tui config --email YOU@gmail.com --app-password YOUR_APP_PASSWORD",
        )
    months, archive, deleted, target = resolve_index_flags(
        months, archive, deleted, index_all
    )
    if index_recount_required(months, target):
        if not click.confirm(f"{INDEX_RECOUNT_TITLE} {INDEX_RECOUNT_BODY}"):
            click.echo("Index cancelled.")
            return
        reset_index_counts()
    remember_index_run(months, target)

    from gdeclutter.imap import index_mailbox

    task_ids: dict[str, object] = {}
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=CONSOLE,
    ) as progress:

        def report(folder: str, done: int, total: int) -> None:
            if folder not in task_ids:
                task_ids[folder] = progress.add_task(folder, total=max(total, 1))
            progress.update(task_ids[folder], completed=done, total=max(total, 1))

        totals = index_mailbox(
            months=months,
            archive=archive,
            deleted=deleted,
            progress=report,
        )
    for folder, count in totals.items():
        click.echo(f"{folder}: processed {count} message(s)")
    click.echo("Indexing complete. Run: gdeclutter analysis")


def show_main_menu() -> None:
    """Display the Textual menu when no command is passed."""
    from gdeclutter.tui.menu import MenuApp

    MenuApp().run()


@click.group(
    invoke_without_command=True,
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog=HELP_EPILOG,
)
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
@click.version_option(
    version=__version__,
    prog_name="GDeclutter",
    message="%(prog)s %(version)s\nA local CLI tool to index and declutter Gmail inboxes using IMAP and XML filters.\n\n"
    + LICENSE_TEXT,
)
@click.pass_context
def main(ctx: click.Context, no_tui: bool) -> None:
    """GDeclutter — a local CLI tool to index and declutter Gmail inboxes.

    \b
    Modes and flags:
      config   [--email ...] [--app-password ...] [--no-tui] [--print] [--json]
               Set Gmail credentials and analysis defaults
      import   [PATH]
               Import a Gmail mailFilters.xml export (default: last path or import/mailFilters.xml)
      index    [--months N] [--archive] [--deleted] [--all] [--no-tui]
               Count senders via IMAP (resumable)
      analysis [--view primary|actual|email] [--minimum N] [--months N] [--csv] [--json] [--no-tui]
               Review senders (TUI) or export a table (non-interactive)
      rules    [--view all|primary|actual|email] [--print] [--csv] [--json] [--no-tui]
               View rules (TUI) or export a table (non-interactive)
      export   [PATH]
               Write Gmail-compatible filter XML (default: last path or export/mailFilters.xml)
      reset    [--index] [--rules] [--all] [--yes]
               Interactive Reset dialog, or flags for index (default), rules, or all
    """
    ctx.ensure_object(dict)
    ctx.obj["no_tui"] = no_tui
    try:
        _ensure_db()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)
    if ctx.invoked_subcommand is None:
        if no_tui:
            click.echo(ctx.get_help())
            return
        show_main_menu()


@main.command()
@click.option("--json", "as_json", is_flag=True, help="Print configuration as JSON.")
@click.option("--print", "as_table", is_flag=True, help="Print configuration as a table.")
@click.option("--show-secrets", is_flag=True, help="Include the App Password in output.")
@click.option("--email", "email_value", default=None, help="Gmail address.")
@click.option("--app-password", "app_password", default=None, help="Google App Password.")
@click.option(
    "--index-target",
    type=click.Choice(INDEX_TARGETS, case_sensitive=False),
    default=None,
    help="Default index target: inbox, archive, deleted, or all.",
)
@click.option("--index-months", type=int, default=None, help="Default months to index (0 = all time).")
@click.option("--min-emails", type=int, default=None, help="Default Analysis minimum email count.")
@click.option("--analysis-months", type=int, default=None, help="Default Analysis window in months (0 = all time).")
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def config(
    as_json: bool,
    as_table: bool,
    show_secrets: bool,
    email_value: str | None,
    app_password: str | None,
    index_target: str | None,
    index_months: int | None,
    min_emails: int | None,
    analysis_months: int | None,
    no_tui: bool,
) -> None:
    """Configure your Gmail address, App Password, and defaults."""
    try:
        updates: dict[str, str] = {}
        if email_value is not None:
            updates["email"] = email_value
        if app_password is not None:
            updates["app_password"] = app_password
        if index_target is not None:
            updates["pref_index_target"] = index_target.lower()
        if index_months is not None:
            updates["pref_index_months"] = str(index_months)
        if min_emails is not None:
            updates["pref_min_emails"] = str(min_emails)
        if analysis_months is not None:
            updates["pref_analysis_months"] = str(analysis_months)
        for key, value in updates.items():
            error = validate_config_value(key, value)
            if error:
                raise GDeclutterError(error)
            set_value(key, value)

        skip_tui = _no_tui(no_tui) or as_json or as_table or bool(updates)
        if skip_tui:
            if as_json:
                payload = {row["key"]: row["value"] for row in _config_records(show_secrets)}
                _emit_json(payload)
            else:
                _print_config_table(show_secrets)
            if not as_json:
                _maybe_index_after_config(use_tui=not _no_tui(no_tui))
            return
        from gdeclutter.tui.config_app import ConfigApp

        if ConfigApp().run():
            _start_index(use_tui=True)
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
@click.option("--yes", "assume_yes", is_flag=True, help="Replace existing rules without asking.")
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def import_filters(xml_path: pathlib.Path | None, assume_yes: bool, no_tui: bool) -> None:
    """Import a Gmail filter XML export (default: last path or import/mailFilters.xml)."""
    try:
        path = xml_path if xml_path is not None else remembered_io_path("import")
        if has_rules() and not assume_yes:
            if not click.confirm(f"{IMPORT_REPLACE_TITLE} {IMPORT_REPLACE_BODY}"):
                click.echo("Import cancelled.")
                return
        total, managed, restored = import_from_path(path)
        click.echo(
            f"Imported {total} filter(s) from {path} "
            f"({managed} GDeclutter-managed; restored {restored} rule(s))."
        )
        _maybe_remember_io_path("import", path, assume_yes)
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option(
    "--months",
    type=click.IntRange(min=0),
    default=None,
    help="Months to index (0 = all time). Defaults to saved preference.",
)
@click.option("--archive", is_flag=True, help="Index All Mail (inbox + archived) instead of Inbox only.")
@click.option("--deleted", is_flag=True, help="Also index deleted mail in a separate pass.")
@click.option("--all", "index_all", is_flag=True, help="Shortcut for --archive and --deleted.")
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def index(months: int | None, archive: bool, deleted: bool, index_all: bool, no_tui: bool) -> None:
    """Parse your Google mailbox and count received emails/domains."""
    try:
        if _no_tui(no_tui):
            _index_cli(months, archive, deleted, index_all)
            return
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
@click.option(
    "--view",
    type=click.Choice(["primary", "actual", "email"], case_sensitive=False),
    default="primary",
    show_default=True,
    help="Group by primary domain, actual domain, or email address.",
)
@click.option("--minimum", type=click.IntRange(min=0), default=None, help="Minimum emails in the selected window. Defaults to saved preference.")
@click.option("--months", type=click.IntRange(min=0), default=None, help="Time window in months (0 = all time). Defaults to saved preference.")
@click.option("--csv", "as_csv", is_flag=True, help="Output rows as CSV (non-interactive).")
@click.option("--json", "as_json", is_flag=True, help="Output rows as JSON (non-interactive).")
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def analysis(
    view: str,
    minimum: int | None,
    months: int | None,
    as_csv: bool,
    as_json: bool,
    no_tui: bool,
) -> None:
    """Analyze indexed senders and create Label, Archive, or Delete rules."""
    try:
        if minimum is None:
            minimum = int_pref("pref_min_emails", 10)
        if months is None:
            months = int_pref("pref_analysis_months", 3)
        view = view.lower()
        if as_csv or as_json or _no_tui(no_tui):
            rows = _load_analysis_rows(
                view=view,
                minimum=minimum,
                months=months,
                rules_only=False,
            )
            if as_json:
                _emit_json(_analysis_records(rows))
            elif as_csv:
                _emit_csv(rows)
            else:
                _print_sender_table(rows, "GDeclutter analysis")
            return
        from gdeclutter.tui.app import AnalysisApp

        AnalysisApp(view=view, minimum=minimum, months=months).run()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option("--csv", "as_csv", is_flag=True, help="Output rules as CSV (non-interactive).")
@click.option("--json", "as_json", is_flag=True, help="Output rules as JSON (non-interactive).")
@click.option("--print", "as_table", is_flag=True, help="Print rules as a table (non-interactive).")
@click.option(
    "--view",
    type=click.Choice(["all", "primary", "actual", "email"], case_sensitive=False),
    default="all",
    show_default=True,
    help="Show all rules, or only primary, actual, or email rules.",
)
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def rules(
    as_csv: bool,
    as_json: bool,
    as_table: bool,
    view: str,
    no_tui: bool,
) -> None:
    """View and modify currently configured rules."""
    try:
        view = view.lower()
        include_type = view == "all"
        if as_csv or as_json or as_table or _no_tui(no_tui):
            rows = _load_analysis_rows(
                view=view,
                minimum=0,
                months=0,
                rules_only=True,
            )
            if as_json:
                _emit_json(_analysis_records(rows, include_type=include_type))
            elif as_csv:
                _emit_csv(rows, include_type=include_type)
            else:
                _print_sender_table(rows, "GDeclutter rules", include_type=include_type)
            return
        from gdeclutter.tui.app import RulesApp

        RulesApp(view=view).run()
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.argument(
    "xml_path",
    required=False,
    default=None,
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
)
@click.option("--yes", "assume_yes", is_flag=True, help="Skip the save-path prompt.")
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def export(xml_path: pathlib.Path | None, assume_yes: bool, no_tui: bool) -> None:
    """Export GDeclutter-managed filters as Gmail XML (default: last path or export/mailFilters.xml)."""
    try:
        path = xml_path if xml_path is not None else remembered_io_path("export")
        email = get_value("email", "").strip() or "user@gmail.com"
        export_to_path(path, email)
        click.echo(f"Wrote GDeclutter-managed filters to {path}")
        click.echo(GMAIL_IMPORT_HINT)
        _maybe_remember_io_path("export", path, assume_yes)
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


@main.command()
@click.option(
    "--index",
    "index_only",
    is_flag=True,
    help="Clear indexed senders and counts. Keep rules and config. (default)",
)
@click.option(
    "--rules",
    "rules_only",
    is_flag=True,
    help="Clear rules and imported filters. Keep indexed mail and config.",
)
@click.option(
    "--all",
    "reset_all",
    is_flag=True,
    help="Wipe everything, including credentials.",
)
@click.option("--yes", "assume_yes", is_flag=True, help="Do not prompt for confirmation.")
@click.option("--no-tui", is_flag=True, help=NO_TUI_HELP)
def reset(index_only: bool, rules_only: bool, reset_all: bool, assume_yes: bool, no_tui: bool) -> None:
    """Reset local data. Default clears the index; --rules or --all select other scopes."""
    try:
        chosen = [name for name, flag in (("index", index_only), ("rules", rules_only), ("all", reset_all)) if flag]
        if len(chosen) > 1:
            raise GDeclutterError(
                "Choose only one of --index, --rules, or --all.",
                "Omit the flags to reset the index.",
            )
        mode = chosen[0] if chosen else "index"
        titles = {"index": RESET_INDEX_TITLE, "rules": RESET_RULES_TITLE, "all": RESET_ALL_TITLE}
        bodies = {"index": RESET_INDEX_BODY, "rules": RESET_RULES_BODY, "all": RESET_ALL_BODY}
        if not assume_yes:
            if _no_tui(no_tui):
                prompt = f"{titles[mode]} {bodies[mode]}"
                if not click.confirm(prompt):
                    click.echo("Reset cancelled.")
                    return
            else:
                from gdeclutter.tui.dialogs import ResetApp

                actions = ResetApp(
                    index=mode == "index",
                    rules=mode == "rules",
                    wipe_all=mode == "all",
                ).run()
                if not actions:
                    return
                apply_reset_actions(actions)
                _echo_reset(actions)
                return
        _apply_reset(mode)
        _echo_reset([mode])
    except GDeclutterError as exc:
        _report_error(exc)
        sys.exit(1)


def _apply_reset(mode: str) -> None:
    apply_reset_actions([mode])


def _echo_reset(actions: list[str]) -> None:
    title, body = reset_done_message(actions)
    click.echo(f"{title}. {body}")


if __name__ == "__main__":
    main()
