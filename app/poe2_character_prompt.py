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
from poe2_playtime import SEGMENT_LABELS, _last_segment
from ui_kit import Action, Button, Card, Select, ToolWindow

NEW = ""                      # the "new character" choice
LOGIN_TIMEOUT_MS = 90_000     # the small question disappears on its own; the proposal then stays


def class_art(ascendancy):
    """The picture for what the log calls the character's class: after the ascendancy its ascendancy's picture,
    before it (or if there is no picture for it) the base class's."""
    name = (ascendancy or "").strip()
    if not name:
        return None
    base = name
    try:
        from poe2_game_build import interchange_ids
        base = next((base for base, ascendant in interchange_ids()["ascendancies"].values()
                     if ascendant.casefold() == name.casefold()), name)
    except Exception:
        pass
    if base.casefold() != name.casefold() and _has_art(f"art/tree/{_slug(name)}.webp"):
        return f"art/tree/{_slug(name)}.webp"
    return f"art/classes/{base.casefold()}.webp"


def _slug(name):
    return name.casefold().replace(" ", "-")


def _has_art(ref):
    try:
        from poe2_build_art import _pack
        return ref in _pack()[1]["refs"]
    except Exception:
        return False


def portrait(master, ref, size):
    """The picture as a PhotoImage. Ascendancy pictures are kept almost transparent in the art pack (the website
    lays them faintly under the ascendancy tree); as a portrait they are shown fully opaque."""
    if not ref or not ref.startswith("art/tree/"):
        return build_icon(master, ref, size)
    root = master._root()
    cache = root.__dict__.setdefault("_poe2_portraits", {})
    if (ref, size) not in cache:
        try:
            from poe2_build_art import _pack, _pixels, _png, _resize
            images = _pixels(_pack()[1]["refs"][ref], _pack)
            source = max(images)
            pixels = bytearray(images[source])
            peak = max(pixels[3::4]) or 1
            pixels[3::4] = bytes(min(255, value * 255 // peak) for value in pixels[3::4])
            if source != size:
                pixels = _resize(memoryview(pixels), source, size)
            cache[(ref, size)] = tk.PhotoImage(master=root, data=_png(pixels, size), format="png")
        except Exception:               # the art pack's format changed: the plain picture, faint as it is
            return build_icon(master, ref, size)
    return cache[(ref, size)]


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
        image = self._picture(char.ascendancy if char else "", self.px(84 if big else 56))
        tk.Label(card, image=image, text="" if image else "?", bg=card.cget("bg"), fg=style.muted,
                 font=style.font(20, "bold"), width=self.px(84 if big else 56) if image else 4,
                 height=self.px(84 if big else 56) if image else 2).pack(padx=self.px(3), pady=self.px(3))
        info = tk.Frame(body, bg=style.panel)
        info.pack(side="left", fill="both", expand=True, padx=(self.px(12), 0))
        if char is None:
            self.label(info, "Neuer Charakter", style.accent, 14 if big else 12, "bold", heading=True).pack(anchor="w")
            self.label(info, "Die Zeit wird gehalten, bis der erste Level-up seinen Namen zeigt.", style.muted, 9,
                       wraplength=self.px(300), justify="left").pack(anchor="w", pady=(self.px(2), 0))
        else:
            self.label(info, char.name, style.accent, 14 if big else 12, "bold", heading=True).pack(anchor="w")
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
        options = [(name, name) for name in names] + [(NEW, "＋ Neuer Charakter")]
        side = tk.Frame(body, bg=style.panel)
        side.pack(side="right", anchor="n", padx=(self.px(14), 0))
        Select(side, style, options, self.choice, self._pick).pack(anchor="e")
        Button(side, style, "✓  Ja, weiter", self._confirm, tone="good").pack(anchor="e", pady=(self.px(10), 0))
        if big:
            self.label(outer, "Das Spiel-Log nennt deinen Charakter erst beim nächsten Level-up. Mit deiner Bestätigung "
                       "zählt ab diesem Login jede Map für den richtigen. Ändern: Rechtsklick auf die Timer.",
                       style.muted, 8, wraplength=self.px(520), justify="left").pack(
                anchor="w", padx=self.px(14), pady=(0, self.px(10)))

    def _picture(self, ascendancy, size):
        ref = class_art(ascendancy)
        image = portrait(self.win, ref, size) if ref else None
        if image is not None:
            self.images.append(image)
        return image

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
