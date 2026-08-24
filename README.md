```
 ▗▄▄▖    ▗▄▄▄ ▗▄▄▄▖ ▗▄▄▖▗▖   ▗▖ ▗▖▗▄▄▄▖▗▄▄▄▖▗▄▄▄▖▗▄▄▖ 
▐▌       ▐▌  █▐▌   ▐▌   ▐▌   ▐▌ ▐▌  █    █  ▐▌   ▐▌ ▐▌
▐▌▝▜▌    ▐▌  █▐▛▀▀▘▐▌   ▐▌   ▐▌ ▐▌  █    █  ▐▛▀▀▘▐▛▀▚▖
▝▚▄▞▘    ▐▙▄▄▀▐▙▄▄▖▝▚▄▄▖▐▙▄▄▖▝▚▄▞▘  █    █  ▐▙▄▄▖▐▌ ▐▌
```
Declutter your Gmail inbox. 100% Local. 100% Free.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![UI: Textual](https://img.shields.io/badge/UI-Textual-green)](https://textual.textualize.io/)

# GDeclutter

GDeclutter is a lightweight, privacy-first CLI tool designed to index your Gmail inbox, surface your highest-frequency email senders, and generate native Gmail filter rules.

Unlike commercial inbox cleanup tools, GDeclutter runs 100% locally on your machine. It requires zero third-party cloud connections, paid Google Cloud OAuth verifications, or risky account permissions. Everything is stored in SQLite at `~/.gdeclutter/data.db`.

---

Features

* Privacy-first: Runs locally using IMAP and SQLite. Your password and email data never leave your computer.
* Resumable indexing: Counts mail per sender, actual domain, and primary domain by month (1M, 3M, 6M, 12M, all time). Cancel and resume without losing progress.
* Interactive TUI: Built with [Textual](https://textual.textualize.io/), with hotkeys and two-tone row highlighting. Pass `--no-tui` for plain terminal output.
* Native Gmail XML: Exports only GDeclutter-managed filters. In Gmail you choose which filters to import, so your own rules are left alone.
* Tagged filters: GDeclutter rules include `{GDeclutter_Managed}` so you can find and replace them later.

## Gmail setup

GDeclutter does not use OAuth. It logs in over IMAP (`imap.gmail.com:993`) with your address and a [Google App Password](https://myaccount.google.com/apppasswords).

Google will only create an App Password if **2-Step Verification** is enabled on the account. That is a Google requirement, not a GDeclutter setting.

1. Turn on [2-Step Verification](https://myaccount.google.com/signinoptions/two-step-verification).
2. Create an [App Password](https://myaccount.google.com/apppasswords) and keep it handy.
3. In Gmail: **See all settings → [Forwarding and POP/IMAP](https://mail.google.com/mail/u/0/#settings/fwdandpop) → Enable IMAP**.

## Install

Python 3.10+ is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .
python3 -m unittest discover tests/
```

Then run:

```bash
gdeclutter --help
# or
python3 -m gdeclutter --help
```

## Typical workflow

1. **Config** — save your Gmail address, App Password, and analysis defaults.
2. **Index** — count mail by sender and domain (resumable). If you **widen** the month window or **change** the Index target, GDeclutter asks before clearing counts and re-indexing (rules are kept).
3. **Analysis** — assign Label / Archive / Delete rules. Starts on **primary domains** (e.g. `mydomain.com`); Tab cycles to actual domains (`mail.mydomain.com`) then email addresses. Senders that already have a rule stay visible even if they are below the minimum count. Rows covered by a broader rule are hidden by default (press **X** to show them in orange; they cannot have their own rule).
4. **Export** — write Gmail XML (default `export/mailFilters.xml`, or the last path you saved). Export is blocked until at least one rule exists.
5. **Gmail** — delete any existing filters that mention `{GDeclutter_Managed}`, then import the XML. Select the GDeclutter filters and tick **Apply new filters to existing email** (recommended so mail already in the mailbox is processed).

The export file contains only GDeclutter-managed rules. Gmail’s importer lets you pick which filters to add, so your other filters stay as they are.

Optionally **Import** a Gmail XML export first to restore GDeclutter rules. That **replaces** any rules already in GDeclutter (you will be asked to confirm). If you use a path other than the last saved one (or the built-in `import/mailFilters.xml` / `export/mailFilters.xml`), GDeclutter asks whether to remember it. Those default folders are created in the **current working directory**. The main menu **Reset** item opens a checkbox dialog (Index, Rules, All).

## Commands

```text
gdeclutter                      Interactive menu
gdeclutter --no-tui COMMAND     Same commands, plain terminal (no Textual)
gdeclutter config               Textual form, or set values with flags
gdeclutter import [PATH]        Import a Gmail XML export; replaces local rules (asks if any exist). Default: last saved path or import/mailFilters.xml
gdeclutter index                IMAP index
gdeclutter analysis             Textual analysis (or table/CSV/JSON with --no-tui)
gdeclutter rules                Textual rules (or table/CSV/JSON with --no-tui)
gdeclutter export [PATH]        Write GDeclutter XML (default: last saved path or export/mailFilters.xml)
gdeclutter reset                Interactive Reset dialog (Index / Rules / All)
gdeclutter reset --index        Clear indexed senders and counts; keep rules and config (CLI default)
gdeclutter reset --rules        Clear rules and imported filters; keep index and config
gdeclutter reset --all          Wipe ~/.gdeclutter/data.db (asks for confirmation)
```

`--no-tui` can go before or after the command, for example `gdeclutter --no-tui index` or `gdeclutter index --no-tui`. Import and export `--yes` skips the “save this path for next time?” prompt (import `--yes` also replaces existing rules without asking).

Analysis and Rules cannot assign filters without the TUI; in `--no-tui` they print (or `--csv` / `--json`) the current table. Use `--view primary|actual|email` (Rules also accepts `--view all`) to choose the grouping.

### Config flags (`--no-tui` or to set values from the shell)

| Flag | Sets |
|------|------|
| `--email` | Gmail address |
| `--app-password` | App Password (spaces are stripped) |
| `--index-target` | `inbox`, `archive` (All Mail except Trash), `deleted` (Inbox plus Trash), or `all` |
| `--index-months` | Default months to index (`0` = all time) |
| `--min-emails` | Default Analysis minimum count |
| `--analysis-months` | Default Analysis window (`0` = all time) |
| `--print` / `--json` | Show current config |

Changing `--index-target` or `--index-months` uses the same re-index prompt as Index when the last run cannot be resumed (skipped with `--json`).

Example:

```bash
gdeclutter --no-tui config --email you@gmail.com --app-password "abcd efgh ijkl mnop"
```

### Index flags

| Flag | Meaning |
|------|---------|
| `--months N` | Index the last N calendar months (`0` = all time). Default: saved preference (12). |
| `--archive` | Index `[Gmail]/All Mail` instead of Inbox (inbox + archived, no double-count). |
| `--deleted` | Also index Trash/Bin in a second pass. |
| `--all` | `--archive` and `--deleted`. |

Index fetches From/Date headers in batches of 100 (`FETCH_BATCH_SIZE` in `src/gdeclutter/imap.py`). Raise that value (200–500) if you want to try faster indexing. Widening `--months` or changing the Index target asks you to clear the previous count and start again. Narrowing the window does not.

### Analysis / Rules keys (TUI)

| Key | Action |
|-----|--------|
| ↑ / ↓ | Move |
| L | Label (`GDeclutter/<sender>`) |
| A | Archive (label + skip inbox) |
| D | Delete (trash) |
| C | Clear rule |
| Tab | Cycle views: Analysis starts on primary domain, then actual domain, then email. Rules starts on all rules, then the same three views. |
| X | Analysis: show or hide rows covered by a broader rule (hidden by default). |
| Click header | Sort by that column. Click again to flip ascending / descending. |
| [ / ] | Move the sort column left or right. |
| O | Flip sort direction. |
| Orange row | Covered by a broader rule (primary covers actual and email; actual covers email). Hidden until you press X. L/A/D/C are disabled. |
| `*` in the rule | This primary or actual domain has narrower rules underneath. |
| S | Save and return to menu |
| Esc | Return to menu (asks before discarding unsaved rule changes) |

Tables start sorted by the analysis window column descending (`3M` when months is 3, `All` when months is 0), then sender. The active header shows ▼ or ▲. Sort is session-only.

Creating a primary-domain rule asks before deleting overlapping actual-domain and email rules. Creating an actual-domain rule asks before deleting overlapping email rules.

A primary-domain filter is exported as `from: mydomain.com`. Gmail matches that as text in the From header, so it typically also catches `mail.mydomain.com` (same limitation as other domain filters).

## License

MIT. Copyright (c) 2026 Neil Innes.
