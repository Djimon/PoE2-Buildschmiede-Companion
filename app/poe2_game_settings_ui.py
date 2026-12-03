"""Browse the bundled recommendations for PoE 2 game settings in the Companion."""

from functools import lru_cache
import tkinter as tk
from urllib.parse import urlsplit
import webbrowser

from poe2_hud_icons import hud_icon
from poe2_overlay_controls import GuideSearchEntry
from poe2_overlay_lookup import QUERY_LIMIT, editorial_entries, search_text
from poe2_overlay_theme_art import mix_color
from poe2_r18_features import BASE_DIR, read_json


@lru_cache(maxsize=1)
def game_settings_catalog():
    return read_json(BASE_DIR / "shared-data" / "game-settings-guide.json")


def render_game_settings(window, parent, entry):
    render_settings_panel(parent, window.display_language, window.theme, window.layout.px, window.ui_font,
                          window=window, entry=entry)


def render_settings_panel(parent, language, theme, px, ui_font, *, window=None, entry=None):
    """Show a categorized overview in the tutorial or the searchable guide in the HUD."""
    english = language == "en"
    label_lang = "de" if language == "de" else "en"
    prose_lang = "en" if english else "de"
    guide = game_settings_catalog()
    categories = guide.get("categories", ())
    faq = guide.get("faq", {})
    surface = window.hud_bg if window else theme.control
    line = theme.edge if window else mix_color(surface, theme.text, .12)
    muted = mix_color(theme.text, theme.control, .32)
    gold = theme.accent if window else mix_color(theme.accent, surface, .23)
    panel = tk.Frame(parent, bg=surface)
    if not window:
        panel.configure(padx=px(12), pady=px(9))
    panel.pack(fill="x")
    expanded = window.game_settings_expanded if window else set()
    icons = {"grafik": "modifier", "spiel": "settings", "benutzeroberflaeche": "compact",
             "ton": "detailed", "eingabe": "keyboard", "benachrichtigungen": "faq"}

    def label(container, text, *, color=theme.text, points=10, font=None, bottom=0):
        control = tk.Label(container, text=text, width=1, anchor="w", justify="left", bd=0,
                           bg=surface, fg=color, padx=0, pady=0, font=font or ui_font(points))
        control.pack(fill="x", pady=(0, px(bottom)))

        def wrap(event):
            width = max(1, event.width - 2 * control.winfo_pixels(control.cget("padx")))
            if control.winfo_pixels(control.cget("wraplength")) != width:
                control.configure(wraplength=width)

        control.bind("<Configure>", wrap)
        return control

    intro_text = "Recommended PC settings" if english else "Empfohlene PC-Startwerte"
    if patch := guide.get("patch"):
        intro_text += f" · PoE 2 {patch}"
    if window:
        title = label(panel, entry.title, color=theme.accent, font=window.title_font(11, "bold"), bottom=3)
    intro = label(panel, intro_text, color=muted, points=9, bottom=8)
    if not categories:
        intro.configure(text="The guide is currently unavailable." if english else
                        "Der Guide ist gerade nicht verfügbar.")
        return

    results = tk.Frame(panel, bg=surface)

    row_color = window.lookup_badge_color(entry) if window else None

    def row(container, text, command, *, marker="", icon="settings", value=""):
        if window:
            item, badge = window.lookup_row(container, text, command, icon, row_color, badge=value or marker)
            return item, None if value else badge

        item = tk.Frame(container, bg=surface)
        item.pack(fill="x")
        button = tk.Button(item, text=text, command=command, cursor="hand2", width=1, anchor="w", justify="left",
                           font=ui_font(10, "bold" if value else "normal"),
                           bg=surface, activebackground=theme.active, activeforeground=theme.text, fg=theme.text,
                           relief="flat", overrelief="flat", bd=0, highlightthickness=1,
                           highlightbackground=surface, highlightcolor=gold, padx=px(5), pady=px(4 if value else 5))
        button.pack(fill="x")
        indicator = tk.Label(button, text=marker, bg=surface, fg=muted, font=ui_font(12), bd=0)
        indicator.place(relx=1, rely=.5, x=-px(6), anchor="e")
        indicator.bind("<ButtonRelease-1>", lambda _: button.invoke())

        def bind_wrap(control, inset):
            def wrap(event):
                width = max(1, event.width - px(inset))
                if control.winfo_pixels(control.cget("wraplength")) != width:
                    control.configure(wraplength=width)

            control.bind("<Configure>", wrap)

        bind_wrap(button, 23)
        if value:
            value_button = tk.Button(item, text=value, command=command, width=1, anchor="w", justify="left",
                                     font=ui_font(10), bg=surface, fg=gold,
                                     activebackground=theme.active, activeforeground=theme.accent,
                                     cursor="hand2", relief="flat", bd=0, highlightthickness=0, takefocus=False,
                                     padx=px(6), pady=0)
            value_button.pack(fill="x", pady=(0, px(5)))
            bind_wrap(value_button, 12)
        tk.Frame(item, bg=line, height=px(1)).pack(fill="x")
        return item, indicator

    def disclosure(key, text, render, *, value="", icon="settings"):
        body = tk.Frame(results, bg=surface, padx=px(8), pady=px(6))

        def show():
            if not body.winfo_children():
                render(body)
            body.pack(fill="x", after=item)
            if indicator is not None:
                indicator.configure(text="-", fg=row_color if window else gold)

        def toggle():
            if body.winfo_manager():
                body.pack_forget()
                if indicator is not None:
                    indicator.configure(text="+", fg=row_color if window else muted)
                expanded.discard(key)
            else:
                expanded.add(key)
                show()
            if window:
                window._schedule_targets()

        item, indicator = row(results, text, toggle, marker="+", icon=icon, value=value)
        if key in expanded:
            show()

    def setting_body(body, category, setting):
        path = (category["label"][label_lang], *setting.get(f"menu_{label_lang}", [setting["label"][label_lang]]))
        label(body, " › ".join(path), color=muted, points=9, bottom=3)
        notes = setting.get("recommendation_note", {})
        if note := notes.get(language) or notes.get(prose_lang):
            label(body, note)
        if related := setting.get("guide"):
            destination = next((item for item in editorial_entries(language) if item.category == "tips"
                                and urlsplit(item.url).path == related["path"]), None)
            if destination:
                if window:
                    row(body, related["label"][prose_lang], lambda: window._pick_lookup(destination), marker="›")
                else:
                    row(body, related["label"][prose_lang], lambda: webbrowser.open(destination.url), marker="↗")

    def setting_row(category, setting):
        key = category["id"], setting["label"]["en"]
        recommendations = setting.get("recommendation", {})
        disclosure(key, setting["label"][label_lang], lambda body: setting_body(body, category, setting),
                   icon=icons.get(category["id"], "settings"),
                   value=recommendations.get(language) or recommendations.get(prose_lang, ""))

    if not window:
        results.pack(fill="x")
        heading_color = mix_color(surface, theme.accent, .10)
        for category in categories:
            heading = label(results, category["label"][label_lang], color=theme.accent, font=ui_font(13, "bold"))
            heading.configure(bg=heading_color, padx=px(6), pady=px(4))
            heading.pack_configure(pady=(px(8), px(4)))
            for setting in category["settings"]:
                setting_row(category, setting)
        return

    category_id, query = window.game_settings_filter
    search_value = tk.StringVar(panel, query)
    search_box = tk.Frame(panel, bg=theme.field_color, highlightthickness=1, highlightbackground=line)
    search_box.pack(fill="x", pady=(0, px(8)))
    search_box.columnconfigure(1, weight=1)
    field = GuideSearchEntry(search_box, width=1, textvariable=search_value,
                             bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                             selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                             font=ui_font(10), bd=0, highlightthickness=0)
    field.grid(row=0, column=1, sticky="nsew", ipady=px(4))

    def search_focus():
        field.focus_force()

    search_icon = tk.Button(search_box, command=search_focus, bg=theme.field_color, activebackground=theme.field_color,
                            cursor="hand2", bd=0, highlightthickness=0, takefocus=False, padx=px(6))
    search_icon.image = hud_icon(search_icon, "lookup", px(14), muted)
    search_icon.configure(image=search_icon.image)
    search_icon.grid(row=0, column=0, sticky="ns")
    prompt = tk.Button(search_box, text="Search settings" if english else "Einstellungen suchen",
                       command=search_focus, font=ui_font(10), anchor="w", cursor="hand2",
                       bg=theme.field_color, fg=muted, activebackground=theme.field_color, activeforeground=muted,
                       bd=0, relief="flat", highlightthickness=0, takefocus=False, padx=0, pady=0)
    clear = tk.Button(search_box, text="×", command=lambda: search_value.set(""),
                      bg=theme.field_color, fg=muted, activebackground=theme.field_color, activeforeground=theme.text,
                      font=ui_font(12), cursor="hand2", bd=0, highlightthickness=0, padx=px(7), pady=0)
    clear.grid(row=0, column=2, sticky="ns")
    results.pack(fill="x")

    def sync_search(_event=None):
        focused = field.focus_get() is field
        has_query = bool(search_value.get())
        if focused or has_query:
            prompt.place_forget()
        else:
            prompt.place(in_=field, relwidth=1, relheight=1)
            prompt.lift()
        if has_query:
            clear.grid()
        else:
            clear.grid_remove()
        search_box.configure(highlightbackground=gold if focused else line)
        window._schedule_targets()

    def faq_steps(body, item):
        for index, step in enumerate(item["steps"][prose_lang], 1):
            step_row = tk.Frame(body, bg=surface)
            step_row.pack(fill="x", pady=(0, px(5)))
            tk.Label(step_row, text=f"{index}.", bg=surface, fg=theme.accent, font=ui_font(10, "bold"),
                     bd=0, padx=0, pady=0).pack(side="left", anchor="n", padx=(0, px(6)))
            label(step_row, step)

    def faq_rows(terms):
        ignored = {"ich", "mein", "meine", "mir", "hab", "habe", "das", "der", "die", "ist", "sind",
                   "es", "und", "im", "bei", "wenn", "zu", "aber", "the", "my", "is", "are", "it",
                   "when", "and", "in", "on", "with", "a", "to", "at", "even", "though", "really"}
        query = set(terms) - ignored
        ranked = []
        for item in faq["entries"]:
            words = set(search_text(item["keywords"]).split())
            score = len(query & words)
            if not terms or query and score >= min(2, len(query)):
                ranked.append((score, item))
        if not ranked:
            return False
        if terms:
            label(results, faq["label"][prose_lang], color=theme.accent, font=ui_font(12, "bold"), bottom=4)
        label(results, faq["intro"][prose_lang], bottom=8)
        for _, item in sorted(ranked, key=lambda match: -match[0]):
            disclosure(("faq", item["id"]), item["label"][prose_lang],
                       lambda body, item=item: faq_steps(body, item), icon="faq")
        return True

    def back():
        if search_value.get():
            search_value.set("")
        elif category_id:
            select("")
        else:
            window._lookup_back()

    def select(ident):
        nonlocal category_id
        category_id = ident
        draw()

    def draw(*_):
        query = search_value.get()[:QUERY_LIMIT]
        window.game_settings_filter = category_id, query
        terms = search_text(query).split()
        active = next((category for category in categories if category["id"] == category_id), None)
        in_faq = bool(faq) and category_id == "faq" and not terms
        title.configure(text=faq["label"][prose_lang] if in_faq else
                        active["label"][label_lang] if active and not terms else entry.title)
        if in_faq:
            intro.pack_forget()
        elif not intro.winfo_manager():
            intro.pack(after=title, fill="x", pady=(0, px(8)))
        window.lookup_back.configure(command=back)
        for child in results.winfo_children():
            child.destroy()

        if in_faq:
            faq_rows(terms)
        elif not active and not terms:
            for category in categories:
                ident = category["id"]
                row(results, category["label"][label_lang], lambda ident=ident: select(ident),
                    marker="›", icon=icons.get(ident, "settings"))
            if faq:
                row(results, faq["label"][prose_lang], lambda: select("faq"), marker="›", icon="faq")
        else:
            visible = categories if terms else (active,)
            matched = False
            for category in visible:
                rows = []
                for setting in category["settings"]:
                    keywords = search_text(" ".join((*category["label"].values(), *setting["label"].values(),
                                                    *setting.get("keywords", ()),
                                                    *setting.get("menu_de", ()), *setting.get("menu_en", ()),
                                                    *setting.get("recommendation", {}).values(),
                                                    *setting.get("recommendation_note", {}).values())))
                    if all(term in keywords for term in terms):
                        rows.append(setting)
                if rows and terms:
                    label(results, category["label"][label_lang], color=gold, points=9, bottom=2)
                for setting in rows:
                    setting_row(category, setting)
                matched = matched or bool(rows)
            if terms and faq:
                matched = faq_rows(terms) or matched
            if not matched:
                label(results, "No matching settings." if english else "Keine passende Einstellung gefunden.", color=muted)
        sync_search()
        window.route_canvas.yview_moveto(0)

    field.bind("<FocusIn>", sync_search)
    field.bind("<FocusOut>", sync_search)

    def clear_search(_event):
        search_value.set("")
        return "break"

    field.bind("<Escape>", clear_search)
    trace = search_value.trace_add("write", draw)
    panel.bind("<Destroy>", lambda event: search_value.trace_remove("write", trace) if event.widget is panel else None)
    draw()
