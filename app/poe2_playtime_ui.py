"""Play time on screen: two small timers (active / passive for the act being played) and the analysis window."""

from __future__ import annotations

from datetime import datetime
import time
import tkinter as tk

import poe2_class_symbols as classes
from poe2_overlay_theme_art import mix_color
from poe2_playtime import (RUN_KINDS, SEGMENT_LABELS, SEGMENTS, _last_segment, is_passive, mechanic_group,
                           unique_map)
from ui_kit import (Action, Card, Check, Column, IconButton, Section, Select, Split, StatBlock, Style, Switch, Tab,
                    TabBar, Table, ToolWindow)

ACTIVE = "#e7b75f"
PASSIVE = "#8fb7d9"
DEATH = "#ff907f"
UNIQUE = "#e8c25a"          # unique maps ("MapUnique…") in the endgame tables
POINTS = "#9fc8ff"          # skill points among the bonuses (the others are gold)
FAST = "#5fdc6a"           # the shortest times in a table turn this green; long ones stay plain
MILESTONE_ICONS = {"created": "★", "ascend": "⬆", "first_map": "◆", "bonus": "✚", "pinnacle": "♛"}
CAMPAIGN = tuple(key for key in SEGMENTS if key != "endgame")
RUN_NAME = 22               # the timer bar shortens longer map names



def deaths_part(stats):
    """"☠ n" for a part's headline: the deaths in its areas, so the table's ☠ column adds up to it; dimmed at 0."""
    deaths = sum(area.deaths for area in stats.areas.values())
    return f"☠ {deaths}", DEATH if deaths else "muted"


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
    """A small bar: act, active time, passive time. Click opens the analysis; the gear (and a right click) opens the
    settings: analysis, character, timers, the original overlay, quitting. The bar always stays on screen, with only
    "⏱" and the gear while there is nothing to count or the timers are switched off, so quitting stays reachable."""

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
        self.idle = self.label(self.frame, "⏱", self.muted(), 10, padx=self.px(6))   # shown while nothing counts
        self.counters = (self.who, self.act, self.active, self.passive)
        # The gear has its own click: it neither drags the bar nor opens the analysis.
        self.gear = IconButton(self.frame, self.style, "⚙", self._gear, tip="Einstellungen", size=10, padx=5)
        self.gear.pack(side="right")
        for widget in self.counters:
            widget.pack(side="left")
        self.compact = False
        self._drag = None
        for widget in (self.frame, self.idle, *self.counters):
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
        self._compact(now is None)
        if now is not None:
            name, seg, active, passive = now
            confirmed = getattr(self.live, "confirmed", lambda: None)() == name
            symbol = classes.symbol(self.win, getattr(self.live, "ascendancy", lambda _n: "")(name), self.px(16))
            self.who.configure(text=f" {name} {'✓' if confirmed else '?'}", image=symbol or "", compound="left")
            if seg is None:     # after the game started, in a hideout: counting starts with the first real area
                self.act.configure(text="⏸ startet im ersten Gebiet", fg=self.muted())
                self.active.configure(text="")
                self.passive.configure(text="")
            elif (run := self._endgame_run(seg)) is not None:
                self._show_run(*run)
            else:
                self.act.configure(text=SEGMENT_LABELS[seg][self.app.language == "en"], fg=self.muted())
                self.active.configure(text="⚔ " + clock(active), fg=ACTIVE)
                self.passive.configure(text="⌂ " + clock(passive))
        if getattr(self.app, "visible", True):
            if not self.win.winfo_viewable():
                x, y = self.app.prefs.get("playtime_timer_pos") or (self.win.winfo_screenwidth() // 2 - self.px(120),
                                                                   self.px(6))
                self.win.geometry(f"+{int(x)}+{int(y)}")
                self.win.deiconify()
            self.win.lift()
        else:
            self.win.withdraw()
        self.job = self.win.after(1000, self.tick)

    def _endgame_run(self, seg):
        """In the endgame the bar shows the map being played, not the sum (see LivePlaytime.current_run)."""
        if seg != "endgame" or not hasattr(self.live, "current_run"):
            return None
        return self.live.current_run()

    def _show_run(self, name, area_id, active, playing, since):
        """In the map: its name and its time, ticking. Waiting in a hideout, town or hub: the last map's time,
        standing still and dimmed, and the passive time since leaving it."""
        title = name if len(name) <= RUN_NAME else name[:RUN_NAME - 1].rstrip() + "…"
        color = UNIQUE if unique_map(area_id) else self.style.text
        dim = self.theme.panel
        self.act.configure(text=title, fg=color if playing else mix_color(color, dim, 0.45))
        self.active.configure(text="⚔ " + clock(active), fg=ACTIVE if playing else mix_color(ACTIVE, dim, 0.45))
        self.passive.configure(text="" if playing else "⌂ " + clock(since))

    def _compact(self, compact):
        """Nothing to count (timers off, no character yet): only "⏱" and the gear stay."""
        if compact == self.compact:
            return
        self.compact = compact
        for widget in (self.idle, *self.counters):
            widget.pack_forget()
        for widget in ((self.idle,) if compact else self.counters):
            widget.pack(side="left")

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

    def settings_menu(self):
        """The settings, for the gear and the right click; built anew, so switches show their current state."""
        theme = self.theme
        menu = tk.Menu(self.win, tearoff=False, bg=theme.panel, fg=theme.text, activebackground=theme.active,
                       activeforeground=theme.accent, selectcolor=theme.accent, font=self.font(9))
        menu.add_command(label="Spielzeit-Analyse öffnen", command=self.open_analysis)
        menu.add_command(label="Charakter wählen …", command=lambda: self.ask("start"))
        if self.app.prefs.get("playtime_timers", True) is not False:
            menu.add_command(label="Timer ausblenden (nur ⏱ und ⚙ bleiben)", command=lambda: self.set_visible(False))
        else:
            menu.add_command(label="Timer einblenden", command=lambda: self.set_visible(True))
        if getattr(self.app, "original", None) is not None:      # the tools as their own program: their switches
            from poe2_character_prompt import add_tool_entries
            menu.add_separator()
            add_tool_entries(menu, self.app)
        return menu

    def _menu(self, event):
        self.settings_menu().tk_popup(event.x_root, event.y_root)

    def _gear(self):
        self.settings_menu().tk_popup(self.gear.winfo_rootx(), self.gear.winfo_rooty() + self.gear.winfo_height())

    def open_analysis(self):
        if self.window is None or not self.window.alive():
            self.window = PlaytimeWindow(self.app, self.live, self)
        self.window.show()


