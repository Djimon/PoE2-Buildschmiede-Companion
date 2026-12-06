"""Play time on screen: two small timers (active / passive for the act being played) and the analysis window."""

from __future__ import annotations

from datetime import datetime
import time
import tkinter as tk

from poe2_overlay_theme_art import mix_color
from poe2_playtime import SEGMENT_LABELS, SEGMENTS, is_passive

ACTIVE = "#e7b75f"
PASSIVE = "#8fb7d9"
DEATH = "#ff907f"
MILESTONE_ICONS = {"created": "★", "ascend": "⬆", "first_map": "◆", "bonus": "✚"}


def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def short(seconds):
    minutes = int(seconds // 60)
    return f"{minutes // 60}:{minutes % 60:02d} h" if minutes >= 60 else f"{minutes} min"


class _Window:
    """Shared look: themed fonts and colours of the overlay."""

    def __init__(self, app):
        self.app = app
        self.layout = app.current.layout
        self.px = self.layout.px

    @property
    def theme(self):
        return self.app.theme

    def font(self, points, weight="normal", heading=False):
        return self.layout.font(self.app.theme_font(heading=heading), points, weight)

    def muted(self):
        return mix_color(self.theme.panel, self.theme.text, 0.62)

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
        self.act = self.label(self.frame, "", self.muted(), 9, "bold", padx=self.px(6))
        self.active = self.label(self.frame, "", ACTIVE, 10, "bold", padx=self.px(4))
        self.passive = self.label(self.frame, "", PASSIVE, 10, "bold", padx=self.px(6))
        for widget in (self.act, self.active, self.passive):
            widget.pack(side="left")
        self._drag = None
        for widget in (self.frame, self.act, self.active, self.passive):
            widget.bind("<ButtonPress-1>", self._press)
            widget.bind("<B1-Motion>", self._move)
            widget.bind("<ButtonRelease-1>", self._release)
            widget.bind("<Button-3>", self._menu)
        self.menu = tk.Menu(self.win, tearoff=False)
        self.menu.add_command(label="Spielzeit-Analyse öffnen", command=self.open_analysis)
        self.menu.add_command(label="Timer ausblenden", command=lambda: self.set_visible(False))
        self.window = None
        self.job = None
        self.tick()

    def visible_wanted(self):
        return self.app.prefs.get("playtime_timers", True) is not False and getattr(self.app, "visible", True)

    def set_visible(self, shown):
        self.app.save_preferences(playtime_timers=bool(shown))
        self.tick()

    def tick(self):
        if self.job:
            self.win.after_cancel(self.job)
        now = self.live.current() if self.visible_wanted() else None
        if now is None:
            self.win.withdraw()
        else:
            _, seg, active, passive = now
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
        self.menu.tk_popup(event.x_root, event.y_root)

    def open_analysis(self):
        if self.window is None or not self.window.alive():
            self.window = PlaytimeWindow(self.app, self.live, self)
        self.window.show()


class PlaytimeWindow(_Window):
    """Each act on its own tab: the areas with their summed active time, plus the character's milestones."""

    def __init__(self, app, live, timers=None):
        super().__init__(app)
        self.live = live
        self.timers = timers
        self.win = tk.Toplevel(app.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.bind("<Escape>", lambda _e: self.close())
        self.character = None
        self.segment = None
        self._drag = None

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def show(self):
        now = self.live.current()
        if now is not None:
            self.character, self.segment = now[0], now[1]
        self.draw()
        self.win.update_idletasks()
        if not self.win.winfo_viewable():
            width = self.win.winfo_reqwidth()
            self.win.geometry(f"+{(self.win.winfo_screenwidth() - width) // 2}+{self.px(80)}")
            self.win.deiconify()
        self.win.lift()

    # -- drawing ------------------------------------------------------------------------------------------
    def draw(self):
        for child in self.win.winfo_children():
            child.destroy()
        theme = self.theme
        characters = self.live.characters()
        if self.character not in characters and characters:
            self.character = max(characters.values(), key=lambda c: c.last_seen).name
        char = characters.get(self.character)
        self.win.configure(bg=theme.edge)
        outer = tk.Frame(self.win, bg=theme.panel)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        self._titlebar(outer, characters)
        if char is None:
            text = "Spielzeit wird noch gelesen …" if not self.live.ready else "Im Spiel-Log ist noch kein Charakter."
            self.label(outer, text, self.muted(), 10, padx=self.px(14), pady=self.px(14)).pack()
            return
        segments = [key for key in SEGMENTS if key in char.segments]
        if self.segment not in segments:
            self.segment = segments[-1] if segments else None
        active = sum(s.active for s in char.segments.values())
        passive = sum(s.passive for s in char.segments.values())
        head = tk.Frame(outer, bg=theme.panel)
        head.pack(fill="x", padx=self.px(12), pady=(self.px(8), self.px(4)))
        self.label(head, f"{char.name} · {char.ascendancy} · Level {char.level}", theme.accent, 12, "bold",
                   heading=True).pack(side="left")
        self.label(head, f"⚔ {short(active)}   ⌂ {short(passive)}   ☠ {char.deaths}", self.muted(), 10).pack(side="right")
        tabs = tk.Frame(outer, bg=theme.panel)
        tabs.pack(fill="x", padx=self.px(10))
        for key in segments:
            chosen = key == self.segment
            tab = self.label(tabs, SEGMENT_LABELS[key][self.app.language == "en"], theme.accent if chosen else self.muted(),
                             10, "bold" if chosen else "normal", bg=theme.control if chosen else theme.panel,
                             padx=self.px(9), pady=self.px(4), cursor="" if chosen else "hand2")
            tab.pack(side="left", padx=(0, self.px(2)))
            if not chosen:
                tab.bind("<Button-1>", lambda _e, key=key: self._select(key))
        tk.Frame(outer, bg=theme.edge, height=1).pack(fill="x", padx=self.px(10))
        body = tk.Frame(outer, bg=theme.panel)
        body.pack(fill="both", expand=True, padx=self.px(12), pady=self.px(8))
        left = tk.Frame(body, bg=theme.panel)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=theme.panel)
        right.pack(side="left", fill="y", padx=(self.px(14), 0))
        if self.segment:
            self._areas(left, char, self.segment)
        self._milestones(right, char)
        bottom = tk.Frame(outer, bg=theme.panel)
        bottom.pack(fill="x", padx=self.px(12), pady=(0, self.px(8)))
        shown = tk.BooleanVar(self.win, self.app.prefs.get("playtime_timers", True) is not False)
        tk.Checkbutton(bottom, text="Timer im Spiel anzeigen", variable=shown, bg=theme.panel, fg=theme.text,
                       selectcolor=theme.control, activebackground=theme.panel, activeforeground=theme.text,
                       font=self.font(9), command=lambda: self.timers and self.timers.set_visible(shown.get())
                       ).pack(side="left")
        self.label(bottom, "⚔ aktiv (Gebiete, Maps)  ·  ⌂ passiv (Städte, Verstecke)  ·  AFK zählt nicht",
                   self.muted(), 8).pack(side="right")

    def _titlebar(self, parent, characters):
        theme = self.theme
        bar = tk.Frame(parent, bg=theme.control)
        bar.pack(fill="x")
        title = self.label(bar, "⏱ Spielzeit-Analyse", theme.accent, 10, "bold", heading=True,
                           padx=self.px(8), pady=self.px(4))
        title.pack(side="left")
        if len(characters) > 1:
            names = sorted(characters, key=lambda n: -characters[n].last_seen)
            choice = tk.StringVar(self.win, self.character or names[0])
            menu = tk.OptionMenu(bar, choice, *names, command=self._choose)
            menu.configure(bg=theme.control, fg=theme.text, activebackground=theme.panel, activeforeground=theme.text,
                           highlightthickness=0, bd=0, font=self.font(9))
            menu["menu"].configure(bg=theme.panel, fg=theme.text, font=self.font(9))
            menu.pack(side="left", padx=self.px(6))
        close = self.label(bar, "✕", self.muted(), 11, cursor="hand2", padx=self.px(8))
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.close())
        refresh = self.label(bar, "⟳", self.muted(), 11, cursor="hand2", padx=self.px(4))
        refresh.pack(side="right")
        refresh.bind("<Button-1>", lambda _e: self.draw())
        for widget in (bar, title):
            widget.bind("<ButtonPress-1>", lambda e: setattr(self, "_drag", (e.x_root - self.win.winfo_x(),
                                                                              e.y_root - self.win.winfo_y())))
            widget.bind("<B1-Motion>", lambda e: self._drag and self.win.geometry(
                f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}"))

    def _choose(self, name):
        self.character, self.segment = name, None
        self.draw()

    def _select(self, key):
        self.segment = key
        self.draw()

    def _areas(self, parent, char, key):
        theme = self.theme
        stats = char.segments[key]
        reached = next((ts for ts, kind, _ in char.milestones if kind == f"start:{key}"), None)
        done = next((ts for ts, kind, _ in char.milestones if kind == f"done:{key}"), None)
        span = ""
        if reached:
            span = f"{datetime.fromtimestamp(reached):%d.%m. %H:%M}"
            span += f" bis {datetime.fromtimestamp(done):%d.%m. %H:%M}" if done else " bis heute"
        line = tk.Frame(parent, bg=theme.panel)
        line.pack(fill="x", pady=(0, self.px(6)))
        self.label(line, f"⚔ {short(stats.active)}", ACTIVE, 11, "bold").pack(side="left")
        self.label(line, f"   ⌂ {short(stats.passive)}", PASSIVE, 11, "bold").pack(side="left")
        if span:
            self.label(line, f"   {span}", self.muted(), 9).pack(side="left")
        if key == "endgame" and char.map_runs:
            self._runs(parent, char)
            return
        grid = tk.Frame(parent, bg=theme.panel)
        grid.pack(fill="x")
        heads = ("Gebiet", "Stufe", "Besuche", "⚔ aktiv", "⌂ passiv", "☠")
        for column, text in enumerate(heads):
            self.label(grid, text, self.muted(), 8, "bold", anchor="w" if column == 0 else "e").grid(
                row=0, column=column, sticky="ew", padx=self.px(4))
        rows = sorted(stats.areas.items(), key=lambda kv: -(kv[1].active + kv[1].passive))
        longest = max((area.active for _, area in rows), default=0) or 1
        for row, (name, area) in enumerate(rows[:28], 1):
            town = is_passive(area.area_id)
            bg = mix_color(theme.panel, ACTIVE, 0.06 + 0.22 * area.active / longest) if not town else theme.panel
            values = (name, area.level or "", area.visits, short(area.active) if area.active else "–",
                      short(area.passive) if area.passive else "–", area.deaths or "")
            for column, value in enumerate(values):
                color = PASSIVE if town and column == 0 else DEATH if column == 5 else theme.text
                self.label(grid, str(value), color, 9, "bold" if column == 3 and not town else "normal", bg=bg,
                           anchor="w" if column == 0 else "e").grid(row=row, column=column, sticky="ew",
                                                                    padx=0, ipadx=self.px(4))
        if len(rows) > 28:
            self.label(parent, f"… und {len(rows) - 28} weitere Gebiete", self.muted(), 8).pack(anchor="w")

    def _runs(self, parent, char):
        theme = self.theme
        self.label(parent, f"Die letzten {len(char.map_runs)} Maps", theme.accent, 9, "bold").pack(anchor="w")
        grid = tk.Frame(parent, bg=theme.panel)
        grid.pack(fill="x")
        for column, text in enumerate(("Start", "Map", "Stufe", "⚔ aktiv", "☠")):
            self.label(grid, text, self.muted(), 8, "bold", anchor="w" if column < 2 else "e").grid(
                row=0, column=column, sticky="ew", padx=self.px(4))
        runs = list(reversed(char.map_runs))[:24]
        longest = max((run[3] for run in runs), default=0) or 1
        for row, run in enumerate(runs, 1):
            bg = mix_color(theme.panel, ACTIVE, 0.06 + 0.22 * run[3] / longest)
            values = (f"{datetime.fromtimestamp(run[0]):%d.%m. %H:%M}", run[1], run[2], short(run[3]), run[4] or "")
            for column, value in enumerate(values):
                self.label(grid, str(value), DEATH if column == 4 else theme.text, 9, bg=bg,
                           anchor="w" if column < 2 else "e").grid(row=row, column=column, sticky="ew", ipadx=self.px(4))
        totals = char.segments["endgame"].areas
        maps = sorted(((n, a) for n, a in totals.items() if a.area_id.startswith("Map")), key=lambda kv: -kv[1].visits)
        if maps:
            self.label(parent, "Am häufigsten: " + ", ".join(f"{n} {a.visits}×" for n, a in maps[:6]),
                       self.muted(), 8, wraplength=self.px(430), justify="left").pack(anchor="w", pady=(self.px(6), 0))

    def _milestones(self, parent, char):
        theme = self.theme
        self.label(parent, "Meilensteine", theme.accent, 10, "bold", heading=True).pack(anchor="w")
        main = [(ts, kind, text) for ts, kind, text in char.milestones if kind != "bonus" and not kind.startswith("start:")]
        bonus = [(ts, kind, text) for ts, kind, text in char.milestones if kind == "bonus"]
        for ts, kind, text in main[-16:]:
            icon = MILESTONE_ICONS.get(kind, "✔" if kind.startswith("done:") else "•")
            line = tk.Frame(parent, bg=theme.panel)
            line.pack(fill="x", anchor="w")
            self.label(line, f"{datetime.fromtimestamp(ts):%d.%m. %H:%M}", self.muted(), 8).pack(side="left")
            self.label(line, f" {icon} {text}", theme.text, 9, "bold" if kind.startswith("done:") else "normal").pack(
                side="left")
        if bonus:
            self.label(parent, f"Dauerhafte Boni ({len(bonus)})", theme.accent, 9, "bold").pack(anchor="w",
                                                                                               pady=(self.px(8), 0))
            for ts, _, text in bonus[-10:]:
                self.label(parent, f"✚ {text}", ACTIVE, 8, wraplength=self.px(300), justify="left").pack(anchor="w")
