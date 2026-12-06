"""Level 5 of the kit: a tool window of the overlay (crafting check, play time analysis, …).

A borderless, always-on-top window with a title bar (title or tabs, actions, dragging), drawn without flicker:
while it is on screen, the next state is built into a second window off screen and then swapped in. Subclasses
implement build() and call redraw() whenever their state changed.
"""

from __future__ import annotations

import tkinter as tk

from .controls import Action, IconButton, Tab, TabBar
from .containers import ScrollArea
from .primitives import rule, text, tooltip
from .style import Style

OFFSCREEN = -20000   # where the next frame is drawn before it replaces the visible one


class ToolWindow:
    def __init__(self, app):
        self.app = app
        self.style = Style(app)
        self.layout = self.style.layout
        self.px = self.style.px
        self.win = self._toplevel()
        self.scrolls = {}            # name -> ScrollArea of the current frame (scroll position kept on redraw)
        self._drawing = False
        self._pending = False
        self._drag = None

    # -- to implement --------------------------------------------------------------------------------------
    def build(self):
        """Build the window's content into self.win (a fresh, empty window)."""
        raise NotImplementedError

    # -- shortcuts for content code --------------------------------------------------------------------------
    @property
    def theme(self):
        return self.app.theme

    def font(self, points, weight="normal", heading=False):
        return self.style.font(points, weight, heading)

    def muted(self):
        return self.style.muted

    def label(self, parent, value, fg=None, size=9, weight="normal", heading=False, bg=None, **options):
        return text(parent, self.style, value, fg, size, weight, heading, bg, **options)

    def tooltip(self, widget, message):
        tooltip(widget, self.style, message)

    def scroll_area(self, parent, name="main", **options):
        """A ScrollArea whose position survives redraw(keep_scroll=True) (matched by name)."""
        area = ScrollArea(parent, self.style, **options)
        self.scrolls[name] = area
        return area

    # -- life ------------------------------------------------------------------------------------------------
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

    def visible(self):
        return self.alive() and bool(self.win.winfo_viewable())

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    # -- drawing ---------------------------------------------------------------------------------------------
    def redraw(self, keep_scroll=False):
        """Draw the window. While it is on screen, the next state is drawn into a second window off screen and then
        swapped in: rebuilding the visible one left it blank for a moment on every click."""
        if self._drawing:            # a click that arrived while the next frame was being painted
            self._pending = True
            return
        old = self.win if self.visible() else None
        positions = {name: area.position() for name, area in self.scrolls.items()
                     if keep_scroll and _exists(area)}
        self._drawing = True
        try:
            self.scrolls = {}
            if old is None:
                for child in self.win.winfo_children():
                    child.destroy()
            else:
                self.win = self._toplevel()
            self.build()
            if old is not None:
                self._swap(old, positions)
        finally:
            self._drawing = False
        if self._pending:
            self._pending = False
            self.win.after_idle(self.redraw)

    def _swap(self, old, positions):
        new = self.win
        x, y = old.winfo_x(), old.winfo_y()
        new.geometry(f"+{OFFSCREEN}+{OFFSCREEN}")
        new.deiconify()
        new.update_idletasks()
        for name, position in positions.items():
            if name in self.scrolls:
                self.scrolls[name].restore(position)
        new.update()                 # lets Windows paint the hidden frame completely
        for _ in range(3):           # a late move event of the off-screen step can undo the move back: check
            new.geometry(f"+{x}+{y}")
            new.lift()
            new.update()             # painted at its place, on top of the old one ...
            if (new.winfo_x(), new.winfo_y()) == (x, y):
                break
        old.destroy()                # ... and only then the old one goes

    def frame(self):
        """The window's outer frame: a 1 px edge around the panel. Call at the start of build()."""
        self.win.configure(bg=self.style.edge)
        outer = tk.Frame(self.win, bg=self.style.panel)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        return outer

    # -- title bar -------------------------------------------------------------------------------------------
    def titlebar(self, parent, *, title="", tabs=(), selected=None, on_tab=None, actions=(), line=True):
        """The bar on top: a title or header tabs (Tab objects) on the left, actions (Action objects, the first one
        rightmost) on the right. Returns the bar, so a window can add its own widgets (a dropdown …)."""
        style = self.style
        bar = tk.Frame(parent, bg=style.control)
        bar.pack(fill="x")
        handles = [bar]
        if title:
            caption = text(bar, style, title, "accent", 10, "bold", heading=True, padx=style.px(8), pady=style.px(4))
            caption.pack(side="left")
            handles.append(caption)
        if tabs:
            row = TabBar(bar, style, tabs, selected, on_tab, look="header")
            row.pack(side="left")
            handles.append(row)
        for action in actions:
            IconButton(bar, style, action.glyph, action.command, tip=action.tip, padx=action.padx).pack(side="right")
        for widget in handles:
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
        if line:
            rule(parent, style).pack(fill="x")
        return bar

    def _drag_start(self, event):
        self._drag = (event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            self.win.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    # -- placing ---------------------------------------------------------------------------------------------
    def place_near_pointer(self, gap=28):
        """Next to the mouse pointer, inside the work area of the monitor it is on."""
        self.win.update_idletasks()
        width, height = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        x, y = self.win.winfo_pointerxy()
        left, top, right, bottom = 0, 0, self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        native = getattr(self.app, "native", None)
        if native:
            try:
                area = native.work_area(point=(x, y))
                if area:
                    left, top, right, bottom = area
            except Exception:
                pass
        gap = self.px(gap)
        nx = x + gap if x + gap + width <= right else x - gap - width
        nx = max(left, min(nx, right - width))
        ny = max(top, min(y - self.px(40), bottom - height))
        self.win.geometry(f"+{nx}+{ny}")
        self.win.deiconify()
        self.win.lift()

    def place_top_center(self, top=60):
        """Centred near the top of the main screen, unless the window is already open (then it stays)."""
        self.win.update_idletasks()
        if not self.win.winfo_viewable():
            width = self.win.winfo_reqwidth()
            self.win.geometry(f"+{(self.win.winfo_screenwidth() - width) // 2}+{self.px(top)}")
            self.win.deiconify()
        self.win.lift()


def _exists(widget):
    try:
        return bool(widget.winfo_exists())
    except tk.TclError:
        return False


__all__ = ["ToolWindow", "Action", "Tab", "OFFSCREEN"]
