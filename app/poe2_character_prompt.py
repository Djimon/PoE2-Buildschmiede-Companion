"""Who plays? The play time's safety net against the wrong character.

The game log names a character only when it levels up, dies or gets a bonus; above level 90 a level-up can take
hours. So the companion asks: at its start (a start screen with the last character) and after every login it sees
in the log (a small question next to the timers). The answer is bound to that login and kept; until the log says
otherwise (a level-up of another name), every area from that login on counts for the confirmed character.
No answer: the proposed character counts, as before; the choice can be corrected later from the timers' menu.
"""

from __future__ import annotations

from datetime import datetime
import os
import sys
import tkinter as tk

from poe2_build_art import build_icon
import poe2_class_symbols as classes
from poe2_playtime import SEGMENT_LABELS, _last_segment
from ui_kit import Action, Button, Card, IconButton, Select, ToolWindow

NEW = ""                      # the "new character" choice
ORIGINAL_OPTIONS = "Original-Optionen (Layout, Design) …"
LOGIN_TIMEOUT_MS = 90_000     # the small question disappears on its own; the proposal then stays


def add_tool_entries(menu, app):
    """The tools' switches in a menu (the gear here, the timers' right click): the original overlay, the bonus
    hint, quitting. Only where the tools run as their own program."""
    original = getattr(app, "original", None)
    if original is None:
        return
    shown = tk.BooleanVar(menu, original.running() or app.prefs.get("original_overlay") is True)
    menu.add_checkbutton(label="Original-Overlay (Kampagnen-Guide) dazu", variable=shown,
                         command=lambda: original.set(shown.get()))
    hint = tk.BooleanVar(menu, app.prefs.get("bonus_hint", True) is not False)
    menu.add_checkbutton(label="Hinweis bei dauerhaften Boni", variable=hint,
                         command=lambda: app.save_preferences(bonus_hint=hint.get()))
    examples = tk.BooleanVar(menu, app.prefs.get("example_builds") is True)
    menu.add_checkbutton(label="Beispiel-Builds der Buildschmiede anzeigen", variable=examples,
                         command=lambda: app.save_preferences(example_builds=examples.get()))
    if hasattr(original, "open_options"):           # until the tools have options of their own
        menu.add_command(label=ORIGINAL_OPTIONS, command=original.open_options)
    menu.add_separator()
    menu.add_command(label="Werkzeuge beenden", command=app.quit)
    menu._variables = (shown, hint, examples)   # keep the variables alive as long as the menu


def tool_menu(app, widget):
    theme = app.theme
    menu = tk.Menu(widget, tearoff=False, bg=theme.panel, fg=theme.text, activebackground=theme.active,
                   activeforeground=theme.accent, selectcolor=theme.accent)
    add_tool_entries(menu, app)
    menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())


