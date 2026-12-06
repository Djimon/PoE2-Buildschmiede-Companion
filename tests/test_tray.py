import os
import queue
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import poe2_tray as tray  # noqa: E402


class FakeOriginal:
    def __init__(self):
        self.shown = False
        self.calls = []

    def running(self):
        return self.shown

    def set(self, shown):
        self.calls.append(shown)
        self.shown = shown


class FakeTimers:
    def __init__(self, app):
        self.app, self.calls = app, []

    def open_analysis(self):
        self.calls.append("analysis")

    def ask(self, mode):
        self.calls.append(("ask", mode))

    def set_visible(self, shown):
        self.calls.append(("visible", shown))
        self.app.prefs["playtime_timers"] = shown


class FakeApp:
    def __init__(self):
        self.prefs = {}
        self.original = FakeOriginal()
        self.playtime_timers = FakeTimers(self)
        self.quit_called = False

    def save_preferences(self, **changes):
        self.prefs.update(changes)

    def quit(self):
        self.quit_called = True


class TrayMenuTest(unittest.TestCase):
    def test_menu_entries_and_actions_fit_together(self):
        idents = [ident for ident, _, _ in tray.MENU if ident]
        self.assertEqual(len(idents), len(set(idents)))                    # unique menu ids
        self.assertEqual(set(idents), set(tray.ACTIONS))                    # every entry does something
        captions = [caption for _, caption, _ in tray.MENU]
        self.assertIn("Werkzeuge beenden", captions)
        self.assertEqual(tray.ACTIONS[9], "quit")
        checked = {key for _, _, key in tray.MENU if key}
        self.assertEqual(checked, set(tray.snapshot(FakeApp())))            # every check mark has a state

    def test_snapshot_defaults(self):
        self.assertEqual(tray.snapshot(FakeApp()),
                         {"timers": True, "original": False, "bonus_hint": True, "example_builds": False})

    def test_actions_reach_the_app_and_switches_flip(self):
        app = FakeApp()
        actions = queue.Queue()
        for action in ("analysis", "character", "timers", "original", "bonus_hint", "example_builds"):
            actions.put(action)
        while not actions.empty():
            tray.dispatch(app, actions.get_nowait())
        self.assertEqual(app.playtime_timers.calls, ["analysis", ("ask", "start"), ("visible", False)])
        self.assertEqual(app.original.calls, [True])
        self.assertEqual((app.prefs["bonus_hint"], app.prefs["example_builds"]), (False, True))
        tray.dispatch(app, "quit")
        self.assertTrue(app.quit_called)

    def test_no_tray_on_other_systems(self):
        if os.name == "nt":
            self.skipTest("Windows has a tray")
        self.assertIsNone(tray.create_tray(lambda action: None))

    @unittest.skipUnless(os.name == "nt" and os.environ.get("POE2_TRAY_TEST") == "1",
                         "puts a real symbol into the taskbar; set POE2_TRAY_TEST=1")
    def test_real_symbol_comes_and_goes(self):
        icon = Path(__file__).resolve().parents[1] / "app" / "runbook.ico"
        symbol = tray.create_tray(lambda action: None, icon)
        self.assertIsNotNone(symbol)
        symbol.update({"timers": True})
        time.sleep(1)
        symbol.stop()
        self.assertFalse(symbol.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
