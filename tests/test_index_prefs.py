import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

from textual.app import App
from textual.screen import Screen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.config import (
    INDEX_RECOUNT_TITLE,
    remember_index_run,
    saved_index_recount_required,
    seed_defaults,
    set_value,
)
from gdeclutter.database import init_db
from gdeclutter.tui.config_app import ConfigScreen
from gdeclutter.tui.dialogs import ConfirmScreen
from gdeclutter.tui.modes import IndexScreen
import gdeclutter.database as database


class SavedRecountTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "data.db"
        self._orig_db = database.DB_PATH
        database.DB_PATH = self.db_path
        init_db()
        seed_defaults()

    def tearDown(self) -> None:
        database.DB_PATH = self._orig_db
        self.tmp.cleanup()

    def test_matches_index_recount_rules(self) -> None:
        self.assertFalse(saved_index_recount_required())
        remember_index_run(3, "inbox")
        set_value("pref_index_months", "3")
        set_value("pref_index_target", "inbox")
        self.assertFalse(saved_index_recount_required())
        set_value("pref_index_months", "1")
        self.assertFalse(saved_index_recount_required())
        set_value("pref_index_months", "12")
        self.assertTrue(saved_index_recount_required())
        set_value("pref_index_months", "3")
        set_value("pref_index_target", "archive")
        self.assertTrue(saved_index_recount_required())


class ReindexPromptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "data.db"
        self._orig_db = database.DB_PATH
        database.DB_PATH = self.db_path
        init_db()
        seed_defaults()
        set_value("email", "user@gmail.com")
        set_value("app_password", "abcdefghijklmnop")
        remember_index_run(3, "inbox")

    def tearDown(self) -> None:
        database.DB_PATH = self._orig_db
        self.tmp.cleanup()

    def test_save_opens_index_recount_when_window_widens(self) -> None:
        class Harness(App):
            def on_mount(self) -> None:
                self.push_screen(Screen())
                self.push_screen(ConfigScreen())

        async def run() -> None:
            async with Harness().run_test() as pilot:
                await pilot.pause()
                screen = pilot.app.screen
                self.assertIsInstance(screen, ConfigScreen)
                screen.values["pref_index_months"] = "12"
                screen.action_save_and_exit()
                await pilot.pause()
                self.assertIsInstance(pilot.app.screen, ConfirmScreen)
                self.assertTrue(any(isinstance(item, IndexScreen) for item in pilot.app.screen_stack))
                self.assertEqual(
                    str(pilot.app.screen.query_one("#alert-title").content),
                    INDEX_RECOUNT_TITLE,
                )

        asyncio.run(run())

    def test_save_skips_when_recount_not_required(self) -> None:
        class Harness(App):
            def get_default_screen(self):
                return ConfigScreen()

        async def run() -> None:
            async with Harness().run_test() as pilot:
                await pilot.pause()
                screen = pilot.app.screen
                screen.values["pref_index_months"] = "1"
                screen.values["pref_min_emails"] = "20"
                screen.action_save_and_exit()
                await pilot.pause()
                self.assertFalse(pilot.app.is_running)

        asyncio.run(run())
