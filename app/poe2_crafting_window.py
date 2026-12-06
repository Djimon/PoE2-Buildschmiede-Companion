"""Crafting check window (default Strg+Alt+E): the hovered item, its currencies and the chances.

Layout follows the agreed mockup (mockups/crafting-check-mockups.html): horizontal by default
(item and currencies left, chances right), vertical as an option; both show the same content.
Colours and fonts come from the companion theme, so theme switching keeps working.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk

from poe2_build_art import build_icon
from poe2_crafting_engine import currency_options, load_weights, rules
from poe2_crafting_item import ItemTextError, parse_item
from poe2_experience import focus_detail_mode
from poe2_crafting_view import (BuildGoal, LaterGoal, ROMAN, applicable_omens, build_fit, currency_description,
                                currency_icon, goal_from_gear, later_want, omen_icon, overview, percent,
                                stage_families, tier_values)
from poe2_item_capture import append_log, capture_item, return_focus
from poe2_overlay_theme_art import mix_color
from poe2_theme_scrollbar import ThemeScrollbar

RARE = "#f3d36b"
MAGIC = "#8ea8ff"
BAD = "#ff907f"
WARN = "#f2cd69"
GOOD = "#a0ee7d"
INFO = "#87ecff"
STATUS = {"verified": ("Regel geprüft", GOOD), "research": ("Regel aus Recherche", WARN),
          "unverified": ("Regel ungeprüft", None)}
RARITY_COLORS = {"rare": RARE, "magic": MAGIC, "normal": "#d8d8d8", "unique": "#d98a3a"}
FRACTURED = "#a29162"    # the game's colour for fractured modifier text (poe2wiki --poe-color-fractured)
# Desecrated modifiers: the game frames them with an abyss decorator (poe2db mod-decorator-abyss.webp): thin
# yellow-green edges and an olive glow at both ends that fades out towards the middle. Text keeps its colour.
DESECRATED = "#93ad37"
DESECRATED_EDGE = "#80981e"
DESECRATED_GLOW = "#4c6400"
DESECRATED_TINT = "#3c5a08"
HOLD_MS = 350
OFFSCREEN = -20000   # where the next frame of the window is drawn before it replaces the visible one
# The two views of the window, each with its own hotkey slot (poe2_hotkeys.HUD_HOTKEYS) and default key.
VIEWS = {"craft": ("⚒ Crafting", 99, "Strg+Alt+E"), "fit": ("✓ Passt zum Build?", 98, "Strg+Alt+B")}
LATER_GOLD = "#e8c25a"   # mods the build only wants in a later phase: worth keeping
FIT_COLORS = {"great": GOOD, "usable": "#d6e86a", "base": INFO, "weak": WARN, "no": BAD, "unknown": None}


def _tier_span(best):
    return "nur T1" if best == 1 else f"T1–T{best}"


class CraftingCheck:
    """Hotkey entry point owned by the overlay app: capture in a worker, then show the window."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.results = queue.Queue()
        self.busy = False

    def trigger(self, view="craft"):
        if self.busy:
            return
        self.busy = True
        self.view = view
        threading.Thread(target=lambda: self.results.put(capture_item()), daemon=True).start()
        self.app.root.after(30, self._collect)

    def _collect(self):
        try:
            capture = self.results.get_nowait()
        except queue.Empty:
            self.app.root.after(30, self._collect)
            return
        self.busy = False
        if self.window is None or not self.window.alive():
            self.window = CraftingWindow(self.app)
        self.window.view = getattr(self, "view", "craft")
        item, note = None, ""
        if capture.text is None:
            self.window.show_message(capture.reason)
        else:
            try:
                item = parse_item(capture.text)
                note = f" → {item.rarity} {item.base} (Profil {item.profile or 'unbekannt'}, " \
                       f"{len(item.explicit_mods())} Mods)"
            except ItemTextError as error:
                note = f" → nicht lesbar: {error}"
                self.window.show_message(str(error))
        if item is not None:
            try:
                self.window.show_item(item)
            except Exception as error:  # keep the overlay alive and say what broke
                note += f" → Fenster-Fehler: {error.__class__.__name__}: {error}"
                self.window.show_message(f"Fehler beim Anzeigen ({error.__class__.__name__}).")
        directory = getattr(self.app, "directory", None)
        if directory is not None:
            append_log(directory / "crafting_erfassung.txt", capture, note=note)
        # The window must not keep the keyboard: WASD and the next hotkey belong to the game.
        self.app.root.after(60, return_focus)


