"""Clipboard and price-check controls shared by the item cards."""

import tkinter as tk
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import ttk
from types import SimpleNamespace
import webbrowser

from poe2_build_art import build_icon
from poe2_build_interchange import _pob_item
from poe2_build_items import RARITY_HEADER, _display_line, item_card, rarity_color, render_item_card
from poe2_hud_icons import hud_icon
from poe2_item_actions import (AFFIX_LIMITS, TradeFilter, TradeOfferError, fetch_trade_offers, item_clipboard_text,
                               market_affix_choices, market_affix_details, market_item_states, market_search_payload,
                               market_trade_bases, market_trade_bounds, market_trade_filters, market_trade_unmatched,
                               market_level_bounds, market_trade_url,
                               item_levels, trade_item, trade_league_name, trade_leagues)
from poe2_market import market_unit_art
from poe2_overlay_controls import AutoHideScrollbar, FlowRow
from poe2_overlay_theme_art import mix_color


def open_trade_dialog(parent, theme, language, px, app=None, *, listing=None, card=None, existing=None,
                      item_text=None):
    guide = getattr(app, "current", None)
    if getattr(guide, "window", None) is not parent.winfo_toplevel():
        guide = None
    active = guide.lookup_dialog if guide else existing
    if active and active.winfo_exists():
        active.lift()
        active.focus_force()
        if item_text and (dialog := getattr(active, "trade_dialog", None)):
            dialog.load_item_text(item_text)
        return active
    dialog = TradeDialog(parent, listing, theme, language, px, app, card, guide=guide)
    if item_text:
        dialog.load_item_text(item_text)
    return dialog.window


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


@dataclass
class _ModifierControls:
    modifier: TradeFilter
    checked: tk.BooleanVar
    minimum: tk.StringVar
    maximum: tk.StringVar
    tolerance: tk.StringVar
    details: ttk.Button
    inputs: list
    lock: ttk.Button | None = None
    roll: int | float | None = None
    saved_bounds: tuple[str, str] | None = None
    manual_bounds: bool = False
    updating: bool = False
    side: str = ""
    added: bool = False
    holder: tk.Frame | None = None


