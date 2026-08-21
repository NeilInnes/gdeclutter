"""Shared Textual helpers."""

from __future__ import annotations

from pathlib import Path

from textual.screen import Screen

CSS_PATH = Path(__file__).parent / "styles.tcss"


def leave_mode(screen: Screen, result: object = None) -> None:
    """Pop back to the menu, or exit when this screen is the whole app."""
    if len(screen.app.screen_stack) > 1:
        screen.app.pop_screen()
    else:
        screen.app.exit(result)
