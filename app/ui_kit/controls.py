"""Level 3 of the kit: controls made of primitives (tabs, switches, checks, buttons, icon buttons, a dropdown).

Tabs are one control with several looks. A look is data (TabLook), so a new kind of tab row is a new entry in
LOOKS, not new code:

    header   tabs in a window's title bar, each its own box, the open one underlined (Crafting | Passt zum Build?)
    panel    equal-width segments over a panel (Dein Build | Alle Mods)
    chips    small tabs in a row, e.g. acts or filters; may wrap onto several lines
    switch   a compact segmented toggle (Σ Summe | ↓ Verlauf)
"""

from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk

from poe2_overlay_controls import FlowRow

from .primitives import clickable, hover, text, tooltip


@dataclass
class Tab:
    key: object
    caption: str
    count: object = None     # shown after the caption ("Alle Mods  29")
    hint: str = ""           # small text in the tab (a hotkey)
    tip: str = ""            # tooltip
    enabled: bool = True


@dataclass(frozen=True)
class TabLook:
    size: int = 10
    heading: bool = True
    weight_on: str = "bold"
    weight_off: str = "bold"
    fill_on: str = "active"          # colour tokens (see Style.color)
    fill_off: str = "control"
    text_on: str = "accent"
    text_off: str = "muted"
    bar: str | None = None           # colour between the tabs (None: the parent's)
    gap: tuple = (0, 1)              # (left, right) space of each tab
    first_gap: tuple | None = None   # the first tab's space, if different
    pad: tuple = (0, 0, 0, 0)        # (left, right, top, bottom) around the caption
    label_pad: tuple = (None, None)  # (x, y) inside the caption label; None keeps Tk's default
    tab_pady: int = 0                # space above and below each tab
    expand: bool = False             # tabs share the full width
    underline: int = 0               # accent line under the open tab (scaled height)
    hover: bool = False
    hint_size: int = 7
    count_sep: str = "  "


LOOKS = {
    "header": TabLook(pad=(10, 10, 4, 2), underline=2, hover=True),
    "panel": TabLook(bar="edge", gap=(1, 0), first_gap=(0, 0), label_pad=(None, 5), expand=True),
    "chips": TabLook(size=10, heading=False, weight_off="normal", fill_on="control", fill_off="panel",
                     gap=(0, 2), label_pad=(8, 3), tab_pady=1),
    "switch": TabLook(size=9, heading=False, weight_off="normal", fill_on="control", fill_off="panel",
                      gap=(0, 0), label_pad=(6, 1)),
}


class TabBar(tk.Frame):
    """A row of tabs. `on_select(key)` is called for a click on a tab that is not open (and enabled).

    look: a name from LOOKS or a TabLook; size overrides the look's font size; prefix puts a small caption in front
    ("Liga"); wrap lets the tabs flow onto more lines when the row gets too narrow."""

    def __init__(self, parent, style, tabs, selected, on_select, *, look="panel", size=None, prefix="",
                 prefix_width=6, wrap=False, bg=None):
        self.look = LOOKS[look] if isinstance(look, str) else look
        if size is not None:
            self.look = TabLook(**{**self.look.__dict__, "size": size})
        background = style.color(self.look.bar) or bg or parent.cget("bg")
        super().__init__(parent, bg=background)
        self.style = style
        self.on_select = on_select
        self.tabs = {}
        holder = self
        if prefix:
            text(self, style, prefix, "muted", 8, "bold", width=prefix_width, anchor="w").pack(side="left")
        if wrap:
            holder = FlowRow(self, bg=background, gap=style.px(2))
            holder.pack(side="left", fill="x", expand=True)
        for index, tab in enumerate(tabs):
            self.tabs[tab.key] = self._tab(holder, tab, tab.key == selected, index == 0, wrap)

    def _tab(self, parent, tab, on, first, wrap):
        style, look = self.style, self.look
        fill = style.color(look.fill_on if on else look.fill_off)
        box = tk.Frame(parent, bg=fill)
        if not wrap:
            gap = look.first_gap if first and look.first_gap is not None else look.gap
            box.pack(side="left", fill="x" if look.expand else "y", expand=look.expand,
                     padx=tuple(style.px(value) for value in gap), pady=style.px(look.tab_pady))
        parts = [box]
        if look.underline:
            line = tk.Frame(box, bg=style.accent if on else fill, height=style.px(look.underline))
            line.pack(side="bottom", fill="x")
            parts.append(line)
        row = tk.Frame(box, bg=fill)
        left, right, top, bottom = (style.px(value) for value in look.pad)
        row.pack(padx=(left, right), pady=(top, bottom))
        parts.append(row)
        caption = tab.caption if tab.count is None else f"{tab.caption}{look.count_sep}{tab.count}"
        color = style.color(look.text_on if on else look.text_off) if tab.enabled else style.faint(0.35, fill)
        padding = {option: style.px(value) for option, value in zip(("padx", "pady"), look.label_pad)
                   if value is not None}
        name = text(row, style, caption, color, look.size, look.weight_on if on else look.weight_off,
                    heading=look.heading, bg=fill, **padding)
        name.pack(side="left")
        parts.append(name)
        if tab.hint:
            hint = text(row, style, tab.hint, style.faint(0.45, fill), look.hint_size, bg=fill)
            hint.pack(side="left", padx=(style.px(6), 0), pady=(style.px(2), 0))
            parts.append(hint)
        if tab.tip:
            tooltip(name, style, tab.tip)
        if not on and tab.enabled:
            clickable(parts, lambda key=tab.key: self.on_select(key))
            if look.hover:
                hover(parts, fill, style.hover(fill))
        return box


