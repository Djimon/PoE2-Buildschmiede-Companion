import json
import os
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import shared_tk  # noqa: E402


class FakeOriginal:
    def __init__(self):
        self.opened = 0

    def running(self):
        return False

    def open_options(self):
        self.opened += 1

    def set(self, shown):
        pass


class OriginalOptionsTest(unittest.TestCase):
    """Until the tools have options of their own, the original's options are one click away, and what is set there
    (design, language) reaches the tools without a restart."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = shared_tk.root()
        except tk.TclError as error:
            raise unittest.SkipTest(str(error))

    def test_gear_and_timer_menu_offer_the_original_options(self):
        from poe2_character_prompt import ORIGINAL_OPTIONS, add_tool_entries
        original = FakeOriginal()
        app = SimpleNamespace(original=original, prefs={}, save_preferences=lambda **_: None, quit=lambda: None)
        menu = tk.Menu(self.root, tearoff=False)
        add_tool_entries(menu, app)
        entries = {menu.entrycget(index, "label"): index for index in range(menu.index("end") + 1)
                   if menu.type(index) != "separator"}
        self.assertIn(ORIGINAL_OPTIONS, entries)
        menu.invoke(entries[ORIGINAL_OPTIONS])
        self.assertEqual(original.opened, 1)
        menu.destroy()

    def test_tray_offers_the_original_options(self):
        from poe2_tray import ACTIONS, MENU, dispatch
        ident = next(ident for ident, action in ACTIONS.items() if action == "original_options")
        self.assertTrue(any(row[0] == ident for row in MENU))
        original = FakeOriginal()
        app = SimpleNamespace(original=original, playtime_timers=None, prefs={})
        dispatch(app, "original_options")
        self.assertEqual(original.opened, 1)

    def test_the_design_follows_the_original_without_a_restart(self):
        import poe2_werkzeuge as werkzeuge
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            options = folder / werkzeuge.ORIGINAL_PREFS
            options.write_text(json.dumps({"theme": "Cobalt", "language": "de"}), encoding="utf-8")
            (folder / werkzeuge.PREFS_FILE).write_text(json.dumps({"theme": "Scribe"}), encoding="utf-8")
            app = werkzeuge.ToolsApp(folder, root=self.root)
            self.assertEqual(app.theme_name, "Cobalt")                 # the original leads, not an old copy
            self.assertFalse(app.reload_original_settings())           # unchanged file: nothing to do
            options.write_text(json.dumps({"theme": "Scribe", "language": "en"}), encoding="utf-8")
            later = options.stat().st_mtime + 5
            os.utime(options, (later, later))
            self.assertTrue(app.reload_original_settings())
            self.assertEqual((app.theme_name, app.language), ("Scribe", "en"))
            options.write_text(json.dumps({"theme": "Default"}), encoding="utf-8")
            os.utime(options, (later + 5, later + 5))
            app.reload_original_settings()
            self.assertEqual(app.theme_name, "PoE2")                    # the original's own alias


if __name__ == "__main__":
    unittest.main()
