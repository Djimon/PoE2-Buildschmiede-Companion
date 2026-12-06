"""Play time on screen: two small timers (active / passive for the act being played) and the analysis window."""

from __future__ import annotations

from datetime import datetime
import time
import tkinter as tk

from poe2_overlay_theme_art import mix_color
from poe2_playtime import (RUN_KINDS, SEGMENT_LABELS, SEGMENTS, _last_segment, id_mechanic, is_passive,
                           mechanic_group, run_kind)
from poe2_theme_scrollbar import ThemeScrollbar

ACTIVE = "#e7b75f"
PASSIVE = "#8fb7d9"
DEATH = "#ff907f"
FAST = "#5fdc6a"           # the shortest times in a table turn this green; long ones stay plain
MILESTONE_ICONS = {"created": "★", "ascend": "⬆", "first_map": "◆", "bonus": "✚", "pinnacle": "♛"}
CAMPAIGN = tuple(key for key in SEGMENTS if key != "endgame")


OFFSCREEN = -20000   # where the next frame is drawn before it replaces the visible one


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
        self.menu.tk_popup(event.x_root, event.y_root)

    def open_analysis(self):
        if self.window is None or not self.window.alive():
            self.window = PlaytimeWindow(self.app, self.live, self)
        self.window.show()


class PlaytimeWindow(_Window):
    """Campaign and endgame apart. Campaign: each act on its own tab with its areas. Endgame: filters by run type
    and league mechanic, overviews by area level, mechanic and type, the last map runs, kills and encounters."""

    def __init__(self, app, live, timers=None):
        super().__init__(app)
        self.live = live
        self.timers = timers
        self.win = self._toplevel()
        self._drawing = self._pending = False
        self.character = None
        self.part = None            # "campaign" or "endgame"
        self.segment = None         # act tab in the campaign
        self.filter = ("all", None)  # endgame: ("kind", "map"), ("mechanic", "Abyss") ...
        self._drag = None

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

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def show(self):
        now = self.live.current()
        if now is not None:
            self.character = now[0]
            # In a hideout right after the game started: open where the character was last.
            seg = now[1] or _last_segment(self.live.characters().get(now[0]))
            if seg is not None:
                self.segment = seg
                self.part = "endgame" if seg == "endgame" else "campaign"
        self.draw()
        self.win.update_idletasks()
        if not self.win.winfo_viewable():
            width = self.win.winfo_reqwidth()
            self.win.geometry(f"+{(self.win.winfo_screenwidth() - width) // 2}+{self.px(60)}")
            self.win.deiconify()
        self.win.lift()

    # -- frame --------------------------------------------------------------------------------------------
    def draw(self):
        """Draw the window. While it is on screen, the next state is drawn into a second window off screen and then
        swapped in (as in the crafting window): rebuilding the visible one made it flicker on every click."""
        if self._drawing:            # a click that arrived while the next frame was being painted
            self._pending = True
            return
        old = self.win if self.alive() and self.win.winfo_viewable() else None
        self._drawing = True
        try:
            if old is None:
                for child in self.win.winfo_children():
                    child.destroy()
            else:
                self.win = self._toplevel()
            self._build()
            if old is not None:
                self._swap(old)
        finally:
            self._drawing = False
        if self._pending:
            self._pending = False
            self.win.after_idle(self.draw)

    def _swap(self, old):
        new = self.win
        x, y = old.winfo_x(), old.winfo_y()
        new.geometry(f"+{OFFSCREEN}+{OFFSCREEN}")
        new.deiconify()
        new.update_idletasks()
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
        has_endgame = "endgame" in char.segments
        if self.part not in ("campaign", "endgame") or (self.part == "endgame" and not has_endgame):
            self.part = "endgame" if has_endgame and self.segment == "endgame" else "campaign"
        head = tk.Frame(outer, bg=theme.panel)
        head.pack(fill="x", padx=self.px(12), pady=(self.px(8), self.px(4)))
        self.label(head, f"{char.name} · {char.ascendancy} · Level {char.level}", theme.accent, 12, "bold",
                   heading=True).pack(side="left")
        active = sum(s.active for s in char.segments.values())
        passive = sum(s.passive for s in char.segments.values())
        self.label(head, f"Gesamt  ⚔ {short(active)}   ⌂ {short(passive)}   ☠ {char.deaths}", self.muted(), 10
                   ).pack(side="right")
        parts = tk.Frame(outer, bg=theme.panel)
        parts.pack(fill="x", padx=self.px(10), pady=(self.px(2), 0))
        for key, title in (("campaign", "Kampagne"), ("endgame", "Endgame")):
            if key == "endgame" and not has_endgame:
                continue
            chosen = key == self.part
            tab = self.label(parts, title, theme.accent if chosen else self.muted(), 12, "bold", heading=True,
                             bg=theme.control if chosen else theme.panel, padx=self.px(14), pady=self.px(5),
                             cursor="" if chosen else "hand2")
            tab.pack(side="left", padx=(0, self.px(3)))
            if not chosen:
                tab.bind("<Button-1>", lambda _e, key=key: self._set(part=key))
        tk.Frame(outer, bg=theme.edge, height=2).pack(fill="x", padx=self.px(10))
        page = self._scroll_page(outer)
        if self.part == "endgame":
            self._endgame(page, char)
        else:
            self._campaign(page, char)
        self._fit_page(page)
        bottom = tk.Frame(outer, bg=theme.panel)
        bottom.pack(fill="x", padx=self.px(12), pady=(0, self.px(8)))
        shown = tk.BooleanVar(self.win, self.app.prefs.get("playtime_timers", True) is not False)
        tk.Checkbutton(bottom, text="Timer im Spiel anzeigen", variable=shown, bg=theme.panel, fg=theme.text,
                       selectcolor=theme.control, activebackground=theme.panel, activeforeground=theme.text,
                       font=self.font(9), command=lambda: self.timers and self.timers.set_visible(shown.get())
                       ).pack(side="left")
        self.label(bottom, "⚔ aktiv  ·  ⌂ passiv (Städte, Verstecke)  ·  AFK zählt nicht",
                   self.muted(), 8).pack(side="right")

    def _scroll_page(self, parent):
        """The page below the tabs scrolls when the window would be taller than the screen (e.g. 1080 px)."""
        theme = self.theme
        holder = tk.Frame(parent, bg=theme.panel)
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, bg=theme.panel, highlightthickness=0, bd=0)
        canvas.pack(side="left", fill="both", expand=True)
        page = tk.Frame(canvas, bg=theme.panel)
        canvas.create_window(0, 0, window=page, anchor="nw")
        page.canvas, page.holder = canvas, holder
        return page

    def _fit_page(self, page):
        canvas = page.canvas
        page.update_idletasks()
        width, height = page.winfo_reqwidth(), page.winfo_reqheight()
        # Title, head, tabs and footer take about 190 px; keep a margin to the screen edges. Tk only knows the main
        # monitor's height, so plan for at most 1080 px: the window then also fits a second Full HD screen.
        screen = min(self.win.winfo_screenheight(), 1080)
        room = max(self.px(300), screen - self.px(190) - self.px(120))
        canvas.configure(width=width, height=min(height, room), scrollregion=(0, 0, width, height))
        if height <= room:
            return
        bar = ThemeScrollbar(page.holder, self.theme, canvas.yview, width=self.px(8))
        bar.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=bar.set)

        def wheel(event):
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        def bind(widget):
            widget.bind("<MouseWheel>", wheel)
            for child in widget.winfo_children():
                bind(child)

        bind(page)
        canvas.bind("<MouseWheel>", wheel)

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
            menu = tk.OptionMenu(bar, choice, *names, command=lambda name: self._set(character=name))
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

    def _set(self, *, character=None, part=None, segment=None, filter=None):
        if character is not None:
            self.character, self.segment, self.filter = character, None, ("all", None)
        if part is not None:
            self.part = part
        if segment is not None:
            self.segment = segment
        if filter is not None:
            self.filter = filter
        self.draw()

    def _tabs(self, parent, items, chosen, on_pick, size=10, prefix=""):
        theme = self.theme
        row = tk.Frame(parent, bg=theme.panel)
        row.pack(fill="x", padx=self.px(10), pady=(self.px(6) if not prefix else self.px(2), 0))
        if prefix:
            self.label(row, prefix, self.muted(), 8, "bold", width=6, anchor="w").pack(side="left")
        for key, title in items:
            active = key == chosen
            tab = self.label(row, title, theme.accent if active else self.muted(), size, "bold" if active else "normal",
                             bg=theme.control if active else theme.panel, padx=self.px(8), pady=self.px(3),
                             cursor="" if active else "hand2")
            tab.pack(side="left", padx=(0, self.px(2)), pady=1)
            if not active:
                tab.bind("<Button-1>", lambda _e, key=key: on_pick(key))
        return row

    def _table(self, parent, heads, rows, *, heat=None, colors=None):
        """A small grid: first column left, the rest right. `heat` = (column, [seconds per row]): only that time
        value is coloured, green for the shortest in the table, fading to the plain text colour for the longest.
        Under a minute stays plain: an area left at once is no achievement.
        Drawn as text on one canvas: a label per cell made long tables (hundreds of rows) slow to build and to
        tear down on every click."""
        theme = self.theme
        head_font, cell_font = self.font(8, "bold"), self.font(9)
        pad = self.px(4)
        texts = [[str(value) for value in values] for values in rows]
        widths = [max([head_font.measure(head)] + [cell_font.measure(row[column]) for row in texts]) + 2 * pad
                  for column, head in enumerate(heads)]
        head_height = head_font.metrics("linespace") + self.px(2)
        line = cell_font.metrics("linespace") + self.px(5)
        canvas = tk.Canvas(parent, bg=theme.panel, highlightthickness=0, bd=0, width=sum(widths),
                           height=head_height + line * len(rows))
        canvas.pack(anchor="w")
        lefts = [sum(widths[:column]) for column in range(len(heads))]

        def put(column, y, text, color, font):
            if column == 0:
                canvas.create_text(lefts[0] + pad, y, text=text, fill=color, font=font, anchor="w")
            else:
                canvas.create_text(lefts[column] + widths[column] - pad, y, text=text, fill=color, font=font,
                                   anchor="e")

        for column, text in enumerate(heads):
            put(column, head_height // 2, text, self.muted(), head_font)
        for row, values in enumerate(rows):
            y = head_height + line * row + line // 2
            for column, value in enumerate(values):
                color = (colors or {}).get(column, theme.text)
                if callable(color):
                    color = color(values)
                if heat and column == heat[0]:
                    color = mix_color(theme.text, FAST, _green(heat[1], row))
                put(column, y, texts[row][column], color, cell_font)
        return canvas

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
        for mode, title in (("order", "↓ Verlauf"), ("sum", "Σ Summe")):          # packed right to left
            chosen = (mode == "order") == order
            tab = self.label(line, title, theme.accent if chosen else self.muted(), 9, "bold" if chosen else "normal",
                             bg=theme.control if chosen else theme.panel, padx=self.px(6), pady=self.px(1),
                             cursor="" if chosen else "hand2")
            tab.pack(side="right")
            if not chosen:
                tab.bind("<Button-1>", lambda _e, mode=mode: self._view(mode))
        # Towns, hideouts and hubs can be hidden on both pages; the passive total above stays.
        show_towns = self.app.prefs.get("playtime_show_towns", True) is not False
        shown = tk.BooleanVar(self.win, show_towns)
        tk.Checkbutton(line, text="⌂ Städte/Verstecke", variable=shown, bg=theme.panel, fg=PASSIVE,
                       selectcolor=theme.control, activebackground=theme.panel, activeforeground=PASSIVE,
                       font=self.font(9), command=lambda: self._show_towns(shown.get())).pack(side="right",
                                                                                            padx=(0, self.px(8)))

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
        self.draw()

    def _show_towns(self, shown):
        self.app.save_preferences(playtime_show_towns=bool(shown))
        self.draw()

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