def Switch(parent, style, options, selected, on_select, **kwargs):
    """A compact segmented toggle: options = [(key, caption), ...]."""
    return TabBar(parent, style, [Tab(key, caption) for key, caption in options], selected, on_select,
                  look="switch", **kwargs)


class Check(tk.Frame):
    """A themed on/off control with a caption. Looks: "box" (a drawn check box) or "dot" (● / ○ before the text).

    `on_change(new_value)` is called on click; the control does not redraw itself, the window does."""

    def __init__(self, parent, style, caption, value, on_change, *, look="box", size=9, color=None,
                 color_on="accent", bg=None):
        background = bg or parent.cget("bg")
        super().__init__(parent, bg=background)
        on_color = style.color(color_on)
        off_color = style.color(color) or style.muted
        if look == "dot":
            self.label = text(self, style, ("● " if value else "○ ") + caption, on_color if value else off_color, size,
                              bg=background)
            self.label.pack(side="left")
            parts = [self, self.label]
        else:
            box = style.px(12)
            self.mark = tk.Canvas(self, width=box, height=box, bg=background, highlightthickness=0, bd=0)
            fill = on_color if value else style.field
            self.mark.create_rectangle(1, 1, box - 1, box - 1, fill=fill, outline=on_color if value else style.edge)
            if value:
                self.mark.create_line(box * 0.25, box * 0.52, box * 0.43, box * 0.72, box * 0.76, box * 0.3,
                                      fill=style.panel, width=max(2, style.px(2)), capstyle="round")
            self.mark.pack(side="left", padx=(0, style.px(5)))
            self.label = text(self, style, caption, style.color(color) or style.text, size, bg=background)
            self.label.pack(side="left")
            parts = [self, self.mark, self.label]
        clickable(parts, lambda: on_change(not value))


class Button(tk.Label):
    """A text button. look "solid": filled in its tone (the main action, e.g. a green ✓); "ghost": text only.
    tone: a colour token or value ("good", "accent" ...)."""

    def __init__(self, parent, style, caption, command, *, tone="accent", look="solid", size=10, bg=None):
        color = style.color(tone)
        background = bg or parent.cget("bg")
        if look == "solid":
            fill, hot = style.tint(style.control, color, 0.3), style.tint(style.control, color, 0.48)
            super().__init__(parent, text=caption, fg=style.text, bg=fill, font=style.font(size, "bold"),
                             padx=style.px(14), pady=style.px(5), cursor="hand2", highlightthickness=1,
                             highlightbackground=color, highlightcolor=color)
            hover([self], fill, hot)
        else:
            super().__init__(parent, text=caption, fg=color, bg=background, font=style.font(size, "bold"),
                             padx=style.px(6), pady=style.px(3), cursor="hand2")
            hover([self], color, style.text, option="fg")
        self.bind("<Button-1>", lambda _e: command())


class IconButton(tk.Label):
    """A glyph button for title bars and tool rows (✕ ⟳ ⇅ …); lights up under the mouse."""

    def __init__(self, parent, style, glyph, command, *, tip="", size=11, padx=8, color="muted", bg=None):
        super().__init__(parent, text=glyph, fg=style.color(color), bg=bg or parent.cget("bg"),
                         font=style.font(size), padx=style.px(padx), cursor="hand2")
        self.bind("<Button-1>", lambda _e: command())
        hover([self], style.color(color), style.text, option="fg")
        if tip:
            tooltip(self, style, tip)


class Select(tk.Label):
    """A themed dropdown: shows the chosen caption with ▾, a click opens a themed menu of the options.
    options: (key, caption) or (key, caption, image) — the image (a PhotoImage) stands before the caption, in the
    menu and in the field. placeholder: the field's text while nothing is selected."""

    def __init__(self, parent, style, options, selected, on_select, *, size=9, placeholder="", bg=None):
        background = bg or parent.cget("bg")
        self.options = [tuple(option) + (None,) * (3 - len(option)) for option in options]
        caption, image = next(((caption, image) for key, caption, image in self.options if key == selected),
                              (placeholder or str(selected or ""), None))
        super().__init__(parent, text=(" " if image is not None else "") + f"{caption}  ▾", fg=style.text,
                         bg=background, font=style.font(size),
                         padx=style.px(6), pady=style.px(2), cursor="hand2",
                         **({"image": image, "compound": "left"} if image is not None else {}))
        self.style, self.on_select = style, on_select
        self.bind("<Button-1>", lambda _e: self._open())
        hover([self], background, style.hover(background))

    def _open(self):
        style = self.style
        menu = tk.Menu(self, tearoff=False, bg=style.panel, fg=style.text, activebackground=style.active,
                       activeforeground=style.accent, font=style.font(9), bd=0)
        for key, caption, image in self.options:
            # Not from inside the menu's own callback: the redraw may replace the window that owns the menu.
            extra = {"image": image, "compound": "left"} if image is not None else {}
            menu.add_command(label=f" {caption}" if image is not None else caption, **extra,
                             command=lambda key=key: self._root().after_idle(lambda: self.on_select(key)))
        menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())


@dataclass
class Action:
    """A title bar action: glyph, command, tooltip, horizontal padding."""
    glyph: str
    command: object
    tip: str = ""
    padx: int = 8
