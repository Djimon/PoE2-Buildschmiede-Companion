"""Runbook-Werkzeuge: the variant's own tools as a program of their own.

Play time (timers, analysis, "who plays?"), the crafting check and "Passt zum Build?" and the permanent-bonus hint
run here, without the original overlay (the Buildschmiede campaign guide). The original can be started alongside as
its own program from the gear in the start screen or the timers' menu.

Upstream modules are only used as a library (themes, build data, key names, the platform's hotkeys); the variant
changes no upstream file, so upstream updates merge cleanly. Settings live in userdata/poe2_werkzeuge.json.

A symbol in the taskbar's notification area (Windows) opens the analysis and has the switches and "quit".

Start: python poe2_werkzeuge.py   (Windows: "Runbook Werkzeuge starten.cmd", Linux: Runbook-Werkzeuge-starten.sh)
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
from types import SimpleNamespace
import tkinter as tk
import tkinter.font as tkfont

import poe2_windows_shell_stand_in

APP_DIR = Path(__file__).resolve().parent
NAME = "Runbook Werkzeuge"
PREFS_FILE = "poe2_werkzeuge.json"
ORIGINAL_PREFS = "poe2_hud_preferences.json"   # the original's options: design and language come from there
ORIGINAL_POLL_MS = 1500
START_WATCH_S = 20                      # how long a just started original is watched for a failed start
LOCK_PORT = 47_917                      # one instance: a second start just ends
ORIGINAL_SCRIPT = APP_DIR / "poe2_standalone_overlay.py"

# Our hotkeys: action -> (label, default key). Separate from the original's, which keeps its own.
HOTKEYS = {
    "crafting": ("Crafting-Check", "Strg+Alt+E"),
    "fit": ("Passt das Item zum Build?", "Strg+Alt+B"),
    "playtime": ("Spielzeit-Analyse", ""),
}
# The crafting window names its views by the original's hotkey slots; map them onto ours.
SLOT_ACTIONS = {99: "crafting", 98: "fit", 97: "playtime"}
# Upstream v.1.0.1 lacks a file its Windows part imports: see there. The original is then started through it, too.
WINDOWS_SHELL_MISSING = poe2_windows_shell_stand_in.install()


def key_bindings(keys):
    """{action: (modifier flags, key code)} for the platform's hotkeys, from names like "Strg+Alt+E"."""
    from poe2_hotkeys import MODIFIERS, _key_code, _parts
    bindings, used = {}, set()
    for number, action in enumerate(HOTKEYS, start=1):
        text = (keys.get(action) or "").strip()
        if not text:
            continue
        prefix, name = _parts(text)
        if any(piece.upper() not in MODIFIERS for piece in prefix):
            raise ValueError(f"Unbekannte Kombination: {text}")
        flags = 0
        for piece in prefix:
            flags |= MODIFIERS[piece.upper()]
        code = _key_code(name)
        if code is None:
            raise ValueError(f"Ungültige Taste {text}")
        if (flags, code) in used:
            raise ValueError(f"{text} ist doppelt belegt")
        used.add((flags, code))
        bindings[number] = (flags, code)
    return bindings


class Layout:
    """Pixel and font sizes like the original's layout: the monitor's DPI and the overlay's size setting."""

    def __init__(self, root, native=None, scale=100):
        self.root, self.fonts, self.scale = root, {}, scale
        dpi = 0
        try:
            dpi = native.dpi_for_window(native.hwnd(root)) if native else 0
        except Exception:
            dpi = 0
        self.dpi = dpi or round(root.winfo_fpixels("1i")) or 96

    def px(self, length):
        return max(1, round(length * self.dpi / 96))

    def font(self, family, points, weight="normal"):
        key = (family, points, weight)
        if key not in self.fonts:
            size = -max(8, round(points * self.dpi / 72 * self.scale / 100))
            self.fonts[key] = tkfont.Font(root=self.root, family=family, size=size, weight=weight)
        return self.fonts[key]


