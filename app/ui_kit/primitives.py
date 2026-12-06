"""Level 2 of the kit: single widgets and behaviours every control is made of.

Functions here return widgets that are not placed yet: the caller packs or grids them, so the pieces combine freely.
"""

from __future__ import annotations

import tkinter as tk


def text(parent, style, value, color=None, size=9, weight="normal", heading=False, bg=None, **options):
    """A label in the theme's font; `color` is a token or a colour value, the background follows the parent."""
    return tk.Label(parent, text=value, fg=style.color(color) or style.text, bg=bg or parent.cget("bg"),
                    font=style.font(size, weight, heading), **options)


def rule(parent, style, *, color="edge", thickness=1, vertical=False):
    """A thin line; pack it with fill="x" (or fill="y" when vertical)."""
    size = {"width": thickness} if vertical else {"height": thickness}
    return tk.Frame(parent, bg=style.color(color), **size)


def clickable(widgets, command, cursor="hand2"):
    """One command for a group of widgets that form one control (a tab of frame + labels ...)."""
    for widget in widgets:
        widget.bind("<Button-1>", lambda _e: command())
        if cursor is not None:
            widget.configure(cursor=cursor)


def hover(widgets, normal, hot, *, option="bg"):
    """Change one colour option of a group of widgets while the mouse is over any of them."""
    def paint(color):
        for widget in widgets:
            try:
                widget.configure(**{option: color})
            except tk.TclError:          # destroyed while the pointer was on it
                pass

    for widget in widgets:
        widget.bind("<Enter>", lambda _e: paint(hot), add="+")
        widget.bind("<Leave>", lambda _e: paint(normal), add="+")


def tooltip(widget, style, message):
    """A small themed box under the widget while the mouse is over it. `message` may be a callable (lazy text)."""
    tip = {}

    def show(_event):
        content = message() if callable(message) else message
        if not content:
            return
        top = tk.Toplevel(widget.winfo_toplevel())
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        tk.Label(top, text=content, bg=style.panel, fg=style.text, font=style.font(8), justify="left",
                 highlightthickness=1, highlightbackground=style.edge, padx=6, pady=3).pack()
        top.geometry(f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 2}")
        tip["top"] = top

    def hide(_event):
        if tip.get("top"):
            tip.pop("top").destroy()

    widget.bind("<Enter>", show, add="+")
    widget.bind("<Leave>", hide, add="+")
    widget.bind("<Destroy>", hide, add="+")
