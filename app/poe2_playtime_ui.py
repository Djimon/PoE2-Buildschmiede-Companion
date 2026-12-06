"""Play time on screen: two small timers (active / passive for the act being played) and the analysis window."""

from __future__ import annotations

from datetime import datetime
import time
import tkinter as tk

import poe2_class_symbols as classes
from poe2_overlay_theme_art import mix_color
from poe2_playtime import (RUN_KINDS, SEGMENT_LABELS, SEGMENTS, _last_segment, id_mechanic, is_passive,
                           mechanic_group, run_kind)
from ui_kit import Action, Check, Column, Select, Style, Switch, Tab, TabBar, TabLook, Table, ToolWindow

ACTIVE = "#e7b75f"
PASSIVE = "#8fb7d9"
DEATH = "#ff907f"
FAST = "#5fdc6a"           # the shortest times in a table turn this green; long ones stay plain
MILESTONE_ICONS = {"created": "★", "ascend": "⬆", "first_map": "◆", "bonus": "✚", "pinnacle": "♛"}
CAMPAIGN = tuple(key for key in SEGMENTS if key != "endgame")



def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def stamp(seconds):
    """Play time on a milestone: 00:45:23, hours not capped (124:05:10)."""
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def short(seconds):
    minutes = int(seconds // 60)
    return f"{minutes // 60}:{minutes % 60:02d} h" if minutes >= 60 else f"{minutes} min"


def _green(values, index):
    """0..1: how much greener than the plain text this time is (shortest of the table = 1, longest = 0)."""
    counted = [value for value in values if value >= 60]
    value = values[index]
    if value < 60 or len(counted) < 2 or max(counted) == min(counted):
        return 0.0
    return (max(counted) - value) / (max(counted) - min(counted))


class _Window:
    """The timer bar's look: the overlay theme through the UI kit's Style."""

    def __init__(self, app):
        self.app = app
        self.style = Style(app)
        self.px = self.style.px

    @property
    def theme(self):
        return self.app.theme

    def font(self, points, weight="normal", heading=False):
        return self.style.font(points, weight, heading)

    def muted(self):
        return self.style.muted

    def label(self, parent, text, fg=None, size=9, weight="normal", heading=False, bg=None, **options):
        return tk.Label(parent, text=text, fg=fg or self.theme.text, bg=bg or parent.cget("bg"),
                        font=self.font(size, weight, heading), **options)


class PlaytimeTimers(_Window):
    """A small bar: act, active time, passive time. Click opens the analysis, right click offers to hide it."""

    def __init__(self, app, live):
        super().__init__(app)
        self.live = live
        self.win = tk.Toplevel(app.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.frame = tk.Frame(self.win, bg=self.theme.panel, highlightthickness=1, highlightbackground=self.theme.edge)
        self.frame.pack()
        self.who = self.label(self.frame, "", self.muted(), 9, padx=self.px(6))   # whose time counts: ✓ or ?
        self.act = self.label(self.frame, "", self.muted(), 9, "bold", padx=self.px(6))
        self.active = self.label(self.frame, "", ACTIVE, 10, "bold", padx=self.px(4))
        self.passive = self.label(self.frame, "", PASSIVE, 10, "bold", padx=self.px(6))
        for widget in (self.who, self.act, self.active, self.passive):
            widget.pack(side="left")
        self._drag = None
        for widget in (self.frame, self.who, self.act, self.active, self.passive):
            widget.bind("<ButtonPress-1>", self._press)
            widget.bind("<B1-Motion>", self._move)
            widget.bind("<ButtonRelease-1>", self._release)
            widget.bind("<Button-3>", self._menu)
        self.window = None
        self.prompt = None          # the "who plays?" window, if open
        self.asked = False          # the start screen was shown
        self.job = None
        self.tick()

    def visible_wanted(self):
        return self.app.prefs.get("playtime_timers", True) is not False and getattr(self.app, "visible", True)

    def set_visible(self, shown):
        self.app.save_preferences(playtime_timers=bool(shown))
        self.tick()

    def ask(self, mode):
        """Who plays? mode "start": the start screen; "login": the small question after a login."""
        from poe2_character_prompt import CharacterPrompt
        if self.prompt is not None and self.prompt.alive():
            if mode == "start" and self.prompt.mode != "start":
                self.prompt.close()
            else:
                return
        self.prompt = CharacterPrompt(self.app, self.live, mode=mode, anchor=self.win,
                                      on_close=lambda prompt: setattr(self, "prompt", None))
        self.prompt.show()

    def _who_plays(self):
        """The start screen once the log is read (unless this session is confirmed already), the question after
        every new login."""
        if not getattr(self.live, "ready", False) or not hasattr(self.live, "take_login"):
            return
        if not self.asked:
            self.asked = True
            if self.live.confirmed() is None:
                self.ask("start")
        if self.live.take_login() is not None:
            self.ask("login")

    def tick(self):
        if self.job:
            self.win.after_cancel(self.job)
        try:
            self._who_plays()
        except Exception:           # the safety net must never stop the timers
            import logging
            logging.exception("Charakter-Abfrage fehlgeschlagen.")
        now = self.live.current() if self.visible_wanted() else None
        if now is None:
            self.win.withdraw()
        else:
            name, seg, active, passive = now
            confirmed = getattr(self.live, "confirmed", lambda: None)() == name
            symbol = classes.symbol(self.win, getattr(self.live, "ascendancy", lambda _n: "")(name), self.px(16))
            self.who.configure(text=f" {name} {'✓' if confirmed else '?'}", image=symbol or "", compound="left")
            if seg is None:     # after the game started, in a hideout: counting starts with the first real area
                self.act.configure(text="⏸ startet im ersten Gebiet")
                self.active.configure(text="")
                self.passive.configure(text="")
            else:
                self.act.configure(text=SEGMENT_LABELS[seg][self.app.language == "en"])
                self.active.configure(text="⚔ " + clock(active))
                self.passive.configure(text="⌂ " + clock(passive))
            if not self.win.winfo_viewable():
                x, y = self.app.prefs.get("playtime_timer_pos") or (self.win.winfo_screenwidth() // 2 - self.px(120),
                                                                   self.px(6))
                self.win.geometry(f"+{int(x)}+{int(y)}")
                self.win.deiconify()
            self.win.lift()
        self.job = self.win.after(1000, self.tick)

    def _press(self, event):
        self._drag = (event.x_root, event.y_root, self.win.winfo_x(), self.win.winfo_y(), False)

    def _move(self, event):
        if self._drag:
            x0, y0, wx, wy, _ = self._drag
            if abs(event.x_root - x0) + abs(event.y_root - y0) > 3:
                self._drag = (x0, y0, wx, wy, True)
                self.win.geometry(f"+{wx + event.x_root - x0}+{wy + event.y_root - y0}")

    def _release(self, _event):
        moved = self._drag and self._drag[4]
        self._drag = None
        if moved:
            self.app.save_preferences(playtime_timer_pos=[self.win.winfo_x(), self.win.winfo_y()])
        else:
            self.open_analysis()

    def _menu(self, event):
        menu = tk.Menu(self.win, tearoff=False)      # built anew: switches show their current state
        menu.add_command(label="Spielzeit-Analyse öffnen", command=self.open_analysis)
        menu.add_command(label="Charakter wählen …", command=lambda: self.ask("start"))
        menu.add_command(label="Timer ausblenden", command=lambda: self.set_visible(False))
        if getattr(self.app, "original", None) is not None:      # the tools as their own program: their switches
            from poe2_character_prompt import add_tool_entries
            menu.add_separator()
            add_tool_entries(menu, self.app)
        menu.tk_popup(event.x_root, event.y_root)

    def open_analysis(self):
        if self.window is None or not self.window.alive():
            self.window = PlaytimeWindow(self.app, self.live, self)
        self.window.show()


# Kampagne / Endgame: big tabs over the page (a TabLook of the kit, until the redesign moves them to the title bar)
PART_TABS = TabLook(size=12, fill_on="control", fill_off="panel", gap=(0, 3), label_pad=(14, 5))


class PlaytimeWindow(ToolWindow):
    """Campaign and endgame apart. Campaign: each act on its own tab with its areas. Endgame: filters by run type
    and league mechanic, overviews by area level, mechanic and type, the last map runs, kills and encounters."""

    def __init__(self, app, live, timers=None):
        super().__init__(app)
        self.live = live
        self.timers = timers
        self.character = None
        self.part = None            # "campaign" or "endgame"
        self.segment = None         # act tab in the campaign
        self.filter = ("all", None)  # endgame: ("kind", "map"), ("mechanic", "Abyss") ...

    def show(self):
        now = self.live.current()
        if now is not None:
            self.character = now[0]
            # In a hideout right after the game started: open where the character was last.
            seg = now[1] or _last_segment(self.live.characters().get(now[0]))
            if seg is not None:
                self.segment = seg
                self.part = "endgame" if seg == "endgame" else "campaign"
        self.redraw()
        self.place_top_center(60)

    # -- frame --------------------------------------------------------------------------------------------
    def build(self):
        theme = self.theme
        characters = self.live.characters()
        if self.character not in characters and characters:
            self.character = max(characters.values(), key=lambda c: c.last_seen).name
        char = characters.get(self.character)
        outer = self.frame()
        self._titlebar(outer, characters)
        if char is None:
            text = "Spielzeit wird noch gelesen …" if not self.live.ready else "Im Spiel-Log ist noch kein Charakter."
            self.label(outer, text, self.muted(), 10, padx=self.px(14), pady=self.px(14)).pack()
            return
        has_endgame = "endgame" in char.segments
        if self.part not in ("campaign", "endgame") or (self.part == "endgame" and not has_endgame):
            self.part = "endgame" if has_endgame and self.segment == "endgame" else "campaign"
        head = tk.Frame(outer, bg=theme.panel)
        head.pack(fill="x", padx=self.px(12), pady=(self.px(8), self.px(4)))
        symbol = classes.symbol(self.win, char.ascendancy, self.px(24))
        self.label(head, f" {char.name} · {char.ascendancy} · Level {char.level}", theme.accent, 12, "bold",
                   heading=True, **({"image": symbol, "compound": "left"} if symbol else {})).pack(side="left")
        active = sum(s.active for s in char.segments.values())
        passive = sum(s.passive for s in char.segments.values())
        self.label(head, f"Gesamt  ⚔ {short(active)}   ⌂ {short(passive)}   ☠ {char.deaths}", self.muted(), 10
                   ).pack(side="right")
        parts = [Tab("campaign", "Kampagne")] + ([Tab("endgame", "Endgame")] if has_endgame else [])
        TabBar(outer, self.style, parts, self.part, lambda key: self._set(part=key), look=PART_TABS).pack(
            fill="x", padx=self.px(10), pady=(self.px(2), 0))
        tk.Frame(outer, bg=theme.edge, height=2).pack(fill="x", padx=self.px(10))
        area = self.scroll_area(outer, "page", stretch=False)
        area.pack(fill="both", expand=True)
        if self.part == "endgame":
            self._endgame(area.inner, char)
        else:
            self._campaign(area.inner, char)
        # Title, head, tabs and footer take about 190 px; keep a margin to the screen edges. Tk only knows the main
        # monitor's height, so plan for at most 1080 px: the window then also fits a second Full HD screen.
        screen = min(self.win.winfo_screenheight(), 1080)
        area.fit(max_height=max(self.px(300), screen - self.px(190) - self.px(120)))
        bottom = tk.Frame(outer, bg=theme.panel)
        bottom.pack(fill="x", padx=self.px(12), pady=(self.px(4), self.px(8)))
        Check(bottom, self.style, "Timer im Spiel anzeigen", self.app.prefs.get("playtime_timers", True) is not False,
              self._show_timers).pack(side="left")
        self.label(bottom, "⚔ aktiv  ·  ⌂ passiv (Städte, Verstecke)  ·  AFK zählt nicht",
                   self.muted(), 8).pack(side="right")

    def _show_timers(self, shown):
        if self.timers:
            self.timers.set_visible(shown)
        self.redraw()

    def _titlebar(self, parent, characters):
        bar = self.titlebar(parent, title="⏱ Spielzeit-Analyse", line=False,
                            actions=[Action("✕", self.close), Action("⟳", self.redraw, tip="Neu einlesen", padx=4)])
        if len(characters) > 1:
            names = sorted(characters, key=lambda n: -characters[n].last_seen)
            Select(bar, self.style, [(name, name, classes.symbol(self.win, characters[name].ascendancy, self.px(16)))
                                     for name in names], self.character or names[0],
                   lambda name: self._set(character=name)).pack(side="left", padx=self.px(6))

    def _set(self, *, character=None, part=None, segment=None, filter=None):
        if character is not None:
            self.character, self.segment, self.filter = character, None, ("all", None)
        if part is not None:
            self.part = part
        if segment is not None:
            self.segment = segment
        if filter is not None:
            self.filter = filter
        self.redraw()

    def _tabs(self, parent, items, chosen, on_pick, size=10, prefix=""):
        row = TabBar(parent, self.style, [Tab(key, title) for key, title in items], chosen, on_pick, look="chips",
                     size=size, prefix=prefix)
        row.pack(fill="x", padx=self.px(10), pady=(self.px(6) if not prefix else self.px(2), 0))
        return row

    def _table(self, parent, heads, rows, *, heat=None, colors=None):
        """The kit's table; `heat` = (column, [seconds per row]): only that time value is coloured, green for the
        shortest in the table, fading to the plain text colour for the longest. Under a minute stays plain: an area
        left at once is no achievement."""
        theme = self.theme
        columns = [Column(head, color=(colors or {}).get(index)) for index, head in enumerate(heads)]

        def cell_color(row, column, _values):
            if heat and column == heat[0]:
                return mix_color(theme.text, FAST, _green(heat[1], row))
            return None

        table = Table(parent, self.style, columns, rows, cell_color=cell_color)
        table.pack(anchor="w")
        return table

    # -- campaign -----------------------------------------------------------------------------------------
    def _campaign(self, parent, char):
        segments = [key for key in CAMPAIGN if key in char.segments]
        if self.segment not in segments:
            self.segment = segments[-1] if segments else None
        self._tabs(parent, [(key, SEGMENT_LABELS[key][self.app.language == "en"]) for key in segments], self.segment,
                   lambda key: self._set(segment=key))
        body = tk.Frame(parent, bg=self.theme.panel)
        body.pack(fill="both", expand=True, padx=self.px(12), pady=self.px(8))
        left = tk.Frame(body, bg=self.theme.panel)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=self.theme.panel)
        right.pack(side="left", fill="y", padx=(self.px(14), 0))
        if self.segment:
            self._areas(left, char, self.segment)
        campaign = [m for m in char.milestones if m[1] in ("created", "ascend", "bonus")
                    or m[1].startswith(("done:", "level")) and not m[1].startswith("done:endgame")]
        self._milestones(right, char, campaign, "Meilensteine Kampagne")

    def _areas(self, parent, char, key, keep=None, extra=""):
        """The area table, the same in the campaign and the endgame. "Summe": every area once, summed over all its
        visits; "Verlauf": every stay on its own line, newest first. Towns, hideouts and hubs in blue with their
        passive time. `keep(area_id)` filters the rows (endgame filters)."""
        theme = self.theme
        stats = char.segments[key]
        reached = next((ts for ts, kind, _ in char.milestones if kind == f"start:{key}"), None)
        done = next((ts for ts, kind, _ in char.milestones if kind == f"done:{key}"), None)
        line = tk.Frame(parent, bg=theme.panel)
        line.pack(fill="x", pady=(0, self.px(6)))
        self.label(line, f"⚔ {short(stats.active)}", ACTIVE, 11, "bold").pack(side="left")
        self.label(line, f"   ⌂ {short(stats.passive)}", PASSIVE, 11, "bold").pack(side="left")
        if reached:
            span = f"{datetime.fromtimestamp(reached):%d.%m. %H:%M}"
            span += f" bis {datetime.fromtimestamp(done):%d.%m. %H:%M}" if done else " bis heute"
            self.label(line, f"   {span}", self.muted(), 9).pack(side="left")
        if extra:
            self.label(line, f"   {extra}", self.muted(), 9).pack(side="left")
        order = self.app.prefs.get("playtime_view") == "order"
        Switch(line, self.style, [("sum", "Σ Summe"), ("order", "↓ Verlauf")], "order" if order else "sum",
               self._view).pack(side="right")
        # Towns, hideouts and hubs can be hidden on both pages; the passive total above stays.
        show_towns = self.app.prefs.get("playtime_show_towns", True) is not False
        Check(line, self.style, "⌂ Städte/Verstecke", show_towns, self._show_towns, color=PASSIVE).pack(
            side="right", padx=(0, self.px(8)))

        def wanted(area_id):
            return (keep is None or keep(area_id)) and (show_towns or not is_passive(area_id))

        if order:
            self._stays(parent, [stay for stay in reversed(stats.stays) if wanted(stay[2])], show_towns)
            return
        rows = sorted(((name, area) for name, area in stats.areas.items() if wanted(area.area_id)),
                      key=lambda kv: -(kv[1].active + kv[1].passive))
        if not rows:
            self.label(parent, "Keine Gebiete mit diesem Filter.", self.muted(), 9).pack(anchor="w")
            return
        towns = {name for name, area in rows if is_passive(area.area_id)}
        if show_towns:
            values = [(name, area.level or "", area.visits, short(area.active) if area.active else "–",
                       short(area.passive) if area.passive else "–", area.deaths or "") for name, area in rows]
            self._table(parent, ("Gebiet", "Stufe", "Besuche", "⚔ aktiv", "⌂ passiv", "☠"), values,
                        heat=(3, [0 if name in towns else area.active for name, area in rows]),
                        colors={0: lambda v: PASSIVE if v[0] in towns else theme.text, 5: DEATH})
        else:   # no towns, so no passive column either
            values = [(name, area.level or "", area.visits, short(area.active) if area.active else "–",
                       area.deaths or "") for name, area in rows]
            self._table(parent, ("Gebiet", "Stufe", "Besuche", "⚔ aktiv", "☠"), values,
                        heat=(3, [area.active for _, area in rows]), colors={4: DEATH})

    def _stays(self, parent, stays, show_towns):
        """Verlauf: each stay with the time it began, newest first; every stay kept (the endgame keeps its last 200)."""
        if not stays:
            self.label(parent, "Keine Aufenthalte mit diesem Filter.", self.muted(), 9).pack(anchor="w")
            return
        shown = stays
        towns = {index for index, stay in enumerate(shown) if is_passive(stay[2])}
        names = [f"{datetime.fromtimestamp(stay[0]):%d.%m. %H:%M}  {stay[1]}" for stay in shown]
        if show_towns:
            values = [(names[i], stay[3] or "", short(stay[4]) if stay[4] else "–", short(stay[5]) if stay[5] else "–",
                       stay[6] or "") for i, stay in enumerate(shown)]
            self._table(parent, ("Aufenthalt", "Stufe", "⚔ aktiv", "⌂ passiv", "☠"), values,
                        heat=(2, [0 if i in towns else stay[4] for i, stay in enumerate(shown)]),
                        colors={0: lambda v: PASSIVE if names.index(v[0]) in towns else self.theme.text, 4: DEATH})
        else:
            values = [(names[i], stay[3] or "", short(stay[4]) if stay[4] else "–", stay[6] or "")
                      for i, stay in enumerate(shown)]
            self._table(parent, ("Aufenthalt", "Stufe", "⚔ aktiv", "☠"), values,
                        heat=(2, [stay[4] for stay in shown]), colors={3: DEATH})

    def _view(self, mode):
        self.app.save_preferences(playtime_view=mode)
        self.redraw()

    def _show_towns(self, shown):
        self.app.save_preferences(playtime_show_towns=bool(shown))
        self.redraw()

    # -- endgame ------------------------------------------------------------------------------------------
    def _endgame(self, parent, char):
        theme, totals = self.theme, char.endgame
        runs = sum(entry[0] for entry in totals["kind"].values())
        kinds = [(("all", None), "Alle")]
        kinds += [(("kind", key), RUN_KINDS[key][0]) for key in RUN_KINDS if key in totals["kind"]]
        self._tabs(parent, kinds, self.filter, lambda key: self._set(filter=key), size=9, prefix="Art")
        mechanics = sorted(totals["mechanic"].items(), key=lambda kv: -kv[1][0])
        for group, title in (("league", "Liga"), ("trial", "Prüfung"), ("map", "Map"), ("quest", "Quest")):
            chips = [(("mechanic", name), name) for name, _ in mechanics if mechanic_group(name) == group]
            if chips:
                self._tabs(parent, chips, self.filter, lambda key: self._set(filter=key), size=9, prefix=title)
        body = tk.Frame(parent, bg=theme.panel)
        body.pack(fill="both", expand=True, padx=self.px(12), pady=self.px(8))
        left = tk.Frame(body, bg=theme.panel)
        left.pack(side="left", fill="both", expand=True)
        middle = tk.Frame(body, bg=theme.panel)
        middle.pack(side="left", fill="y", padx=(self.px(14), 0))
        right = tk.Frame(body, bg=theme.panel)
        right.pack(side="left", fill="y", padx=(self.px(14), 0))
        group, key = self.filter
        keep = (None if group == "all" else (lambda area_id: run_kind(area_id) == key) if group == "kind"
                else (lambda area_id: id_mechanic(area_id) == key))
        self._areas(left, char, "endgame", keep=keep, extra=f"{runs} Läufe")
        self._overviews(middle, char)
        endgame = [m for m in char.milestones if m[1] in ("first_map", "pinnacle") or m[1].startswith("encounter:")
                   or m[1] in ("level80", "level90", "level100")]
        self._milestones(right, char, endgame, "Bosse und Meilensteine")

    def _matches(self, run):
        group, key = self.filter
        return group == "all" or (group == "kind" and run[6] == key) or (group == "mechanic" and key in run[7])

    def _overviews(self, parent, char):
        totals = char.endgame
        group, key = self.filter

        def block(title, entries, label):
            if not entries:
                return
            self.label(parent, title, self.theme.accent, 9, "bold").pack(anchor="w", pady=(self.px(4), 0))
            average = [entry[1] / entry[0] if entry[0] else 0 for _, entry in entries]
            values = [(label(name), entry[0], short(entry[1] / entry[0]) if entry[0] else "–", entry[2] or "")
                      for name, entry in entries]
            self._table(parent, ("", "Läufe", "Ø Zeit", "☠"), values,
                        heat=(2, average), colors={3: DEATH})

        if group in ("all", "kind"):
            levels = sorted(totals["level"].items(), key=lambda kv: -kv[0])
            block("Maps nach Gebietsstufe", levels, lambda level: f"Stufe {level}")
        if group == "all":
            block("Nach Art", [(k, v) for k, v in totals["kind"].items()], lambda kind: RUN_KINDS[kind][0])
            mechanics = sorted(totals["mechanic"].items(), key=lambda kv: -kv[1][0])
            block("Liga-Gebiete", [m for m in mechanics if mechanic_group(m[0]) == "league"], str)
            block("Prüfungen", [m for m in mechanics if mechanic_group(m[0]) == "trial"], str)
            block("Map-Mechaniken", [m for m in mechanics if mechanic_group(m[0]) == "map"], str)
            block("Quest-Gebiete", [m for m in mechanics if mechanic_group(m[0]) == "quest"], str)
        else:
            entry = totals[group].get(key)
            if entry:
                self.label(parent, f"{key if group == 'mechanic' else RUN_KINDS[key][0]}: {entry[0]} Läufe, "
                           f"⚔ {short(entry[1])}, ☠ {entry[2]}", self.theme.text, 9, "bold").pack(anchor="w")
            names = {}
            for run in char.map_runs:
                if self._matches(run):
                    names[run[1]] = names.get(run[1], 0) + 1
            if names:
                self.label(parent, "Häufigste Gebiete (letzte 50 Läufe)", self.theme.accent, 9, "bold").pack(
                    anchor="w", pady=(self.px(6), 0))
                for name, count in sorted(names.items(), key=lambda kv: -kv[1])[:8]:
                    self.label(parent, f"{name}  {count}×", self.theme.text, 9).pack(anchor="w")

    # -- milestones ---------------------------------------------------------------------------------------
    def _milestones(self, parent, char, milestones, title):
        """Each milestone with the play time it was reached at (active + passive, no AFK); the date is secondary."""
        theme = self.theme
        self.label(parent, title, theme.accent, 10, "bold", heading=True).pack(anchor="w")

        def played(ts, kind):
            seconds = char.played_at.get((ts, kind))
            return stamp(seconds) if seconds is not None else "–"

        main = [m for m in milestones if m[1] != "bonus"]
        bonus = [m for m in milestones if m[1] == "bonus"]
        for ts, kind, text in main:
            icon = MILESTONE_ICONS.get(kind, "✔" if kind.startswith("done:") else "⚑" if kind.startswith("encounter:")
                                       else "•")
            strong = kind.startswith("done:") or kind == "pinnacle"
            color = ACTIVE if kind == "pinnacle" else self.muted() if kind.startswith("encounter:") else theme.text
            line = tk.Frame(parent, bg=theme.panel)
            line.pack(fill="x", anchor="w")
            self.label(line, played(ts, kind), ACTIVE if strong else theme.text, 9, "bold", width=9, anchor="e").pack(
                side="left")
            self.label(line, f" {icon} {text}", color, 9, "bold" if strong else "normal").pack(side="left")
            self.label(line, f"  {datetime.fromtimestamp(ts):%d.%m.%y}", self.muted(), 7).pack(side="left")
        if bonus:
            self.label(parent, f"Boni und Punkte ({len(bonus)})", theme.accent, 9, "bold").pack(anchor="w",
                                                                                               pady=(self.px(8), 0))
            for ts, kind, text in bonus:
                self.label(parent, f"{played(ts, kind)}  ✚ {text}", ACTIVE, 8, wraplength=self.px(320),
                           justify="left").pack(anchor="w")