class Builds:
    """The builds: your own (imported here or in the original, saved in userdata/build-import-interface) and the
    examples (bundled with the original and from the Buildschmiede website). Nothing is chosen until you choose:
    "Passt zum Build?" then explains how to import a build. The examples only show once switched on."""

    IMPORT_TYPES = "*.json *.build *.zip *.xml *.pob *.pob2 *.txt"
    # What the import reads (poe2_build_import_interface.import_plans), for the hints in the window.
    FORMATS = (("Path of Building 2", ".xml, oder Code als .txt / .pob / .pob2"), ("aus dem Spiel", ".build"),
               ("Buildschmiede-Editor", ".json, mehrere als .zip"))

    def __init__(self, directory, prefs=None):
        self.directory = directory
        self.prefs = prefs if prefs is not None else {}
        self.build_id, self.stage_id = "", ""
        self.own = set()
        self._seen = None
        self.load()

    def load(self):
        from poe2_build_import_interface import BuildImportStore, bundled_plans, guide_build
        from poe2_companion_ui import load_companion
        self.data = load_companion(APP_DIR / "poe2_campaign_companion.json")
        builds = self.data.setdefault("builds", [])

        def register(key, plan):
            build = guide_build(key, plan)
            index = next((i for i, row in enumerate(builds) if row["id"] == key), len(builds))
            builds[index:index + 1] = [build]

        plans, website = bundled_plans(), None
        try:
            from poe2_website_content import WebsiteContent
            website = WebsiteContent(self.directory)
            # The guides the original keeps from the website (its cache, refreshed hourly while it runs) replace the
            # shipped copy of the same guide, as in the original: one entry per guide, the newest version.
            plans = website.official_plans(plans)
        except Exception:
            logging.exception("Website-Guides nicht lesbar.")
        for key, plan in plans.items():
            register(key, plan)
        try:
            from poe2_website_content import merge_builds
            if website is not None:
                merge_builds(self.data, website.get("builds"))
        except Exception:
            logging.exception("Website-Builds nicht lesbar.")
        self.own = set()
        try:
            self.store = BuildImportStore(self.directory)
            for key, plan in self.store.plans.items():
                register(key, plan)
                self.own.add(key)
        except Exception:
            self.store = None
            logging.exception("Importierte Builds nicht lesbar.")
        self._seen = self._stamp()

    def _stamp(self):
        """Changes in the folders of imported builds (also imports made in the original while the tools run)."""
        folders = (self.directory / "build-import-interface", self.directory / "build-planner")
        return tuple((folder.stat().st_mtime_ns if folder.is_dir() else 0) for folder in folders)

    def refresh(self):
        if self._stamp() != self._seen:
            self.load()

    def import_file(self, path):
        """Import a build file (Path of Building, Buildschmiede editor …) like the original does; returns the first
        new build's id. Raises ValueError/OSError with a readable message."""
        from poe2_build_import_interface import BuildImportStore, import_plans
        store = self.store or BuildImportStore(self.directory)
        first = None
        for plan in import_plans(path):
            key = next((key for key, saved in store.plans.items() if saved == plan), None)
            if key is None:
                key = store.save(plan, origin="imported")
            first = first or key
        self.load()
        return first

    @staticmethod
    def name(build):
        value = build.get("name") or build.get("title") or build["id"]
        return (value.get("de") or value.get("en") or build["id"]) if isinstance(value, dict) else str(value)

    def examples_shown(self):
        return self.prefs.get("example_builds") is True

    def options(self):
        """(id, caption) for a dropdown: your own builds, then the examples if they are switched on."""
        self.refresh()
        builds = self.data.get("builds", [])
        own = [(build["id"], self.name(build)) for build in builds if build["id"] in self.own]
        if not self.examples_shown():
            return own
        return own + self.examples()

    def examples(self):
        builds = self.data.get("builds", [])
        return [(build["id"], f"Beispiel: {self.name(build)}") for build in builds if build["id"] not in self.own]

    def current_build(self):
        """The build chosen in the tools; None until one is chosen (an example only counts while they are shown)."""
        self.refresh()
        wanted = self.prefs.get("build")
        if wanted not in self.own and not self.examples_shown():
            return None
        return next((build for build in self.data.get("builds", []) if build["id"] == wanted), None)

    def stage_for_level(self, build, level, campaign_section=""):
        from poe2_companion_ui import CompanionPanel
        return CompanionPanel.automatic_stage(build, level, campaign_section)[0]