class CraftingWindow:
    def __init__(self, app):
        self.app = app
        self.layout = app.current.layout
        self.px = self.layout.px
        self.win = self._toplevel()
        self.images = []
        self.weights = load_weights()
        self.item = None
        self.goal = BuildGoal()
        self.later = []          # LaterGoal for each later build phase
        self.phase_note = ""     # which build phase the item is compared with, and why
        self.message = ""
        self.currency = None
        self.stages = {}
        self.omens = []
        self.advanced = False
        self.mode = app.prefs.get("crafting_mode", "build")
        self.view = "craft"
        self.orientation = app.prefs.get("crafting_layout", "horizontal")
        self.query = tk.StringVar(app.root)
        self.query.trace_add("write", lambda *_: self._draw_list())
        self.open = set()
        self.open_zero = set()
        self.show_other = False
        self.target = None
        self.data = None
        self._drag = None
        self.list_host = None
        self.scroll_canvas = None
        self._drawing = False
        self._pending = False

    # -- helpers -------------------------------------------------------------------------------------------
    @property
    def theme(self):
        return self.app.theme

    @property
    def detailed(self):
        """Help texts follow the guide's Ausführlich/Kompakt switch, like the rest of the companion. In the Fokus
        view they follow its own detail setting, which defaults from the experience level."""
        mode = getattr(self.app, "mode", "basis")
        if mode == "focus":
            prefs = getattr(self.app, "prefs", {}) or {}
            mode = focus_detail_mode(getattr(self.app, "experience_level", None), prefs.get("focus_detail_mode"))
        return mode != "veteran"

    def allows(self, feature):
        allows = getattr(self.app, "allows", None)
        return allows(feature) if callable(allows) else True

    def refresh(self):
        """Redraw after the guide mode or the experience level changed."""
        if not self.alive():
            return
        if not self.allows("crafting"):
            self.advanced, self.omens = False, []
        if self.win.winfo_viewable():
            self._draw()

    def hotkey(self, view=None):
        _, slot, default = VIEWS[view or self.view]
        return str(getattr(self.app, "keys", {}).get(slot) or default)

    def _toplevel(self):
        win = tk.Toplevel(self.app.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.bind("<Escape>", lambda _e: self.close())
        return win

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def font(self, points, weight="normal", heading=False):
        return self.layout.font(self.app.theme_font(heading=heading), points, weight)

    def muted(self):
        return mix_color(self.theme.panel, self.theme.text, 0.62)

    def label(self, parent, text, fg=None, size=9, weight="normal", heading=False, bg=None, **options):
        return tk.Label(parent, text=text, fg=fg or self.theme.text, bg=bg or parent.cget("bg"),
                        font=self.font(size, weight, heading), **options)

    def icon(self, ref, size):
        image = build_icon(self.win, ref, size) if ref else None
        if image is not None:
            self.images.append(image)
        return image

    def tooltip(self, widget, text):
        tip = {}

        def show(_event):
            if not text:
                return
            top = tk.Toplevel(self.win)
            top.overrideredirect(True)
            top.attributes("-topmost", True)
            tk.Label(top, text=text, bg=self.theme.panel, fg=self.theme.text, font=self.font(8), justify="left",
                     highlightthickness=1, highlightbackground=self.theme.edge, padx=6, pady=3).pack()
            top.geometry(f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 2}")
            tip["top"] = top

        def hide(_event):
            if tip.get("top"):
                tip.pop("top").destroy()

        widget.bind("<Enter>", show, add="+")
        widget.bind("<Leave>", hide, add="+")

    # -- entry points --------------------------------------------------------------------------------------
    def show_message(self, text):
        self.item, self.message = None, text
        self._draw()
        self._place()

    def show_item(self, item):
        same = self.item is not None and (self.item.name, self.item.base) == (item.name, item.base)
        self.item, self.message = item, ""
        self.goal = self._build_goal(item)
        usable = {key: ok for key, _, ok, _ in currency_options(item)}
        if not same or not usable.get(self.currency):
            self.currency = next((keys[min(self.stages.get(fam, 0), len(keys) - 1)]
                                  for fam, keys in stage_families() if usable.get(keys[0])), None)
            self.omens, self.target, self.open, self.open_zero = [], None, set(), set()
        if self.mode == "build" and not self.goal.targets:
            self.mode = "all"
        self._draw()
        self._place()

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def _build_goal(self, item):
        try:
            companion = self.app.current.companion
            build = companion.current_build()
            if not build:
                return BuildGoal(reason="Kein Build geladen.")
            level, basis = self._character_level()
            stage = companion.stage_for_level(build, level)
            chosen = companion.build_id == build.get("id") and companion.stage_id == stage.get("id")
            self.phase_note = f"Phase: {self._stage_name(stage)} · " + (
                "im Build-Guide gewählt" if chosen else basis)
            name = build.get("name") or build.get("title") or build.get("id", "Build")
            if isinstance(name, dict):
                name = name.get("de") or name.get("en") or next(iter(name.values()), "Build")
            # Later phases often plan the real goal (e.g. +3 Spell levels) where early ones take cheap mods.
            stages = list(build.get("stages") or ())
            index = next((i for i, row in enumerate(stages) if row.get("id") == stage.get("id")), len(stages))
            self.later = []
            for row in stages[index + 1:]:
                goal = goal_from_gear(item, self._stage_gear(row), str(name))
                if goal.targets:
                    self.later.append(LaterGoal(self._stage_name(row), int(row.get("min_level") or 0), goal))
            return goal_from_gear(item, self._stage_gear(stage), str(name))
        except Exception as error:  # the window must open even if the build data is odd
            self.later = []
            return BuildGoal(reason=f"Build-Ziele nicht lesbar ({error.__class__.__name__}).")

    def _character_level(self):
        """(level, why). The game log or a manual entry knows the level; without them, estimate it from the
        area, so an endgame character is not compared with the build's first phase."""
        state = getattr(self.app, "state", {}) or {}
        check = state.get("levelCheck", {})
        known = check.get("characterLevel") or state.get("progress", {}).get("level")
        if known:
            remembered = check.get("rememberedLevel") or {}
            if remembered.get("level") == known:
                who = f", {remembered['character']}" if remembered.get("character") else ""
                return int(known), f"Charakterstufe {int(known)} (zuletzt bekannt{who})"
            return int(known), f"Charakterstufe {int(known)}"
        try:
            import server
            from poe2_r18_features import hub_kind
            location = server.get_location_status()
            zone = str(location.get("zone") or state.get("progress", {}).get("currentAct") or "")
            area = location.get("area_level")
            if area and not hub_kind(zone):
                return int(area), f"Stufe unbekannt, geschätzt aus Gebietsstufe {int(area)}"
            if (location.get("atlasLocation") or {}).get("kind") or hub_kind(zone) == "hideout":
                return 65, "Stufe unbekannt, im Versteck/Atlas: Endgame (Level 65) angenommen"
        except Exception:
            pass
        return 1, "Stufe unbekannt: Level 1 angenommen (Stufe unter Optionen → Spiel → Levelanzeige eintragen)"

    def _stage_gear(self, stage):
        from poe2_build_loadout import stage_loadout
        return {slot.slot: slot.imported_gear or {"goal": slot.goal, "mod": slot.mod, "base": slot.base}
                for slot in stage_loadout(stage, self.app.language).items}

    def _stage_name(self, stage):
        from poe2_build_editorial import phase_label
        label = stage.get("label")
        if isinstance(label, dict):
            label = label.get(self.app.language) or label.get("de") or label.get("en")
        name = label or phase_label(stage, self.app.language) or str(stage.get("id", ""))
        return name.split(" · ", 1)[-1] if name.startswith("Level ") and " · " in name else name

    # -- window frame --------------------------------------------------------------------------------------
    def _place(self):
        self.win.update_idletasks()
        width, height = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        x, y = self.win.winfo_pointerxy()
        left, top, right, bottom = 0, 0, self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        native = getattr(self.app, "native", None)
        if native:
            try:
                area = native.work_area(point=(x, y))
                if area:
                    left, top, right, bottom = area
            except Exception:
                pass
        gap = self.px(28)
        nx = x + gap if x + gap + width <= right else x - gap - width
        nx = max(left, min(nx, right - width))
        ny = max(top, min(y - self.px(40), bottom - height))
        self.win.geometry(f"+{nx}+{ny}")
        self.win.deiconify()
        self.win.lift()

    def _titlebar(self, parent):
        theme = self.theme
        bar = tk.Frame(parent, bg=theme.control)
        bar.pack(fill="x")
        title = tk.Frame(bar, bg=theme.control)
        title.pack(side="left")
        # The two views are real tabs, like "Dein Build | Alle Mods" below: each its own box, the open one filled
        # and underlined in the accent colour, each with its own hotkey.
        for view, (caption, _, _) in VIEWS.items():
            active = view == self.view
            fill = theme.active if active else theme.control
            tab = tk.Frame(title, bg=fill, cursor="" if active else "hand2")
            tab.pack(side="left", padx=(0, 1), fill="y")
            line = tk.Frame(tab, bg=theme.accent if active else fill, height=2)
            line.pack(side="bottom", fill="x")
            row = tk.Frame(tab, bg=fill)
            row.pack(padx=self.px(10), pady=(self.px(4), self.px(2)))
            name = self.label(row, caption, theme.accent if active else self.muted(), 10, "bold", heading=True,
                              bg=fill)
            name.pack(side="left")
            keys = self.label(row, self.hotkey(view), mix_color(fill, theme.text, 0.45), 7, bg=fill)
            keys.pack(side="left", padx=(self.px(6), 0), pady=(self.px(2), 0))
            if not active:
                hover = mix_color(theme.control, theme.text, 0.08)
                parts = (tab, line, row, name, keys)
                for widget in parts:
                    widget.bind("<Button-1>", lambda _e, view=view: self._set_view(view))
                    widget.bind("<Enter>", lambda _e, parts=parts, hover=hover: [w.configure(bg=hover) for w in parts])
                    widget.bind("<Leave>", lambda _e, parts=parts, fill=fill: [w.configure(bg=fill) for w in parts])
        close = self.label(bar, "✕", self.muted(), 11, cursor="hand2", padx=self.px(8))
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.close())
        switch = self.label(bar, "⇅" if self.orientation == "horizontal" else "⇆", self.muted(), 11, cursor="hand2",
                            padx=self.px(4))
        switch.pack(side="right")
        switch.bind("<Button-1>", lambda _e: self._toggle_orientation())
        self.tooltip(switch, "Ansicht wechseln: horizontal / vertikal")
        for widget in (bar, title):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
        tk.Frame(parent, bg=theme.edge, height=1).pack(fill="x")

    def _drag_start(self, event):
        self._drag = (event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            self.win.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _set_view(self, view):
        self.view = view
        self._draw()

    def _toggle_orientation(self):
        self.orientation = "vertical" if self.orientation == "horizontal" else "horizontal"
        self.app.save_preferences(crafting_layout=self.orientation)
        self._draw()

    # -- drawing -------------------------------------------------------------------------------------------
    def _draw(self, keep_scroll=False):
        """Draw the window. While it is on screen, the next state is drawn into a second window off screen
        and then swapped in: rebuilding the visible one left it blank for up to 150 ms on every click."""
        if self._drawing:            # a click that arrived while the next frame was being painted
            self._pending = True
            return
        old = self.win if self.alive() and self.win.winfo_viewable() else None
        scroll = self.scroll_canvas.yview()[0] if keep_scroll and self._has_scroll() else 0.0
        self._drawing = True
        try:
            if old is None:
                for child in self.win.winfo_children():
                    child.destroy()
            else:
                self.win = self._toplevel()
            self._build()
            if old is not None:
                self._swap(old, scroll)
        finally:
            self._drawing = False
        if self._pending:
            self._pending = False
            self.win.after_idle(self._draw)

    def _has_scroll(self):
        try:
            return self.scroll_canvas is not None and bool(self.scroll_canvas.winfo_exists())
        except tk.TclError:
            return False

    def _swap(self, old, scroll):
        new = self.win
        x, y = old.winfo_x(), old.winfo_y()
        new.geometry(f"+{OFFSCREEN}+{OFFSCREEN}")
        new.deiconify()
        new.update_idletasks()
        if scroll and self._has_scroll():
            self.scroll_canvas.yview_moveto(scroll)
        new.update()                 # lets Windows paint the hidden frame completely
        for _ in range(3):           # a late move event of the off-screen step can undo the move back: check
            new.geometry(f"+{x}+{y}")
            new.lift()
            new.update()             # painted at its place, on top of the old one ...
            if (new.winfo_x(), new.winfo_y()) == (x, y):
                break
        old.destroy()                # ... and only then the old one goes

    def _build(self):
        theme = self.theme
        self.images = []
        self.list_host = None
        self.scroll_canvas = None
        self.win.configure(bg=theme.edge)
        outer = tk.Frame(self.win, bg=theme.panel)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        self._titlebar(outer)
        if self.item is None:
            self.label(outer, self.message or "Kein Item.", BAD, 10, wraplength=self.px(360), justify="left",
                       padx=self.px(12), pady=self.px(12)).pack(anchor="w")
            if self.detailed:
                self.label(outer, f"Maus über ein Item halten und {self.hotkey()} drücken. Spielclient auf Englisch.",
                           self.muted(), 8, wraplength=self.px(360), justify="left", padx=self.px(12)).pack(
                    anchor="w", pady=(0, self.px(10)))
            return
        # The verdict view shows no currency effects on the item card, only the build mods.
        self.data = overview(self.item, self.currency, self.omens, self.goal,
                             self.target if self.mode == "all" else None, self.weights) \
            if self.currency and self.view == "craft" else None
        body = tk.Frame(outer, bg=theme.panel)
        body.pack(fill="both", expand=True)
        if self.orientation == "horizontal":
            left = tk.Frame(body, bg=theme.panel, width=self.px(300))
            left.pack(side="left", fill="y")
            tk.Frame(body, bg=theme.edge, width=1).pack(side="left", fill="y")
            right = tk.Frame(body, bg=theme.panel, width=self.px(470))
            right.pack(side="left", fill="both", expand=True)
        else:
            left = right = tk.Frame(body, bg=theme.panel, width=self.px(470))
            left.pack(fill="both", expand=True)
        self._item_card(left)
        if self.view == "fit":
            self._fit_panel(right)
            return
        self._currency_bar(left)
        self._results(right)

    def _item_card(self, parent):
        theme, item = self.theme, self.item
        rarity = RARITY_COLORS.get(item.rarity, theme.text)
        # Corrupted items: a red frame and a plain notice, beginners otherwise only see that no currency fits.
        card = tk.Frame(parent, bg=mix_color(theme.panel, "#000000", 0.3), highlightthickness=2 if item.corrupted else 1,
                        highlightbackground=BAD if item.corrupted else mix_color(theme.edge, rarity, 0.5))
        card.pack(fill="x", padx=self.px(8), pady=self.px(8))
        head = tk.Frame(card, bg=mix_color(theme.control, rarity, 0.14))
        head.pack(fill="x")
        self.label(head, item.name, rarity, 11, "bold", heading=True).pack(pady=(self.px(4), 0))
        if item.base and item.base != item.name:
            self.label(head, item.base, rarity, 9, heading=True).pack(pady=(0, self.px(4)))
        if item.corrupted:
            self.label(card, "⛔ Corrupted: Dieses Item kann nicht weiter verarbeitet werden." + (
                " Keine Währung und kein Omen verändert es mehr." if self.detailed else ""),
                "#ffffff", 9, "bold", bg=mix_color(BAD, "#000000", 0.45), wraplength=self.px(270), justify="left",
                anchor="w", padx=self.px(6), pady=self.px(4)).pack(fill="x")
        prefixes, suffixes = item.count("prefix"), item.count("suffix")
        info = f"Itemlevel {item.item_level or '?'} · Präfix {prefixes}/{item.limit('prefix')} · " \
               f"Suffix {suffixes}/{item.limit('suffix')}"
        self.label(card, info, self.muted(), 8).pack(pady=self.px(3))
        data = self.data
        if data and data.loss_risk:
            self.label(card, f"⚠ {percent(data.loss_risk)} Risiko, einen Build-Mod zu verlieren", "#ffffff", 9,
                       bg=mix_color(BAD, "#000000", 0.45), padx=self.px(6), pady=self.px(3), anchor="w").pack(
                fill="x", padx=self.px(6), pady=(0, self.px(4)))
        removals = {row.index: row for row in data.result.removals} if data and data.result.applicable else {}
        fractures = {row.index: row for row in data.result.fractures} if data and data.result.applicable else {}
        changes = bool(removals)
        for index, mod in enumerate(item.explicit_mods()):
            row = removals.get(index)
            hit = row is not None and row.chance > 0
            wanted = self.goal.wanted_mod(mod)
            state = "" if not changes else ("want" if hit and wanted else "risk" if hit else "safe")
            if index in fractures:
                state = "fix" if wanted else ""
            color = {"want": BAD, "risk": WARN, "fix": GOOD}.get(state)
            background = mix_color(card.cget("bg"), color, 0.16) if color else card.cget("bg")
            if mod.desecrated and not color:
                background = mix_color(background, DESECRATED_TINT, 0.18)
            # Build mods always stand out: bold, glowing in their own text colour (magic blue, fractured gold ...).
            # Mods only a later phase wants (the real goal behind cheap early picks) glow gold: worth keeping.
            later = None if wanted else later_want(mod, self.later)
            text_color = mix_color(MAGIC, theme.text, 0.3) if state != "safe" or wanted or later else self.muted()
            if mod.fractured:
                text_color = FRACTURED
            glow = text_color if wanted else LATER_GOLD if later else DESECRATED_GLOW if mod.desecrated else None
            if wanted or later:
                background = mix_color(background, glow, 0.12)
            edge = glow if (wanted or later) else DESECRATED_EDGE
            framed = mod.desecrated or wanted or later is not None
            line = tk.Frame(card, bg=background, highlightthickness=(2 if later else 1) if framed else 0,
                            highlightbackground=edge, highlightcolor=edge)
            line.pack(fill="x", padx=self.px(4), pady=1)
            if glow:
                for side in ("left", "right"):
                    for strength in (0.9, 0.65, 0.42, 0.22):   # glow fading from the end towards the text
                        tk.Frame(line, bg=mix_color(background, glow, strength),
                                 width=self.px(3)).pack(side=side, fill="y")
            tk.Frame(line, bg=color or background, width=self.px(2)).pack(side="left", fill="y")
            lock = FRACTURED if mod.fractured else DESECRATED if mod.desecrated else INFO
            self.label(line, "P" if mod.side == "prefix" else "S", self.muted(), 8, width=2).pack(side="left")
            self.label(line, " / ".join(mod.lines), text_color, 9, "bold" if (wanted or later) else "normal", anchor="w",
                       justify="left", wraplength=self.px(170)).pack(side="left", fill="x", expand=True)
            if later:
                tag = self.label(line, "Build+", LATER_GOLD, 7, "bold", padx=2, highlightthickness=1,
                                 highlightbackground=LATER_GOLD)
                tag.pack(side="left", padx=2)
                self.tooltip(tag, f"Im Build {later.caption}. Für später wertvoll.")
            elif self.goal.wants(mod.group):
                best = self.goal.best(mod.group)
                tag = "Build" if wanted else f"Build will T{best}+"
                self.label(line, tag, theme.accent if wanted else self.muted(), 7, padx=2,
                           highlightthickness=1, highlightbackground=theme.edge).pack(side="left", padx=2)
            badge = ""
            if index in fractures:
                badge = f"🔒 {percent(fractures[index].chance)} brüchig"
            elif hit:
                badge = f"⚠ Build-Mod · {percent(row.chance)} weg" if wanted else f"{percent(row.chance)} weg"
            elif changes and row is not None:
                badge = "🔒 " + row.reason.replace("Bleibt ", "bleibt ")
            elif mod.fractured:
                badge = "🔒 fractured"
            if badge:
                self.label(line, badge, "#ffffff" if state == "want" else (color or lock if "🔒" in badge else self.muted()),
                           7, bg=mix_color(BAD, "#000000", 0.3) if state == "want" else background,
                           padx=3).pack(side="right", padx=2)
            if mod.tier_rank:
                self.label(line, f"T{mod.tier_rank}", self.muted(), 7).pack(side="right")
        if self.detailed:
            self._legend(card, changes, bool(fractures))
        for warning in item.warnings:
            self.label(card, warning, WARN, 8, wraplength=self.px(270), justify="left").pack(anchor="w", padx=self.px(6))

    def _legend(self, card, changes, fractures):
        """Ausführlich only: what the colours in the item card mean."""
        explicit = self.item.explicit_mods()
        parts = []
        if changes:
            parts += [("gelb", WARN, "kann wegfallen"), ("rot", BAD, "Build-Mod in Gefahr"), ("grau", None, "bleibt")]
        if fractures:
            parts.append(("grün", GOOD, "Build-Mod würde fixiert"))
        if any(mod.fractured for mod in explicit):
            parts.append(("gold", FRACTURED, "fractured, bleibt immer"))
        if any(mod.desecrated for mod in explicit):
            parts.append(("grüner Rahmen", DESECRATED, "desecrated"))
        if any(later_want(mod, self.later) and not self.goal.wanted_mod(mod) for mod in explicit):
            parts.append(("goldener Rahmen", LATER_GOLD, "Build+: später im Build"))
        if not parts:
            return
        box = tk.Frame(card, bg=card.cget("bg"))
        box.pack(fill="x", padx=self.px(6), pady=(self.px(3), self.px(4)))
        for start in range(0, len(parts), 3):   # three per line, so the legend never widens the card
            row = tk.Frame(box, bg=card.cget("bg"))
            row.pack(fill="x")
            for word, color, meaning in parts[start:start + 3]:
                self.label(row, "■", color or self.muted(), 8).pack(side="left")
                self.label(row, meaning, self.muted(), 7).pack(side="left", padx=(1, self.px(6)))

    def _fit_panel(self, parent):
        """Only the question: is this item worth it for my build?"""
        theme, fit = self.theme, build_fit(self.item, self.goal, self.later)
        color = FIT_COLORS.get(fit.verdict) or self.muted()
        box = tk.Frame(parent, bg=theme.panel, padx=self.px(10), pady=self.px(8))
        box.pack(fill="both", expand=True)
        banner = tk.Frame(box, bg=mix_color(theme.panel, color, 0.22), highlightthickness=1,
                          highlightbackground=color)
        banner.pack(fill="x", pady=(0, self.px(8)))
        self.label(banner, fit.headline, color, 12, "bold", heading=True, wraplength=self.px(400), justify="left",
                   bg=banner.cget("bg"), padx=self.px(10), pady=self.px(8)).pack(anchor="w")
        if self.goal.source:
            self.label(box, f"Verglichen mit: {self.goal.source}" + (f" ({self.goal.base})" if self.goal.base else ""),
                       self.muted(), 8, wraplength=self.px(400), justify="left").pack(anchor="w")
        if self.phase_note:
            unknown = "unbekannt" in self.phase_note
            self.label(box, self.phase_note, WARN if unknown else self.muted(), 8, wraplength=self.px(400),
                       justify="left").pack(anchor="w")
        tk.Frame(box, bg=theme.panel, height=self.px(6)).pack()
        rows = [("✓", GOOD, " / ".join(mod.lines), f"T{mod.tier_rank}" if mod.tier_rank else "") for mod in fit.hits]
        rows += [("~", WARN, " / ".join(mod.lines), f"T{mod.tier_rank or '?'} · Build will T{best}+")
                 for mod, best in fit.low]
        sides = {"prefix": "Präfix", "suffix": "Suffix"}
        rows += [("★", LATER_GOLD, " / ".join(mod.lines), f"Build+ {phase.caption}") for mod, phase in fit.later_mods]
        rows += [("✗", BAD, name, sides.get(side, "")) for name, side in fit.missing]
        for mark, mark_color, text, note in rows:
            line = tk.Frame(box, bg=theme.panel)
            line.pack(fill="x", pady=1)
            self.label(line, mark, mark_color, 11, "bold", width=2).pack(side="left")
            self.label(line, text, theme.text if mark != "✗" else self.muted(), 9, "bold" if mark in "✓★" else "normal",
                       anchor="w", justify="left", wraplength=self.px(300)).pack(side="left", fill="x", expand=True)
            if note:
                self.label(line, note, self.muted(), 8).pack(side="right")
        if fit.later:
            phase, later = fit.later
            words = {"great": "passt sehr gut", "usable": "brauchbar", "base": "passende Basis", "weak": "etwas besser"}
            self.label(box, f"💡 Für später aufheben: {words.get(later.verdict, later.verdict)} {phase.caption}.",
                       LATER_GOLD, 10, "bold", wraplength=self.px(400), justify="left").pack(anchor="w", pady=(self.px(8), 0))
        for note in fit.notes:
            self.label(box, note, INFO, 9, wraplength=self.px(400), justify="left").pack(anchor="w", pady=(self.px(6), 0))
        if self.detailed and fit.verdict != "unknown":
            self.label(box, "✓ Build-Mod da  ·  ~ richtige Gruppe, Tier zu niedrig  ·  ★ erst später im Build  ·  ✗ fehlt. "
                       "Verglichen wird mit dem geplanten Item deiner aktuellen Build-Phase.", self.muted(), 8,
                       wraplength=self.px(400), justify="left").pack(anchor="w", pady=(self.px(8), 0))

    def _currency_bar(self, parent):
        theme = self.theme
        head = tk.Frame(parent, bg=theme.panel)
        head.pack(fill="x", padx=self.px(10), pady=(self.px(4), 0))
        self.label(head, "WÄHRUNG", theme.accent, 8, "bold", heading=True).pack(side="left")
        if self.item.corrupted:
            self.label(parent, "Keine Währung möglich: Das Item ist corrupted (verderbt).", BAD, 9,
                       wraplength=self.px(280), justify="left").pack(anchor="w", padx=self.px(10), pady=self.px(6))
            return
        if self.allows("crafting"):   # "Ich bin neu in PoE 2": fewer buttons, no omens
            toggle = self.label(head, ("● " if self.advanced else "○ ") + "Omen",
                                theme.accent if self.advanced else self.muted(), 9, cursor="hand2")
            toggle.pack(side="right")
            toggle.bind("<Button-1>", lambda _e: self._toggle_omens())
        row = tk.Frame(parent, bg=theme.panel)
        row.pack(fill="x", padx=self.px(8), pady=self.px(4))
        options = {key: (name, ok, reason) for key, name, ok, reason in currency_options(self.item)}
        hidden = []
        for family, keys in stage_families():
            name, usable, reason = options[keys[0]]
            if not usable:
                hidden.append(f"{name}: {reason}")
                continue
            self._currency_button(row, family, keys, options)
        if hidden:
            note = self.label(row, f"{len(hidden)} ausgeblendet", self.muted(), 8, cursor="question_arrow")
            note.pack(side="left", padx=self.px(6))
            self.tooltip(note, "\n".join(hidden))
        if self.advanced and self.currency:
            omen_row = tk.Frame(parent, bg=theme.panel)
            omen_row.pack(fill="x", padx=self.px(8))
            for key, name, usable, reason in applicable_omens(self.item, self.currency):
                self._omen_button(omen_row, key, name, usable, reason)
        if self.currency:
            names = [rules()["omens"][key]["name"].replace("Omen of ", "") for key in self.omens]
            if names or self.detailed:
                chain = (" + ".join(names) + " → " if names else "kein Omen → ") + options[self.currency][0]
                self.label(parent, "Reihenfolge: " + chain, self.muted(), 8, anchor="w").pack(
                    fill="x", padx=self.px(10), pady=(self.px(2), 0 if self.detailed else self.px(6)))
            description = currency_description(self.currency) if self.detailed else ""
            if description:
                self.label(parent, f"{options[self.currency][0]}: {description}", self.muted(), 8, anchor="w",
                           justify="left", wraplength=self.px(280)).pack(fill="x", padx=self.px(10),
                                                                         pady=(self.px(2), self.px(6)))

    def _currency_button(self, parent, family, keys, options):
        theme = self.theme
        selected = self.currency in keys
        stage = keys.index(self.currency) if selected else min(self.stages.get(family, 0), len(keys) - 1)
        key = keys[stage]
        cell = tk.Frame(parent, bg=theme.active if selected else theme.field_color, highlightthickness=1,
                        highlightbackground=theme.accent if selected else theme.edge, cursor="hand2")
        cell.pack(side="left", padx=(0, self.px(4)))
        image = self.icon(currency_icon(family), self.px(30))
        face = tk.Label(cell, image=image, text="" if image else options[key][0][:3], bg=cell.cget("bg"),
                        fg=theme.text, width=self.px(34) if image else 4, height=self.px(34) if image else 2)
        face.pack()
        if len(keys) > 1:
            badge = tk.Label(cell, text=ROMAN[stage], bg=cell.cget("bg"), fg=theme.accent, font=self.font(7, "bold"))
            badge.place(relx=1.0, rely=1.0, anchor="se")
        self.tooltip(face, options[key][0] + (" · halten für Stufe" if len(keys) > 1 else ""))
        hold = {}

        def press(_event):
            hold["held"] = False
            if len(keys) > 1:
                hold["job"] = self.win.after(HOLD_MS, lambda: self._stage_menu(face, family, keys, options, hold))

        def release(_event):
            if hold.get("job"):
                self.win.after_cancel(hold.pop("job"))
            if not hold.get("held"):
                self._select(key)

        for widget in (cell, face):
            widget.bind("<ButtonPress-1>", press)
            widget.bind("<ButtonRelease-1>", release)

    def _stage_menu(self, widget, family, keys, options, hold):
        hold["held"] = True
        hold.pop("job", None)
        theme = self.theme
        menu = tk.Menu(self.win, tearoff=False, bg=theme.panel, fg=theme.text, activebackground=theme.active,
                       activeforeground=theme.accent, disabledforeground=self.muted(), font=self.font(9))
        table = rules()["currencies"]
        for stage, key in enumerate(keys):
            name, usable, reason = options[key]
            level = table[key].get("minModLevel")
            text = f"{ROMAN[stage]}   {name}" + (f"  ·  Mindest-Modlevel {level}" if level else "")
            if not usable:
                text += f"  ·  {reason}"
            menu.add_command(label=text, state="normal" if usable else "disabled",
                             command=lambda key=key, stage=stage: self._pick_stage(family, stage, key))
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def _pick_stage(self, family, stage, key):
        self.stages[family] = stage
        # Not from inside the menu's own callback: the redraw replaces the window that owns the menu.
        self.app.root.after_idle(lambda: self._select(key))

    def _select(self, key):
        if key != self.currency:
            self.currency, self.omens, self.target = key, [], None
        self._draw()

    def _toggle_omens(self):
        self.advanced = not self.advanced
        if not self.advanced:
            self.omens = []
        self._draw()

    def _omen_button(self, parent, key, name, usable, reason):
        theme = self.theme
        on = key in self.omens
        cell = tk.Frame(parent, bg=theme.active if on else theme.field_color, highlightthickness=1,
                        highlightbackground=theme.accent if on else theme.edge,
                        cursor="hand2" if usable else "X_cursor")
        cell.pack(side="left", padx=(0, self.px(4)))
        image = self.icon(omen_icon(key), self.px(24))
        face = tk.Label(cell, image=image, text="" if image else name.replace("Omen of ", "")[:4], bg=cell.cget("bg"),
                        fg=theme.text if usable else self.muted())
        face.pack(padx=1, pady=1)
        if not usable:
            tk.Label(cell, text="✕", bg=cell.cget("bg"), fg=BAD, font=self.font(7, "bold")).place(relx=1, rely=0, anchor="ne")
        self.tooltip(face, name if usable else f"{name}: {reason}")
        if usable:
            for widget in (cell, face):
                widget.bind("<Button-1>", lambda _e: self._toggle_omen(key))

    def _toggle_omen(self, key):
        self.omens = [o for o in self.omens if o != key] if key in self.omens else self.omens + [key]
        self._draw()

    # -- results -------------------------------------------------------------------------------------------
    def _results(self, parent):
        theme, data = self.theme, self.data
        tabs = tk.Frame(parent, bg=theme.edge)
        tabs.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(2)))
        ok = data is not None and data.result.applicable
        build_count = len(self.goal.targets)
        all_count = sum(1 for row in data.result.outcomes if row.chance) if ok else 0
        for mode, text in (("build", f"Dein Build  {build_count}"), ("all", f"Alle Mods  {all_count}")):
            active = self.mode == mode
            tab = tk.Label(tabs, text=text, bg=theme.active if active else theme.control,
                           fg=theme.accent if active else self.muted(), font=self.font(10, "bold", heading=True),
                           pady=self.px(5), cursor="hand2")
            tab.pack(side="left", fill="x", expand=True, padx=(0 if mode == "build" else 1, 0))
            tab.bind("<Button-1>", lambda _e, mode=mode: self._set_mode(mode))
        if self.mode == "all":
            search = tk.Frame(parent, bg=theme.field_color, highlightthickness=1, highlightbackground=theme.edge)
            search.pack(fill="x", padx=self.px(10), pady=self.px(4))
            self.label(search, "⌕", self.muted(), 10).pack(side="left", padx=self.px(4))
            entry = tk.Entry(search, textvariable=self.query, bg=theme.field_color, fg=theme.text, bd=0,
                             insertbackground=theme.text, font=self.font(9))
            entry.pack(side="left", fill="x", expand=True, pady=self.px(3))
        host = tk.Frame(parent, bg=theme.panel)
        host.pack(fill="both", expand=True)
        self.list_host = host
        self._draw_list()
        self._footer(parent)

    def _set_mode(self, mode):
        self.mode = mode
        self.target = None
        self.app.save_preferences(crafting_mode=mode)
        self._draw()

    def _scroll_area(self, parent):
        theme = self.theme
        canvas = tk.Canvas(parent, bg=theme.panel, highlightthickness=0, height=self.px(330), width=self.px(450))
        bar = ThemeScrollbar(parent, theme, canvas.yview, width=self.px(8))
        inner = tk.Frame(canvas, bg=theme.panel)
        window = canvas.create_window(0, 0, anchor="nw", window=inner)
        canvas.configure(yscrollcommand=bar.set)
        self.scroll_canvas = canvas
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        canvas.pack(side="left", fill="both", expand=True, padx=(self.px(6), 0))
        bar.pack(side="right", fill="y")

        def wheel(event):
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))
        return inner

    def _draw_list(self):
        if self.list_host is None or not self.list_host.winfo_exists():
            return
        for child in self.list_host.winfo_children():
            child.destroy()
        data = self.data
        theme = self.theme
        if data is None:
            if self.item is not None and self.item.corrupted:
                self.label(self.list_host, "Corrupted: Dieses Item kann nicht mehr verändert werden, darum passt keine "
                           "Währung. Es lohnt sich nur so, wie es ist.", BAD, 9, wraplength=self.px(420),
                           justify="left").pack(anchor="w", padx=self.px(10), pady=self.px(10))
                return
            self.label(self.list_host, "Keine Währung passt auf dieses Item.", self.muted(), 9).pack(pady=self.px(10))
            return
        result = data.result
        if not result.applicable:
            self.label(self.list_host, f"Nicht anwendbar: {result.reason}", BAD, 9, wraplength=self.px(420),
                       justify="left").pack(anchor="w", padx=self.px(10), pady=self.px(8))
            return
        inner = self._scroll_area(self.list_host)
        if result.info:
            self._info_rows(inner)
            return
        if result.values:
            self._value_rows(inner)
            return
        if result.fractures:
            self._fracture_rows(inner)
            return
        if not result.outcomes:
            text = f"{result.currency_name} fügt keinen Mod hinzu, er entfernt nur."
            if self.goal.targets:
                text += (f" Risiko, einen Build-Mod zu verlieren: {percent(data.loss_risk)}."
                         if data.loss_risk else " Kein Build-Mod in Gefahr.")
            self.label(inner, text, self.muted(), 9, wraplength=self.px(420), justify="left").pack(
                anchor="w", padx=self.px(4), pady=self.px(6))
            return
        if self.mode == "build":
            self._build_rows(inner)
        else:
            self._all_rows(inner)

    def _value_rows(self, inner):
        """Divine Orb: every value is rerolled inside its range; the modifiers themselves stay."""
        result, goal, theme = self.data.result, self.goal, self.theme
        explicit = self.item.explicit_mods()
        if self.detailed:
            self.label(inner, f"{result.currency_name} würfelt die Werte aller Mods neu. Der Wert bleibt im selben "
                              f"Tier: neu gewürfelt wird nur die Zahl innerhalb der Tier-Spanne.", self.muted(), 9,
                       wraplength=self.px(420),
                       justify="left").pack(anchor="w", padx=self.px(4), pady=(self.px(6), self.px(2)))
        head = tk.Frame(inner, bg=theme.panel)
        head.pack(fill="x", padx=self.px(4), pady=(self.px(4), 0))
        self.label(head, "Wert in der Tier-Spanne", self.muted(), 7).pack(side="left", padx=(self.px(24), 0))
        for text in ("schlechter", "besser"):
            self.label(head, text, self.muted(), 7, width=8, anchor="e").pack(side="right")
        rows = sorted(result.values, key=lambda row: not goal.wanted_mod(explicit[row.index]))
        for row in rows:
            wanted = goal.wanted_mod(explicit[row.index])
            line = tk.Frame(inner, bg=theme.panel)
            line.pack(fill="x", padx=self.px(4), pady=(self.px(3), 0))
            self.label(line, "★" if wanted else " ", theme.accent, 8, width=2).pack(side="left")
            self.label(line, "P" if row.side == "prefix" else "S", self.muted(), 7, width=2).pack(side="left")
            self.label(line, row.line, theme.text if wanted else mix_color(theme.text, theme.panel, 0.15), 9,
                       "bold" if wanted else "normal", anchor="w").pack(side="left")
            self.label(line, percent(row.worse), BAD if row.worse else self.muted(), 9, width=8,
                       anchor="e").pack(side="right")
            self.label(line, percent(row.better), GOOD if row.better else self.muted(), 9, width=8,
                       anchor="e").pack(side="right")
            track = tk.Canvas(inner, height=self.px(6), bg=theme.panel, highlightthickness=0)
            track.pack(fill="x", padx=(self.px(40), self.px(150)))
            track.bind("<Configure>", lambda event, row=row: self._draw_track(event.widget, row))
            if row.best and row.position < 1:
                self.label(inner, f"Höchstwert des Tiers: {percent(row.best)}", self.muted(), 7, anchor="w").pack(
                    fill="x", padx=(self.px(40), 0))

    def _draw_track(self, canvas, row):
        canvas.delete("all")
        width, height = canvas.winfo_width(), self.px(6)
        canvas.create_rectangle(0, 1, width, height - 1, fill=self.theme.field_color, width=0)
        x = int(width * row.position)
        canvas.create_rectangle(0, 1, x, height - 1, fill=mix_color(self.theme.accent, self.theme.panel, 0.4), width=0)
        canvas.create_rectangle(max(0, x - 2), 0, min(width, x + 2), height, fill=self.theme.accent, width=0)

    def _info_rows(self, inner):
        """Vaal Orb: what can happen to this item, without chances, and that it is final."""
        result = self.data.result
        self.label(inner, "⚠ Danach ist das Item verderbt: Keine Währung kann es mehr verändern.", "#ffffff", 9,
                   bg=mix_color(BAD, "#000000", 0.45), padx=self.px(6), pady=self.px(3), anchor="w",
                   wraplength=self.px(420), justify="left").pack(fill="x", padx=self.px(4), pady=(self.px(6), 0))
        self._section(inner, f"Mögliche Ergebnisse für dieses Item ({len(result.info)})")
        for text in result.info:
            line = tk.Frame(inner, bg=self.theme.panel)
            line.pack(fill="x", padx=self.px(4), pady=1)
            self.label(line, "•", self.theme.accent, 9, width=2).pack(side="left", anchor="n")
            self.label(line, text, self.theme.text, 9, anchor="w", justify="left",
                       wraplength=self.px(400)).pack(side="left", fill="x")
        if self.detailed:
            self.label(inner, "Ein Ergebnis wird zufällig gewählt; Wahrscheinlichkeiten veröffentlicht GGG nicht.",
                       self.muted(), 8, wraplength=self.px(420), justify="left", anchor="w").pack(
                fill="x", padx=self.px(4), pady=(self.px(6), 0))

    def _fracture_rows(self, inner):
        """Fracturing Orb: which of the item's modifiers gets locked, and how likely a build modifier is it."""
        result, goal = self.data.result, self.goal
        if self.detailed:
            text = f"{result.currency_name} macht einen zufälligen Mod brüchig: Er bleibt danach bei Chaos und Annulment."
            self.label(inner, text, self.muted(), 9, wraplength=self.px(420), justify="left").pack(
                anchor="w", padx=self.px(4), pady=(self.px(6), self.px(2)))
        self._section(inner, "Welcher Mod brüchig wird")
        explicit = self.item.explicit_mods()
        for row in sorted(result.fractures, key=lambda row: not goal.wanted_mod(explicit[row.index])):
            mod = explicit[row.index]
            wanted = goal.wanted_mod(mod)
            name = mod.label() + ("  ★ Build" if wanted else "")
            self._tier_line(inner, "P" if mod.side == "prefix" else "S", name, f"T{mod.tier_rank}" if mod.tier_rank
                            else "", row.chance)

    def _section(self, parent, text):
        line = tk.Frame(parent, bg=self.theme.panel)
        line.pack(fill="x", pady=(self.px(6), self.px(2)))
        self.label(line, text, self.theme.accent, 8, "bold", heading=True).pack(side="left", padx=self.px(4))
        tk.Frame(line, bg=self.theme.edge, height=1).pack(side="left", fill="x", expand=True, padx=self.px(4))

    def _build_rows(self, inner):
        result, goal, data = self.data.result, self.goal, self.data
        if not goal.targets:
            self.label(inner, goal.reason or "Keine Build-Ziele für dieses Item.", self.muted(), 9,
                       wraplength=self.px(420), justify="left").pack(anchor="w", padx=self.px(4), pady=self.px(6))
            return
        self._section(inner, f"Ziele aus {goal.source}")
        rows, zeros = [], []
        for target in goal.targets:
            group, _, rank = target.partition(":")
            family = next((row for row in result.outcomes if row.group == group), None)
            if family is None:
                zeros.append((group, "Auf dieser Basis nicht möglich"))
                continue
            best = int(rank) if rank else None
            wanted = [t for t in family.tiers if best is None or t.rank <= best]
            chance = sum(t.chance or 0 for t in wanted) if family.chance is not None else None
            if chance or chance is None and family.chance is None and not family.reason:
                rows.append((chance or 0, ("family", family, best, chance)))
            else:
                # The family may roll, but not at the tier the build wants: say why for its best wanted tier.
                why = family.reason or next((f"T{t.rank} {t.reason[0].lower()}{t.reason[1:]}"
                                             for t in sorted(wanted, key=lambda t: t.rank) if t.reason), "")
                zeros.append((family.name + (f" ({_tier_span(best)})" if best else ""), why))
        if data.unwanted is not None:
            rows.append((data.unwanted, ("other", None, None, data.unwanted)))
        for _, (kind, family, best, chance) in sorted(rows, key=lambda pair: -pair[0]):
            if kind == "family":
                self._family_row(inner, family, best, chance)
            else:
                self._other_row(inner)
        names = {row.group: row.name for row in result.outcomes}
        for name, why in zeros:
            self.label(inner, f"0 %  {names.get(name, name)} · {why}", self.muted(), 8, anchor="w",
                       wraplength=self.px(430), justify="left").pack(fill="x", padx=self.px(4))

    def _other_row(self, inner):
        data, result, goal = self.data, self.data.result, self.goal
        title = "Mind. ein anderer Mod" if data.multi else "Anderer Mod"
        self._family_line(inner, key="__other__", name=title, side_tag="", sub="nicht im Build", chance=data.unwanted,
                          color=BAD, open=self.show_other, on_toggle=self._toggle_other, on_click=self._toggle_other)
        if not self.show_other:
            return
        box = tk.Frame(inner, bg=self.theme.panel)
        box.pack(fill="x", padx=(self.px(34), self.px(4)))
        for family in result.outcomes:
            if family.chance and not goal.wants(family.group):
                self._tier_line(box, "P" if family.side == "prefix" else "S", family.name, "", family.chance)
            elif family.chance and goal.best(family.group):
                low = sum(t.chance or 0 for t in family.tiers if t.rank > goal.best(family.group))
                if low:
                    self._tier_line(box, "P" if family.side == "prefix" else "S",
                                    f"{family.name} unter T{goal.best(family.group)}", "", low)

    def _toggle_other(self):
        self.show_other = not self.show_other
        self._draw(keep_scroll=True)

    def _all_rows(self, inner):
        result = self.data.result
        words = self.query.get().lower().split()
        families = [row for row in result.outcomes
                    if all(word in (row.name + " " + row.group + " " +
                                    " ".join(" ".join(t.stats) for t in row.tiers)).lower() for word in words)]
        for family in (row for row in families if row.chance):
            self._family_row(inner, family, None, family.chance)
        groups = {}
        for family in (row for row in families if not row.chance):
            groups.setdefault(family.reason or "nicht möglich", []).append(family)
        for reason, rows in groups.items():
            open_ = reason in self.open_zero
            head = self.label(inner, f"{'▾' if open_ else '▸'}  0 %  {reason}  ({len(rows)})", self.muted(), 8,
                              anchor="w", cursor="hand2")
            head.pack(fill="x", padx=self.px(4), pady=(self.px(3), 0))
            head.bind("<Button-1>", lambda _e, reason=reason: self._toggle_zero(reason))
            if open_:
                for family in rows:
                    self._family_row(inner, family, None, 0.0)

    def _toggle_zero(self, reason):
        self.open_zero ^= {reason}
        self._draw(keep_scroll=True)

    def _family_row(self, inner, family, best, chance):
        is_target = (self.mode == "all" and self.target == family.group) or (self.mode == "build")
        sub = _tier_span(best) if best else ""
        self._family_line(inner, key=family.group, name=family.name, side_tag="P" if family.side == "prefix" else "S",
                          sub=sub, chance=chance, color=None, open=family.group in self.open, star=is_target,
                          on_toggle=lambda: self._toggle_open(family.group),
                          on_click=(lambda: self._toggle_target(family.group)) if self.mode == "all" and family.chance
                          else (lambda: self._toggle_open(family.group)))
        if family.group in self.open:
            box = tk.Frame(inner, bg=self.theme.panel)
            box.pack(fill="x", padx=(self.px(34), self.px(4)))
            for tier in family.tiers:
                dim = best is not None and tier.rank > best
                self._tier_line(box, f"T{tier.rank}", tier_values(tier.stats), f"ab {tier.level}", tier.chance,
                                reason=tier.reason, note=tier.note, dim=dim, full=" / ".join(tier.stats))

    def _family_line(self, inner, *, key, name, side_tag, sub, chance, color, open, on_toggle, on_click, star=False):
        theme = self.theme
        line = tk.Frame(inner, bg=theme.panel, cursor="hand2")
        line.pack(fill="x", pady=1)
        chevron = self.label(line, "▼" if open else "▶", theme.accent if open else self.muted(), 7, width=2)
        chevron.pack(side="left")
        chevron.bind("<Button-1>", lambda _e: on_toggle())
        self.label(line, "★" if star else " ", theme.accent if star else self.muted(), 8, width=2).pack(side="left")
        self.label(line, side_tag, self.muted(), 7, width=2).pack(side="left")
        title = self.label(line, name, color or theme.text, 9, "bold" if color is None else "normal", anchor="w")
        title.pack(side="left")
        if sub:
            self.label(line, sub, self.muted(), 7).pack(side="left", padx=self.px(4))
        value = self.label(line, percent(chance), color or theme.text, 9, width=7, anchor="e")
        value.pack(side="right", padx=(0, self.px(4)))
        bar = tk.Canvas(line, width=self.px(60), height=self.px(5), bg=theme.field_color, highlightthickness=0)
        bar.pack(side="right", padx=self.px(4))
        if chance:
            bar.create_rectangle(0, 0, int(self.px(60) * min(1.0, chance / .15)), self.px(5), width=0,
                                 fill=color or theme.accent)
        for widget in (line, title):
            widget.bind("<Button-1>", lambda _e: on_click())

    def _tier_line(self, box, rank, text, level, chance, reason="", note="", dim=False, full=""):
        theme = self.theme
        row = tk.Frame(box, bg=theme.panel)
        row.pack(fill="x")
        zero = not chance
        fg = self.muted() if zero or dim else theme.text
        self.label(row, rank, theme.accent, 8, width=4, anchor="w").pack(side="left")
        values = self.label(row, text, fg, 8, anchor="w")
        values.pack(side="left")
        if full:
            self.tooltip(values, full)
        self.label(row, percent(chance) if not zero else "0 %", BAD if zero else fg, 8, width=7,
                   anchor="e").pack(side="right")
        if level:
            self.label(row, level, self.muted(), 8, width=6, anchor="e").pack(side="right")
        for text_line, color in ((reason if zero else "", BAD), (note, INFO)):
            if text_line:
                self.label(box, text_line, color, 7, anchor="w", wraplength=self.px(380), justify="left").pack(
                    fill="x", padx=(self.px(30), 0))

    def _toggle_open(self, group):
        self.open ^= {group}
        self._draw(keep_scroll=True)

    def _toggle_target(self, group):
        self.target = None if self.target == group else group
        self._draw(keep_scroll=True)

    def _footer(self, parent):
        theme, data = self.theme, self.data
        if data is None or not data.result.applicable:
            return
        result = data.result
        foot = tk.Frame(parent, bg=theme.control)
        foot.pack(fill="x", side="bottom")
        tk.Frame(foot, bg=theme.edge, height=1).pack(fill="x")
        goal_line = tk.Frame(foot, bg=theme.control)
        goal_line.pack(fill="x", padx=self.px(10), pady=(self.px(4), 0))
        chance, caption = None, ""
        if self.goal.targets and result.fractures:
            chance, caption = result.target_chance, "Ein Build-Mod wird brüchig"
        elif result.values:
            if result.target_chance is not None:
                chance, caption = result.target_chance, "Alle Build-Mods mindestens so gut wie jetzt"
            else:
                caption = "Kein Build-Mod auf dem Item"
        elif self.mode == "build" and self.goal.targets and result.outcomes:
            chance, caption = result.target_chance, "Mindestens ein Build-Mod"
        elif self.mode == "all" and self.target:
            family = next((row for row in result.outcomes if row.group == self.target), None)
            chance, caption = data.group_target, f"Ziel: {family.name if family else self.target}"
        elif self.mode == "all" and result.outcomes and self.detailed:
            caption = "Zeile anklicken, um ein Ziel zu setzen"
        if caption:
            self.label(goal_line, caption, theme.text if chance is not None else self.muted(), 9).pack(side="left")
        if chance is not None:
            # Attempts only make sense when the chance is "get it"; a Divine's "keep it" is one try.
            attempts = f" · Ø {1 / chance:.1f} Versuche".replace(".", ",") if chance and not result.values else ""
            self.label(goal_line, percent(chance) + attempts, theme.accent, 11, "bold", heading=True).pack(side="right")
        meta = tk.Frame(foot, bg=theme.control)
        meta.pack(fill="x", padx=self.px(10), pady=(self.px(2), self.px(5)))
        for key, status in result.rule_status.items():
            text, color = STATUS.get(status, (status, None))
            self.label(meta, text, color or self.muted(), 7, padx=3, highlightthickness=1,
                       highlightbackground=color or theme.edge).pack(side="left", padx=(0, self.px(4)))
        source = (self.weights.source if self.weights else {}) or {}
        weights = {"ok": "vollständig", "partial": "teilweise", "missing": "keine Gewichte"}.get(result.weights_status)
        if weights:
            self.label(meta, f"Gewichte: {source.get('name', '–')} {source.get('fetched', '')} · {weights}",
                       self.muted(), 7).pack(side="left")
        for note in result.notes:
            if note.startswith("Annahme"):
                continue
            self.label(foot, note, WARN if note.startswith("Näherung") else self.muted(), 7, wraplength=self.px(440),
                       justify="left", anchor="w").pack(fill="x", padx=self.px(10), pady=(0, self.px(3)))
