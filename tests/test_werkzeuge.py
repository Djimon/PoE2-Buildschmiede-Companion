import subprocess
import sys
import tempfile
import textwrap
import tkinter as tk
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import poe2_werkzeuge as werkzeuge  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import shared_tk  # noqa: E402


def example_id():
    """A build the release ships as an example; the shipped guides change between releases."""
    from poe2_build_import_interface import bundled_plans
    return next(iter(bundled_plans()))


def labels(widget):
    found = [widget] if isinstance(widget, tk.Label) else []
    for child in widget.winfo_children():
        found += labels(child)
    return found


def werkzeuge_offscreen():
    from ui_kit import OFFSCREEN
    return OFFSCREEN


class ToolsAppTest(unittest.TestCase):
    """The tools as their own program: everything they need without the original overlay."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        try:
            cls.app = werkzeuge.ToolsApp(Path(cls.folder.name), root=shared_tk.root())
        except tk.TclError as error:
            cls.folder.cleanup()
            raise unittest.SkipTest(str(error))

    @classmethod
    def tearDownClass(cls):
        for child in cls.app.root.winfo_children():
            child.destroy()
        cls.folder.cleanup()

    def test_hotkeys_of_their_own(self):
        bindings = werkzeuge.key_bindings({"crafting": "Strg+Alt+E", "fit": "Strg+Alt+B", "playtime": ""})
        self.assertEqual(sorted(bindings), [1, 2])                         # an empty key is no binding
        with self.assertRaises(ValueError):
            werkzeuge.key_bindings({"crafting": "Strg+Alt+E", "fit": "Strg+Alt+E"})
        self.assertEqual(self.app.keys[99], "Strg+Alt+E")                 # the crafting window's hotkey label

    def test_theme_fonts_and_builds_without_the_original(self):
        self.assertIn(self.app.theme_name, self.app.themes)
        self.assertTrue(self.app.theme_font(heading=True))
        examples = self.app.builds.examples()
        self.assertTrue(examples and all(caption.startswith("Beispiel: ") for _, caption in examples))
        build = next(build for build in self.app.builds.data["builds"] if build["id"] == examples[0][0])
        stage = self.app.builds.stage_for_level(build, 70)
        self.assertIn(stage, build["stages"])

    def test_no_build_is_chosen_until_you_choose_and_the_window_explains(self):
        from poe2_crafting_item import parse_item
        from poe2_craftcheck_window import CraftingWindow
        self.app.prefs.pop("build", None)
        self.app.prefs.pop("example_builds", None)
        self.assertIsNone(self.app.builds.current_build())               # nothing pre-chosen, no example
        self.assertTrue(all(key in self.app.builds.own for key, _ in self.app.builds.options()))   # examples off
        self.app.prefs["build"] = example_id()
        self.assertIsNone(self.app.builds.current_build())               # an example counts only while shown
        self.app.prefs.pop("build")
        item = parse_item((Path(__file__).parent / "fixtures" / "rare_boots_en.txt").read_text(encoding="utf-8"))
        window = CraftingWindow(self.app)
        window.view, window.item = "fit", item
        window.goal = window._build_goal(item)
        window.redraw()
        texts = [label.cget("text") for label in labels(window.win)]
        self.assertIn("Noch kein Build gewählt", texts)
        self.assertTrue(any("Build-Datei importieren" in text for text in texts))
        self.assertTrue(any("Beispiel-Builds der Buildschmiede anzeigen" in text for text in texts))
        self.assertTrue(any(".build" in text for text in texts))                 # the formats are named
        self.assertFalse(any("Beispiel wählen" in text for text in texts))       # no example list until switched on
        window.close()

    def test_importing_a_build_makes_it_your_own(self):
        guide = sorted((Path(werkzeuge.APP_DIR) / "guides").glob("*.json"))[0]
        key = self.app.builds.import_file(guide)
        self.assertIn(key, self.app.builds.own)
        options = self.app.builds.options()
        self.assertEqual(options[0][0], key)                              # your own builds come first
        self.assertFalse(options[0][1].startswith("Beispiel"))

    def test_the_original_is_started_through_the_stand_in_only_while_the_file_is_missing(self):
        from unittest import mock
        for missing, script in ((True, "poe2_windows_shell_stand_in.py"), (False, "poe2_standalone_overlay.py")):
            original = werkzeuge.OriginalOverlay(self.app)
            with mock.patch.object(werkzeuge, "WINDOWS_SHELL_MISSING", missing), \
                    mock.patch.object(werkzeuge.subprocess, "Popen") as popen:
                popen.return_value.poll.return_value = None
                original.start()
                self.assertEqual(Path(popen.call_args.args[0][-1]).name, script)
                original.process = None                               # the watch over the start ends

    def test_a_failed_start_of_the_original_is_said(self):
        from unittest import mock
        from types import SimpleNamespace
        from poe2_original_window import Notice
        original = werkzeuge.OriginalOverlay(self.app)
        with mock.patch.object(Notice, "show", lambda notice: notice.redraw()):
            for code, said in ((0, False), (1, True)):
                original.process = SimpleNamespace(poll=lambda code=code: code)
                original._watch_start(original.process, 5)
                self.assertEqual(original.notice is not None, said)
        self.assertTrue(any("startet nicht" in label.cget("text") for label in labels(original.notice.win)))
        original.notice.close()

    @unittest.skipUnless(werkzeuge.WINDOWS_SHELL_MISSING, "the original ships the file")
    def test_the_original_loads_with_the_stand_in(self):
        """In a process of its own, as the starter runs it, up to the point where it would open its window."""
        code = textwrap.dedent("""
            import runpy, sys
            import poe2_windows_shell_stand_in as stand_in
            assert stand_in.install()
            from plattform import windows
            commands = windows.CommandEvents()
            assert not list(commands.requested())
            commands.close()
            windows.TrayIcon(None, "runbook.ico", "Runbook", print, print).close()
            windows.set_jump_list("id", (), None)
            script = runpy.run_path(str(stand_in.ORIGINAL_SCRIPT), run_name="original")
            assert callable(script["main"]) and script["StandaloneOverlay"]
            """)
        done = subprocess.run([sys.executable, "-E", "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1])\n" + code,
                               str(werkzeuge.APP_DIR)], cwd=werkzeuge.APP_DIR, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_settings_are_the_tools_own(self):
        self.app.save_preferences(original_overlay=False, bonus_hint=True)
        saved = werkzeuge.ToolsApp._read(Path(self.folder.name) / werkzeuge.PREFS_FILE)
        self.assertEqual((saved["original_overlay"], saved["bonus_hint"]), (False, True))

    def test_crafting_and_fit_window_with_the_phase_search(self):
        from poe2_crafting_item import parse_item
        from poe2_craftcheck_window import CraftingWindow
        item = parse_item((Path(__file__).parent / "fixtures" / "rare_boots_en.txt").read_text(encoding="utf-8"))
        self.app.save_preferences(build=example_id(), example_builds=True)   # an example, switched on
        self.assertEqual(self.app.builds.current_build()["id"], example_id())
        window = CraftingWindow(self.app)
        window.view = "fit"
        window.item, window.message = item, ""
        window.goal = window._build_goal(item)
        window.redraw()                                    # built, but not shown: no window on screen
        texts = [label.cget("text") for label in labels(window.win)]
        self.assertTrue(any("Suchtext dieser Phase kopieren" in text for text in texts), texts)
        self.assertTrue(window.phase_note.startswith("Phase:"))
        window.close()

    def test_the_timer_bar_has_a_gear_with_quitting_even_without_timers(self):
        from poe2_playtime_ui import PlaytimeTimers

        class Live:
            ready = False

            def current(self, now=None):
                return None

        self.app.prefs["playtime_timer_pos"] = [werkzeuge_offscreen(), werkzeuge_offscreen()]   # never on screen
        timers = PlaytimeTimers(self.app, Live())
        self.assertEqual(timers.gear.cget("text"), "⚙")
        self.assertTrue(timers.compact)                                   # nothing to count: only ⏱ and the gear
        menu = timers.settings_menu()
        labels = [menu.entrycget(index, "label") for index in range(menu.index("end") + 1)
                  if menu.type(index) != "separator"]
        self.assertIn("Werkzeuge beenden", labels)
        self.assertIn("Original-Overlay (Kampagnen-Guide) dazu", labels)
        self.app.prefs["playtime_timers"] = False
        labels = [timers.settings_menu().entrycget(index, "label") for index in range(menu.index("end") + 1)
                  if menu.type(index) != "separator"]
        self.assertIn("Timer einblenden", labels)
        self.app.prefs.pop("playtime_timers")
        self.app.prefs.pop("playtime_timer_pos")
        timers.win.after_cancel(timers.job)
        timers.win.destroy()

    def test_the_timer_bar_shows_the_current_map_in_the_endgame(self):
        from poe2_playtime_ui import ACTIVE, UNIQUE, PlaytimeTimers

        class Live:
            ready = False
            run = ("Untainted Paradise", "MapUniqueUntaintedParadise", 125.0, True, 0.0)

            def current(self, now=None):
                return "Test", "endgame", 4000.0, 900.0

            def current_run(self, now=None):
                return self.run

        self.app.prefs["playtime_timer_pos"] = [werkzeuge_offscreen(), werkzeuge_offscreen()]   # never on screen
        live = Live()
        timers = PlaytimeTimers(self.app, live)
        try:
            # In the map: its name (gold for a unique map) and its own time; no passive time.
            self.assertEqual(timers.act.cget("text"), "Untainted Paradise")
            self.assertEqual(timers.act.cget("fg"), UNIQUE)
            self.assertEqual((timers.active.cget("text"), timers.active.cget("fg")), ("⚔ 0:02:05", ACTIVE))
            self.assertEqual(timers.passive.cget("text"), "")
            # Back in the hideout: the map's time stands still, dimmed; the passive time since leaving it.
            live.run = ("The Vaal City of the Very Long Name", "MapVaalCity", 300.0, False, 42.0)
            timers.tick()
            self.assertEqual(timers.act.cget("text"), "The Vaal City of the…")
            self.assertEqual(timers.active.cget("text"), "⚔ 0:05:00")
            self.assertNotEqual(timers.active.cget("fg"), ACTIVE)
            self.assertEqual(timers.passive.cget("text"), "⌂ 0:00:42")
            # No map yet in this session: the endgame's sums as before.
            live.run = None
            timers.tick()
            self.assertEqual(timers.act.cget("text"), "Endgame")
            self.assertEqual((timers.active.cget("text"), timers.active.cget("fg")), ("⚔ 1:06:40", ACTIVE))
            self.assertEqual(timers.passive.cget("text"), "⌂ 0:15:00")
        finally:
            self.app.prefs.pop("playtime_timer_pos")
            timers.win.after_cancel(timers.job)
            timers.win.destroy()

    def test_the_act_headline_counts_the_deaths_in_red(self):
        from poe2_playtime_ui import DEATH, PlaytimeWindow
        from test_playtime import enter, log

        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 1, "G1_1", "The Riverbank"),
                      ("20:01:00", ": Test (Witch) is now level 2"), ("20:02:00", ": Test has been slain."),
                      *enter("20:03:00", 3, "G1_town", "Clearfell Encampment"),
                      *enter("20:04:00", 5, "G1_2", "Clearfell"), ("20:05:00", ": Test has been slain."))

        class Live:
            ready = True

            def characters(self):
                return tracker.characters

            def current(self, now=None):
                return None

        window = PlaytimeWindow(self.app, Live())
        try:
            window.character, window.part, window.segment = "Test", "campaign", "act1"
            window.redraw()                                # built, but not shown: no window on screen
            found = [label for label in labels(window.win) if label.cget("text").startswith("☠ ")]
            self.assertEqual([(label.cget("text"), label.cget("fg")) for label in found], [("☠ 2", DEATH)])
            # The ☠ column of the table adds up to the headline.
            areas = tracker.characters["Test"].segments["act1"].areas
            self.assertEqual(sum(area.deaths for area in areas.values()), 2)
            tracker.characters["Test"].segments["act1"].areas.clear()
            window.redraw()
            found = [label for label in labels(window.win) if label.cget("text").startswith("☠ ")]
            self.assertEqual(found[0].cget("text"), "☠ 0")
            self.assertNotEqual(found[0].cget("fg"), DEATH)                 # none: dimmed
        finally:
            window.close()

    def test_bonus_hint_text_for_a_bonus_area(self):
        import server
        import poe2_variante as variante
        from poe2_bonus_hint import area_clues
        state = server.load_state()
        bonus = variante.permanent_bonuses(server.BUNDLED_CLUES.values())[0]
        zone = (bonus.get("zoneMatch") or [bonus.get("zone")])[0]
        self.assertTrue(variante.bonus_hint(area_clues(state, zone)), zone)


if __name__ == "__main__":
    unittest.main()
