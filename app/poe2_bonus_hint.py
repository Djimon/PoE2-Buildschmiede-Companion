"""The permanent-bonus hint as a window of its own (UI kit), independent of the original overlay.

When the character enters a campaign area with a permanent bonus (resistances, life, spirit, skill points …), a
small window lights up below the timers for a few seconds: what to do here for the bonus. The area comes from the
play time's reading of the game log, the bonuses from the campaign route data (server.load_state()).
"""

from __future__ import annotations

import logging
import tkinter as tk

import poe2_variante as variante
from poe2_playtime import is_passive
from ui_kit import Action, ToolWindow

POLL_MS = 1000
BLINK_MS = 280


def area_clues(state, zone):
    """The route clues of an area (the original's matching of area names)."""
    from poe2_standalone_overlay import area_clues as original
    return original(state, zone)


class BonusHint(ToolWindow):
    def __init__(self, app, live):
        super().__init__(app)
        self.live = live
        self.zone = None
        self.text = ""
        self.lit = True
        self.job = None
        self.state = None
        self.app.root.after(POLL_MS, self._poll)

    def enabled(self):
        return self.app.prefs.get("bonus_hint", True) is not False

    def _poll(self):
        try:
            self._check()
        except Exception:
            logging.exception("Bonus-Hinweis fehlgeschlagen.")
        self.app.root.after(POLL_MS, self._poll)

    def _check(self):
        area = self.live.area() if getattr(self.live, "ready", False) else None
        if not area or area[3] in (None, "endgame") or is_passive(area[1]) or area[0] == self.zone:
            return
        self.zone = area[0]
        if not self.enabled():
            return
        if self.state is None:
            import server
            self.state = server.load_state()
        text = variante.bonus_hint(area_clues(self.state, area[0]), self.app.language == "en", area[0])
        if text:
            self.show(text)

    def show(self, text):
        self.text, self.lit = text, True
        self.redraw()
        anchor = getattr(getattr(self.app, "playtime_timers", None), "win", None)
        self.win.update_idletasks()
        if anchor is not None and anchor.winfo_viewable():
            x, y = anchor.winfo_x(), anchor.winfo_y() + anchor.winfo_height() + 6
            self.win.geometry(f"+{x}+{y}")
            self.win.deiconify()
            self.win.lift()
        else:
            self.place_top_center(40)
        self._blink(0)

    def build(self):
        style = self.style
        outer = self.frame()
        self.titlebar(outer, title="✦ Dauerhafter Bonus", actions=[Action("✕", self.close)], line=False)
        fill = style.tint(style.panel, style.color("good"), 0.22 if self.lit else 0.08)
        self.body = tk.Label(outer, text=self.text.split(": ", 1)[-1], fg=style.text, bg=fill,
                             font=style.font(10, "bold"), wraplength=self.px(420), justify="left", anchor="w",
                             padx=self.px(10), pady=self.px(8))
        self.body.pack(fill="x")

    def _blink(self, step):
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job = None
        if not self.alive():
            return
        if step >= variante.BONUS_BLINKS:
            self._paint(True)
            self.job = self.app.root.after(variante.BONUS_HINT_MS, self.close)
            return
        self._paint(step % 2 == 0)
        self.job = self.app.root.after(BLINK_MS, lambda: self._blink(step + 1))

    def _paint(self, lit):
        style = self.style
        try:
            self.body.configure(bg=style.tint(style.panel, style.color("good"), 0.22 if lit else 0.06))
        except tk.TclError:
            pass

    def close(self):
        if self.job is not None:
            try:
                self.app.root.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        try:
            self.win.withdraw()
        except tk.TclError:
            pass
