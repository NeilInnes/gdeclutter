import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from textual.app import App

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gdeclutter.config import CONFIG_FIELDS, get_value, seed_defaults
from gdeclutter.database import init_db
from gdeclutter.tui.modes import ExportScreen, ImportScreen
from gdeclutter.xml_handler import (
    DEFAULT_EXPORT_PATH,
    DEFAULT_IMPORT_PATH,
    io_path_needs_save,
    normalize_io_path,
    remembered_io_path,
    save_io_path,
)
import gdeclutter.database as database


class IoPathTests(unittest.TestCase):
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

    def test_remembered_defaults_when_never_saved(self) -> None:
        self.assertEqual(remembered_io_path("import"), DEFAULT_IMPORT_PATH)
        self.assertEqual(remembered_io_path("export"), DEFAULT_EXPORT_PATH)
        self.assertEqual(get_value("pref_import_path"), "")
        self.assertNotIn("pref_import_path", CONFIG_FIELDS)
        self.assertNotIn("pref_export_path", CONFIG_FIELDS)

    def test_default_path_does_not_need_save(self) -> None:
        self.assertFalse(io_path_needs_save("import", DEFAULT_IMPORT_PATH))
        self.assertFalse(io_path_needs_save("import", Path("./import/mailFilters.xml")))
        self.assertTrue(io_path_needs_save("import", Path("/tmp/other.xml")))

    def test_save_then_remember_and_detect_change(self) -> None:
        saved = Path("/tmp/custom-filters.xml")
        save_io_path("export", saved)
        self.assertEqual(remembered_io_path("export"), saved)
        self.assertFalse(io_path_needs_save("export", saved))
        self.assertTrue(io_path_needs_save("export", DEFAULT_EXPORT_PATH))

    def test_tui_import_save_prompt_persists_path(self) -> None:
        custom = Path(self.tmp.name) / "custom-import.xml"

        class Harness(App):
            def on_mount(self) -> None:
                self.push_screen(ImportScreen())

        async def run() -> None:
            with patch(
                "gdeclutter.tui.modes.import_from_path",
                return_value=(1, 1, 1),
            ):
                async with Harness().run_test() as pilot:
                    await pilot.pause()
                    pilot.app.screen.query_one("#path").value = str(custom)
                    await pilot.click("#ok")
                    await pilot.pause()
                    self.assertEqual(str(pilot.app.screen.query_one("#alert-title").content), "Save this path for next time?")
                    await pilot.click("#ok")
                    await pilot.pause()
                    self.assertEqual(remembered_io_path("import"), normalize_io_path(custom))

        asyncio.run(run())

    def test_tui_import_enter_defaults_to_saving_path(self) -> None:
        custom = Path(self.tmp.name) / "enter-import.xml"

        class Harness(App):
            def on_mount(self) -> None:
                self.push_screen(ImportScreen())

        async def run() -> None:
            with patch(
                "gdeclutter.tui.modes.import_from_path",
                return_value=(1, 1, 1),
            ):
                async with Harness().run_test() as pilot:
                    await pilot.pause()
                    path_input = pilot.app.screen.query_one("#path")
                    path_input.value = str(custom)
                    await pilot.press("enter")
                    await pilot.pause()
                    self.assertEqual(
                        str(pilot.app.screen.query_one("#alert-title").content),
                        "Save this path for next time?",
                    )
                    await pilot.press("enter")
                    await pilot.pause()
                    self.assertEqual(remembered_io_path("import"), normalize_io_path(custom))

        asyncio.run(run())

    def test_tui_export_save_prompt_persists_path(self) -> None:
        custom = Path(self.tmp.name) / "custom-export.xml"

        class Harness(App):
            def on_mount(self) -> None:
                self.push_screen(ExportScreen())

        async def run() -> None:
            with patch("gdeclutter.tui.modes.export_to_path"):
                async with Harness().run_test() as pilot:
                    await pilot.pause()
                    pilot.app.screen.query_one("#path").value = str(custom)
                    await pilot.click("#ok")
                    await pilot.pause()
                    self.assertEqual(str(pilot.app.screen.query_one("#alert-title").content), "Save this path for next time?")
                    await pilot.click("#ok")
                    await pilot.pause()
                    self.assertEqual(remembered_io_path("export"), normalize_io_path(custom))

        asyncio.run(run())