class OriginalOverlay:
    """The original overlay as its own program: started from here, stopped from here (if started from here)."""

    def __init__(self, app):
        self.app = app
        self.process = None
        self.notice = None

    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self):
        if self.running():
            return
        python = Path(sys.executable)
        windowed = python.with_name("pythonw.exe")
        script = poe2_windows_shell_stand_in.__file__ if WINDOWS_SHELL_MISSING else ORIGINAL_SCRIPT
        command = [str(windowed if windowed.is_file() else python), "-E", "-B", str(script)]
        try:
            self.process = subprocess.Popen(command, cwd=str(APP_DIR))
        except OSError as error:
            logging.exception("Original-Overlay konnte nicht starten.")
            self.failed(error)
            return
        self._watch_start(self.process, START_WATCH_S)

    def _watch_start(self, process, left):
        """The original runs without a console: if it dies while starting, say so instead of nothing."""
        if process is not self.process or left <= 0:        # stopped from here, or it runs
            return
        code = process.poll()
        if code is None:
            self.app.root.after(1000, lambda: self._watch_start(process, left - 1))
        elif code:                                          # 0: it handed over to one already running
            self.failed(f"beendet mit Code {code}")

    def failed(self, reason):
        from poe2_original_window import Notice
        from poe2_overlay_version import BUILD_LABEL
        logging.warning("Original-Overlay %s startet nicht: %s", BUILD_LABEL, reason)
        if self.notice is not None:
            self.notice.close()
        self.notice = Notice(self.app, f"Das Original ({BUILD_LABEL}) startet nicht: {reason}. "
                                       "Die Werkzeuge laufen ohne es weiter.")
        self.notice.show()

    def stop(self):
        if self.running():
            self.process.terminate()
        self.process = None

    def set(self, shown):
        self.app.save_preferences(original_overlay=bool(shown))
        self.start() if shown else self.stop()

    def open_options(self, tries=40):
        """The original's options (layout, theme …): its control window comes to the front, where "Optionen" opens
        them. Not running yet: it is started first, and the window is looked for until it is there (~30 s)."""
        from poe2_original_window import find_control_window, show_control_window
        if not self.running() and find_control_window() is None:
            self.start()

        def attempt(left):
            if show_control_window() or left <= 0:
                return
            self.app.root.after(750, lambda: attempt(left - 1))

        attempt(tries)


