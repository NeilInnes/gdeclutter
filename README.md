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

Unlike commercial inbox cleanup tools, GDeclutter runs 100% locally on your machine. It requires zero third-party cloud connections, paid Google Cloud OAuth verifications, or risky account permissions.  Everything runs on your machine and is stored in SQLite at `~/.gdeclutter/data.db`.

---

✨ Features

* 🔒 Privacy-First: Runs locally using standard IMAP and local SQLite storage. Your passwords and email data never leave your computer.
* 📊 Resumable Indexing: Parses your email volume and frequency per sender/domain across monthly breakdowns (1M, 3M, 6M, 12M, and All Time). Cancel and resume anytime without losing progress.
* ⚡ Interactive TUI: Built with Textual (https://textual.textualize.io/), featuring a hotkey-driven terminal application with two-tone dynamic row highlighting.
* 🏷️ Native Gmail XML Sync: Generates a clean mailFilters.xml file that you can directly import into Gmail. It auto-creates nested labels and cleans up inbox noise without requiring complex OAuth setups.
* 🛡️ Safe & Preserved: Uses unique tagging (-{GDeclutter_Managed}) to distinguish system-generated filters from your personal rules, preserving your existing configuration untouched.

## Prerequisites

### Gmail setup

1. Enable **2-Step Verification** on your Google account.
2. Create an **[App Password](https://myaccount.google.com/apppasswords)** and keep it handy.
3. In Gmail: **See all settings → [Forwarding and POP/IMAP](https://mail.google.com/mail/u/0/#settings/fwdandpop) → Enable IMAP**.

GDeclutter never uses OAuth. It logs in with your address and App Password over IMAP (`imap.gmail.com:993`).

## Install

Python 3.10+ is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .
```

Then run:

```bash
gdeclutter --help
```
#or
```
python3 -m gdeclutter --help
```

For non-interactive mode, run:
```

```

## Typical workflow

1. **Config** — save your Gmail address, App Password, and analysis defaults.
2. **Import** — load a Gmail filter export so existing filters can be preserved.
3. **Index** — count mail by sender and domain (resumable).
4. **Analysis** — assign Label / Archive / Delete rules.
5. **Export** — write `export/mailFilters.xml` and import it back into Gmail.

Import should happen before you export. Export keeps non-GDeclutter filters **exactly as they were** and regenerates GDeclutter-managed filters from your current rules. If you skip import, Gmail filters you already have may be missing from the export.

Place a Gmail XML export at `import/mailFilters.xml` (that folder is created on startup). Export writes to `export/mailFilters.xml` by default.

## Commands

```text
gdeclutter                 Interactive menu
gdeclutter config          Textual form (or --print / --json)
gdeclutter import [PATH]   Import a Gmail mailFilters.xml export (default: import/mailFilters.xml)
gdeclutter index           IMAP index (see flags below)
gdeclutter analysis        Textual analysis table, domains first (or --csv / --json)
gdeclutter rules           Textual rules table, domains first (or --csv / --json / --print)
gdeclutter export          Write export/mailFilters.xml (--output to override)
gdeclutter reset           Wipe ~/.gdeclutter/data.db
```

### Index flags

| Flag | Meaning |
|------|---------|
| `--months N` | Index the last N calendar months (`0` = all time). Default: saved preference (12). |
| `--archive` | Index `[Gmail]/All Mail` instead of Inbox (inbox + archived, no double-count). |
| `--deleted` | Also index Trash/Bin in a second pass. |
| `--all` | `--archive` and `--deleted`. |

If config is missing, Index opens the Config form first, then continues.

### Analysis / Rules keys

| Key | Action |
|-----|--------|
| ↑ / ↓ | Move |
| L | Label (`GDeclutter/<sender>`) |
| A | Archive (label + skip inbox) |
| D | Delete (trash) |
| C | Clear rule |
| Tab | Toggle domain / email view (domains first) |
| S | Save and exit |
| Q | Quit without saving |

## License

MIT. Copyright (c) 2026 Neil Innes.
