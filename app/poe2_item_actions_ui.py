"""Clipboard and price-check controls shared by the item cards."""

import tkinter as tk
from collections import Counter
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import ttk
from types import SimpleNamespace
import webbrowser

from poe2_build_art import build_icon
from poe2_build_interchange import _pob_item
from poe2_build_items import RARITY_HEADER, _display_line, item_card, render_item_card
from poe2_item_actions import (TradeOfferError, fetch_trade_offers, item_clipboard_text, market_search_payload,
                               market_trade_bases, market_trade_bounds, market_trade_filters, market_trade_unmatched,
                               market_trade_url,
                               trade_item, trade_league_name, trade_leagues)
from poe2_market import market_unit_art
from poe2_overlay_controls import AutoHideScrollbar, FlowRow


def open_trade_dialog(parent, theme, language, px, app=None, *, listing=None, card=None, existing=None):
    guide = getattr(app, "current", None)
    if getattr(guide, "window", None) is not parent.winfo_toplevel():
        guide = None
    active = guide.lookup_dialog if guide else existing
    if active and active.winfo_exists():
        active.lift()
        active.focus_force()
        return active
    return TradeDialog(parent, listing, theme, language, px, app, card, guide=guide).window


def render_item_actions(parent, gear, theme, language, px, app=None, *, card=None):
    def text(de, en):
        return en if language == "en" else de

    clipboard_text = item_clipboard_text(gear)
    listing = trade_item(gear)
    if not clipboard_text and listing is None:
        return None

    actions = FlowRow(parent, bg=theme.control, gap=px(4))
    field = getattr(theme, "field_color", theme.control)
    active = getattr(theme, "active", theme.control)

    def button(label, command):
        return tk.Button(actions, text=label, command=command, bg=field, fg=theme.text, bd=0, pady=px(3),
                         activebackground=active, activeforeground=theme.text, relief="flat",
                         highlightthickness=1, highlightbackground=theme.control, highlightcolor=theme.accent,
                         cursor="hand2", padx=px(8))

    if clipboard_text:
        copy_label = text("Item kopieren", "Copy item")
        notice = None

        def reset_caption():
            nonlocal notice
            notice = None
            copied.config(text=copy_label)
            actions.reflow()

        def copy():
            nonlocal notice
            try:
                actions.clipboard_clear()
                actions.clipboard_append(clipboard_text)
            except tk.TclError:
                copied.config(text=text("Kopieren fehlgeschlagen", "Copy failed"))
            else:
                copied.config(text=text("Für PoB kopiert", "Copied for PoB"))
            actions.reflow()
            if notice:
                copied.after_cancel(notice)
            notice = copied.after(1400, reset_caption)

        copied = button(copy_label, copy)
        copied.bind("<Destroy>", lambda _: copied.after_cancel(notice) if notice else None)
    if listing:
        def open_dialog():
            actions.trade_dialog = open_trade_dialog(parent, theme, language, px, app, listing=listing, card=card,
                                                     existing=getattr(actions, "trade_dialog", None))

        button(text("Handel …", "Trade …"), open_dialog)
    actions.reflow()
    return actions


