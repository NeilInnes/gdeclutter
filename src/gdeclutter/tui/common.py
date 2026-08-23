"""Shared Textual helpers."""

from __future__ import annotations

from pathlib import Path

from textual.screen import Screen

CSS = """
Screen {
    layout: vertical;
    background: #1e1e1e;
}

#mode-title {
    width: 100%;
    height: auto;
    background: #3b82f6;
    color: white;
    text-style: bold;
    text-align: center;
    padding: 1;
}

#mode-subtitle {
    width: 100%;
    height: auto;
    color: #bbbbbb;
    text-align: center;
    padding: 1 1 0 1;
    margin-bottom: 1;
}

#mode-keys {
    width: 100%;
    height: auto;
    color: #888888;
    text-align: center;
    padding: 1;
}

#mode-body {
    width: 100%;
    height: 1fr;
    align: center middle;
}

#mode-frame {
    width: 100%;
    height: 1fr;
    layout: vertical;
}

#config-panel {
    width: 72;
    height: auto;
    background: #252525;
    border: heavy #3b82f6;
}

#settings {
    width: 100%;
    height: auto;
    background: #252525;
    border: none;
    padding: 0 1;
}

#index-panel {
    width: 68;
    height: auto;
    background: #252525;
    border: heavy #3b82f6;
}

#index-status,
#index-counts {
    width: 100%;
    height: auto;
    color: #dddddd;
    text-align: center;
    padding: 0 1;
}

#index-progress {
    width: 100%;
    padding: 1 2;
}

#table-panel {
    width: 100%;
    height: 1fr;
    margin: 1 2;
    border: heavy #3b82f6;
    background: #252525;
    padding: 0 1;
}

DataTable {
    width: 100%;
    height: 1fr;
    background: #252525;
    margin-top: 1;
    margin-bottom: 1;
}

DataTable > .datatable--header {
    background: #1e40af;
    color: white;
    text-style: bold;
}

DataTable > .datatable--cursor {
    background: #3b82f6;
    color: white;
    text-style: bold;
}

.rule-none-odd { background: #333333; color: white; }
.rule-none-even { background: #444444; color: white; }
.rule-label-odd { background: #1b5e20; color: white; }
.rule-label-even { background: #2e7d32; color: white; }
.rule-archive-odd { background: #f57f17; color: black; }
.rule-archive-even { background: #f9a825; color: black; }
.rule-delete-odd { background: #b71c1c; color: white; }
.rule-delete-even { background: #c62828; color: white; }

EditValueScreen,
ChoiceScreen,
AlertScreen,
ConfirmScreen,
ImportScreen,
ExportScreen {
    align: center middle;
}

#dialog {
    width: 68;
    height: auto;
    background: #252525;
    border: double #3b82f6;
    padding: 1 2;
}

#dialog Label {
    margin-bottom: 1;
    text-style: bold;
}

#dialog Input {
    margin-bottom: 1;
    border: solid #3b82f6;
}

#dialog OptionList {
    margin-bottom: 1;
    border: solid #3b82f6;
}

#alert-title {
    text-style: bold;
    color: white;
}

#alert-body {
    color: #cccccc;
    height: auto;
    margin-bottom: 1;
}

#buttons {
    height: auto;
    align: right middle;
    margin-top: 1;
}

#hint {
    color: #bbbbbb;
    height: auto;
    padding: 0 1;
}

OptionList > .option-list--option-highlighted {
    background: #3b82f6;
    color: white;
    text-style: bold;
}

#menu-body {
    width: 100%;
    height: 1fr;
    align: center middle;
}

#menu-panel {
    width: 62;
    height: auto;
    align: center middle;
}

#logo {
    width: 100%;
    height: auto;
    color: #3b82f6;
    text-align: left;
}

#version {
    width: 100%;
    height: auto;
    color: #bbbbbb;
    text-align: center;
    padding: 1 0;
}

#menu-choices {
    width: 100%;
    height: auto;
    background: #252525;
    border: heavy #3b82f6;
    padding: 0 1;
}

#menu-hint {
    width: 100%;
    height: auto;
    color: #888888;
    text-align: center;
    padding-top: 1;
}

#legal-footer {
    dock: bottom;
    width: 100%;
    height: auto;
    color: #888888;
    text-align: center;
    padding: 1;
    background: #1e1e1e;
}
"""


def leave_mode(screen: Screen, result: object = None) -> None:
    """Pop back to the menu, or exit when this screen is the whole app."""
    if len(screen.app.screen_stack) > 1:
        screen.app.pop_screen()
    else:
        screen.app.exit(result)