def duration(seconds):
    minutes = int(seconds // 60)
    return f"{minutes // 60}:{minutes % 60:02d} h" if minutes >= 60 else f"{minutes} min"


class CharacterPrompt(ToolWindow):
    """mode "start": the start screen, centred; mode "login": a compact question below the timers."""

    def __init__(self, app, live, *, mode="start", anchor=None, on_close=None):
        super().__init__(app)
        self.live = live
        self.mode = mode
        self.anchor = anchor                  # the timers' window: the login question appears below it
        self.on_close = on_close
        self.choice = live.proposal()
        self.choice = NEW if self.choice is None else self.choice
        self.images = []
        self.job = None

    def show(self):
        def present():
            self.redraw()
            if self.mode == "login" and self.anchor is not None and self.anchor.winfo_viewable():
                self.win.update_idletasks()
                self.win.geometry(f"+{self.anchor.winfo_x()}+{self.anchor.winfo_y() + self.anchor.winfo_height() + 6}")
                self.win.deiconify()
                self.win.lift()
            else:
                self.place_top_center(110)
        _keep_game_focus(present, self.win)
        if self.mode == "login":
            self.job = self.app.root.after(LOGIN_TIMEOUT_MS, self.close)

    def close(self):
        if self.job is not None:
            try:
                self.app.root.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        super().close()
        if self.on_close is not None:
            self.on_close(self)

    # -- content ---------------------------------------------------------------------------------------------
    def build(self):
        style = self.style
        self.images = []
        outer = self.frame()
        title = "⏱ Mit welchem Charakter spielst du?" if self.mode == "start" else "⏱ Neuer Login: wer spielt?"
        self.titlebar(outer, title=title, actions=[Action("✕", self.close, tip="Später: der Vorschlag zählt")])
        body = tk.Frame(outer, bg=style.panel)
        body.pack(fill="both", expand=True, padx=self.px(14), pady=self.px(12))
        characters = self.live.characters()
        char = characters.get(self.choice) if self.choice else None
        big = self.mode == "start"
        card = Card(body, style)
        card.pack(side="left", anchor="n")
        image = self._picture(char.ascendancy if char else "", big)
        tk.Label(card, image=image, text="" if image else "?", bg=card.cget("bg"), fg=style.muted,
                 font=style.font(20, "bold"), width=4 if image is None else 0,
                 height=2 if image is None else 0).pack(padx=self.px(3), pady=self.px(3))
        info = tk.Frame(body, bg=style.panel)
        info.pack(side="left", fill="both", expand=True, padx=(self.px(12), 0))
        if char is None:
            self.label(info, "Neuer Charakter", style.accent, 14 if big else 12, "bold", heading=True).pack(anchor="w")
            self.label(info, "Die Zeit wird gehalten, bis der erste Level-up seinen Namen zeigt.", style.muted, 9,
                       wraplength=self.px(300), justify="left").pack(anchor="w", pady=(self.px(2), 0))
        else:
            self.label(info, f" {char.name}", style.accent, 14 if big else 12, "bold", heading=True,
                       **self._symbol(char.ascendancy, 24 if big else 16)).pack(anchor="w")
            level = f"Level {char.level}" if char.level else "Level unbekannt"
            self.label(info, f"{char.ascendancy or 'Klasse unbekannt'} · {level}", style.text, 10).pack(anchor="w")
            where = _last_segment(char)
            facts = [f"{duration(char.played)} gespielt"] if char.played else []
            if where:
                facts.append(SEGMENT_LABELS[where][self.app.language == "en"])
            self.label(info, " · ".join(facts), style.muted, 9).pack(anchor="w", pady=(self.px(4), 0))
            if char.last_seen and big:
                self.label(info, f"zuletzt {datetime.fromtimestamp(char.last_seen):%d.%m. %H:%M}", style.muted,
                           8).pack(anchor="w")
        names = sorted((name for name, c in characters.items() if c.last_seen or c.level),
                       key=lambda name: -characters[name].last_seen)
        options = [(name, name, classes.symbol(self.win, characters[name].ascendancy, 16)) for name in names]
        options.append((NEW, "＋ Neuer Charakter"))
        side = tk.Frame(body, bg=style.panel)
        side.pack(side="right", anchor="n", padx=(self.px(14), 0))
        Select(side, style, options, self.choice, self._pick).pack(anchor="e")
        Button(side, style, "✓  Ja, weiter", self._confirm, tone="good").pack(anchor="e", pady=(self.px(10), 0))
        if big:
            foot = tk.Frame(outer, bg=style.panel)
            foot.pack(fill="x", padx=self.px(14), pady=(0, self.px(10)))
            if getattr(self.app, "original", None) is not None:      # the gear: switches of the tools
                gear = IconButton(foot, style, "⚙", lambda: tool_menu(self.app, gear), size=14, padx=2,
                                  tip="Einstellungen: Original-Overlay, Bonus-Hinweis, Beenden")
                gear.pack(side="right", anchor="s")
            self.label(foot, "Das Spiel-Log nennt deinen Charakter erst beim nächsten Level-up. Mit deiner Bestätigung "
                       "zählt ab diesem Login jede Map für den richtigen. Ändern: Rechtsklick auf die Timer.",
                       style.muted, 8, wraplength=self.px(480), justify="left").pack(side="left", anchor="w")

    def _picture(self, ascendancy, big):
        """The portrait: the ascendancy's once ascended, before that the base class's (the round class picture
        while there is no portrait for it)."""
        image = classes.portrait(self.win, ascendancy, small=not big)
        if image is None:
            base = classes.base_class(ascendancy)
            ref = f"art/classes/{base.casefold()}.webp" if base else None
            image = build_icon(self.win, ref, self.px(91 if big else 60)) if ref else None
        if image is not None:
            self.images.append(image)
        return image

    def _symbol(self, ascendancy, height):
        """Label options that put the base class symbol before a name."""
        image = classes.symbol(self.win, ascendancy, self.px(height))
        return {"image": image, "compound": "left"} if image is not None else {}

    def _pick(self, key):
        self.choice = key
        self.redraw()

    def _confirm(self):
        self.live.choose(self.choice)
        self.close()


def _keep_game_focus(show, window):
    """Show a window without taking the keyboard from the game (WASD must keep moving the character)."""
    if sys.platform != "win32":
        show()
        return
    try:
        from poe2_item_capture import WindowsClipboard
        board = WindowsClipboard()
        before = board.foreground()
    except Exception:
        show()
        return
    show()

    def give_back():
        try:
            if before[3] and before[0] != os.getpid() and board.foreground()[0] == os.getpid():
                board.activate(before[3])
        except Exception:
            pass

    window.after(80, give_back)