class TradeDialog:
    WIDTH = 710
    MIN_VIEWPORT_HEIGHT = 520
    CURRENCIES = (("exalted", "Exalted Orb", "Erhabene Sphäre"),
                  ("divine", "Divine Orb", "Göttliche Sphäre"),
                  ("chaos", "Chaos Orb", "Chaossphäre"),
                  ("annul", "Orb of Annulment", "Sphäre der Annullierung"))
    # Seller status as on the Trade site; Instant Buyout is what most listings use.
    STATUSES = (("securable", "Sofortkauf", "Instant Buyout"),
                ("available", "Sofortkauf & persönlich", "Instant Buyout and In Person"),
                ("onlineleague", "Persönlich (online in Liga)", "In Person (Online in League)"),
                ("online", "Persönlich (online)", "In Person (Online)"),
                ("any", "Beliebig", "Any"))
    LISTED = (("", "Gelistet: jederzeit", "Listed: any time"),
              ("1hour", "Gelistet: letzte Stunde", "Listed: last hour"),
              ("3hours", "Gelistet: letzte 3 Stunden", "Listed: last 3 hours"),
              ("12hours", "Gelistet: letzte 12 Stunden", "Listed: last 12 hours"),
              ("1day", "Gelistet: letzter Tag", "Listed: last day"),
              ("3days", "Gelistet: letzte 3 Tage", "Listed: last 3 days"),
              ("1week", "Gelistet: letzte Woche", "Listed: last week"),
              ("2weeks", "Gelistet: letzte 2 Wochen", "Listed: last 2 weeks"),
              ("1month", "Gelistet: letzter Monat", "Listed: last month"),
              ("2months", "Gelistet: letzte 2 Monate", "Listed: last 2 months"))
    RARITIES = (("normal", "Normal", "Normal"), ("magic", "Magisch", "Magic"), ("rare", "Selten", "Rare"),
                ("nonunique", "Beliebig", "Any"))
    SECTIONS = (("implicit", "Implizit", "Implicit"), ("Prefix", "Präfixe", "Prefixes"),
                ("Suffix", "Suffixe", "Suffixes"), ("other", "Weitere Mods", "Other modifiers"))
    # Item states as the game prints them; each narrows the search to listings in the same state.
    STATES = (("corrupted", "Verderbt", "Corrupted"), ("twice_corrupted", "Doppelt verderbt", "Twice Corrupted"),
              ("sanctified", "Geheiligt", "Sanctified"))
    CORRUPTED = "#e04848"
    # Tier column for rows the affix database does not rank.
    TIERS = {"implicit": ("Impl.", "Impl."), "corrupted": ("Verd.", "Corr."), "sanctified": ("Heil.", "Sanct.")}
    # The website's listing service accepts only these seller states so far.
    WEBSITE_STATUSES = ("any", "online")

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
        self.fit_job = None
        self.generation = 0
        self.league_touched = False
        self.next_cursor = None
        self.preview = None
        self.preview_card = None
        self.filter_rows = []
        self.website_any_status = False
        self.show_empty = tk.BooleanVar(parent, value=bool(getattr(app, "prefs", {}).get("item_check_empty_affixes")))

        owner = parent.winfo_toplevel()
        window = self.window = tk.Toplevel(parent)
        window.trade_dialog = self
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

        self.available, pending = trade_leagues.snapshot(refresh=bool(getattr(app, "website_enabled", True)))
        item_league = trade_league_name(listing.league) if listing else None
        default = item_league or self.previous_league or (self.available or ("Standard",))[0]
        self.league = tk.StringVar(window, value=default)
        self.league_draft = tk.StringVar(window)

        tk.Frame(window, bg=theme.accent, height=max(1, px(1))).pack(fill="x")
        header = tk.Frame(window, bg=theme.control, padx=px(14), pady=px(8))
        header.pack(fill="x")
        self._rule(window)
        self._label(header, self.text("Item prüfen", "Check item"), bold=True, points=11).pack(side="left")
        self._league_link(header)
        self.change_item = self._button(header, self.text("Item wechseln", "Change item"), self._toggle_import)

        self.actions = tk.Frame(window, bg=theme.control)
        viewport = self.viewport = tk.Frame(window, bg=self.panel)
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
        self.body.bind("<Configure>", self._body_configured)
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.contents, width=event.width))
        window.bind("<MouseWheel>", lambda e: self._scroll(e, -1 if e.delta > 0 else 1))
        window.bind("<Button-4>", lambda e: self._scroll(e, -1))
        window.bind("<Button-5>", lambda e: self._scroll(e, 1))
        window.bind("<KeyPress-Alt_L>", self._inspect_hovered, add="+")
        window.bind("<KeyPress-Alt_R>", self._inspect_hovered, add="+")

        self._item_import()
        self.form = tk.Frame(self.body, bg=self.panel)
        self.form.pack(fill="x")
        if listing:
            self._render_item()
            focus = self.search_button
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
        accent_ink = getattr(theme, "selection_text", "#111214")
        style.configure("Primary.Trade.TButton", background=theme.accent, foreground=accent_ink,
                        bordercolor=theme.accent, lightcolor=theme.accent, darkcolor=theme.accent,
                        focuscolor=accent_ink)
        style.map("Primary.Trade.TButton", background=[("disabled", self.field),
                  ("active", mix_color(theme.accent, theme.text, 0.18))],
                  foreground=[("disabled", "#929292"), ("!disabled", accent_ink)])
        style.configure("Outline.Trade.TButton", foreground=theme.accent, bordercolor=theme.accent)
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

    def _button(self, parent, title, action, *, role=""):
        style = f"{role}.Trade.TButton" if role else "Trade.TButton"
        return ttk.Button(parent, text=title, command=action, style=style)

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

    def _league_link(self, header):
        """The league reads like a link beside the title; leagues rarely change, so a click opens a short menu."""
        px, muted = self.px, getattr(self.theme, "muted", "#929292")
        self.league_dot = self._label(header, "·", color=muted, points=11)
        self.league_dot.pack(side="left", padx=px(7))
        link = self.league_link = self._label(header, color=self.theme.accent)
        link.configure(cursor="hand2", takefocus=True)
        link.pack(side="left")
        link.bind("<Enter>", lambda _: link.configure(font=(self.family, 10, "underline")))
        link.bind("<Leave>", lambda _: link.configure(font=(self.family, 10)))
        link.bind("<Button-1>", self._choose_league)
        link.bind("<Return>", self._choose_league)
        link.bind("<space>", self._choose_league)
        self.league_entry = self._entry(header, self.league_draft, width=22)
        self.league_entry.bind("<Return>", lambda _: self._finish_league(True))
        self.league_entry.bind("<Escape>", lambda _: self._finish_league(False))
        self.league_entry.bind("<FocusOut>", lambda _: self._finish_league(True))
        self.league.trace_add("write", self._show_league)
        self._show_league()

    def _show_league(self, *_):
        self.league_link.configure(text=self.league.get() or self.text("Liga wählen", "Choose league"))

    def _league_menu(self):
        theme = self.theme
        menu = tk.Menu(self.window, tearoff=False, bg=self.field, fg=theme.text, activebackground=self.active,
                       activeforeground=theme.text, selectcolor=theme.accent, bd=0, font=(self.family, 10))
        for name in self._league_choices():
            menu.add_radiobutton(label=name, value=name, variable=self.league, command=self._league_changed)
        menu.add_separator()
        menu.add_command(label=self.text("Andere Liga eingeben …", "Enter another league …"), command=self._edit_league)
        return menu

    def _choose_league(self, _=None):
        menu = self._league_menu()
        link = self.league_link
        try:
            menu.tk_popup(link.winfo_rootx(), link.winfo_rooty() + link.winfo_height() + self.px(4))
        finally:
            menu.grab_release()
        return "break"

    def _edit_league(self):
        self.league_draft.set(self.league.get())
        self.league_link.pack_forget()
        self.league_entry.pack(side="left", after=self.league_dot)
        self.league_entry.focus_set()
        self.league_entry.select_range(0, "end")

    def _finish_league(self, keep):
        if not self.league_entry.winfo_manager():
            return "break"
        name = trade_league_name(self.league_draft.get())
        self.league_entry.pack_forget()
        self.league_link.pack(side="left", after=self.league_dot)
        if keep and name and name != self.league.get():
            self.league.set(name)
            self._league_changed()
        return "break"

    def _league_changed(self):
        self.league_touched = True
        if self.listing and getattr(self, "results", None) is not None:
            self._invalidate_results()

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

    def load_item_text(self, raw):
        """Take an item the game just copied, as if it had been pasted, and search its price right away."""
        if not self.importbox.winfo_manager():
            self._toggle_import()
        self.paste.delete("1.0", "end")
        self.paste.insert("1.0", raw)
        self._accept_item(None)
        if not self.importbox.winfo_manager():
            self.search_button.invoke()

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
        for child in self.actions.winfo_children():
            child.destroy()
        self.filter_rows.clear()
        self.open_bounds = None
        self.seen_offers = set()
        self.next_cursor = None
        self.base_values = market_trade_bases(self.listing, self.language)
        self.availability = tk.StringVar(self.window, value=self._choice_label(self.STATUSES[0]))
        rarity = self.listing.rarity if self.listing.rarity in ("normal", "magic", "rare") else "nonunique"
        self.rarity = tk.StringVar(self.window, value=self._choice_label(dict((row[0], row) for row in self.RARITIES)[rarity]))
        self.listed = tk.StringVar(self.window, value=self._choice_label(self.LISTED[0]))
        self.tolerance = tk.StringVar(self.window, value="10")
        self.currency = ""
        self.price_minimum = tk.StringVar(self.window)
        self.price_maximum = tk.StringVar(self.window)
        self.price_order = tk.StringVar(self.window, value=self.text("Günstigste zuerst", "Cheapest first"))
        self._item_header(self.form)
        self._scope(self.form)
        self._levels(self.form)
        self._filters(self.form)
        self._offer_panel(self.form)
        self._footer()
        self._refresh_filters()
        self.tolerance.trace_add("write", self._update_tolerance)
        for variable in (self.price_minimum, self.price_maximum, self.price_order, self.availability, self.listed):
            variable.trace_add("write", self._query_changed)
        self.rarity.trace_add("write", self._rarity_changed)

    def _choice_label(self, choice):
        return self.text(choice[1], choice[2])

    def _choice_key(self, choices, variable):
        label = variable.get()
        return next((choice[0] for choice in choices if label in choice[1:]), choices[0][0])

    def _rarity_key(self):
        return "" if self.listing.unique else self._choice_key(self.RARITIES, self.rarity)

    def _title_color(self):
        rarity = self._rarity_key()
        return rarity_color(rarity if rarity in ("normal", "magic", "rare") else self.listing.rarity or "normal")

    def _rarity_changed(self, *_):
        self.title_label.configure(fg=self._title_color())
        self._render_empty_slots()
        self._query_changed()

    def _item_header(self, parent):
        px = self.px
        hero = tk.Frame(parent, bg=self.panel)
        hero.pack(fill="x", pady=(0, px(8)))
        upper = tk.Frame(hero, bg=self.panel)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        card = self.card
        if card and card.icon and (art := build_icon(upper, card.icon, px(46))):
            picture = tk.Label(upper, bg=self.field, image=art, bd=0,
                               highlightbackground=self.edge, highlightthickness=1)
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(9)))
        title = card.base if card and card.base else self.listing.base
        if self.listing.unique and card and card.title and card.title != title:
            title = f"{card.title} · {title}"
        heading = self.title_label = self._label(upper, title, points=16)
        heading.configure(fg=self._title_color())
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        self._item_states(upper)
        self.base_field = None
        if len(self.base_values) > 1:
            cell = tk.Frame(upper, bg=self.panel)
            cell.grid(row=0, column=2, sticky="e", padx=(px(12), 0))
            self.base_field = self._combo(cell, tuple(label for _, label in self.base_values), width=19)
            self.base_field.current(0)
            self._field(self.text("Basis", "Base"), self.base_field)
            self.base_field.bind("<<ComboboxSelected>>", self._query_changed)

    def _item_states(self, parent):
        """Corrupted or sanctified, only when the item says so; checked, the search keeps to the same state."""
        px, theme = self.px, self.theme
        self.state_filters = {}
        if not self.listing.states:
            return
        badges = tk.Frame(parent, bg=self.panel)
        badges.grid(row=1, column=1, sticky="w")
        for key, german, english in self.STATES:
            if key not in self.listing.states:
                continue
            color = theme.accent if key == "sanctified" else self.CORRUPTED
            checked = self.state_filters[key] = tk.BooleanVar(self.window, value=True)
            tk.Checkbutton(badges, text=self.text(german, english), variable=checked, command=self._query_changed,
                           bg=self.panel, fg=color, activebackground=self.panel, activeforeground=color,
                           selectcolor=self.field, font=(self.family, 9, "bold"), highlightthickness=0, bd=0,
                           padx=0, pady=0, cursor="hand2").pack(side="left", padx=(0, px(12)))

    def _scope(self, parent):
        px = self.px
        scope = tk.Frame(parent, bg=self.panel)
        scope.pack(fill="x", pady=(0, px(7)))
        for column, label in enumerate((self.text("Seltenheit", "Rarity"), "Status",
                                        self.text("Toleranz ± %", "Tolerance ± %"))):
            if column < 2:
                scope.columnconfigure(column, weight=1, uniform="scope")
            cell = tk.Frame(scope, bg=self.panel)
            cell.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(7), 0))
            if column == 0:
                if self.listing.unique:
                    # A unique is searched by its name; its rarity stays as it is.
                    fixed = self.text("Relikt", "Relic") if self.listing.rarity == "relic" else self.text("Einzigartig", "Unique")
                    self.rarity.set(fixed)
                    widget = self.rarity_field = self._combo(cell, (fixed,), variable=self.rarity, width=12)
                    widget.configure(state="disabled")
                else:
                    widget = self.rarity_field = self._combo(cell, tuple(map(self._choice_label, self.RARITIES)),
                                                             variable=self.rarity, width=12)
            elif column == 1:
                widget = self._combo(cell, tuple(map(self._choice_label, self.STATUSES)),
                                     variable=self.availability, width=26)
            else:
                widget = self._entry(cell, self.tolerance, width=8)
            self._field(label, widget)

    LEVELS = (("item_level", "Gegenstandsstufe", "Item level"),
              ("required_level", "Benötigte Stufe", "Required level"))

    def _levels(self, parent):
        """Detected item and equip levels; each range filters the search once it is turned on or edited."""
        theme, px = self.theme, self.px
        box = tk.Frame(parent, bg=self.panel)
        box.pack(fill="x", pady=(0, px(7)))
        detected = {"item_level": self.listing.item_level, "required_level": self.listing.required_level}
        self.level_filters = {}
        for column, (key, german, english) in enumerate(self.LEVELS):
            box.columnconfigure(column, weight=1, uniform="levels")
            tile = tk.Frame(box, bg=self.panel)
            tile.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(7), 0))
            value = detected[key]
            caption = self.text(german, english) + (f" ({self.text('Item', 'item')}: {value})" if value else "")
            checked = tk.BooleanVar(self.window, value=False)
            tk.Checkbutton(tile, text=caption, variable=checked, command=self._query_changed, bg=self.panel,
                           fg=theme.text, font=(self.family, 10), activebackground=self.panel,
                           activeforeground=theme.text, selectcolor=self.field, highlightthickness=0, bd=0,
                           anchor="w", padx=0, pady=px(3), cursor="hand2").pack(fill="x")
            # Comparable listings: at least this item level, equippable no later than this item.
            lower = tk.StringVar(self.window, value=str(value) if value and key == "item_level" else "")
            upper = tk.StringVar(self.window, value=str(value) if value and key == "required_level" else "")
            fields = tk.Frame(tile, bg=self.panel)
            fields.pack(fill="x")
            for label, variable in (("Min", lower), ("Max", upper)):
                cell = tk.Frame(fields, bg=self.panel)
                cell.pack(side="left", padx=(0, px(6)))
                self._field(label, self._entry(cell, variable, width=6))
                variable.trace_add("write", lambda *_, checked=checked: self._level_edited(checked))
            self.level_filters[key] = (checked, lower, upper)

    def _level_edited(self, checked):
        checked.set(True)
        self._query_changed()

    def _level_ranges(self):
        ranges = {key: (lower.get().strip(), upper.get().strip())
                  for key, (checked, lower, upper) in self.level_filters.items() if checked.get()}
        try:
            for levels in ranges.values():
                market_level_bounds(levels)
        except ValueError:
            raise ValueError(self.text("Stufen sind ganze Zahlen von 1 bis 100, Min nicht über Max.",
                                       "Levels are whole numbers from 1 to 100, with min not above max.")) from None
        return ranges

    def _league_choices(self):
        saved = (self.listing.league, self.previous_league, self.league.get())
        names = [name for value in saved if (name := trade_league_name(value))]
        return tuple(dict.fromkeys((*self.available, *names)))

    def _update_league_choices(self):
        self.available, pending = trade_leagues.snapshot()
        self.league_job = self.window.after(150, self._update_league_choices) if pending else None
        if pending:
            return
        item_league = self.listing.league if self.listing else None
        if not self.previous_league and not item_league and not self.league_touched and self.available:
            self.league.set(self.available[0])
            if self.listing:
                self._invalidate_results()


    def _filters(self, parent):
        px, theme = self.px, self.theme
        rows = market_trade_filters(self.listing)
        self._rule(parent, pady=(px(4), px(7)))
        heading = tk.Frame(parent, bg=self.panel)
        heading.pack(fill="x")
        self._label(heading, self.text("Modifikatoren", "Modifiers"), bold=True).pack(side="left")
        if not self.listing.unique:
            tk.Checkbutton(heading, text=self.text("Leere Affixe einblenden", "Show empty affixes"),
                           variable=self.show_empty, command=self._toggle_empty, bg=self.panel, fg=theme.text,
                           font=(self.family, 9), activebackground=self.panel, activeforeground=theme.text,
                           selectcolor=self.field, highlightthickness=0, bd=0, padx=0, pady=0,
                           cursor="hand2").pack(side="right")
        self.mod_box = tk.Frame(parent, bg=self.panel)
        self.mod_box.pack(fill="x", pady=(px(3), 0))
        self.affix_details = market_affix_details(self.listing)
        self.affix_sections = {}
        for key, german, english in self.SECTIONS:
            section = tk.Frame(self.mod_box, bg=self.panel)
            if key != "implicit":
                # The implicit stands right below the heading; the other groups open with a labelled divider.
                self._rule(section, pady=(px(5), px(4)))
                self._label(section, self.text(german, english), bold=True, points=8,
                            color=getattr(theme, "muted", "#929292")).pack(anchor="w", pady=(0, px(1)))
            section.rows = tk.Frame(section, bg=self.panel)
            section.rows.pack(fill="x")
            section.empty = tk.Frame(section, bg=self.panel)
            section.empty.pack(fill="x")
            self.affix_sections[key] = section
        for row in rows:
            side = self._section_of(row)
            self._filter_row(self.affix_sections[side].rows, row, side=side)
        self._render_empty_slots()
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

    def _section_of(self, row):
        return self.affix_details.get(row.id, ("other", ""))[0]

    def _tier_text(self, tier):
        muted = getattr(self.theme, "muted", "#929292")
        if type(tier) is int:
            return f"T{tier}", self.theme.text
        if tier in self.TIERS:
            color = self.CORRUPTED if tier == "corrupted" else self.theme.accent if tier == "sanctified" else muted
            return self.text(*self.TIERS[tier]), color
        return ("–" if tier is None else ""), muted

    def _row_start(self, tile, checked, tier):
        """Checkbox and tier column, shared by modifier rows and free slots so their texts line up."""
        px = self.px
        tile.columnconfigure(1, minsize=px(42))
        tile.columnconfigure(2, weight=1)
        toggle = tk.Checkbutton(tile, variable=checked, command=self._query_changed, bg=self.panel,
                                fg=self.theme.text, activebackground=self.panel, activeforeground=self.theme.text,
                                selectcolor=self.field, highlightthickness=0, bd=0, padx=0, pady=px(3),
                                cursor="hand2" if checked else "",
                                state="normal" if checked else "disabled")
        toggle.grid(row=0, column=0, sticky="w")
        text, color = self._tier_text(tier)
        tk.Label(tile, text=text, anchor="w", bg=self.panel, fg=color, bd=0, padx=0, pady=0,
                 font=(self.family, 9, "bold")).grid(row=0, column=1, sticky="w", padx=(px(5), px(4)))
        return toggle

    def _arrange_sections(self):
        for key, _, _ in self.SECTIONS:
            section = self.affix_sections[key]
            section.pack_forget()
            if section.rows.winfo_children() or section.empty.winfo_children():
                section.pack(fill="x")

    def _toggle_empty(self):
        self._render_empty_slots()
        if hasattr(self.app, "save_preferences"):
            self.app.save_preferences(item_check_empty_affixes=self.show_empty.get())

    def _render_empty_slots(self):
        """Free prefix and suffix slots up to the chosen rarity, each ready for a modifier from the affix database."""
        if not hasattr(self, "affix_sections"):
            return
        rarity = self._rarity_key()
        limit = AFFIX_LIMITS.get(rarity, 3) if rarity else 0
        for side in ("Prefix", "Suffix"):
            box = self.affix_sections[side].empty
            for child in box.winfo_children():
                child.destroy()
            if not self.show_empty.get():
                continue
            used = sum(controls.side == side for controls in self.filter_rows)
            choices = market_affix_choices(self.listing, side, self.language)
            for _ in range(max(0, limit - used) if choices else 0):
                self._empty_slot(box, side, choices)
        self._arrange_sections()

    def _empty_slot(self, parent, side, choices):
        px, theme = self.px, self.theme
        muted = getattr(theme, "muted", "#929292")
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        self._row_start(tile, None, "")
        caption = self.text("Freies Präfix", "Open prefix") if side == "Prefix" else self.text("Freies Suffix", "Open suffix")
        self._label(tile, caption, color=muted).grid(row=0, column=2, sticky="w")
        labels = tuple(row.text for row in choices)
        hint = self.text("+ Mod hinzufügen …", "+ Add modifier …")
        field = holder.field = self._combo(tile, labels, width=38, readonly=False)
        field.set(hint)
        field.configure(foreground=muted)
        field.grid(row=0, column=3, columnspan=3, sticky="e")
        # Suggestions while typing; the arrow still lists every modifier of this side.
        hints = holder.hints = tk.Frame(tile, bg=self.field, highlightthickness=1, highlightbackground=self.edge)
        shown = SimpleNamespace(rows=(), index=0)

        def matching(text):
            words = text.casefold().split()
            rows = [row for row in choices if words and all(word in row.text.casefold() for word in words)]
            # Whole words first, then the shortest text: "leben" lists "+# zu maximalem Leben" before longer lines.
            return sorted(rows, key=lambda row: (sum(f" {word}" not in f" {row.text.casefold()}" for word in words),
                                                 len(row.text)))

        def mark(position):
            shown.index = position
            for index, label in enumerate(hints.winfo_children()):
                label.configure(bg=self.active if index == position else self.field)

        def show(rows):
            if not hints.winfo_exists():
                return
            for child in hints.winfo_children():
                child.destroy()
            shown.rows, shown.index = tuple(rows[:8]), 0
            if not shown.rows:
                hints.grid_remove()
                return
            for position, row in enumerate(shown.rows):
                label = tk.Label(hints, text=row.text, anchor="w", bg=self.field, fg=theme.text, bd=0,
                                 padx=px(7), pady=px(3), font=(self.family, 10), cursor="hand2")
                label.pack(fill="x")
                label.bind("<Button-1>", lambda _, row=row: choose(row))
                label.bind("<Enter>", lambda _, position=position: mark(position))
            mark(0)
            hints.grid(row=1, column=3, columnspan=3, sticky="ew", pady=(px(2), 0))

        def choose(row):
            self.window.after_idle(lambda: self._add_affix(side, row))

        def focus_in(_):
            if field.get() == hint:
                field.set("")
                field.configure(foreground=theme.text)

        def focus_out(_):
            show(())
            if field.winfo_exists() and not field.get().strip():
                field.set(hint)
                field.configure(foreground=muted)

        def typed(event):
            if event.keysym not in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab"):
                show(matching(field.get()))

        def move(step):
            if not shown.rows:
                return None  # The combobox opens its full list instead.
            mark((shown.index + step) % len(shown.rows))
            return "break"

        def pick(_=None):
            text = field.get().strip()
            row = shown.rows[shown.index] if shown.rows else next(
                (row for row in choices if row.text == text), None) or next(iter(matching(text)), None)
            if row:
                choose(row)
            return "break"

        def close(_):
            if shown.rows:
                show(())
                return "break"
            return None

        field.bind("<FocusIn>", focus_in, add="+")
        field.bind("<FocusOut>", focus_out, add="+")
        field.bind("<KeyRelease>", typed, add="+")
        field.bind("<Down>", lambda _: move(1))
        field.bind("<Up>", lambda _: move(-1))
        field.bind("<Escape>", close)
        field.bind("<<ComboboxSelected>>", pick, add="+")
        field.bind("<Return>", pick, add="+")
        field.bind("<KP_Enter>", pick, add="+")

    def _add_affix(self, side, row):
        known = next((controls for controls in self.filter_rows if controls.modifier.id == row.id), None)
        if known:
            known.checked.set(True)
        else:
            self._filter_row(self.affix_sections[side].rows, row, side=side, added=True)
        self._render_empty_slots()
        self._query_changed()

    def _remove_affix(self, controls):
        if self.open_bounds and self.open_bounds.master.master is controls.holder:
            self.open_bounds = None
        self.filter_rows.remove(controls)
        controls.holder.destroy()
        self._render_empty_slots()
        self._query_changed()

    def _filter_row(self, parent, row, *, side="", added=False):
        theme, px = self.theme, self.px
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        checked = tk.BooleanVar(self.window, value=row.selected)
        toggle = self._row_start(tile, checked, "" if added else self.affix_details.get(row.id, ("other", ""))[1])
        caption = self._label(tile, _display_line(row.text, self.language))
        caption.configure(cursor="hand2")
        caption.grid(row=0, column=2, sticky="ew")
        caption.bind("<Button-1>", lambda _: toggle.invoke())
        self._wrap(caption)
        bounds = tk.Frame(tile, bg=theme.control, padx=px(6), pady=px(6))
        lo, hi, override = (tk.StringVar(self.window) for _ in range(3))
        adjust = self._button(tile, "", lambda: self._toggle_bounds(bounds))
        adjust.configure(width=0)
        adjust.grid(row=0, column=3, sticky="e", padx=(px(6), 0))
        controls = _ModifierControls(row, checked, lo, hi, override, adjust, [], side=side, added=added, holder=holder)
        self.filter_rows.append(controls)
        if added:
            # Added from the affix database: no roll of this item to lock, but it can go again.
            self._button(tile, "✕", lambda: self._remove_affix(controls)).grid(row=0, column=5, sticky="e",
                                                                              padx=(px(4), 0))
        self._set_bounds(controls)
        if "|" not in row.id:
            for label, variable in (("Min", lo), ("Max", hi), ("± %", override)):
                if variable is override and not (lo.get() or hi.get()):
                    continue
                cell = tk.Frame(bounds, bg=theme.control)
                cell.pack(side="left", anchor="s", padx=(0, px(6)))
                entry = self._entry(cell, variable, width=7)
                self._field(label, entry)
                controls.inputs.append(entry)
            exact_low, exact_high = market_trade_bounds(row, 0)
            if exact_low is not None and exact_low == exact_high:
                controls.roll = exact_low
                controls.lock = self._button(tile, "", lambda: self._toggle_lock(controls))
                controls.lock.grid(row=0, column=4, sticky="e", padx=(px(4), 0))
            reset = self._button(bounds, self.text("Standard", "Default"), lambda: controls.tolerance.set(""))
            reset.pack(side="left", anchor="s")
            controls.inputs.append(reset)
        only = self._button(bounds, self.text("Nur diesen Mod", "Only this modifier"), lambda: self._only_filter(checked))
        only.pack(side="left", anchor="s", padx=(px(6), 0))
        override.trace_add("write", lambda *_: self._update_row_tolerance(controls))
        for value in (lo, hi):
            value.trace_add("write", lambda *_: self._bounds_edited(controls))

    def _toggle_bounds(self, bounds):
        if self.open_bounds:
            self.open_bounds.grid_remove()
        self.open_bounds = None if bounds is self.open_bounds else bounds
        if self.open_bounds:
            self.open_bounds.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(self.px(4), 0))

    def _only_filter(self, chosen):
        for controls in self.filter_rows:
            controls.checked.set(controls.checked is chosen)
        self._query_changed()

    def _number(self, number):
        if number is None:
            return ""
        value = f"{number:g}"
        return value.replace(".", ",") if self.language != "en" else value

    def _write_bounds(self, controls, lower, upper):
        controls.updating = True
        try:
            controls.minimum.set(lower)
            controls.maximum.set(upper)
        finally:
            controls.updating = False

    def _set_bounds(self, controls):
        percent = controls.tolerance.get().strip() or self.tolerance.get()
        try:
            lower, upper = market_trade_bounds(controls.modifier, percent)
        except ValueError:
            return False
        self._write_bounds(controls, self._number(lower), self._number(upper))
        return True

    def _update_tolerance(self, *_):
        for controls in self.filter_rows:
            if controls.saved_bounds is None and not controls.manual_bounds and not controls.tolerance.get().strip():
                self._set_bounds(controls)
        self._query_changed()

    def _update_row_tolerance(self, controls):
        if controls.updating:
            return
        if self._set_bounds(controls):
            controls.manual_bounds = False
        self._query_changed()

    def _bounds_edited(self, controls):
        if not controls.updating:
            controls.manual_bounds = True
            if controls.tolerance.get():
                controls.updating = True
                try:
                    controls.tolerance.set("")
                finally:
                    controls.updating = False
            self._query_changed()

    def _toggle_lock(self, controls):
        saved = controls.saved_bounds
        if saved is not None:
            controls.saved_bounds = None
            if controls.manual_bounds or not self._set_bounds(controls):
                self._write_bounds(controls, *saved)
        else:
            controls.saved_bounds = controls.minimum.get(), controls.maximum.get()
            roll = self._number(controls.roll)
            self._write_bounds(controls, roll, roll)
        self._query_changed()

    def _refresh_filters(self):
        for controls in self.filter_rows:
            lower, upper = controls.minimum.get(), controls.maximum.get()
            value = lower if lower == upper else f"{lower or '…'}–{upper or '…'}"
            controls.details.configure(text=(value or self.text("Optionen", "Options")) + "  ▾")
            locked = controls.saved_bounds is not None
            checked = controls.checked.get()
            if lock := controls.lock:
                caption = self.text("Fixiert", "Locked") if locked else self.text("Fix", "Lock")
                symbol = "locked" if locked else "unlocked"
                if getattr(lock, "symbol", "") != symbol:
                    lock.symbol = symbol
                    lock.image = hud_icon(lock, symbol, self.px(14), self.theme.accent if locked else self.theme.text)
                lock.configure(text=caption, image=lock.image, compound="left", width=8,
                               style="Outline.Trade.TButton" if locked else "Trade.TButton",
                               state="normal" if checked else "disabled")
            for entry in controls.inputs:
                entry.configure(state="normal" if checked and not locked else "disabled")
        selected = sum(controls.checked.get() for controls in self.filter_rows)
        count = f"{selected} / {len(self.filter_rows)}"
        self.count.configure(text=f"{count} " + self.text("Mods gewählt", "mods selected"))

    def _offer_panel(self, parent):
        px = self.px
        self._rule(parent, pady=(px(12), px(9)))
        self._label(parent, self.text("Passende Angebote", "Matching listings"), bold=True).pack(anchor="w")
        controls = tk.Frame(parent, bg=self.panel)
        controls.pack(fill="x", pady=(px(7), 0))
        units = tk.Frame(controls, bg=self.panel)
        units.pack(side="left")
        self.unit_buttons = {}
        for ident, unit, german in (("", "", ""), *self.CURRENCIES):
            art = build_icon(units, market_unit_art(unit), px(24)) if ident else None
            title = self.text(german, unit) if ident else self.text("Alle", "All")
            button = tk.Button(units, text=title, image=art or "", compound="none",
                               command=lambda ident=ident: self._pick_currency(ident), bg=self.field,
                               fg=self.theme.text, activebackground=self.active, activeforeground=self.theme.text,
                               bd=0, relief="flat", highlightthickness=1, highlightbackground=self.edge,
                               highlightcolor=self.theme.accent, padx=px(5), pady=px(4), cursor="hand2",
                               font=(self.family, 9))
            button.image = art
            if art:
                button.configure(width=px(35), height=px(28), padx=px(3), pady=px(3))
            button.pack(side="left", padx=(0, px(4)))
            self.unit_buttons[ident] = button
        self.unit_buttons[""].configure(bg=self.active, highlightbackground=self.theme.accent)
        self._combo(controls, (self.text("Günstigste zuerst", "Cheapest first"),
                               self.text("Teuerste zuerst", "Most expensive first")),
                    variable=self.price_order, width=17).pack(side="right")
        self._combo(controls, tuple(map(self._choice_label, self.LISTED)), variable=self.listed,
                    width=24).pack(side="right", padx=(px(8), px(7)))

        self.limits = tk.Frame(parent, bg=self.panel)
        for label, variable in ((self.text("Min. Preis", "Min. price"), self.price_minimum),
                                (self.text("Max. Preis", "Max. price"), self.price_maximum)):
            cell = tk.Frame(self.limits, bg=self.panel)
            cell.pack(side="left", padx=(0, px(7)))
            self._field(label, self._entry(cell, variable))
        status_area = self.status_area = tk.Frame(parent, bg=self.panel)
        status_area.pack(fill="x", pady=(px(6), 0))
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
            self.limits.pack(fill="x", before=self.status_area, pady=(self.px(4), 0))
        else:
            self.limits.pack_forget()
        self.price_minimum.set("")
        self.price_maximum.set("")
        self._query_changed()

    def _footer(self):
        px = self.px
        self.actions.pack(side="bottom", fill="x", before=self.viewport)
        self._rule(self.actions)
        footer = tk.Frame(self.actions, bg=self.theme.control, padx=px(14), pady=px(7))
        footer.pack(fill="x")
        self.search_button = self._button(footer, self.text("Angebote suchen", "Search listings"),
                                          self._search_offers, role="Primary")
        self.search_button.pack(side="right")
        if self.request_job is not None:
            self.search_button.configure(state="disabled")
        self._button(footer, self.text("PoE2 Trade öffnen ↗", "Open PoE2 Trade ↗"),
                     self._open_trade, role="Outline").pack(side="right", padx=(px(6), px(6)))
        self.count = self._label(footer)
        self.count.pack(side="left")

    def _query_changed(self, *_):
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
            self._edit_league()
            raise ValueError(self.text("Gib den Namen deiner Liga ein.", "Enter the name of your league."))
        enabled = [controls for controls in self.filter_rows if controls.checked.get()]
        if any(controls.saved_bounds is None and not controls.manual_bounds and controls.tolerance.get().strip()
               and not self._valid_tolerance(controls.tolerance.get()) for controls in enabled):
            raise ValueError(self.text("Die Toleranz muss zwischen 0 und 100 liegen.", "Tolerance must be between 0 and 100."))
        selected = {controls.modifier.id for controls in enabled}
        bounds = {controls.modifier.id: (controls.minimum.get(), controls.maximum.get()) for controls in enabled}
        base = self.base_values[self.base_field.current()][0] if self.base_field else None
        levels = self._level_ranges()
        try:
            query = market_search_payload(self.listing, selected, self.tolerance.get(), base=base,
                                          status=self._choice_key(self.STATUSES, self.availability), bounds=bounds,
                                          rarity=self._rarity_key(), listed=self._choice_key(self.LISTED, self.listed),
                                          extra=tuple(controls.modifier for controls in enabled if controls.added),
                                          states=tuple(key for key, checked in self.state_filters.items()
                                                       if checked.get()),
                                          currency=self.currency, minimum=self.price_minimum.get(),
                                          maximum=self.price_maximum.get(),
                                          sort="asc" if self.price_order.get() == self.text("Günstigste zuerst",
                                              "Cheapest first") else "desc",
                                          item_level=levels.get("item_level"),
                                          required_level=levels.get("required_level"))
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
        status = query["query"]["status"]["option"]
        # The website's listing service knows only some seller states; its answer then shows any seller.
        relaxed = deepcopy(query)
        relaxed["query"]["status"] = {"option": "any"}

        def load():
            try:
                if self.website_any_status and status not in self.WEBSITE_STATUSES:
                    outcome.put(((fetch_trade_offers(league, relaxed, cursor=cursor), True), None))
                    return
                try:
                    outcome.put(((fetch_trade_offers(league, query, cursor=cursor), False), None))
                except TradeOfferError as error:
                    if error.code != "query" or status in self.WEBSITE_STATUSES:
                        raise
                    outcome.put(((fetch_trade_offers(league, relaxed, cursor=cursor), True), None))
            except TradeOfferError as error:
                outcome.put((None, error.code))
            except (OSError, ValueError):
                outcome.put((None, "source_unavailable"))

        def poll():
            try:
                result, error = outcome.get_nowait()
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
            page, relaxed_status = result
            self.website_any_status = self.website_any_status or relaxed_status
            outside, rarity, state = self._publish_offers(page, self._offer_levels(query), self._offer_rarity(query),
                                                          self._offer_states(query))
            self.next_cursor = page.next_cursor if page.next_cursor != cursor else None
            if self.next_cursor:
                self.more.pack(fill="x", pady=(self.px(5), 0))
            else:
                self.more.pack_forget()
            notes = []
            if outside and rarity:
                notes.append(self.text(f"{outside + rarity} Angebote passen nicht zu den gewählten Stufen oder der "
                                       "Seltenheit und sind ausgeblendet.",
                                       f"{outside + rarity} listings do not match the chosen levels or rarity "
                                       "and are hidden."))
            elif outside:
                notes.append(self.text(f"{outside} Angebote liegen außerhalb der gewählten Stufen und sind ausgeblendet.",
                                       f"{outside} listings fall outside the chosen levels and are hidden."))
            elif rarity:
                notes.append(self.text(f"{rarity} Angebote haben eine andere Seltenheit und sind ausgeblendet.",
                                       f"{rarity} listings have another rarity and are hidden."))
            if state:
                notes.append(self.text(f"{state} Angebote haben einen anderen Zustand und sind ausgeblendet.",
                                       f"{state} listings are in another state and are hidden."))
            if not notes and not self.results.winfo_children():
                notes.append(self.text("Die Angebote enthalten keinen lesbaren Itemtext.",
                                       "The listings contain no readable item text.") if page.offers else
                             self.text("Keine Angebote für diese Filter.", "No listings match these filters."))
            if note := self._website_note(relaxed_status, query):
                notes.append(note)
            self._status(" ".join(notes))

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

    def _website_note(self, relaxed_status, query):
        """Name the filters the website's listing service ignores; the Trade link keeps all of them."""
        ignored = []
        if relaxed_status:
            ignored.append(f"„{self.availability.get()}“" if self.language != "en" else f"“{self.availability.get()}”")
        if query["query"].get("filters", {}).get("trade_filters", {}).get("filters", {}).get("indexed"):
            ignored.append(self.text("das Listungsalter", "the listing age"))
        if not ignored:
            return ""
        return self.text(f"Die Website filtert {' und '.join(ignored)} noch nicht. „PoE2 Trade öffnen“ sucht genau.",
                         f"The website does not filter {' and '.join(ignored)} yet. “Open PoE2 Trade” searches exactly.")

    @staticmethod
    def _offer_rarity(query):
        filters = query["query"].get("filters", {}).get("type_filters", {}).get("filters", {})
        return filters.get("rarity", {}).get("option", "")

    @staticmethod
    def _offer_states(query):
        return tuple(query["query"].get("filters", {}).get("misc_filters", {}).get("filters", {}))

    @staticmethod
    def _offer_levels(query):
        """Level ranges sent with the search; listings outside them are not shown."""
        filters = query["query"].get("filters", {})
        return (filters.get("type_filters", {}).get("filters", {}).get("ilvl", {}),
                filters.get("req_filters", {}).get("filters", {}).get("lvl", {}))

    def _publish_offers(self, page, levels=({}, {}), rarity="", states=()):
        """Show new listings; returns how many fall outside the levels, have another rarity or another state."""
        px = self.px
        hidden = 0
        other_rarity = 0
        other_state = 0
        for offer in page.offers:
            if offer.id in self.seen_offers:
                continue
            gear = self._copied_gear(offer.text)
            if not gear:
                continue
            self.seen_offers.add(offer.id)
            if any(levels):
                # Kept even where the listing source ignores level filters.
                values = item_levels(gear)
                if any(value is not None and not limits.get("min", value) <= value <= limits.get("max", value)
                       for value, limits in zip(values, levels)):
                    hidden += 1
                    continue
            if offer.sockets:
                gear["socketed"] = [{"name": name} if name else None for name in offer.sockets]
            card = item_card(gear, self.language)
            # The website ignores the rarity filter, so it is applied to the listed items here.
            if rarity and (card.rarity in ("unique", "relic") if rarity == "nonunique" else card.rarity != rarity):
                other_rarity += 1
                continue
            if states:
                # The website ignores the state filters as well; twice corrupted listings are corrupted, too.
                found = set(market_item_states(offer.text))
                if "twice_corrupted" in found:
                    found.add("corrupted")
                if not found.issuperset(states):
                    other_state += 1
                    continue
            self._rule(self.results, pady=(px(3), px(3)))
            row = tk.Frame(self.results, bg=self.panel)
            row.pack(fill="x")
            row.columnconfigure(1, weight=1)
            if card.icon and (art := build_icon(row, card.icon, px(36))):
                picture = tk.Label(row, bg=self.field, image=art, bd=0)
                picture.image = art
                picture.grid(row=0, column=0, rowspan=2, padx=(0, px(7)))
            label = self._button(row, card.title or card.base, lambda row=row, card=card: self._inspect_offer(row, card))
            label.grid(row=0, column=1, sticky="ew")
            label.trade_card = card
            details = [card.base] if card.base and card.base != card.title else []
            details.append("Online" if offer.online else "Offline")
            self._label(row, " · ".join(details), points=8).grid(row=1, column=1, sticky="ew")
            amount = self._label(row, self._number(offer.amount), bold=True)
            if art := build_icon(row, market_unit_art(offer.currency), px(19)):
                amount.configure(image=art, compound="right", padx=px(4))
                amount.image = art
            else:
                amount.configure(text=f"{self._number(offer.amount)} {offer.currency}")
            amount.grid(row=0, column=2, padx=px(5), sticky="e")
            if offer.trade_url:
                self._button(row, self.text("Zum Trade", "Trade"),
                             lambda url=offer.trade_url: self._open_browser(url)).grid(row=0, column=3, sticky="e")
        return hidden, other_rarity, other_state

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

    def _body_configured(self, _):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self.fit_job is None and self.window.winfo_ismapped():
            self.fit_job = self.window.after_idle(self._fit_height)

    def _fit_height(self):
        self.fit_job = None
        window, px = self.window, self.px
        extra = self.body.winfo_reqheight() - self.canvas.winfo_height()
        if extra <= 0:
            return
        x, y = window.winfo_x(), window.winfo_y()
        width, height = window.winfo_width(), window.winfo_height()
        _, top, _, bottom = self._work_area(window)
        fitted = min(height + extra, bottom - top - px(52))
        if fitted > height:
            y = max(top, min(y, bottom - fitted - px(40)))
            window.geometry(f"{width}x{fitted}+{x}+{y}")

    def _on_destroy(self, event):
        if event.widget is not self.window:
            return
        for job in (self.league_job, self.request_job, self.fit_job):
            if job is not None:
                self.window.after_cancel(job)

    def _work_area(self, anchor):
        native = getattr(self.app, "native", None)
        x, y = anchor.winfo_rootx(), anchor.winfo_rooty()
        w, h = anchor.winfo_width(), anchor.winfo_height()
        workarea = native.work_area(rect=(x, y, x + w, y + h)) if native else None
        return workarea or (0, 0, anchor.winfo_screenwidth(), anchor.winfo_screenheight())

    def _show(self, owner):
        window, px = self.window, self.px
        native = getattr(self.app, "native", None)
        x, y = owner.winfo_rootx(), owner.winfo_rooty()
        w, h = owner.winfo_width(), owner.winfo_height()
        left, top, right, bottom = self._work_area(owner)
        width = min(px(self.WIDTH), max(1, right - left - px(20)))
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        window.update_idletasks()
        self.canvas.configure(height=max(px(self.MIN_VIEWPORT_HEIGHT), self.body.winfo_reqheight()))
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
