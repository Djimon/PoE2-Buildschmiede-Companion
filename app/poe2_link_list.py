"""Link list (design A1): the targets of an article as rows in one card.

Runbook rows read in gold and end in ›, web rows in the body ink and end in ↗. Each row keeps a
real button with the plain title, so keyboard focus, invoke() and caption lookups stay unchanged.
"""

import tkinter as tk
from urllib.parse import urlsplit

from poe2_overlay_theme_art import mix_color

ICON_SIZE = 20
WEB_ICONS = {"buildschmiede.de": "brand", "www.buildschmiede.de": "brand"}


def web_icon(url):
    """Our own pages carry the brand mark, reference sites a neutral book."""
    return WEB_ICONS.get(urlsplit(url or "").hostname or "", "book")


class LinkList:
    def __init__(self, window, parent, *, external=False):
        self.window = window
        self.external = external
        theme, px = window.theme, window.layout.px
        self.surface = window.card_shell(parent, border=theme.edge, radius=px(9), inset=px(2))
        self.fill = self.surface.fill
        self.hover = mix_color(self.fill, theme.text, .07)
        self.rows = []

    # The lexicon packs, hides and checks its link rows like any other container.
    def pack(self, **options):
        self.surface.pack(**options)
        return self

    def pack_forget(self):
        self.surface.pack_forget()

    def winfo_manager(self):
        return self.surface.winfo_manager()

    def add(self, title, action, *, icon="", art="", subtitle=""):
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        fill = self.fill
        body = self.surface.body
        if self.rows:
            tk.Frame(body, bg=mix_color(fill, theme.edge, .75), height=max(1, px(1))).pack(fill="x", padx=px(8))
        muted = mix_color(theme.text, fill, .38)
        ink = theme.text if self.external else theme.accent
        row = tk.Frame(body, bg=fill, cursor="hand2")
        row.pack(fill="x")
        glyph = tk.Label(row, text="↗" if self.external else "›", bg=fill, fg=muted if self.external else theme.accent,
                         font=window.ui_font(10 if self.external else 13, "bold"), bd=0, padx=0, pady=0, cursor="hand2")
        glyph.pack(side="right", padx=(px(6), px(9)))
        picture = None
        if icon or art:
            picture = tk.Label(row, bg=fill, bd=0, padx=0, pady=0, cursor="hand2")
            window._set_hud_icon(picture, icon or "lookup", window._icon_pixels(ICON_SIZE),
                                 muted if self.external else theme.accent, artwork=art)
            picture.pack(side="left", padx=(px(8), 0), pady=px(4))
        texts = tk.Frame(row, bg=fill, width=1, cursor="hand2")
        texts.pack(side="left", fill="x", expand=True)
        button = window.small_button(texts, title, action)
        button.configure(anchor="w", justify="left", width=1, bd=0, relief="flat", overrelief="flat",
                         padx=px(8), pady=px(5) if not subtitle else px(4), highlightthickness=0,
                         font=window.ui_font(10, "bold" if not self.external else "normal"),
                         bg=fill, fg=ink, activebackground=self.hover, activeforeground=ink)
        button.pack(fill="x")
        parts = [row, glyph, texts, button] + ([picture] if picture else [])
        if subtitle:
            note = tk.Label(texts, text=subtitle, width=1, anchor="w", justify="left", bg=fill, fg=muted,
                            font=window.ui_font(9), bd=0, padx=px(8), pady=0, cursor="hand2")
            note.pack(fill="x", pady=(0, px(5)))
            parts.append(note)
            button.link_subtitle = note
        button.link_row, button.link_glyph = row, glyph

        def paint(color):
            for part in parts:
                part.configure(bg=color)
            button.configure(activebackground=color)

        def fit(event):
            wrap = max(1, event.width - 2 * px(8))
            for part in parts[3:]:
                if part is not picture and part.winfo_pixels(part.cget("wraplength")) != wrap:
                    part.configure(wraplength=wrap)

        for part in parts:
            part.bind("<Enter>", lambda _event: paint(self.hover), add="+")
            part.bind("<Leave>", lambda _event: paint(fill), add="+")
            if part is not button:
                part.bind("<ButtonRelease-1>", lambda _event: button.invoke(), add="+")
        texts.bind("<Configure>", fit)
        self.rows.append(button)
        return button
