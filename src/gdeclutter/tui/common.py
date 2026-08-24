"""Shared Textual helpers."""

from __future__ import annotations

from pathlib import Path

from textual.screen import Screen

CSS = """
Screen {
    layout: vertical;
    background: #1c1c1c;
}

#mode-title {
    width: 100%;
    height: auto;
    background: #0087ff;
    color: #ffffff;
    text-style: bold;
    text-align: center;
    padding: 1;
}

#mode-subtitle {
    width: 100%;
    height: auto;
    color: #bcbcbc;
    text-align: center;
    padding: 1 1 0 1;
    margin-bottom: 1;
}

#mode-keys {
    width: 100%;
    height: auto;
    color: #808080;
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
    background: #262626;
    border: heavy #0087ff;
}

#settings {
    width: 100%;
    height: auto;
    background: #262626;
    border: none;
    padding: 0 1;
}

#index-panel {
    width: 68;
    height: auto;
    background: #262626;
    border: heavy #0087ff;
}

#index-status,
#index-counts {
    width: 100%;
    height: auto;
    color: #dadada;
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
    border: heavy #0087ff;
    background: #262626;
    padding: 0 1;
}

DataTable {
    width: 100%;
    height: 1fr;
    background: #262626;
    margin-top: 1;
    margin-bottom: 1;
}

DataTable > .datatable--header {
    background: #000087;
    color: #ffffff;
    text-style: bold;
}

DataTable > .datatable--cursor {
    background: #0087ff;
    color: #ffffff;
    text-style: bold;
}

.rule-none-odd { background: #303030; color: #ffffff; }
.rule-none-even { background: #444444; color: #ffffff; }
.rule-label-odd { background: #005f00; color: #ffffff; }
.rule-label-even { background: #008700; color: #ffffff; }
.rule-archive-odd { background: #ff8700; color: #000000; }
.rule-archive-even { background: #ffaf00; color: #000000; }
.rule-delete-odd { background: #af0000; color: #ffffff; }
.rule-delete-even { background: #d70000; color: #ffffff; }

EditValueScreen,
ChoiceScreen,
AlertScreen,
ConfirmScreen,
ImportScreen,
ExportScreen,
ResetScreen {
    align: center middle;
}

#dialog {
    width: 68;
    height: auto;
    background: #262626;
    border: double #0087ff;
    padding: 1 2;
}

#dialog Label {
    margin-bottom: 1;
    text-style: bold;
}

#dialog Input {
    margin-bottom: 1;
    border: solid #0087ff;
}

#dialog Checkbox {
    width: 100%;
    margin-bottom: 1;
    border: solid #0087ff;
}

#dialog OptionList {
    margin-bottom: 1;
    border: solid #0087ff;
}

#alert-title {
    text-style: bold;
    color: #ffffff;
}

#alert-body {
    color: #d0d0d0;
    height: auto;
    margin-bottom: 1;
}

#buttons {
    height: auto;
    align: right middle;
    margin-top: 1;
}

#hint {
    color: #bcbcbc;
    height: auto;
    padding: 0 1;
}

OptionList > .option-list--option-highlighted {
    background: #0087ff;
    color: #ffffff;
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
    color: #0087ff;
    text-align: left;
}

#version {
    width: 100%;
    height: auto;
    color: #bcbcbc;
    text-align: center;
    padding: 1 0;
}

#menu-choices {
    width: 100%;
    height: auto;
    background: #262626;
    border: heavy #0087ff;
    padding: 0 1;
}

#menu-hint {
    width: 100%;
    height: auto;
    color: #808080;
    text-align: center;
    padding-top: 1;
}

#legal-footer {
    dock: bottom;
    width: 100%;
    height: auto;
    color: #808080;
    text-align: center;
    padding: 1;
    background: #1c1c1c;
}
"""


def leave_mode(screen: Screen, result: object = None) -> None:
    """Pop back to the menu, or exit when this screen is the whole app."""
    if len(screen.app.screen_stack) > 1:
        screen.app.pop_screen()
    else:
        screen.app.exit(result)