class TradeDialog:
    WIDTH = 710
    MIN_VIEWPORT_HEIGHT = 520
    CURRENCIES = (("exalted", "Exalted Orb", "Erhabene Sphäre"),
                  ("divine", "Divine Orb", "Göttliche Sphäre"),
                  ("chaos", "Chaos Orb", "Chaossphäre"),
                  ("annul", "Orb of Annulment", "Sphäre der Annullierung"))

    def __init__(self, parent, listing, theme, language, px, app, card, *, guide=None):
        self.listing, self.card = listing, card
        self.theme, self.language, self.px, self.app = theme, language, px, app
        self.field = getattr(theme, "field_color", theme.control)
        self.active = getattr(theme, "active", theme.control)
        self.edge = getattr(theme, "edge", self.field)
        self.panel = getattr(theme, "panel", theme.control)
        self.family = "Segoe UI"
        self.previous_league = trade_league_name(getattr(app, "prefs", {}).get("item_trade_league"))
        self.league_job = None
        self.request_job = None
        self.generation = 0
        self.league_touched = False
        self.next_cursor = None
        self.preview = None
        self.preview_card = None
        self.filter_rows = []

        owner = parent.winfo_toplevel()
        window = self.window = tk.Toplevel(parent)
        window.withdraw()
        window.title(self.text("Ähnliches Item finden", "Find a similar item") if listing else
                     self.text("Item prüfen", "Check item"))
        if owner.winfo_viewable():
            window.transient(owner)
        if guide:
            window.attributes("-topmost", True)
        window.bind("<Escape>", lambda _: window.destroy())
        window.bind("<Destroy>", self._on_destroy, add="+")
        window.configure(bg=self.panel, highlightthickness=1, highlightbackground=self.edge)
        self._styles()

        tk.Frame(window, bg=theme.accent, height=max(1, px(1))).pack(fill="x")
        header = tk.Frame(window, bg=theme.control, padx=px(14), pady=px(8))
        header.pack(fill="x")
        self._rule(window)
        self._label(header, self.text("Item prüfen", "Check item"), bold=True, points=11).pack(side="left")
        self.change_item = self._button(header, self.text("Item wechseln", "Change item"), self._toggle_import)

        viewport = tk.Frame(window, bg=self.panel)
        viewport.pack(fill="both", expand=True)
        viewport.columnconfigure(0, weight=1)
        viewport.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(viewport, bg=self.panel, width=1, height=1, bd=0, highlightthickness=0,
                                yscrollincrement=px(18))
        self.canvas.grid(sticky="nsew")
        scroll = AutoHideScrollbar(viewport, orient="vertical", command=self.canvas.yview,
                                   style="Trade.Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.body = tk.Frame(self.canvas, bg=self.panel, padx=px(14), pady=px(10))
        self.contents = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.contents, width=event.width))
        window.bind("<MouseWheel>", lambda e: self._scroll(e, -1 if e.delta > 0 else 1))
        window.bind("<Button-4>", lambda e: self._scroll(e, -1))
        window.bind("<Button-5>", lambda e: self._scroll(e, 1))
        window.bind("<KeyPress-Alt_L>", self._inspect_hovered, add="+")
        window.bind("<KeyPress-Alt_R>", self._inspect_hovered, add="+")

        self.available, pending = trade_leagues.snapshot(refresh=bool(getattr(app, "website_enabled", True)))
        item_league = trade_league_name(listing.league) if listing else None
        default = item_league or self.previous_league or (self.available or ("Standard",))[0]
        self.league = tk.StringVar(window, value=default)
        self._item_import()
        self.form = tk.Frame(self.body, bg=self.panel)
        self.form.pack(fill="x")
        if listing:
            self._render_item()
            focus = self.league_field
        else:
            self._toggle_import()
            focus = self.paste
        if pending:
            self.league_job = window.after(150, self._update_league_choices)
        self._show(owner)
        if guide:
            guide.track_lookup_dialog(window, keep_hud_for_item_check=True)
            focus.focus_force()
        else:
            focus.focus_set()

    def text(self, de, en):
        return en if self.language == "en" else de

    def _styles(self):
        theme, px = self.theme, self.px
        style = ttk.Style(self.window)
        bevel = dict(bordercolor=self.edge, lightcolor=self.field, darkcolor=self.field)
        style.configure("Trade.TCombobox", fieldbackground=self.field, background=self.field, foreground=theme.text,
                        arrowcolor=theme.text, insertcolor=theme.text, selectbackground=self.active,
                        selectforeground=theme.text, padding=(px(7), px(4)), **bevel)
        style.map("Trade.TCombobox", fieldbackground=[("readonly", self.field), ("focus", self.field)],
                  foreground=[("readonly", theme.text)], bordercolor=[("focus", theme.accent)])
        style.configure("Trade.TButton", background=self.field, foreground=theme.text, **bevel,
                        focuscolor=theme.accent, focusthickness=1, padding=(px(9), px(6)),
                        font=(self.family, 9, "bold"))
        style.map("Trade.TButton", background=[("pressed", self.active), ("active", self.active)],
                  foreground=[("disabled", getattr(theme, "muted", "#929292"))])
        style.configure("Trade.Vertical.TScrollbar", troughcolor=self.panel, background=self.field,
                        arrowcolor=theme.accent, gripcount=0, **bevel)

    def _label(self, parent, value="", *, color=None, points=10, bold=False):
        return tk.Label(parent, text=value, anchor="w", justify="left", bg=parent.cget("bg"),
                        fg=color or self.theme.text, bd=0, padx=0, pady=0,
                        font=(self.family, points, "bold" if bold else "normal"))

    def _wrap(self, widget, reserve=0):
        def resize(event):
            width = max(1, event.width - reserve)
            if widget.winfo_pixels(widget["wraplength"]) != width:
                widget.configure(wraplength=width)
        widget.bind("<Configure>", resize)

    def _button(self, parent, title, action):
        return ttk.Button(parent, text=title, command=action, style="Trade.TButton")

    def _rule(self, parent, *, pady=0):
        tk.Frame(parent, bg=self.edge, height=max(1, self.px(1))).pack(fill="x", pady=pady)

    def _combo(self, parent, values, *, variable=None, width=10, readonly=True):
        field = ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                             state="readonly" if readonly else "normal", style="Trade.TCombobox",
                             font=(self.family, 10))
        dropdown = field.tk.call("ttk::combobox::PopdownWindow", field)
        field.tk.call(dropdown + ".f.l", "configure", "-background", self.field, "-foreground", self.theme.text,
                      "-selectbackground", self.active, "-selectforeground", self.theme.text,
                      "-highlightthickness", 0, "-borderwidth", 0)
        return field

    def _entry(self, parent, variable, *, width=8):
        return tk.Entry(parent, textvariable=variable, width=width, bg=self.field, fg=self.theme.text,
                        insertbackground=self.theme.text, disabledbackground=self.field, relief="flat", bd=4,
                        font=(self.family, 10), highlightthickness=1, highlightbackground=self.edge,
                        highlightcolor=self.theme.accent)

    def _field(self, label, widget):
        self._label(widget.master, label).pack(anchor="w")
        widget.pack(fill="x", pady=(self.px(3), 0))

    def _item_import(self):
        px = self.px
        self.importbox = tk.Frame(self.body, bg=self.panel)
        self._label(self.importbox, self.text("Gegenstand aus dem Spiel", "Item from game")).pack(anchor="w")
        self.paste = tk.Text(self.importbox, bg=self.field, fg=self.theme.text, insertbackground=self.theme.text,
                             height=3, width=1, wrap="word", highlightthickness=1,
                             highlightbackground=self.edge, highlightcolor=self.theme.accent,
                             font=(self.family, 9), padx=px(5), pady=px(4))
        self.paste.pack(fill="x", pady=(px(3), 0))
        self._button(self.importbox, self.text("Aus Zwischenablage einfügen", "Paste from clipboard"),
                     self._paste_item).pack(anchor="w", pady=(px(4), 0))
        self.import_message = self._label(self.importbox, points=9)
        self.import_message.pack(fill="x", pady=(px(3), 0))
        self._wrap(self.import_message)
        self.paste.bind("<<Modified>>", self._accept_item)
        self.paste.bind("<<Paste>>", self._paste_item)

    def _paste_item(self, _=None):
        try:
            raw = self.paste.clipboard_get()
        except tk.TclError:
            self.import_message.configure(text=self.text("Die Zwischenablage enthält keinen Itemtext.",
                                                           "There is no item text on the clipboard."))
        else:
            self.paste.delete("1.0", "end")
            self.paste.insert("1.0", raw)
        return "break"

    def _toggle_import(self):
        if self.importbox.winfo_manager():
            self.importbox.pack_forget()
            return
        self.import_message.configure(text=self.text("Item im Spiel mit Strg+C kopieren und hier mit Strg+V einfügen.",
                                                       "Copy the item in game and paste it here."))
        self.paste.delete("1.0", "end")
        self.paste.edit_modified(False)
        self.importbox.pack(fill="x", before=self.form, pady=(0, self.px(8)))
        self.paste.focus_set()

    def _accept_item(self, _):
        if not self.paste.edit_modified():
            return
        self.paste.edit_modified(False)
        raw = self.paste.get("1.0", "end-1c").strip()
        if not raw:
            return
        gear = self._copied_gear(raw)
        listing = trade_item(gear) if gear else None
        if not listing:
            self.import_message.configure(text=self.text("Itemtext nicht erkannt. Kopiere das vollständige Item im Spiel.",
                                                           "Item text not recognized. Copy the full item in game."))
            return
        self.listing = listing
        self.card = item_card(gear, self.language)
        if league := trade_league_name(listing.league):
            self.league.set(league)
        self.importbox.pack_forget()
        self._render_item()
        self.canvas.yview_moveto(0)

    @staticmethod
    def _copied_gear(raw):
        raw = raw.strip().lstrip("\ufeff").strip()
        if not raw or len(raw) > 32000 or not RARITY_HEADER.search(raw):
            return None
        return _pob_item(SimpleNamespace(text=raw))

    def _render_item(self):
        self.change_item.pack(side="right")
        self.generation += 1
        self._close_preview()
        for child in self.form.winfo_children():
            child.destroy()
        self.filter_rows.clear()
        self.open_bounds = None
        self.seen_offers = set()
        self.next_cursor = None
        self.base_values = market_trade_bases(self.listing, self.language)
        self.availability = tk.StringVar(self.window, value="ANY")
        self.tolerance = tk.StringVar(self.window, value="10")
        self.currency = ""
        self.price_minimum = tk.StringVar(self.window)
        self.price_maximum = tk.StringVar(self.window)
        self.price_order = tk.StringVar(self.window, value=self.text("Günstigste zuerst", "Cheapest first"))
        self._item_header(self.form)
        self._scope(self.form)
        self._filters(self.form)
        self._offer_panel(self.form)
        self._footer(self.form)
        self._refresh_filters()
        self.tolerance.trace_add("write", self._update_tolerance)
        for variable in (self.price_minimum, self.price_maximum, self.price_order, self.availability):
            variable.trace_add("write", self._query_changed)

    def _item_header(self, parent):
        px = self.px
        hero = tk.Frame(parent, bg=self.panel)
        hero.pack(fill="x", pady=(0, px(8)))
        upper = tk.Frame(hero, bg=self.panel)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        card = self.card
        if card and card.icon and (art := build_icon(upper, card.icon, px(36))):
            picture = tk.Label(upper, bg=self.field, image=art, bd=0,
                               highlightbackground=self.edge, highlightthickness=1)
            picture.image = art
            picture.grid(row=0, column=0, padx=(0, px(9)))
        title = card.base if card and card.base else self.listing.base
        if self.listing.unique and card and card.title and card.title != title:
            title = f"{card.title} · {title}"
        heading = self._label(upper, title, points=16)
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        self.base_field = None
        if len(self.base_values) > 1:
            lower = tk.Frame(hero, bg=self.panel)
            lower.pack(fill="x", pady=(px(7), 0))
            lower.columnconfigure((0, 1, 2), weight=1, uniform="base")
            cell = tk.Frame(lower, bg=self.panel)
            cell.grid(row=0, column=1, sticky="ew")
            self.base_field = self._combo(cell, tuple(label for _, label in self.base_values), width=20)
            self.base_field.current(0)
            self._field(self.text("Basis", "Base"), self.base_field)
            self.base_field.bind("<<ComboboxSelected>>", self._query_changed)

    def _scope(self, parent):
        px = self.px
        scope = tk.Frame(parent, bg=self.panel)
        scope.pack(fill="x", pady=(0, px(7)))
        scope.columnconfigure(0, weight=1)
        for column, label in enumerate((self.text("Liga", "League"), "Status",
                                        self.text("Toleranz ± %", "Tolerance ± %"))):
            cell = tk.Frame(scope, bg=self.panel)
            cell.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(7), 0))
            if column == 0:
                widget = self.league_field = self._combo(cell, self._league_choices(), variable=self.league,
                                                        width=16, readonly=False)
                widget.bind("<<ComboboxSelected>>", self._query_changed)
                widget.bind("<KeyRelease>", self._query_changed, add="+")
            elif column == 1:
                widget = self._combo(cell, ("ANY", "Online"), variable=self.availability, width=8)
            else:
                widget = self._entry(cell, self.tolerance, width=8)
            self._field(label, widget)

    def _league_choices(self):
        saved = (self.listing.league, self.previous_league, self.league.get())
        names = [name for value in saved if (name := trade_league_name(value))]
        return tuple(dict.fromkeys((*self.available, *names)))

    def _update_league_choices(self):
        self.available, pending = trade_leagues.snapshot()
        self.league_job = self.window.after(150, self._update_league_choices) if pending else None
        if pending:
            return
        if self.listing:
            self.league_field.configure(values=self._league_choices())
        item_league = self.listing.league if self.listing else None
        if not self.previous_league and not item_league and not self.league_touched and self.available:
            self.league.set(self.available[0])
            if self.listing:
                self._invalidate_results()


    def _filters(self, parent):
        px = self.px
        rows = market_trade_filters(self.listing)
        for row in rows:
            self._rule(parent)
            self._filter_row(parent, row)
        count = market_trade_unmatched(self.listing)
        if count:
            unknown = tk.Frame(parent, bg=self.panel)
            unknown.pack(fill="x", pady=(px(5), 0))
            content = tk.Frame(unknown, bg=self.panel)
            self._button(unknown, self.text(f"Ohne eindeutigen Handelsfilter ({count}) ▾",
                                            f"No verified trade filter ({count}) ▾"),
                         lambda: content.pack_forget() if content.winfo_manager() else content.pack(fill="x")).pack(anchor="w")
            matched = Counter(row.text for row in rows)
            for _, line in self.listing.market_modifiers or ():
                if matched[line]:
                    matched[line] -= 1
                else:
                    label = self._label(content, _display_line(line, self.language), points=9)
                    label.pack(fill="x")
                    self._wrap(label)

    def _filter_row(self, parent, row):
        theme, px = self.theme, self.px
        tile = tk.Frame(parent, bg=self.panel)
        tile.pack(fill="x", pady=(px(3), px(3)))
        tile.columnconfigure(0, weight=1)
        checked = tk.BooleanVar(self.window, value=row.selected)
        caption = _display_line(row.text, self.language)
        toggle = tk.Checkbutton(tile, text=caption, variable=checked, command=self._query_changed, bg=self.panel,
                                fg=theme.text, font=(self.family, 10), activebackground=self.panel,
                                activeforeground=theme.text, selectcolor=self.field, highlightthickness=0,
                                bd=0, anchor="w", justify="left", padx=0, pady=px(3), cursor="hand2")
        toggle.grid(row=0, column=0, sticky="ew")
        self._wrap(toggle, px(26))
        bounds = tk.Frame(tile, bg=theme.control, padx=px(6), pady=px(6))
        lo, hi, override = (tk.StringVar(self.window) for _ in range(3))
        self._set_bounds(row, lo, hi, override)
        inputs = []
        if "|" not in row.id:
            for column, (label, variable) in enumerate((("Min", lo), ("Max", hi), ("± %", override))):
                if variable is override and not (lo.get() or hi.get()):
                    continue
                cell = tk.Frame(bounds, bg=theme.control)
                cell.grid(row=0, column=column, padx=(0, px(6)))
                entry = self._entry(cell, variable, width=7)
                self._field(label, entry)
                inputs.append(entry)
        only = self._button(bounds, self.text("Nur diesen Mod", "Only this modifier"), lambda: self._only_filter(checked))
        only.grid(row=0, column=3, sticky="se")
        adjust = self._button(tile, "", lambda: self._toggle_bounds(bounds))
        adjust.configure(width=0)
        adjust.grid(row=0, column=1, sticky="e", padx=(px(6), 0))
        self.filter_rows.append((row, checked, lo, hi, override, adjust, inputs))
        override.trace_add("write", lambda *_: self._update_row_tolerance(row, lo, hi, override))
        lo.trace_add("write", self._query_changed)
        hi.trace_add("write", self._query_changed)

    def _toggle_bounds(self, bounds):
        if self.open_bounds:
            self.open_bounds.grid_remove()
        self.open_bounds = None if bounds is self.open_bounds else bounds
        if self.open_bounds:
            self.open_bounds.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(self.px(4), 0))

    def _only_filter(self, chosen):
        for _, checked, *_ in self.filter_rows:
            checked.set(checked is chosen)
        self._query_changed()

    def _number(self, number):
        if number is None:
            return ""
        value = f"{number:g}"
        return value.replace(".", ",") if self.language != "en" else value

    def _set_bounds(self, row, lo, hi, override):
        percent = override.get().strip() or self.tolerance.get()
        try:
            lower, upper = market_trade_bounds(row, percent)
        except ValueError:
            return
        lo.set(self._number(lower))
        hi.set(self._number(upper))

    def _update_tolerance(self, *_):
        for row, _, lo, hi, override, *_ in self.filter_rows:
            self._set_bounds(row, lo, hi, override)
        self._query_changed()

    def _update_row_tolerance(self, row, lo, hi, override):
        self._set_bounds(row, lo, hi, override)
        self._query_changed()

    def _refresh_filters(self):
        for _, checked, lo, hi, _, adjust, inputs in self.filter_rows:
            lower, upper = lo.get(), hi.get()
            value = lower if lower == upper else f"{lower or '…'}–{upper or '…'}"
            adjust.configure(text=(value or self.text("Optionen", "Options")) + "  ▾")
            for entry in inputs:
                entry.configure(state="normal" if checked.get() else "disabled")
        selected = sum(checked.get() for _, checked, *_ in self.filter_rows)
        count = f"{selected} / {len(self.filter_rows)}"
        self.count.configure(text=f"{count} " + self.text("Mods gewählt", "mods selected"))

    def _offer_panel(self, parent):
        px = self.px
        self._rule(parent, pady=(px(6), px(7)))
        self._label(parent, self.text("Passende Angebote", "Matching listings"), bold=True).pack(anchor="w")
        controls = tk.Frame(parent, bg=self.panel)
        controls.pack(fill="x", pady=(px(6), 0))
        units = tk.Frame(controls, bg=self.panel)
        units.pack(side="left")
        self.unit_buttons = {}
        for ident, unit, german in (("", "", ""), *self.CURRENCIES):
            art = build_icon(units, market_unit_art(unit), px(21)) if ident else None
            title = self.text(german, unit) if ident else self.text("Alle", "All")
            button = tk.Button(units, text=title, image=art or "", compound="none",
                               command=lambda ident=ident: self._pick_currency(ident), bg=self.field,
                               fg=self.theme.text, activebackground=self.active, activeforeground=self.theme.text,
                               bd=0, relief="flat", highlightthickness=1, highlightbackground=self.edge,
                               highlightcolor=self.theme.accent, padx=px(5), pady=px(4), cursor="hand2",
                               font=(self.family, 9))
            button.image = art
            if art:
                button.configure(width=px(32), height=px(25), padx=px(3), pady=px(3))
            button.pack(side="left", padx=(0, px(4)))
            self.unit_buttons[ident] = button
        self.unit_buttons[""].configure(bg=self.active, highlightbackground=self.theme.accent)
        self._combo(controls, (self.text("Günstigste zuerst", "Cheapest first"),
                               self.text("Teuerste zuerst", "Most expensive first")),
                    variable=self.price_order, width=17).pack(side="right")

        self.limits = tk.Frame(parent, bg=self.panel)
        for label, variable in ((self.text("Min. Preis", "Min. price"), self.price_minimum),
                                (self.text("Max. Preis", "Max. price"), self.price_maximum)):
            cell = tk.Frame(self.limits, bg=self.panel)
            cell.pack(side="left", padx=(0, px(7)))
            self._field(label, self._entry(cell, variable))
        self.search_bar = tk.Frame(parent, bg=self.panel)
        self.search_bar.pack(fill="x", pady=(px(5), px(6)))
        self.search_button = self._button(self.search_bar, self.text("Angebote suchen", "Search listings"), self._search_offers)
        self.search_button.pack(side="right")
        if self.request_job is not None:
            self.search_button.configure(state="disabled")

        status_area = tk.Frame(parent, bg=self.panel)
        status_area.pack(fill="x")
        self.results = tk.Frame(status_area, bg=self.panel)
        self.results.pack(fill="x")
        self.message = self._label(status_area, self._initial_message())
        self.message.pack(fill="x")
        self._wrap(self.message)
        self.more = self._button(status_area, self.text("Weitere Angebote anzeigen", "Show more listings"),
                                 lambda: self._search_offers(self.next_cursor))

    def _initial_message(self):
        return self.text("Starte die Suche, um Angebote zu laden.", "Start a search to load listings.")

    def _pick_currency(self, ident):
        if ident == self.currency:
            return
        self.currency = ident
        for key, button in self.unit_buttons.items():
            button.configure(bg=self.active if key == ident else self.field,
                             highlightbackground=self.theme.accent if key == ident else self.edge)
        if ident:
            self.limits.pack(fill="x", before=self.search_bar, pady=(self.px(4), 0))
        else:
            self.limits.pack_forget()
        self.price_minimum.set("")
        self.price_maximum.set("")
        self._query_changed()

    def _footer(self, parent):
        px = self.px
        self._rule(parent, pady=(px(8), px(6)))
        footer = tk.Frame(parent, bg=self.panel)
        footer.pack(fill="x")
        self.count = self._label(footer)
        self.count.pack(side="left")
        self._button(footer, self.text("PoE2 Trade öffnen ↗", "Open PoE2 Trade ↗"), self._open_trade).pack(side="right")

    def _query_changed(self, *args):
        if args and getattr(args[0], "widget", None) is self.league_field:
            self.league_touched = True
        self._refresh_filters()
        self._invalidate_results()

    def _invalidate_results(self):
        self.generation += 1
        self.next_cursor = None
        self.seen_offers.clear()
        self._close_preview()
        for child in self.results.winfo_children():
            child.destroy()
        self.more.pack_forget()
        self._status(self._initial_message())

    def _criteria(self):
        league = trade_league_name(self.league.get())
        if not league:
            self.league_field.focus_set()
            raise ValueError(self.text("Gib den Namen deiner Liga ein.", "Enter the name of your league."))
        if any(checked.get() and override.get().strip() and not self._valid_tolerance(override.get())
               for _, checked, _, _, override, *_ in self.filter_rows):
            raise ValueError(self.text("Die Toleranz muss zwischen 0 und 100 liegen.", "Tolerance must be between 0 and 100."))
        selected = {row.id for row, checked, *_ in self.filter_rows if checked.get()}
        bounds = {row.id: (lo.get(), hi.get()) for row, checked, lo, hi, *_ in self.filter_rows if checked.get()}
        base = self.base_values[self.base_field.current()][0] if self.base_field else None
        try:
            query = market_search_payload(self.listing, selected, self.tolerance.get(), base=base,
                                          status=self.availability.get().casefold(), bounds=bounds,
                                          currency=self.currency, minimum=self.price_minimum.get(),
                                          maximum=self.price_maximum.get(),
                                          sort="asc" if self.price_order.get() == self.text("Günstigste zuerst",
                                              "Cheapest first") else "desc")
        except ValueError:
            raise ValueError(self.text("Prüfe Toleranz, Suchfilter und Preisgrenzen.",
                                       "Check tolerance, filters and price limits.")) from None
        return league, query

    @staticmethod
    def _valid_tolerance(value):
        try:
            return 0 <= float(value.replace(",", ".")) <= 100
        except ValueError:
            return False

    def _status(self, message):
        self.message.configure(text=message)
        if message:
            if not self.message.winfo_manager():
                self.message.pack(fill="x", after=self.results)
        else:
            self.message.pack_forget()

    def _open_trade(self):
        try:
            league, query = self._criteria()
            uri = market_trade_url(league, query)
        except ValueError as error:
            self._status(str(error))
            return
        if not self._open_browser(uri):
            return
        if hasattr(self.app, "save_preferences") and self.previous_league != league:
            try:
                self.app.save_preferences(item_trade_league=league)
            except OSError:
                self._status(self.text("Die Liga konnte nicht gespeichert werden.", "Could not save the league."))
            else:
                self.previous_league = league

    def _open_browser(self, uri):
        try:
            opened = webbrowser.open(uri)
        except webbrowser.Error:
            opened = False
        if not opened:
            self._status(self.text("Der Browser konnte nicht geöffnet werden.", "Could not open the browser."))
        return opened


    def _search_offers(self, cursor=None):
        if self.request_job is not None:
            return
        if not getattr(self.app, "website_enabled", True):
            self._status(self.text("Website-Inhalte sind in den Optionen ausgeschaltet.",
                                   "Website content is turned off in settings."))
            return
        try:
            league, query = self._criteria()
        except ValueError as error:
            self._status(str(error))
            return
        if cursor is None:
            self._invalidate_results()
        generation = self.generation
        outcome = SimpleQueue()
        self.more.configure(state="disabled")
        self.search_button.configure(state="disabled")
        self._status(self.text("Angebote werden gesucht …", "Searching listings …"))

        def load():
            try:
                outcome.put((fetch_trade_offers(league, query, cursor=cursor), None))
            except TradeOfferError as error:
                outcome.put((None, error.code))
            except (OSError, ValueError):
                outcome.put((None, "source_unavailable"))

        def poll():
            try:
                page, error = outcome.get_nowait()
            except Empty:
                self.request_job = self.window.after(80, poll)
                return
            self.request_job = None
            self.search_button.configure(state="normal")
            self.more.configure(state="normal")
            if generation != self.generation:
                return
            if error:
                self._offer_error(error)
                return
            self._publish_offers(page)
            self.next_cursor = page.next_cursor if page.next_cursor != cursor else None
            if self.next_cursor:
                self.more.pack(fill="x", pady=(self.px(5), 0))
            else:
                self.more.pack_forget()
            if self.results.winfo_children():
                self._status("")
            elif page.offers:
                self._status(self.text("Die Angebote enthalten keinen lesbaren Itemtext.",
                                       "The listings contain no readable item text."))
            else:
                self._status(self.text("Keine Angebote für diese Filter.", "No listings match these filters."))

        Thread(target=load, daemon=True, name="item-market-offers").start()
        self.request_job = self.window.after(80, poll)

    def _offer_error(self, code):
        if code == "expired":
            self.next_cursor = None
            self.more.pack_forget()
        messages = {
            "disabled": self.text("Live-Angebote sind auf der Website noch nicht freigeschaltet.",
                                  "Live listings are not enabled on the website."),
            "busy": self.text("Die Handelsquelle ist ausgelastet. Versuche es gleich erneut.",
                              "The trade source is busy. Please try again shortly."),
            "expired": self.text("Die Suche ist abgelaufen. Starte sie erneut.",
                                 "This search expired. Start a new search."),
            "query": self.text("Die Handelsquelle konnte diese Filter nicht verarbeiten.",
                               "The trade source could not process these filters."),
            "source_access": self.text("Die Handelsquelle ist für die Website aktuell nicht erreichbar.",
                                       "The website cannot currently access the trade source."),
        }
        self._status(messages.get(code, self.text("Angebote konnten nicht geladen werden.",
                                                  "Could not load listings.")))

    def _publish_offers(self, page):
        px = self.px
        for offer in page.offers:
            if offer.id in self.seen_offers:
                continue
            gear = self._copied_gear(offer.text)
            if not gear:
                continue
            self.seen_offers.add(offer.id)
            if offer.sockets:
                gear["socketed"] = [{"name": name} if name else None for name in offer.sockets]
            card = item_card(gear, self.language)
            self._rule(self.results, pady=(px(3), px(3)))
            row = tk.Frame(self.results, bg=self.panel)
            row.pack(fill="x")
            row.columnconfigure(1, weight=1)
            if card.icon and (art := build_icon(row, card.icon, px(28))):
                picture = tk.Label(row, bg=self.field, image=art, bd=0)
                picture.image = art
                picture.grid(row=0, column=0, padx=(0, px(7)))
            label = self._button(row, card.title or card.base, lambda row=row, card=card: self._inspect_offer(row, card))
            label.grid(row=0, column=1, sticky="ew")
            label.trade_card = card
            details = [card.base] if card.base and card.base != card.title else []
            details.append("Online" if offer.online else "Offline")
            self._label(row, " · ".join(details), points=8).grid(row=1, column=1, sticky="ew")
            amount = self._label(row, self._number(offer.amount), bold=True)
            if art := build_icon(row, market_unit_art(offer.currency), px(17)):
                amount.configure(image=art, compound="right", padx=px(4))
                amount.image = art
            else:
                amount.configure(text=f"{self._number(offer.amount)} {offer.currency}")
            amount.grid(row=0, column=2, padx=px(5), sticky="e")
            if offer.trade_url:
                self._button(row, self.text("Zum Trade", "Trade"),
                             lambda url=offer.trade_url: self._open_browser(url)).grid(row=0, column=3, sticky="e")

    def _inspect_hovered(self, _):
        widget = self.window.winfo_containing(*self.window.winfo_pointerxy())
        if widget and hasattr(widget, "trade_card"):
            self._inspect_offer(widget, widget.trade_card)
            return "break"

    def _inspect_offer(self, row, card):
        if self.preview and self.preview.winfo_exists() and self.preview_card is card:
            self._close_preview()
            return
        self._close_preview()
        popup = self.preview = tk.Toplevel(self.window)
        self.preview_card = card
        popup.transient(self.window)
        popup.title(card.title)
        popup.bind("<Escape>", lambda _: self._close_preview())
        popup.configure(bg=self.panel)
        rendered = render_item_card(popup, card, self.theme, px=self.px)
        rendered.pack(fill="both", expand=True)
        popup.update_idletasks()
        width = self.px(310)
        left = row.winfo_rootx() - width - self.px(7)
        if left < 0:
            left = row.winfo_rootx()
        top = min(row.winfo_rooty(), popup.winfo_screenheight() - popup.winfo_reqheight() - self.px(42))
        popup.geometry(f"{width}x{popup.winfo_reqheight()}{left:+d}{max(0, top):+d}")

    def _close_preview(self):
        if self.preview and self.preview.winfo_exists():
            self.preview.destroy()
        self.preview, self.preview_card = None, None

    def _scroll(self, event, direction):
        if isinstance(event.widget, (ttk.Combobox, tk.Text)):
            return
        self.canvas.yview_scroll(direction, "units")
        return "break"

    def _on_destroy(self, event):
        if event.widget is not self.window:
            return
        for job in (self.league_job, self.request_job):
            if job is not None:
                self.window.after_cancel(job)

    def _show(self, owner):
        window, px = self.window, self.px
        native = getattr(self.app, "native", None)
        x, y = owner.winfo_rootx(), owner.winfo_rooty()
        w, h = owner.winfo_width(), owner.winfo_height()
        workarea = native.work_area(rect=(x, y, x + w, y + h)) if native else None
        left, top, right, bottom = workarea or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        width = min(px(self.WIDTH), max(1, right - left - px(20)))
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        window.update_idletasks()
        self.canvas.configure(height=max(px(self.MIN_VIEWPORT_HEIGHT), self.body.winfo_reqheight() + px(54)))
        window.update_idletasks()
        height = min(window.winfo_reqheight(), max(1, bottom - top - px(52)))
        x = min(max(left, x + (w - width) // 2), max(left, right - width - px(8)))
        y = min(max(top, y + (h - height) // 2), max(top, bottom - height - px(40)))
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.minsize(min(px(420), width), min(px(305), height))
        window.deiconify()
        if native:
            window.update_idletasks()
            native.style_dialog(window, palette=(self.edge, self.panel, self.theme.text))