class PlaytimeWindow(ToolWindow):
    """Play time in the crafting window's layout: Kampagne | Endgame as tabs in the title bar; on the left what holds
    for the whole part (the character, totals, milestones), on the right the details (the act's or the endgame's time
    and its areas, as a sum or one stay after the other)."""

    def __init__(self, app, live, timers=None):
        super().__init__(app)
        self.live = live
        self.timers = timers
        self.character = None
        self.part = None            # "campaign" or "endgame"
        self.segment = None         # act tab in the campaign
        self.side = app.prefs.get("playtime_side", "stats")    # endgame, left: "stats" or "milestones"
        # campaign, left: "stats" (totals and milestones) or "bonuses" (permanent rewards found and missing)
        self.campaign_side = app.prefs.get("playtime_side_campaign", "stats")
        self.unknown_open = False   # bonuses of areas the log never shows: folded away until opened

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
        has_endgame = char is not None and "endgame" in char.segments
        if self.part not in ("campaign", "endgame") or (self.part == "endgame" and not has_endgame):
            self.part = "endgame" if has_endgame and self.segment == "endgame" else "campaign"
        parts = [Tab("campaign", "Kampagne")] + ([Tab("endgame", "Endgame")] if has_endgame else [])
        self.titlebar(outer, title="⏱ Spielzeit", tabs=parts if char is not None else (), selected=self.part,
                      on_tab=lambda key: self._set(part=key),
                      actions=[Action("✕", self.close), Action("⟳", self.redraw, tip="Neu einlesen", padx=4)])
        if char is None:
            text = "Spielzeit wird noch gelesen …" if not self.live.ready else "Im Spiel-Log ist noch kein Charakter."
            self.label(outer, text, self.muted(), 10, padx=self.px(14), pady=self.px(14)).pack()
            return
        # Tk only knows the main monitor's height: plan for at most 1080 px, so the window also fits a Full HD one.
        self.room = max(self.px(320), min(self.win.winfo_screenheight(), 1080) - self.px(200))
        body = Split(outer, self.style, left_width=300, right_width=560)
        body.pack(fill="both", expand=True)
        left = self.scroll_area(body.left, "left", stretch=False, pad_left=self.px(10))
        left.pack(fill="both", expand=True, pady=(self.px(8), 0))
        self._character_card(left.inner, char, characters)
        if self.part == "endgame":
            self._endgame_left(left.inner, char)
            self._endgame_right(body.right, char)
        else:
            self._campaign_left(left.inner, char)
            self._campaign_right(body.right, char)
        left.fit(max_height=self.room)
        tk.Frame(outer, bg=theme.edge, height=1).pack(fill="x")
        bottom = tk.Frame(outer, bg=theme.panel)
        bottom.pack(fill="x", padx=self.px(12), pady=self.px(6))
        Check(bottom, self.style, "Timer im Spiel anzeigen", self.app.prefs.get("playtime_timers", True) is not False,
              self._show_timers).pack(side="left")
        self.label(bottom, "⚔ aktiv  ·  ⌂ passiv (Städte, Verstecke)  ·  AFK zählt nicht",
                   self.muted(), 8).pack(side="right")

    def _show_timers(self, shown):
        if self.timers:
            self.timers.set_visible(shown)
        self.redraw()

    def _set(self, *, character=None, part=None, segment=None, side=None, campaign_side=None):
        if character is not None:
            self.character, self.segment = character, None
        if part is not None:
            self.part = part
        if segment is not None:
            self.segment = segment
        if side is not None:
            self.side = side
            self.app.save_preferences(playtime_side=side)
        if campaign_side is not None:
            self.campaign_side = campaign_side
            self.app.save_preferences(playtime_side_campaign=campaign_side)
        self.redraw()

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

    # -- left: the character and what holds for the whole part ---------------------------------------------
    def _character_card(self, parent, char, characters):
        style = self.style
        card = Card(parent, style)
        card.pack(fill="x", padx=(0, self.px(10)))
        row = tk.Frame(card, bg=card.cget("bg"))
        row.pack(fill="x", padx=self.px(6), pady=self.px(6))
        picture = classes.portrait(self.win, char.ascendancy, small=True)
        if picture is not None:
            tk.Label(row, image=picture, bg=card.cget("bg"), bd=0).pack(side="left", anchor="n")
        info = tk.Frame(row, bg=card.cget("bg"))
        info.pack(side="left", fill="x", expand=True, padx=(self.px(8), 0))
        symbol = classes.symbol(self.win, char.ascendancy, self.px(16))
        self.label(info, f" {char.name}", style.accent, 12, "bold", heading=True,
                   **({"image": symbol, "compound": "left"} if symbol else {})).pack(anchor="w")
        self.label(info, f"{char.ascendancy or 'Klasse unbekannt'} · Level {char.level}", style.text, 9).pack(
            anchor="w")
        total = sum(s.active + s.passive for s in char.segments.values())
        self.label(info, f"{short(total)} gespielt · ☠ {char.deaths}", style.muted, 8).pack(anchor="w")
        if len(characters) > 1:
            names = sorted(characters, key=lambda n: -characters[n].last_seen)
            Select(info, style, [(name, name, classes.symbol(self.win, characters[name].ascendancy, self.px(16)))
                                 for name in names], char.name, lambda name: self._set(character=name),
                   size=8, placeholder="Charakter wechseln").pack(anchor="w", pady=(self.px(2), 0))

    def _section(self, parent, title):
        section = Section(parent, self.style, title.upper())
        section.pack(fill="x", padx=(0, self.px(10)), pady=(self.px(10), self.px(4)))
        return section

    def _campaign_left(self, parent, char):
        side = self.campaign_side if self.campaign_side in ("stats", "bonuses") else "stats"
        TabBar(parent, self.style, [Tab("stats", "Statistik & Meilensteine"), Tab("bonuses", "Dauerhafte Boni")],
               side, lambda key: self._set(campaign_side=key), look="panel", size=9).pack(
            fill="x", padx=(0, self.px(10)), pady=(self.px(10), self.px(2)))
        if side == "bonuses":
            self._campaign_bonuses(parent, char)
            return
        active = sum(char.segments[key].active for key in CAMPAIGN if key in char.segments)
        passive = sum(char.segments[key].passive for key in CAMPAIGN if key in char.segments)
        self._section(parent, "Kampagne gesamt")
        StatBlock(parent, self.style, short(active + passive), "Gesamtzeit",
                  parts=[(f"⚔ {short(active)} aktiv", ACTIVE), (f"⌂ {short(passive)} passiv", PASSIVE)]).pack(
            anchor="w")
        campaign = [m for m in char.milestones if m[1] == "created" or m[1].startswith(("ascend", "done:", "level"))
                    and not m[1].startswith("done:endgame")]
        self._milestones(parent, char, campaign, "Meilensteine")

    def _campaign_bonuses(self, parent, char):
        """The campaign's permanent rewards: how many of the 24 weapon set points and of the other bonuses the log
        shows; below, only if something is missing, where to get it; then every bonus with its play time."""
        from poe2_bonus_items import campaign_bonuses
        style = self.style
        result = campaign_bonuses(char)
        self._section(parent, "Zusammenfassung")
        for caption, found, total in (("Waffen-Set-Punkte", result["points"], result["points_total"]),
                                      ("Dauerhafte Boni", result["bonuses"], result["bonuses_total"])):
            line = tk.Frame(parent, bg=style.panel)
            line.pack(fill="x", padx=(0, self.px(10)))
            done = found >= total
            self.label(line, caption, style.text, 10).pack(side="left")
            self.label(line, ("✓ " if done else "") + f"{found}/{total}", style.color("good") if done else ACTIVE,
                       11, "bold").pack(side="right")
        if result["missing"]:
            self._section(parent, "Fehlt noch")
            areas = {stay[1] for stats in char.segments.values() for stay in stats.stays}
            missed = [entry for entry in result["missing"] if entry["reached"]]
            unknown = [entry for entry in result["missing"] if not entry["reached"]]
            unsure = any(entry.get("unsure") and entry["area"] in areas for entry in unknown)
            quiet = any(entry.get("unlogged") for entry in unknown)
            for entry in missed:        # area entered, bonus not in the log: a real gap
                self._missing_entry(parent, entry, style.color("warn"), style.text, "bold")
            if unknown:                 # area never in the log (e.g. played on another device): folded away
                head = self.label(parent, f"{'▾' if self.unknown_open else '▸'}  Unbekannt ({len(unknown)})"
                                  + ("  · ab Spielversion 1.0 nicht im Log" if quiet else "" if unsure
                                     else "  · Gebiet nicht im Log"), style.muted, 9, cursor="hand2", anchor="w")
                head.pack(anchor="w", pady=(self.px(2), self.px(2)))
                head.bind("<Button-1>", lambda _e: self._toggle_unknown())
                if self.unknown_open:
                    for entry in unknown:
                        self._missing_entry(parent, entry, style.muted, style.muted, "normal", indent=self.px(8))
        bonus = [m for m in char.milestones if m[1] == "bonus"]
        if bonus:
            self._bonus_list(parent, char, bonus)

    def _missing_entry(self, parent, entry, head_color, text_color, weight, indent=0):
        more = f"  (noch {entry['remaining']})" if entry["remaining"] > 1 else ""
        self.label(parent, f"{entry['act']} · {entry['area']}", head_color, 9, weight, wraplength=self.px(270),
                   justify="left").pack(anchor="w", padx=(indent, 0))
        self.label(parent, f"{entry['objective']} → {entry['reward']}{more}", text_color, 8,
                   wraplength=self.px(260), justify="left").pack(anchor="w", padx=(indent + self.px(10), 0),
                                                                 pady=(0, self.px(3)))

    def _toggle_unknown(self):
        self.unknown_open = not self.unknown_open
        self.redraw(keep_scroll=True)

    def _endgame_left(self, parent, char):
        TabBar(parent, self.style, [Tab("stats", "Statistik"), Tab("milestones", "Bosse & Meilensteine")],
               self.side if self.side in ("stats", "milestones") else "stats", lambda key: self._set(side=key),
               look="panel", size=9).pack(fill="x", padx=(0, self.px(10)), pady=(self.px(10), self.px(2)))
        if self.side == "milestones":
            # No "Begegnung" lines (a boss voice in an arena): they only filled the list (user's call).
            endgame = [m for m in char.milestones if m[1] in ("first_map", "pinnacle", "level80", "level90", "level100")]
            self._milestones(parent, char, endgame, "Bosse und Meilensteine")
        else:
            self._overviews(parent, char)

    # -- right: the details ------------------------------------------------------------------------------------
    def _campaign_right(self, parent, char):
        segments = [key for key in CAMPAIGN if key in char.segments]
        if self.segment not in segments:
            self.segment = segments[-1] if segments else None
        if not segments:
            self.label(parent, "Noch keine Kampagnengebiete.", self.muted(), 9).pack(padx=self.px(12), pady=self.px(12))
            return
        TabBar(parent, self.style, [Tab(key, SEGMENT_LABELS[key][self.app.language == "en"]) for key in segments],
               self.segment, lambda key: self._set(segment=key), look="panel").pack(
            fill="x", padx=self.px(10), pady=(self.px(8), self.px(2)))
        label = SEGMENT_LABELS[self.segment][self.app.language == "en"]
        self._details(parent, char, self.segment, f"Gesamtzeit {label}")

    def _endgame_right(self, parent, char):
        runs = sum(entry[0] for entry in char.endgame["kind"].values())
        self._details(parent, char, "endgame", "Gesamtzeit Endgame", f"{runs} Läufe")

    def _details(self, parent, char, key, caption, extra=""):
        """The part's time (total, then active and passive) and its areas; the switches sit in the table's head."""
        stats = char.segments[key]
        reached = next((ts for ts, kind, _ in char.milestones if kind == f"start:{key}"), None)
        done = next((ts for ts, kind, _ in char.milestones if kind == f"done:{key}"), None)
        note = ""
        if reached:
            note = f"{datetime.fromtimestamp(reached):%d.%m. %H:%M}"
            note += f" bis {datetime.fromtimestamp(done):%d.%m. %H:%M}" if done else " bis heute"
        if extra:
            note = f"{note}  ·  {extra}" if note else extra
        StatBlock(parent, self.style, short(stats.active + stats.passive), caption,
                  parts=[(f"⚔ {short(stats.active)} aktiv", ACTIVE), (f"⌂ {short(stats.passive)} passiv", PASSIVE),
                         deaths_part(stats)],
                  note=note, size=18).pack(anchor="w", padx=self.px(12), pady=(self.px(10), 0))
        order = self.app.prefs.get("playtime_view") == "order"
        head = Section(parent, self.style, "AUFENTHALTE" if order else "GEBIETE")
        head.pack(fill="x", padx=self.px(10), pady=(self.px(10), self.px(4)))
        Switch(head, self.style, [("sum", "Σ Summe"), ("order", "↓ Verlauf")], "order" if order else "sum",
               self._view).pack(side="right")
        # Towns, hideouts and hubs can be hidden; the passive total above stays.
        show_towns = self.app.prefs.get("playtime_show_towns", True) is not False
        Check(head, self.style, "⌂ Städte/Verstecke", show_towns, self._show_towns, color=PASSIVE).pack(
            side="right", padx=(0, self.px(8)))
        area = self.scroll_area(parent, "table", stretch=False, pad_left=self.px(10))
        area.pack(fill="both", expand=True)
        self._areas(area.inner, stats, show_towns, order)
        area.fit(max_height=max(self.px(200), self.room - self.px(150)))

    def _areas(self, parent, stats, show_towns, order):
        """"Summe": every area once, summed over all its visits; "Verlauf": every stay on its own line, newest
        first. Towns, hideouts and hubs in blue with their passive time."""
        theme = self.theme

        def wanted(area_id):
            return show_towns or not is_passive(area_id)

        if order:
            self._stays(parent, [stay for stay in reversed(stats.stays) if wanted(stay[2])], show_towns)
            return
        rows = sorted(((name, area) for name, area in stats.areas.items() if wanted(area.area_id)),
                      key=lambda kv: -(kv[1].active + kv[1].passive))
        if not rows:
            self.label(parent, "Keine Gebiete.", self.muted(), 9).pack(anchor="w")
            return
        towns = {name for name, area in rows if is_passive(area.area_id)}
        uniques = {name for name, area in rows if unique_map(area.area_id)}

        def name_color(values):
            return PASSIVE if values[0] in towns else UNIQUE if values[0] in uniques else theme.text

        if show_towns:
            values = [(name, area.level or "", area.visits, short(area.active) if area.active else "–",
                       short(area.passive) if area.passive else "–", area.deaths or "") for name, area in rows]
            self._table(parent, ("Gebiet", "Stufe", "Besuche", "⚔ aktiv", "⌂ passiv", "☠"), values,
                        heat=(3, [0 if name in towns else area.active for name, area in rows]),
                        colors={0: name_color, 5: DEATH})
        else:   # no towns, so no passive column either
            values = [(name, area.level or "", area.visits, short(area.active) if area.active else "–",
                       area.deaths or "") for name, area in rows]
            self._table(parent, ("Gebiet", "Stufe", "Besuche", "⚔ aktiv", "☠"), values,
                        heat=(3, [area.active for _, area in rows]), colors={0: name_color, 4: DEATH})

    def _stays(self, parent, stays, show_towns):
        """Verlauf: each stay with the time it began, newest first; every stay kept (the endgame keeps its last 200)."""
        if not stays:
            self.label(parent, "Keine Aufenthalte mit diesem Filter.", self.muted(), 9).pack(anchor="w")
            return
        shown = stays
        towns = {index for index, stay in enumerate(shown) if is_passive(stay[2])}
        names = [f"{datetime.fromtimestamp(stay[0]):%d.%m. %H:%M}  {stay[1]}" for stay in shown]
        colours = {name: PASSIVE if i in towns else UNIQUE if unique_map(shown[i][2]) else self.theme.text
                   for i, name in enumerate(names)}
        if show_towns:
            values = [(names[i], stay[3] or "", short(stay[4]) if stay[4] else "–", short(stay[5]) if stay[5] else "–",
                       stay[6] or "") for i, stay in enumerate(shown)]
            self._table(parent, ("Aufenthalt", "Stufe", "⚔ aktiv", "⌂ passiv", "☠"), values,
                        heat=(2, [0 if i in towns else stay[4] for i, stay in enumerate(shown)]),
                        colors={0: lambda v: colours[v[0]], 4: DEATH})
        else:
            values = [(names[i], stay[3] or "", short(stay[4]) if stay[4] else "–", stay[6] or "")
                      for i, stay in enumerate(shown)]
            self._table(parent, ("Aufenthalt", "Stufe", "⚔ aktiv", "☠"), values,
                        heat=(2, [stay[4] for stay in shown]), colors={0: lambda v: colours[v[0]], 3: DEATH})

    def _view(self, mode):
        self.app.save_preferences(playtime_view=mode)
        self.redraw()

    def _show_towns(self, shown):
        self.app.save_preferences(playtime_show_towns=bool(shown))
        self.redraw()

    # -- endgame statistics ----------------------------------------------------------------------------------
    def _overviews(self, parent, char):
        totals = char.endgame

        def block(title, entries, label):
            if not entries:
                return
            self._section(parent, title)
            average = [entry[1] / entry[0] if entry[0] else 0 for _, entry in entries]
            values = [(label(name), entry[0], short(entry[1] / entry[0]) if entry[0] else "–", entry[2] or "")
                      for name, entry in entries]
            self._table(parent, ("", "Läufe", "Ø Zeit", "☠"), values, heat=(2, average), colors={3: DEATH})

        block("Nach Art", [(k, v) for k, v in totals["kind"].items()], lambda kind: RUN_KINDS[kind][0])
        levels = sorted(totals["level"].items(), key=lambda kv: -kv[0])
        block("Maps nach Gebietsstufe", levels, lambda level: f"Stufe {level}")
        mechanics = sorted(totals["mechanic"].items(), key=lambda kv: -kv[1][0])
        block("Liga-Gebiete", [m for m in mechanics if mechanic_group(m[0]) == "league"], str)
        block("Prüfungen", [m for m in mechanics if mechanic_group(m[0]) == "trial"], str)
        block("Quest-Gebiete", [m for m in mechanics if mechanic_group(m[0]) == "quest"], str)

    # -- milestones ---------------------------------------------------------------------------------------
    def _milestones(self, parent, char, milestones, title):
        """Each milestone with the play time it was reached at (active + passive, no AFK); the date is secondary."""
        theme = self.theme

        def played(ts, kind):
            seconds = char.played_at.get((ts, kind))
            return stamp(seconds) if seconds is not None else "–"

        main = [m for m in milestones if m[1] != "bonus"]
        bonus = [m for m in milestones if m[1] == "bonus"]
        self._section(parent, title)
        grid = tk.Frame(parent, bg=theme.panel)
        grid.pack(fill="x", padx=(0, self.px(10)))
        for row, (ts, kind, text) in enumerate(main):
            icon = MILESTONE_ICONS.get(kind.rstrip("0123456789"), "✔" if kind.startswith("done:") else "•")
            strong = kind.startswith("done:") or kind == "pinnacle"
            color = ACTIVE if kind == "pinnacle" else theme.text
            self.label(grid, played(ts, kind), ACTIVE if strong else theme.text, 9, "bold", anchor="ne").grid(
                row=row, column=0, sticky="ne")
            self.label(grid, f"{icon} {text}  ·  {datetime.fromtimestamp(ts):%d.%m.}", color, 9,
                       "bold" if strong else "normal", anchor="w", justify="left", wraplength=self.px(200)).grid(
                row=row, column=1, sticky="w", padx=(self.px(4), 0))
        if bonus:
            self._bonus_list(parent, char, bonus)

    def _bonus_list(self, parent, char, bonus):
        """Skill points (from quests) in their own colour; other bonuses with the item or place they came from (the
        log only names where the item was used)."""
        from poe2_bonus_items import item_for, skill_points

        def played(ts, kind):
            seconds = char.played_at.get((ts, kind))
            return stamp(seconds) if seconds is not None else "–"

        visited = [(stay[0], stay[1]) for segment in char.segments.values() for stay in segment.stays]
        self._section(parent, f"Erhalten ({len(bonus)})")
        for ts, kind, text in bonus:
            points = skill_points(text)
            source = "" if points else item_for(text, ts, visited)
            self.label(parent, f"{played(ts, kind)}  {'◆' if points else '✚'} {text}"
                       + (f"  ({source})" if source else ""), POINTS if points else ACTIVE, 8,
                       wraplength=self.px(270), justify="left").pack(anchor="w")
