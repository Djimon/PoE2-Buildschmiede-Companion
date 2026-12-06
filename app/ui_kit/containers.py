"""Level 4 of the kit: containers that arrange content (scroll area, two panes, sections, stat blocks, cards).

All of them are frames: build the content into them (`.inner`, `.left` / `.right`, the section itself) and place
them like any widget.
"""

from __future__ import annotations

import tkinter as tk
import weakref

from .primitives import rule, text
from .scrollbar import ThemeScrollbar

# -- mouse wheel -----------------------------------------------------------------------------------------------
# One handler for all scroll areas: it scrolls the area under the mouse pointer, whichever widget inside it the
# pointer is on. (Binding the wheel per widget misses rows added later; binding it globally on enter/leave of the
# canvas loses it when the pointer moves onto a row.) Linux reports the wheel as buttons 4 and 5.
_AREAS = weakref.WeakSet()
_INSTALLED = weakref.WeakSet()


def _wheel(event):
    try:
        widget = event.widget.winfo_containing(event.x_root, event.y_root)
    except (tk.TclError, AttributeError, KeyError):
        return
    steps = -1 if getattr(event, "num", None) == 4 else 1 if getattr(event, "num", None) == 5 else \
        (-1 if event.delta > 0 else 1)
    while widget is not None:
        if widget in _AREAS:
            widget.scroll(steps)
            return
        widget = widget.master


def _install(root):
    if root in _INSTALLED:
        return
    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.bind_all(sequence, _wheel, add="+")
    _INSTALLED.add(root)


class ScrollArea(tk.Frame):
    """A vertically scrolling area with the themed scrollbar. Build the content into `.inner`.

    width/height: the visible size (None: as the content, see fit()); stretch: the content takes the visible width;
    pad_left: space between the area's left edge and the content; bar_width: the scrollbar (it stays invisible but
    keeps its place while everything fits)."""

    def __init__(self, parent, style, *, width=None, height=None, stretch=True, pad_left=0, bar_width=8, bg=None):
        background = bg or style.panel
        super().__init__(parent, bg=background)
        size = {key: value for key, value in (("width", width), ("height", height)) if value is not None}
        self.canvas = tk.Canvas(self, bg=background, highlightthickness=0, bd=0, **size)
        self.bar = ThemeScrollbar(self, style.theme, self.canvas.yview, width=style.px(bar_width))
        self.inner = tk.Frame(self.canvas, bg=background)
        self._window = self.canvas.create_window(0, 0, anchor="nw", window=self.inner)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        if stretch:
            self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._window, width=e.width))
        self.canvas.pack(side="left", fill="both", expand=True, padx=(pad_left, 0))
        self.bar.pack(side="right", fill="y")
        _AREAS.add(self)
        _install(self._root())

    def scroll(self, steps):
        if self.bar.needed():
            self.canvas.yview_scroll(steps, "units")

    def position(self):
        return self.canvas.yview()[0]

    def restore(self, position):
        if position:
            self.canvas.update_idletasks()
            self.canvas.yview_moveto(position)

    def fit(self, max_height=None, max_width=None):
        """Size the visible area to the content, at most max_height / max_width (then it scrolls)."""
        self.inner.update_idletasks()
        width, height = self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()
        self.canvas.configure(width=min(width, max_width or width), height=min(height, max_height or height),
                              scrollregion=(0, 0, width, height))


class Split(tk.Frame):
    """Two panes: main information `.left`, details `.right`, a divider between them.
    orientation "vertical" stacks them into one column (then `.left` and `.right` are the same frame)."""

    def __init__(self, parent, style, *, orientation="horizontal", left_width=300, right_width=470, divider=True,
                 bg=None):
        background = bg or style.panel
        super().__init__(parent, bg=background)
        if orientation == "horizontal":
            self.left = tk.Frame(self, bg=background, width=style.px(left_width))
            self.left.pack(side="left", fill="y")
            if divider:
                rule(self, style, vertical=True).pack(side="left", fill="y")
            self.right = tk.Frame(self, bg=background, width=style.px(right_width))
            self.right.pack(side="left", fill="both", expand=True)
        else:
            self.left = self.right = tk.Frame(self, bg=background, width=style.px(right_width))
            self.left.pack(fill="both", expand=True)


class Section(tk.Frame):
    """A section title (accent, small caps style). line=True draws a rule after the title; widgets packed into the
    section with side="right" become its actions (a toggle, a count ...)."""

    def __init__(self, parent, style, title, *, line=True, size=8, color="accent", pad=4, bg=None):
        super().__init__(parent, bg=bg or parent.cget("bg"))
        self.title = text(self, style, title, color, size, "bold", heading=True)
        if line:
            self.title.pack(side="left", padx=style.px(pad))
            rule(self, style).pack(side="left", fill="x", expand=True, padx=style.px(pad))
        else:
            self.title.pack(side="left")


class StatBlock(tk.Frame):
    """A headline number with its caption and parts beneath: "5:19 h  Gesamtzeit Akt 4", then "⚔ 2:17 h  ⌂ 3:02 h".
    parts: [(text, colour token or value), ...]; note: a small muted line at the end."""

    def __init__(self, parent, style, value, caption="", *, parts=(), note="", color="accent", size=16, bg=None):
        super().__init__(parent, bg=bg or parent.cget("bg"))
        head = tk.Frame(self, bg=self.cget("bg"))
        head.pack(anchor="w")
        text(head, style, value, color, size, "bold", heading=True).pack(side="left")
        if caption:
            text(head, style, caption, "muted", 9).pack(side="left", padx=(style.px(8), 0), pady=(style.px(4), 0))
        if parts:
            line = tk.Frame(self, bg=self.cget("bg"))
            line.pack(anchor="w")
            for index, (part, part_color) in enumerate(parts):
                text(line, style, part, part_color, 10, "bold").pack(side="left", padx=(0 if index == 0 else
                                                                                       style.px(12), 0))
        if note:
            text(self, style, note, "muted", 8).pack(anchor="w")


class Card(tk.Frame):
    """A recessed box with a thin border (item card, verdict banner …); border/fill are tokens or colours."""

    def __init__(self, parent, style, *, border="edge", fill="card", thickness=1):
        super().__init__(parent, bg=style.color(fill), highlightthickness=thickness,
                         highlightbackground=style.color(border), highlightcolor=style.color(border))