class ToolsApp:
    """What the tool windows expect of their app: root, theme, fonts, settings, hotkeys, builds, the log."""

    def __init__(self, directory, native=None, root=None):
        from poe2_standalone_overlay import DEFAULT_THEME, THEMES
        from plattform import register_bundled_fonts
        self.directory = directory
        self.native = native
        register_bundled_fonts(APP_DIR / "fonts")
        self.root = root or (tk.Tk() if os.name == "nt" else tk.Tk(className="Runbook-Werkzeuge"))
        self.root.withdraw()
        self.root.report_callback_exception = lambda *error: logging.error("Fehler im Fenster", exc_info=error)
        self.families = {family.casefold(): family for family in tkfont.families(self.root)}
        self.prefs_path = directory / PREFS_FILE
        self.original_prefs_path = directory / ORIGINAL_PREFS
        original = self._read(self.original_prefs_path)
        self.prefs = self._read(self.prefs_path) or self._first_prefs(original)
        self.themes = THEMES
        self.default_theme = DEFAULT_THEME
        from poe2_experience import experience_allows
        self._allows = experience_allows
        self._original_stamp = None
        self._take_original(original)
        self.mode = "basis"
        self.visible = True
        self.state = {}
        saved = self.prefs.get("hotkeys") if isinstance(self.prefs.get("hotkeys"), dict) else {}
        self.hotkeys = {action: str(saved.get(action, default)) for action, (_, default) in HOTKEYS.items()}
        self.keys = {slot: self.hotkeys[action] for slot, action in SLOT_ACTIONS.items()}
        layout = Layout(self.root, native, self._read(directory / "poe2_overlay_window.json").get("scale", 100))
        self.builds = Builds(directory, self.prefs)
        self.current = SimpleNamespace(layout=layout, companion=self.builds)
        self.crafting_check = None
        self.original = OriginalOverlay(self)
        self.queue = queue.Queue()
        self.tray_queue = queue.Queue()          # actions from the symbol in the taskbar's notification area
        self.tray = None
        self._quitting = False
        self.playtime = self.playtime_timers = self.bonus = None

    # -- what the windows ask for -------------------------------------------------------------------------------
    @property
    def theme(self):
        theme = self.themes[self.theme_name]
        return theme._replace(red_green_aid=True) if self.red_green_aid and hasattr(theme, "_replace") else theme

    # -- the original's settings lead (design, language) until the tools have options of their own --------------
    def _take_original(self, original):
        """Design, language and experience level as the original's options set them."""
        from poe2_experience import saved_experience
        self.experience_level = saved_experience(original)
        name = original.get("theme")
        if self.experience_level == "first_steps" and original.get("beginner_theme") in self.themes:
            name = original["beginner_theme"]
        elif name == "Default":
            name = "PoE2"
        self.theme_name = name if name in self.themes else self.default_theme
        self.red_green_aid = original.get("red_green_aid") is True
        language = original.get("language")
        self.language = language if language in ("de", "en", "hybrid") else "hybrid"
        self._original_stamp = self._stamp(self.original_prefs_path)

    @staticmethod
    def _stamp(path):
        try:
            stat = Path(path).stat()
            return stat.st_mtime_ns, stat.st_size
        except OSError:
            return None

    def reload_original_settings(self):
        """Changed in the original's options (its preferences file): take over design and language and draw the
        open windows anew. True if something changed."""
        stamp = self._stamp(self.original_prefs_path)
        if stamp == self._original_stamp:
            return False
        before = (self.theme_name, self.red_green_aid, self.language)
        self._take_original(self._read(self.original_prefs_path))
        if (self.theme_name, self.red_green_aid, self.language) == before:
            return False
        self._redraw_windows()
        return True

    def _redraw_windows(self):
        timers = self.playtime_timers
        if timers is not None:
            # The timer bar is built once with its colours: a new one in the new design, same windows behind it.
            from poe2_playtime_ui import PlaytimeTimers

            class Rebuilt(PlaytimeTimers):
                def _who_plays(self):
                    self.asked = True                # the start screen was shown already: no second one
                    return super()._who_plays()

            try:
                if timers.job:
                    timers.win.after_cancel(timers.job)
                timers.win.destroy()
            except tk.TclError:
                pass
            fresh = Rebuilt(self, self.playtime)
            fresh.window, fresh.prompt = timers.window, timers.prompt
            if fresh.window is not None:
                fresh.window.timers = fresh
            self.playtime_timers = timers = fresh
        windows = [getattr(timers, "window", None), getattr(timers, "prompt", None), self.bonus,
                   getattr(self.crafting_check, "window", None)]
        for window in windows:
            try:
                if window is not None and window.alive() and window.win.winfo_viewable():
                    window.redraw()
            except Exception:
                logging.exception("Fenster nach Designwechsel nicht neu gezeichnet.")

    def _watch_original(self):
        try:
            self.reload_original_settings()
        except Exception:
            logging.exception("Einstellungen des Originals nicht gelesen.")
        if not self._quitting:
            self.root.after(ORIGINAL_POLL_MS, self._watch_original)

    def theme_font(self, *, heading=False, fallback=None, theme=None):
        treatment = (theme or self.theme).treatment
        names = treatment.heading_fonts + treatment.body_fonts if heading else treatment.body_fonts
        return next((self.families[name.casefold()] for name in names if name.casefold() in self.families),
                    fallback or "Segoe UI")

    def allows(self, feature):
        return self._allows(self.experience_level, feature)

    def save_preferences(self, **changes):
        self.prefs.update(changes)
        temporary = self.prefs_path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(self.prefs, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, self.prefs_path)
        except OSError:
            logging.exception("Einstellungen nicht gespeichert.")

    def character_level(self):
        """(level, name) of the character playing now, from the play time's log reading; None if unknown."""
        live = self.playtime
        if live is None:
            return None
        name = live.proposal()
        level = live.level(name) if name else 0
        return (level, name) if level else None

    # -- start ---------------------------------------------------------------------------------------------------
    @staticmethod
    def _read(path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _first_prefs(original):
        """First start: take over what the tools saved while they still lived in the original overlay."""
        keys = ("playtime_timers", "playtime_timer_pos", "playtime_view", "playtime_show_towns", "crafting_mode",
                "crafting_layout")
        return {key: original[key] for key in keys if key in original}

    def start(self):
        import server
        from poe2_bonus_hint import BonusHint
        from poe2_playtime import LivePlaytime
        from poe2_playtime_ui import PlaytimeTimers
        self.playtime = LivePlaytime(lambda: server.find_client_log(server.get_location_config()),
                                     self.directory / "playtime_logs",
                                     self.directory / "playtime_choices.json").start()
        self.playtime_timers = PlaytimeTimers(self, self.playtime)
        self.bonus = BonusHint(self, self.playtime)
        if self.native:
            try:
                self.native.configure_hotkeys(key_bindings(self.hotkeys))
                self.native.start_hotkeys(self.queue)
            except Exception:
                logging.exception("Hotkeys nicht verfügbar.")
        if self.prefs.get("original_overlay") is True:
            self.original.start()
        from poe2_tray import create_tray, snapshot
        self.tray = create_tray(self.tray_queue.put, APP_DIR / "runbook.ico")
        if self.tray is not None:
            self.tray.update(snapshot(self))
        self.root.after(35, self._poll_hotkeys)
        self.root.after(ORIGINAL_POLL_MS, self._watch_original)

    def _poll_hotkeys(self):
        try:
            while True:
                action = self.queue.get_nowait()
                if isinstance(action, int) and 1 <= action <= len(HOTKEYS):
                    self.hotkey(list(HOTKEYS)[action - 1])
        except queue.Empty:
            pass
        if self.tray is not None:
            from poe2_tray import dispatch, snapshot
            try:
                while True:
                    dispatch(self, self.tray_queue.get_nowait())
            except queue.Empty:
                pass
            except Exception:
                logging.exception("Aktion aus dem Infobereich fehlgeschlagen.")
            if not self._quitting:
                self.tray.update(snapshot(self))       # the menu's check marks, for the tray thread
        if not self._quitting:
            self.root.after(35, self._poll_hotkeys)

    def hotkey(self, action):
        if action in ("crafting", "fit"):
            if self.crafting_check is None:
                from poe2_craftcheck_window import CraftingCheck
                self.crafting_check = CraftingCheck(self)
            self.crafting_check.trigger("craft" if action == "crafting" else "fit")
        elif action == "playtime" and self.playtime_timers is not None:
            self.playtime_timers.open_analysis()

    def quit(self):
        self._quitting = True
        if self.tray is not None:
            self.tray.stop()                           # the symbol leaves the taskbar with the program
            self.tray = None
        if self.playtime is not None:
            self.playtime.stop.set()
        self.root.destroy()

    def run(self):
        self.start()
        self.root.mainloop()


def single_instance():
    """A socket only one process can hold: the second start of the tools ends right away."""
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
        lock.listen(1)
        return lock
    except OSError:
        lock.close()
        return None


def main():
    from plattform import data_dir
    from poe2_overlay_version import INSTALLED_BUILD
    directory = data_dir(APP_DIR, INSTALLED_BUILD)
    directory.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=directory / "werkzeuge_fehler.txt", encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    lock = single_instance()
    if lock is None:
        return 0
    native = None
    try:
        from plattform import create_native_overlay
        native = create_native_overlay()        # hotkeys and monitor areas only: no claim, the original keeps it
    except Exception:
        logging.exception("Ohne Plattform-Anbindung: keine Hotkeys.")
    app = None
    try:
        app = ToolsApp(directory, native)
        logging.info("%s gestartet.", NAME)
        app.run()
        return 0
    except Exception:
        logging.exception("%s konnte nicht starten.", NAME)
        return 1
    finally:
        if app is not None and app.tray is not None:   # also after an error: no orphaned symbol in the taskbar
            app.tray.stop()
        if native:
            try:
                native.close()
            except Exception:
                pass
        lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
