"""A slim scrollbar in the overlay's colours.

Tk's own scrollbar on Windows is the native grey one and ignores colours. This one is a small canvas: the thumb in
the theme's colours, the track in the panel colour. While everything fits, nothing is drawn, so it stays invisible
but keeps its place (the layout does not jump when a list grows long enough to scroll).
"""

from __future__ import annotations

import tkinter as tk

from poe2_overlay_theme_art import mix_color


class ThemeScrollbar(tk.Canvas):
    """Vertical scrollbar: pass `command=canvas.yview` and set the canvas's `yscrollcommand` to `bar.set`."""

    def __init__(self, parent, theme, command, width=8):
        super().__init__(parent, width=width, bg=theme.panel, highlightthickness=0, bd=0, cursor="arrow")
        self.command = command
        self.first, self.last = 0.0, 1.0
        self.thumb = mix_color(theme.panel, theme.text, 0.28)
        self.thumb_hot = mix_color(theme.panel, theme.accent, 0.7)
        self.hot = False
        self._grab = None            # pointer offset inside the thumb while dragging
        self.bind("<Configure>", lambda _e: self._paint())
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_grab", None))

    def needed(self):
        return self.first > 0.0 or self.last < 1.0

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._paint()

    def _span(self):
        height = max(1, self.winfo_height())
        top, bottom = self.first * height, self.last * height
        if bottom - top < 24:                  # a minimum size to grab
            middle = (top + bottom) / 2
            top, bottom = max(0, middle - 12), min(height, middle + 12)
        return top, bottom, height

    def _paint(self):
        self.delete("all")
        if not self.needed():
            return
        top, bottom, _ = self._span()
        width = int(self.cget("width"))
        inset = 2
        color = self.thumb_hot if self.hot or self._grab is not None else self.thumb
        radius = (width - 2 * inset) / 2
        left, right = inset, width - inset
        # a rounded bar: two half circles and a rectangle
        self.create_oval(left, top, right, top + 2 * radius, fill=color, outline=color)
        self.create_oval(left, bottom - 2 * radius, right, bottom, fill=color, outline=color)
        self.create_rectangle(left, top + radius, right, bottom - radius, fill=color, outline=color)

    def _hover(self, hot):
        self.hot = hot
        self._paint()

    def _press(self, event):
        if not self.needed():
            return
        top, bottom, height = self._span()
        if top <= event.y <= bottom:
            self._grab = event.y - top
        else:                                  # a click on the track: jump a page that way
            self.command("scroll", -1 if event.y < top else 1, "pages")
        self._paint()

    def _drag(self, event):
        if self._grab is None:
            return
        _, _, height = self._span()
        self.command("moveto", max(0.0, (event.y - self._grab) / height))
