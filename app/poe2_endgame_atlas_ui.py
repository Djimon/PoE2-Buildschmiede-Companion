"""Compact Tk guide for the bundled Endgame & Atlas data."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from urllib.parse import quote, urlencode
import webbrowser
from poe2_build_art import build_icon
from poe2_overlay_controls import FlowRow, ScrollArrows, detail_action, detail_variant
from poe2_overlay_theme_art import mix_color
from poe2_hud_icons import hud_icon
from poe2_language import area_label, display_label, ui_text
from poe2_lexicon_ui import league_visual
from poe2_r18_features import PALETTE, TIERS, hud_check_id, item_spans
from poe2_regex import LIMIT, query_length


ATLAS_TABS = {
    "progression": (("Fortschritt", "Fortschritt", "Progress"), "atlas_progression"),
    "quests": (("Atlas-Quests", "Atlas-Quests", "Atlas quests"), "atlas_quests"),
    "crafting": (("Crafting", "Crafting", "Crafting"), "build"),
    "affixes": (("Affixe", "Affixe", "Affixes"), "settings"),
    "tablets": (("Tafeln", "Tablets", "Tablets"), "atlas_tablets"),
}
TAB_GRID = ((0, 0, 3), (0, 3, 3), (1, 0, 2), (1, 2, 2), (1, 4, 2))
PROGRESSION_ANCHORS = {"early": "atlas-plan-early", "mid": "atlas-plan-mid", "late": "atlas-plan-end"}
WAYSTONE_ART = "topics/waystones.webp"
TABLET_ART = "atlas/tablet-generic.webp"
TIER_COLORS = {"early": "#d7dce0", "mid": "#e2c17d", "late": "#e6a49d"}
TABLET_TONE = "#c5b49b"
QUEST_ART = {
    "abyss": "atlas/abyss.webp",
    "breach": "topics/breach.webp",
    "delirium": "atlas/delirium.webp",
    "expedition": "atlas/expedition.webp",
    "ritual": "topics/ritual.webp",
    "atziri": "atlas/atziris-temple.webp",
}


def atlas_text(data, value, language):
    return data.get("localized_text", {}).get(language, {}).get(value, value)


class EndgamePanel(tk.Frame):
    def __init__(self, parent, path: Path, palette: dict, ui_font: str, title_font: str,
                 make_font=None, on_view_change=None, fit_height=None,
                 get_language=None, on_check=None, term_tips=None, scale_pixels=None, *,
                 embedded_navigation=True):
        super().__init__(parent, bg=palette["bg"], bd=0, highlightthickness=0)
        self.path = path
        self.palette = palette
        self.ui_font = ui_font
        self.title_font = title_font
        self.make_font = make_font or (lambda family, points, weight="normal": (family, points, weight))
        self.px = scale_pixels or int
        self.embedded_navigation = embedded_navigation
        self.tab_colors = {}
        self.color_headings = True
        self.tint_sections = True
        self.card_border = 0
        self.fit_job = None
        self.on_view_change = on_view_change
        self.fit_height = fit_height
        self.get_language = get_language or (lambda: "hybrid")
        self.on_check = on_check
        self.term_tips = term_tips
        self.boss_terms = []
        self.checklist = None
        self.rendered_language = None
        self.rendered_tab = None
        self.mode = "veteran"
        self.detail_overrides = {}
        self.variant_heading_width = 0
        self.tab = "progression"
        self.encounter = None
        self.stage_index = 0
        self.quest_index = 0
        self.quest_chooser = True
        self.quest_step = ""
        self.quest_jump = False
        self.quest_from_menu = False
        self.quest_steps = {}
        self.quest_choices = []
        self.quest_read_scroll = None
        self.card_grids = []
        self.quest_preview = None
        self.slot_index = 0
        self.build_index = 0
        self.layer_index = 0
        self.craft_view = "steps"
        self.tablet_view = "presets"
        self.tablet_index = 0
        self.tablet_query = ""
        self.preset_index = 0
        self.regex_index = 0
        self.page = 0
        self.focus_title = None
        self.lower_tiers = False
        self.details = False
        self.farming_open = False
        self.data = None
        self.rendered_mode = None
        self._build_ui()

    def _build_ui(self):
        px = self.px
        self.nav = tk.Frame(self, bg=self.palette["bg"])
        for column in range(6):
            self.nav.columnconfigure(column, weight=1, uniform="atlas-tabs")
        if self.embedded_navigation:
            self.nav.pack(fill="x", padx=px(5), pady=(px(4), px(4)))
        self.selectors = tk.Frame(self, bg=self.palette["bg"])
        self.selectors.pack(fill="x", padx=px(6), pady=(0, px(5)))
        self.controls = tk.Frame(self, bg=self.palette["bg"])
        self.controls.columnconfigure(0, weight=1)
        self.controls.pack(side="bottom", fill="x", padx=px(6), pady=(0, px(5)))
        self.control_buttons = FlowRow(self.controls, bg=self.palette["bg"], gap=px(3))
        self.control_buttons.grid(row=0, column=0, sticky="nsew")
        display = tk.Frame(self, bg=self.palette["bg"])
        display.pack(fill="both", expand=True, padx=px(6), pady=(0, px(4)))
        self.text = tk.Text(
            display, bg=self.palette["bg"], fg=self.palette["text"], font=self.make_font(self.ui_font, 10),
            relief="flat", bd=0, highlightthickness=0, takefocus=False, wrap="word",
            width=1, height=1, padx=px(9), pady=px(5), spacing2=px(1), spacing3=px(4), cursor="arrow",
        )
        self.text.tag_configure("heading", foreground=self.palette["gold"],
                                font=self.make_font(self.title_font, 12, "bold"),
                                spacing1=px(7), spacing3=px(6))
        self.text.tag_configure("variant-heading", tabstyle="wordprocessor")
        self.text.tag_configure("value", foreground=self.palette["info"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("muted", foreground=self.palette["muted"], font=self.make_font(self.ui_font, 9))
        self.text.tag_configure("warning", foreground=self.palette["danger"])
        self.text.tag_configure("response", foreground=self.palette["success"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("decision", foreground=self.palette["gold"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("atlas-card-line", lmargin1=px(7), lmargin2=px(7), rmargin=px(5),
                                spacing1=px(3), spacing3=px(5))
        self.text.tag_configure("list", lmargin2=px(17))
        self.text.tag_configure("task", lmargin2=px(17))
        self.text.tag_configure("quest-step", lmargin1=px(3), spacing1=px(8), spacing3=px(2))
        self.text.tag_configure("quest-order", font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("quest-after", font=self.make_font(self.ui_font, 9),
                                spacing3=px(3))
        self.text.tag_configure("boss_term", underline=True)
        if self.term_tips:
            self.text.term_at_point = self._boss_term_at
        for kind, color in PALETTE.items():
            self.text.tag_configure("item_" + kind, foreground=color)
        self.text.bindtags((str(self.text), str(self.winfo_toplevel()), "all"))
        self.text.tag_configure("card-grid", spacing1=px(1), spacing3=px(7))
        self.text.bind("<Configure>", self._fit_card_grids, add="+")
        self.text.pack(side="left", fill="both", expand=True)
        self.scrollbar = ScrollArrows(self.controls, self.text, self.palette["control"],
                                     self.palette["gold"], inset=px(4), inline=True)
        self.text.configure(yscrollcommand=self._scroll_extent, state="disabled")
        for widget in (self.nav, self.selectors, self.controls):
            widget.bind("<Configure>", self._schedule_fit)

    def apply_theme(self, theme, *, surface, body_family, heading_family, control_family,
                    info, success, danger, tab_colors, accents, tint_sections):
        self.palette.update(edge=theme.edge, text=theme.text, control=theme.control, active=theme.active,
                            gold=theme.accent, info=info, success=success, danger=danger,
                            selection=theme.selection_color, selected_text=theme.selection_text,
                            muted=mix_color(theme.text, theme.control, 0.27))
        self.tab_colors = tab_colors
        self.color_headings = accents
        self.tint_sections = tint_sections
        self.ui_font = control_family
        self.title_font = heading_family
        treatment = theme.treatment
        self.card_border = treatment.card_border
        self.text.configure(bg=surface, fg=theme.text,
                            highlightthickness=treatment.card_border, highlightbackground=theme.edge,
                            font=self.make_font(body_family, 10))
        self.text.tag_configure("heading", font=self.make_font(heading_family, 12, "bold"))
        for tag in ("value", "decision"):
            self.text.tag_configure(tag, font=self.make_font(body_family, 10, "bold"))
        self.text.tag_configure("muted", foreground=self.palette["muted"], font=self.make_font(body_family, 9))
        self.text.tag_configure("quest-order", font=self.make_font(body_family, 10, "bold"))
        self.text.tag_configure("quest-after", font=self.make_font(body_family, 9))
        self.text.tag_configure("value", foreground=info)
        self.text.tag_configure("warning", foreground=danger)
        self.text.tag_configure("response", foreground=success, font=self.make_font(body_family, 10, "bold"))
        self.scrollbar.colors(theme.control, theme.accent)
        self.invalidate()

    def display(self, mode: str, checklist=None):
        checklist_changed = checklist != self.checklist
        self.checklist = checklist
        if mode != self.rendered_mode or self.get_language() != self.rendered_language or self.tab != self.rendered_tab:
            self.mode = mode
            scroll = self.text.yview()[0] if self.tab == self.rendered_tab == "quests" else 0
            self.render(scroll=scroll)
        elif checklist_changed:
            self.render(scroll=self.text.yview()[0])

    def _button(self, parent, label, command, active=False, disabled=False, *, tab=None, tone=None):
        if parent is self.controls:
            parent = self.control_buttons
        palette = self.palette
        accent = self.tab_colors.get(tab or tone, palette["gold"])
        selection = palette.get("selection", palette["active"])
        background, foreground, border = palette["control"], palette["text"], palette["edge"]
        if active:
            if (tab or tone) and self.color_headings:
                background, foreground, border = mix_color(background, accent, 0.23), accent, accent
            else:
                background, foreground, border = selection, palette.get("selected_text", foreground), selection
        button = tk.Button(
            parent, text=self._text(label), command=command, bd=0, padx=self.px(6), pady=self.px(4), cursor="hand2",
            font=self.make_font(self.ui_font, 9 if tab else 8, "bold"),
            fg=foreground, bg=background, activebackground=background if active else palette["active"],
            activeforeground=foreground if active else palette["gold"],
            disabledforeground=palette["muted"], highlightthickness=1,
            highlightbackground=border, highlightcolor=accent,
            state="disabled" if disabled else "normal",
        )
        if tab:
            icon = hud_icon(button, ATLAS_TABS[tab][1], self.px(15), foreground)
            if icon:
                button.configure(image=icon, compound="left")
                button.icon = icon
        elif isinstance(parent, FlowRow):
            parent.reflow()
        elif parent is not self.text:
            button.pack(side="left", padx=(0, 4))
        return button

    def _render_tabs(self):
        for (tab, (labels, _)), (row, column, span) in zip(ATLAS_TABS.items(), TAB_GRID):
            button = self._button(self.nav, display_label(labels, self.get_language()),
                                  lambda tab=tab: self._set("tab", tab), self.tab == tab, tab=tab)
            button.grid(row=row, column=column, columnspan=span, sticky="ew",
                        padx=self.px(2), pady=self.px(2))

    def _set(self, field, value):
        setattr(self, field, value)
        if field == "tablet_view":
            self.tablet_query = ""
        self.page = 0
        self.details = False
        self.farming_open = False
        self.render()

    def _view_header(self, label, color, art, fallback):
        if not self.color_headings:
            color = self.palette["text"]
        heading = tk.Label(self.selectors, text=label, anchor="w", bg=self.palette["bg"], fg=color,
                           font=self.make_font(self.title_font, 12, "bold"), compound="left", padx=self.px(2))
        icon = build_icon(heading, art, self.px(25)) or hud_icon(heading, fallback, self.px(22), color)
        heading.configure(image=icon)
        heading.icon = icon
        heading.pack(fill="x", pady=(0, self.px(4)))

    def _card_button(self, parent, label, color, selected, command, art=None, fallback=None):
        p = self.palette
        base = p["control"]
        selected_bg = p.get("selection", p["active"])
        bg = mix_color(base, color, .30 if selected else .15) if self.tint_sections else (selected_bg if selected else base)
        text = color if self.color_headings else p["text"]
        button = tk.Button(parent, text=label, command=command, font=self.make_font(self.ui_font, 9, "bold"),
                           anchor="w", justify="left", compound="left", padx=self.px(6), pady=self.px(5),
                           fg=text, bg=bg, activeforeground=p["text"], bd=0, cursor="hand2",
                           highlightthickness=1, highlightbackground=color if selected else bg,
                           highlightcolor=p["text"], activebackground=mix_color(base, color, .38))
        size = self.px(21)
        icon = build_icon(button, art, size) or (hud_icon(button, fallback, size, text) if fallback else None)
        if icon:
            button.configure(image=icon)
            button.icon = icon
        return button

    def _fit_card_grids(self, event=None):
        width = self.text.winfo_width()
        if width <= 1:
            width = self.px(250)
        inset = int(self.text["padx"]) + int(self.text["highlightthickness"])
        header_width = max(1, width - 2 * inset - self.px(3))
        if header_width != self.variant_heading_width:
            self.variant_heading_width = header_width
            self.text.tag_configure("variant-heading", tabs=(header_width, "right"))
        for frame, columns, buttons in self.card_grids:
            cell = max(1, (width - 2 * inset - self.px(3)) // columns)
            if not frame.winfo_exists() or getattr(frame, "card_width", None) == cell:
                continue
            frame.card_width = cell
            frame.columnconfigure(tuple(range(columns)), minsize=cell, uniform="cards")
            for button in buttons:
                icon = getattr(button, "icon", None)
                wrap = max(1, cell - self.px(20) - (icon.width() if icon else 0))
                if button.winfo_pixels(button["wraplength"]) != wrap:
                    button.configure(wraplength=wrap)

    def _control_cards(self, choices):
        row = FlowRow(self.selectors, bg=self.palette["bg"], gap=self.px(4), distribute=True)
        row.pack(fill="x", pady=(0, self.px(4)))
        for label, color, selected, action in choices:
            self._card_button(row, label, color, selected, action)
        row.reflow()

    def _metric_cards(self, checkpoints):
        color = self.tab_colors.get("progression", self.palette["info"])
        surface = mix_color(self.palette["control"], color, .10) if self.tint_sections else self.text["bg"]
        frame = tk.Frame(self.text, bg=self.text["bg"])
        labels = []
        for column, (name, value) in enumerate(checkpoints):
            card = tk.Frame(frame, bg=surface)
            card.grid(row=0, column=column, sticky="nsew", padx=(0, self.px(4)))
            title = tk.Label(card, text=self._text(name), bg=surface,
                             fg=color if self.color_headings else self.palette["text"], anchor="w", justify="left",
                             font=self.make_font(self.ui_font, 9, "bold"))
            body = tk.Label(card, text=self._text(value), bg=surface,
                            fg=self.palette["text"], anchor="w", justify="left",
                            font=self.make_font(self.ui_font, 9))
            title.pack(fill="x", padx=self.px(6), pady=(self.px(5), self.px(2)))
            body.pack(fill="x", padx=self.px(6), pady=(0, self.px(6)))
            labels.extend((title, body))
        self.card_grids.append((frame, len(checkpoints), labels))
        self.text.window_create("end", window=frame)
        self.text.insert("end", "\n", "card-grid")
        self._fit_card_grids()

    def _dropdown(self, label, field, names, parent=None, *, index=None, on_change=None):
        parent = self.selectors if parent is None else parent
        cell = tk.Frame(parent, bg=self.palette["bg"])
        tk.Label(cell, text=self._text(label), anchor="w", fg=self.palette["muted"], bg=self.palette["bg"],
                 font=self.make_font(self.ui_font, 8)).pack(fill="x")
        box = ttk.Combobox(cell, values=[self._text(name) for name in names], width=14, state="readonly", style="Atlas.TCombobox",
                           font=self.make_font(self.ui_font, 9))
        box.current(getattr(self, field) if index is None else index)
        box.pack(fill="x")
        change = on_change or (lambda value: self._set(field, value))
        box.bind("<<ComboboxSelected>>", lambda event: change(box.current()))
        if isinstance(parent, FlowRow):
            parent.reflow()
        else:
            cell.pack(fill="x")

    def _text(self, value):
        return atlas_text(self.data or {}, value, self.get_language())

    def _task(self, value, prefix=""):
        key = self.data.get("checklist_keys", {}).get(value, value)
        return hud_check_id("atlas", self.tab, prefix + key)

    def _line(self, value="", tag=None, *, task=None, label="", label_tag="decision",
              label_separator=" · ", checkable=True, check_color=None, card=False):
        base_tag = tag or ()
        line_start = self.text.index("end-1c linestart")
        if label:
            self.text.insert("end", label + label_separator, label_tag)
        start_index = self.text.index("end-1c") if self.tab == "boss" and self.term_tips else None
        check = checkable and self.on_check and self.checklist is not None and self.tab != "boss" and value and tag != "heading"
        if check:
            task = task or self._task(value)
            done = self.checklist["checked"].get(task, False)
            color = self.palette["success"] if done else check_color or self.tab_colors.get(self.tab, self.palette["gold"])
            icon = hud_icon(self.text, "checked" if done else "checkbox", self.px(13), color)
            checkbox = tk.Button(self.text, image=icon, command=lambda: self.on_check(task, not done),
                                 bg=self.text.cget("bg"), activebackground=self.palette["active"],
                                 bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2")
            checkbox.icon = icon
            self.text.window_create(line_start, window=checkbox, align="center", padx=self.px(2))
        value = self._text(value)
        if check:
            value = value.removeprefix("•  ")
        if tag and tag.startswith("item_"):
            self.text.insert("end", value, base_tag)
        else:
            last = 0
            for start, end, role in item_spans(value):
                self.text.insert("end", value[last:start], base_tag)
                self.text.insert("end", value[start:end], f"item_{role}")
                last = end
            self.text.insert("end", value[last:], base_tag)
        self.text.insert("end", "\n", base_tag)
        if card:
            self.text.tag_add("atlas-card-line", line_start, "end-1c")
        if check:
            self.text.tag_add("task", line_start, "end-1c")
        if start_index and self.term_tips.enabled:
            for start, end in self.term_tips.spans(value):
                left = self.text.index(f"{start_index}+{start}c")
                right = self.text.index(f"{start_index}+{end}c")
                self.boss_terms.append((left, right, value[start:end]))
                self.text.tag_add("boss_term", left, right)
            if self.boss_terms:
                self.term_tips.register(self.text)

    def _boss_term_at(self, x, y):
        if not self.boss_terms:
            return None
        index = self.text.index(f"@{x},{y}")
        box = self.text.bbox(index)
        if box and box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]:
            return next((phrase for start, end, phrase in self.boss_terms
                         if self.text.compare(start, "<=", index) and self.text.compare(index, "<", end)), None)

    def _list(self, lines, ordered=False):
        for index, line in enumerate(lines, start=1):
            prefix = f"{index}. " if ordered else "•  "
            self._line(prefix + self._text(line), "list", task=self._task(line, prefix))

    def _toggle_details(self):
        self.details = not self.details
        self.render()

    def _detail_button(self, label):
        self._button(self.controls, "Back" if self.details else label, self._toggle_details, self.details)

    def _toggle_farming(self):
        self.farming_open = not self.farming_open
        self.render()

    def _farming(self, farming):
        self._line("Base farming & iLvl breakpoints", "heading")
        self._line(farming["rule"])
        for row in farming["breakpoints"]:
            self.text.insert("end", f'iLvl {row["min_ilvl"]} · ', "value")
            self._line(row["unlocks"])
            self._line(f'{self._text("Regular maps")} · {self._text(row["standard"])}', "muted", checkable=False)
            if row.get("irradiated"):
                self._line(f'{self._text("Irradiated")} · {self._text(row["irradiated"])}', "muted", checkable=False)
        self._line(farming["drop_note"], "muted")
        self._line(farming["early_note"], "muted")

    def _change_page(self, delta):
        self.page += delta
        self.render()

    def _pager(self, count, page_size, label="Page", *, show_position=True):
        pages = (count + page_size - 1) // page_size
        if pages <= 1:
            return
        self._button(self.controls, "Previous", lambda: self._change_page(-1), disabled=self.page == 0)
        if show_position:
            tk.Label(self.control_buttons, text=f'{self._text(label)} {self.page + 1} / {pages}', fg=self.palette["muted"],
                     bg=self.palette["bg"], font=self.make_font(self.ui_font, 8))
            self.control_buttons.reflow()
        self._button(self.controls, "Next", lambda: self._change_page(1), disabled=self.page + 1 >= pages)

    def _variant_copy(self, copy):
        if isinstance(copy, dict):
            return tuple((self._text(label), self._text(line).strip()) for label, line in copy.items() if line.strip())
        if isinstance(copy, str):
            copy = (copy,)
        return tuple(self._text(line).strip() for line in copy or () if line.strip())

    def _variant_heading(self, title, compact, detailed, key):
        use_compact, switch = detail_variant(self._variant_copy(compact), self._variant_copy(detailed),
                                             default_compact=self.mode == "veteran",
                                             overrides=self.detail_overrides, key=key)
        if not switch:
            self._line(title, "heading")
            return use_compact

        def toggle():
            top = self.text.index("@0,0")
            self.detail_overrides[key] = not use_compact
            self.render(top_index=top)

        color = self.tab_colors.get(self.tab, self.palette["gold"])
        button = self._button(self.text, *detail_action(use_compact, self.get_language(), toggle))
        button.configure(bg=mix_color(self.palette["control"], color, .22),
                         activebackground=mix_color(self.palette["control"], color, .34),
                         activeforeground=self.palette["text"],
                         highlightbackground=mix_color(self.palette["edge"], color, .43))
        start = self.text.index("end-1c")
        self._line(title, "heading")
        self.text.insert("end-2c", "\t", "heading")
        self.text.window_create("end-2c", window=button, align="center")
        self.text.tag_add("heading", "end-3c", "end-1c")
        self.text.tag_add("variant-heading", start, "end-1c")
        return use_compact

    def _website_sections(self, placement):
        language = self.get_language()
        for entry in self.data.get("website_sections", []):
            if entry["placement"] == placement:
                short = entry.get("compact", {}).get(language, ())
                full = entry["body"].get(language, ())
                use_compact = self._variant_heading(entry["title"][language], short, full, ("website", entry["id"]))
                for index, line in enumerate((short if use_compact else full) or ()):
                    self._line("•  " + line, "list", task=hud_check_id("atlas-reference", entry["id"], index))

    def _web_guide(self, anchor="", *, label="Web guide ↗"):
        query = urlencode({"sprache": self.get_language()})
        fragment = "#" + quote(anchor.lstrip("#")) if anchor else ""
        url = f"https://buildschmiede.de/endgame-atlas/?{query}{fragment}"
        return self._button(self.controls, label, lambda: webbrowser.open(url))

    def _questlines(self):
        if self.quest_preview is None:
            path = self.path.parent / "shared-data" / "atlas-quests-preview.v1.json"
            try:
                preview = json.loads(path.read_text(encoding="utf-8"))
                if preview.get("schema") != "buildschmiede.atlas-questvorschau" or not preview.get("questlines"):
                    raise ValueError("Invalid Atlas quest catalogue")
                self.quest_preview = preview
            except (OSError, ValueError, AttributeError):
                return ()
        return self.quest_preview["questlines"]

    def select_quest_target(self, anchor):
        self.quest_chooser = False
        self.quest_from_menu = False
        self.quest_read_scroll = None
        self.quest_jump = True
        for index, quest in enumerate(self._questlines()):
            if anchor == quest["id"]:
                self.quest_index, self.quest_step = index, ""
                return
            if any(step["id"] == anchor for step in quest["steps"]):
                self.quest_index, self.quest_step = index, anchor
                return
        self.quest_index, self.quest_step = 0, ""

    def _choose_quest(self, index):
        self.quest_index, self.quest_step = index, ""
        self.quest_chooser = False
        self.quest_from_menu = True
        self.quest_read_scroll = None
        self.render()

    def _show_quest_chooser(self):
        self.quest_read_scroll = self.text.yview()[0]
        self.quest_chooser = True
        self.render()

    def close_quest_chooser(self):
        if not self.quest_chooser or self.quest_read_scroll is None:
            return False
        self.quest_chooser = False
        scroll, self.quest_read_scroll = self.quest_read_scroll, None
        self.render(scroll=scroll)
        return True

    def back_from_quests(self):
        if self.quest_chooser:
            return self.close_quest_chooser()
        if not self.quest_from_menu:
            return False
        self.quest_chooser = True
        self.render()
        return True

    def _quest_visual(self, quest):
        kind = quest["type"]
        accent = self.tab_colors.get("quests", self.palette["gold"])
        if kind == "main":
            return accent, None
        if kind == "master":
            return self.palette["info"], None
        slug = quest["id"].removeprefix("atlas-")
        slug = "atziri" if slug == "temple" else slug
        color, ref = league_visual(slug)
        return color or accent, QUEST_ART.get(slug, ref)

    def _quest_menu(self, quests, language):
        en = language == "en"
        groups = {
            "main": "Atlas story" if en else "Atlas-Handlung",
            "master": "Masters" if en else "Meister",
            "mechanic": "League mechanics" if en else "Liga-Mechaniken",
        }
        self._view_header(display_label(ATLAS_TABS["quests"][0], language), self.palette["gold"],
                          None, "atlas_quests")
        if self.quest_read_scroll is not None:
            self._button(self.controls, "← Current quest" if en else "← Aktuelle Quest",
                         self.close_quest_chooser)
        for kind, label in groups.items():
            group = [(index, quest) for index, quest in enumerate(quests) if quest["type"] == kind]
            columns = min(2, len(group))
            if not columns:
                continue
            self._line(label, "heading", checkable=False)
            frame = tk.Frame(self.text, bg=self.text["bg"])
            buttons = []
            for position, (index, quest) in enumerate(group):
                color, ref = self._quest_visual(quest)
                button = self._card_button(frame, quest["title"][language], color,
                                           index == self.quest_index and self.quest_read_scroll is not None,
                                           lambda index=index: self._choose_quest(index), ref, "atlas_quests")
                row, column = divmod(position, columns)
                button.grid(row=row, column=column, sticky="nsew", padx=(0, self.px(4)), pady=(0, self.px(4)))
                buttons.append(button)
            self.quest_choices.extend(buttons)
            self.card_grids.append((frame, columns, buttons))
            self.text.window_create("end", window=frame)
            self.text.insert("end", "\n", "card-grid")
        self._fit_card_grids()

    def _quest_heading(self, title, color, ref, english, progress):
        palette, px = self.palette, self.px
        row = tk.Frame(self.selectors, bg=palette["bg"])
        row.pack(fill="x", padx=px(3), pady=(px(1), px(3)))
        size = px(25)
        self.quest_icon = build_icon(row, ref, size) or hud_icon(row, ATLAS_TABS["quests"][1], size, color)
        heading = tk.Label(row, text=title, image=self.quest_icon, compound="left", anchor="w",
                           justify="left", padx=0, pady=0, bg=palette["bg"], fg=color,
                           font=self.make_font(self.title_font, 12, "bold"))
        choice = self._button(row, "Switch quest" if english else "Quest wechseln", self._show_quest_chooser)
        choice.icon = hud_icon(choice, "detailed", px(13), palette["text"])
        choice.configure(image=choice.icon, compound="left", padx=px(5), pady=px(3))
        choice.pack_configure(side="right", anchor="n", padx=(px(5), 0))
        heading.pack(side="left", fill="x", expand=True)

        def wrap(event):
            limit = max(1, event.width - size - px(3))
            if heading.winfo_pixels(heading.cget("wraplength")) != limit:
                heading.configure(wraplength=limit)

        heading.bind("<Configure>", wrap)
        tk.Label(self.selectors, text=progress, anchor="w", fg=palette["muted"], bg=palette["bg"],
                 font=self.make_font(self.ui_font, 9)).pack(fill="x", padx=px(5), pady=(0, px(4)))
        tk.Frame(self.selectors, bg=palette["edge"], height=px(1)).pack(fill="x", padx=px(3))

    def _quests(self):
        language = self.get_language()
        english = language == "en"
        quests = self._questlines()
        if not quests:
            message = "Quest preview unavailable." if english else "Questvorschau nicht verfügbar."
            self._line(message, "warning", checkable=False)
            self._button(self.controls, "Retry", self.render)
            self._web_guide("atlas-questvorschau")
            return
        if self.quest_chooser:
            self._quest_menu(quests, language)
            return
        quest = quests[self.quest_index]
        color, ref = self._quest_visual(quest)
        palette, px = self.palette, self.px
        foreground = color if self.color_headings else palette["text"]
        steps = quest["steps"]
        checks = self.checklist["checked"] if self.checklist is not None else None
        active_step = self.quest_step
        if checks is None:
            progress = f"{len(steps)} steps" if english else f"{len(steps)} Schritte"
        else:
            pending = [step["id"] for step in steps if not checks.get(self._task(step["id"]))]
            done = len(steps) - len(pending)
            progress = f"{done} of {len(steps)} complete" if english else f"{done} von {len(steps)} erledigt"
            if not active_step and pending:
                active_step = pending[0]
        self._quest_heading(quest["title"][language], foreground, ref, english, progress)
        self.text.configure(highlightthickness=0)
        gutter = px(42 if self.on_check and self.checklist is not None else 25)
        self.text.tag_configure("quest-step", lmargin2=gutter, tabs=(gutter,))
        self.text.tag_configure("quest-order", foreground=mix_color(palette["muted"], foreground, .5))
        self.text.tag_configure("quest-after", foreground=palette["muted"], lmargin1=gutter, lmargin2=gutter)
        self.text.tag_configure("quest-target", background=mix_color(palette["control"], color, .12))
        self.text.tag_raise("quest-target")
        positions = {step["id"]: str(number) for number, step in enumerate(steps, 1)}
        for number, step in enumerate(steps, 1):
            start = self.text.index("end-1c")
            self.quest_steps[step["id"]] = start
            self._line(step["text"][language], "quest-step", label=f"{number}.", label_tag="quest-order",
                       label_separator="\t", task=self._task(step["id"]), check_color=foreground)
            self.text.tag_add("quest-step", start, "end-1c")
            if step["after"]:
                after = [positions[ident] for ident in step["after"] if ident in positions]
                if after:
                    prefix = "Nach Schritt"
                    if english:
                        prefix = "After steps" if len(after) > 1 else "After step"
                    self._line(prefix + " " + (" and " if english else " und ").join(after), "quest-after", checkable=False)
            if step["id"] == active_step and self.tint_sections:
                self.text.tag_add("quest-target", start, "end-1c")
        preview_label = "Quest preview" if english else "Questvorschau"
        self._line(f'{preview_label} · Patch {self.quest_preview["last_patch_considered"]} · {self.quest_preview["checked_on"]}',
                   "muted", checkable=False)
        anchor = self.quest_step or quest["id"]
        if self.quest_step:
            label = "Step on website" if english else "Schritt im Web"
        else:
            label = "Questline on website" if english else "Questreihe im Web"
        link = self._web_guide(anchor, label=label)
        link.icon = hud_icon(link, "external", px(13), palette["text"])
        link.configure(image=link.icon, compound="left")

    def _progression(self):
        language = self.get_language()
        english = language == "en"
        progression = self.data["progression"]
        stages = progression["stages"]
        stage = stages[self.stage_index]
        color = TIER_COLORS.get(stage["id"], self.palette["info"])
        self._view_header("Atlas progression" if english else "Atlas-Fortschritt",
                          color, WAYSTONE_ART, "atlas_progression")
        self._control_cards([(item["label"].removeprefix("Waystones "),
                              TIER_COLORS.get(item["id"], self.palette["info"]), index == self.stage_index,
                              lambda index=index: self._set("stage_index", index))
                             for index, item in enumerate(stages)])
        if self.farming_open:
            self._farming(progression["farming"])
            self._button(self.controls, "Back", self._toggle_farming, active=True)
            self._web_guide("atlas-base-farming", label="Base farming on website ↗" if english else "Basen im Web ↗")
            return

        if self.encounter:
            label = "Area boss guide" if english else "Boss-Guide für dieses Gebiet"
            self._button(self.controls, label, lambda: self._set("tab", "boss"))

        if not self.details and self.stage_index == 0:
            self._website_sections("atlas-entry")
        quick = stage.get("quick")
        if self.details:
            self._line("Atlas milestones & Map Device", "heading")
            self._list(stage["milestones"], ordered=True)
            slots = " · ".join(f'{row["waystone_mods"]} → {row["slots"]}' for row in progression["tablet_slots"])
            self._line(slots, "value", label=self._text("Waystone mods → Tablet slots"), checkable=False)
            self._line(progression["city_bonus"])
            self._line(progression["note"], "muted")
            if quick:
                self._tier_steps(stage, scope="progression-milestones")
            self._website_sections("atlas-details")
            self._website_sections("progression")
        else:
            self._line("Targets" if english else "Zielwerte", "heading")
            checkpoints = list(stage["checkpoints"].items())
            if checkpoints:
                self._metric_cards(checkpoints[:2])
            for name, value in checkpoints[2:]:
                self._line(value, label=self._text(name), label_tag="value", checkable=False, card=True)
            self._tier_steps(stage, quick)
            if quick:
                self._line(quick["farm"], label=self._text("Farm"), label_tag="value")
            self._website_sections("progression")
            if progression.get("farming"):
                self._button(self.controls, "Bases & iLvl" if english else "Basen & iLvl",
                             self._toggle_farming)
        self._detail_button("Milestones" if english else "Atlas-Etappen")
        self._web_guide(PROGRESSION_ANCHORS.get(stage.get("id"), "guide-atlas-progression"),
                        label="Tier on website ↗" if english else "Stufe im Web ↗")

    def _tier_steps(self, stage, quick=None, *, scope="progression"):
        variants = quick or stage
        short, full = variants.get("veteran"), variants.get("basis")
        title = "Playing this tier" if self.get_language() == "en" else "So spielst du diese Stufe"
        use_compact = self._variant_heading(title, short, full, (scope, stage["id"]))
        if use_compact and isinstance(short, dict):
            for label, tip in short.items():
                self._line(tip, label=self._text(label), label_tag="warning" if label == "Reroll" else "decision")
        else:
            self._list((short if use_compact else full) or ())

    def _toggle_tiers(self):
        self._set("lower_tiers", not self.lower_tiers)

    def _crafting(self, affix_only=False):
        self._web_guide("#guide-crafting")
        data = self.data["crafting"]
        english = self.get_language() == "en"
        color = self.tab_colors.get(self.tab, self.palette["gold"])
        if not affix_only:
            self._view_header("Crafting guides" if english else "Crafting-Guides", color, None, "build")
            self._control_cards([(self._text(label), color, self.craft_view == view,
                                  lambda view=view: self._set("craft_view", view))
                                 for view, label in (("steps", "Crafting Steps"), ("layers", "Special Layers"))])
        fields = FlowRow(self.selectors, bg=self.palette["bg"])
        fields.pack(fill="x", pady=(5, 0))
        if not affix_only and self.craft_view == "layers":
            layers = data["special_layers"]
            self._dropdown("Crafting layer", "layer_index", [item["label"] for item in layers], parent=fields)
            layer = layers[self.layer_index]
            short, full = layer.get("veteran"), layer.get("basis")
            use_compact = self._variant_heading(layer["label"], short, full, ("crafting-layer", layer["id"]))
            self._line((short if use_compact else full) or "")
            if self.details:
                for example in layer["examples"]:
                    self._line(example["label"], "value")
                    self._line(example["text"])
            self._website_sections("crafting")
            self._detail_button("Examples & eligible items")
            return
        slots, builds = data["slots"], data["builds"]
        self._dropdown("Item slot", "slot_index", [item["label"] for item in slots], parent=fields)
        self._dropdown("Build", "build_index", ["All builds"] + [item["label"] for item in builds], parent=fields)
        slot = slots[self.slot_index]
        build = builds[self.build_index - 1] if self.build_index else None
        if not affix_only and self.craft_view == "steps":
            title = f'{self._text(slot["label"])} · {self._text("Crafting Steps")}'
            short, full = slot.get("veteran_craft"), slot.get("basis_craft")
            use_compact = self._variant_heading(title, short, full, ("crafting-steps", slot["id"]))
            self._list((short if use_compact else full) or (), ordered=True)
            if build:
                self._line(build["label"], "heading")
                self._line(build["priorities"], checkable=False)
            self._website_sections("crafting")
            return
        groups = set(build.get("affix_groups", [build["id"]])) if build else set()
        rows = []
        for mod in data["affixes"]:
            if slot["id"] not in mod["slots"] or groups and mod["builds"] and not groups.intersection(mod["builds"]):
                continue
            for group in TIERS.get(mod["id"], []):
                rows.append((mod, group))
        self._website_sections("affixes")
        self._line(data["tier_note"], "muted", checkable=False)
        if build:
            self._line(build["priorities"], "muted")
        if not rows:
            self._line("No curated base affixes for this selection.")
        for mod, group in rows[self.page * 3:(self.page + 1) * 3]:
            self._line(f'{self._text(mod["label"])} · {self._text(mod["side"])}', "item_mod", checkable=False)
            self._line(" / ".join(self._text(source["label"]) for source in group["sources"]) + (
                " · " + self._text(group["restriction"]) if group.get("restriction") else ""), "muted", checkable=False)
            for tier in (group["rows"] if self.lower_tiers else group["rows"][:1]):
                game = f'T{tier["game_tier"]}' if tier.get("game_tier") else self._text("Unverified")
                self._line(f'#{tier["rank"]} · {self._text("In-game tier")} {game} · iLvl {tier["ilvl"]}', "muted", checkable=False)
                self._line(tier["roll"], "item_mod", checkable=False)
            if group.get("count", 3) in (1, 2):
                self._line(f'{group["count"]} {self._text("tiers in pool")}', "muted", checkable=False)
        self._button(self.controls, "Top 3", self._toggle_tiers, self.lower_tiers)
        self._pager(len(rows), 3)

    def _copy(self, pattern, button):
        try:
            self.clipboard_clear()
            self.clipboard_append(pattern)
            button.configure(text=self._text("Copied!"), fg=self.palette["success"])
        except tk.TclError:
            button.configure(text=self._text("Copy failed"), fg=self.palette["danger"])
        self.after(1600, lambda: button.configure(text=self._text("Copy"), fg=self.palette["text"]) if button.winfo_exists() else None)

    def _regexes(self, data):
        entries = data["regexes"]
        self._dropdown("Farming goal", "regex_index", [item["label"] for item in entries])
        item = entries[self.regex_index]
        german = self.get_language() == "de"
        pattern = item.get("pattern_de", "") if german else item["pattern"]
        self._line(item["label"], "heading")
        self._line(item["tooltip"], "warning" if item.get("danger") else None, checkable=False)
        self._line("German game client" if german else "English game client", "muted", checkable=False)
        self._line(pattern, "value", checkable=False)
        self._line("Copy a search and paste it into the stash. Read the full modifier lines before opening a map.", checkable=False)
        button = self._button(self.controls, "Copy", lambda: self._copy(pattern, button),
                              active=True, tone="tablets", disabled=not pattern or query_length(pattern) > LIMIT)
        self._web_guide("#farming-regex")

    def _tablet_filter(self, english):
        p = self.palette
        row = tk.Frame(self.selectors, bg=p["bg"])
        row.pack(fill="x", pady=(self.px(4), 0))
        label = "Find tablet affixes" if english else "Tafel-Affixe suchen"
        tk.Label(row, text=label, anchor="w", bg=p["bg"], fg=p["text"],
                 font=self.make_font(self.ui_font, 9, "bold")).pack(fill="x")
        controls = tk.Frame(row, bg=p["bg"])
        controls.pack(fill="x")
        query = tk.StringVar(row, value=self.tablet_query)
        entry = tk.Entry(controls, textvariable=query, font=self.make_font(self.ui_font, 10),
                         bg=p["control"], fg=p["text"], insertbackground=p["text"], relief="flat",
                         highlightthickness=1, highlightbackground=p["edge"], highlightcolor=TABLET_TONE)

        def search(event=None):
            term = query.get().strip()
            if term != self.tablet_query:
                self._set("tablet_query", term)
            return "break"

        for text, command in (("Clear" if english else "Leeren", lambda: self._set("tablet_query", "")),
                              ("Search" if english else "Suchen", search)):
            control = self._button(controls, text, command)
            control.pack_configure(side="right", padx=(self.px(3), 0))
        entry.pack(side="left", fill="both", expand=True)
        entry.bind("<Return>", search)

    def _tablets(self):
        data = self.data["tablets"]
        language = self.get_language()
        english = language == "en"
        tone = self.tab_colors.get("tablets", TABLET_TONE)
        self._view_header(display_label(ATLAS_TABS["tablets"][0], language), tone, TABLET_ART, "atlas_tablets")
        views = (
            ("presets", "Farming goals" if english else "Farmziele"),
            ("rolls", "Affixes" if english else "Affixe"),
            ("regex", "Stash searches" if english else "Suchtexte"),
        )
        self._control_cards([(label, tone, self.tablet_view == view, lambda view=view: self._set("tablet_view", view))
                             for view, label in views])
        if self.tablet_view == "regex":
            self._regexes(data)
            return
        self._web_guide("#farming-regex")
        if self.tablet_view == "rolls":
            types = data["types"]
            self._dropdown("Tablet type", "tablet_index", [item["label"] for item in types])
            self._tablet_filter(english)
            tablet = types[self.tablet_index]
            pool = next((item for item in types if item["id"] == tablet.get("shared_type")), tablet)
            self._line(tablet["label"], "heading")
            self._line(tablet["tip"], "muted", checkable=False)
            roll_key = "roll_de" if language == "de" else "roll"
            affixes = pool["affixes"]
            words = self.tablet_query.casefold().split()
            if words:
                def matches(mod):
                    fields = [mod.get(key, "") for key in ("label", "roll_de", "roll", "rank", "side", "note")]
                    haystack = " ".join((*fields, *(self._text(field) for field in fields))).casefold()
                    return all(word in haystack for word in words)
                affixes = [mod for mod in affixes if matches(mod)]
            if not affixes:
                self._line("No matching affixes." if english else "Keine passenden Affixe.", "muted", checkable=False)
            for mod in affixes[self.page * 4:(self.page + 1) * 4]:
                self._line(mod.get(roll_key, mod["roll"]), "value", checkable=False)
                meta = " · ".join((self._text(mod["rank"]), self._text(mod["side"]), f'Max. {mod["max_roll"]}'))
                self._line(meta, "muted", checkable=False)
                if mod["note"]:
                    self._line(mod["note"], "muted", checkable=False)
            self._pager(len(affixes), 4)
            return
        presets = data["presets"]
        self._dropdown("Farming preset", "preset_index", [item["label"] for item in presets])
        if self.details:
            crafting = data["crafting"]
            short, full = crafting.get("veteran"), crafting.get("basis")
            use_compact = self._variant_heading("Tablet crafting", short, full, ("tablet-crafting",))
            self._list((short if use_compact else full) or (), ordered=True)
            self._line(crafting["caveat"], "warning")
        else:
            preset = presets[self.preset_index]
            short, full = preset.get("veteran"), preset.get("basis")
            use_compact = self._variant_heading(preset["label"], short, full, ("tablet-preset", preset["id"]))
            self._line(preset["setup"], "value")
            self._list((short if use_compact else full) or ())
            all_affixes = {mod["id"]: mod for item in data["types"] for mod in item["affixes"]}
            summary = " · ".join(self._text(all_affixes[id_]["label"]) for id_ in preset["priorities"])
            self._line(summary, "muted", checkable=False)
            self._website_sections("tablets")
        self._detail_button("Tablet crafting")

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("schema_version") == 1 and all(key in data for key in ("progression", "crafting", "tablets")):
                self.data = data
        except (OSError, ValueError, AttributeError):
            self.data = None

    def invalidate(self):
        self.rendered_mode = None

    def set_encounter(self, encounter):
        if encounter != self.encounter:
            self.encounter = encounter
            if not encounter and self.tab == "boss":
                self.tab = "progression"
            self.invalidate()

    def _boss(self):
        if not self.encounter:
            self.tab = "progression"
            self._progression()
            return
        language = self.get_language()
        if self.embedded_navigation:
            label = "← Back to Atlas" if language == "en" else "← Zurück zum Atlas"
            self._button(self.selectors, label, lambda: self._set("tab", "progression"))
        translation = self.encounter.get("de", {}) if language == "hybrid" else self.encounter.get(language, {})
        if language == "hybrid":
            translation = {key: value for key, value in translation.items() if key != "name"}
        boss = {**self.encounter, **translation}
        self._line(boss["name"], "heading")
        self._line(ui_text("Angriffe & Phasen", language), "warning")
        self._line(boss["cue"], label=ui_text("Signal", language))
        self._line(boss["response"], label=ui_text("Reaktion", language), label_tag="response")
        if boss.get("window"):
            self._line(boss["window"], label=ui_text("Konter", language), label_tag="response")
        self._line()
        self._line(ui_text("Fundort", language), "heading")
        for zone in boss["areas"]:
            url = boss.get("areaUrl")
            if url:
                if language == "de":
                    url = url.replace("poe2db.tw/us/", "poe2db.tw/de/")
                self._button(self.controls, area_label(zone, language) + " ↗",
                             lambda url=url: webbrowser.open(url)).configure(fg=self.palette["gold"])
            else:
                self._line(area_label(zone, language))
        self._button(self.controls, ui_text("Quellen", language),
                     lambda: webbrowser.open(boss["source"])).configure(fg=self.palette["muted"])

    def _scroll_extent(self, first, last):
        self.scrollbar.extent(first, last)
        if self.on_view_change:
            self.on_view_change()
        self._schedule_fit()

    def _schedule_fit(self, event=None):
        if self.fit_height and self.fit_job is None:
            self.fit_job = self.after_idle(self._fit)

    def destroy(self):
        if self.fit_job is not None:
            self.after_cancel(self.fit_job)
            self.fit_job = None
        super().destroy()

    def _fit(self):
        self.fit_job = None
        if not self.winfo_ismapped():
            return
        if self.fit_height:
            pixels = self.text.count("1.0", "end", "ypixels")
            if pixels:
                # Measure the controls independently of the current viewport height. During a
                # resize, the toplevel and its packed children can report different layout passes.
                chrome = self.winfo_rooty() - self.winfo_toplevel().winfo_rooty()
                controls = tuple(widget for widget in (self.nav, self.selectors, self.controls) if widget.winfo_manager())
                chrome += sum(widget.winfo_reqheight() for widget in controls)
                for widget in (*controls, self.text.master):
                    padding = widget.pack_info()["pady"]
                    chrome += sum(padding) if isinstance(padding, tuple) else 2 * int(padding)
                text_padding = int(self.text.cget("pady")) + int(self.text.cget("highlightthickness"))
                self.fit_height(chrome + pixels[0] + 2 * text_padding + 5)

    def _focus_search_result(self):
        title = self.focus_title
        if not title:
            return
        for section in self.data.get("website_sections", ()):
            if title not in section["title"].values():
                continue
            placement = section["placement"]
            if placement == "atlas-details":
                self.details = True
            elif placement == "atlas-entry":
                self.stage_index = 0
            elif placement == "tablets":
                self.tablet_view = "presets"
            return

        crafting = self.data["crafting"]
        tablets = self.data["tablets"]
        selectors = {
            "progression": (("stage_index", self.data["progression"]["stages"], {}),),
            "crafting": (("slot_index", crafting["slots"], {"craft_view": "steps"}),
                         ("layer_index", crafting["special_layers"], {"craft_view": "layers"})),
            "tablets": (("tablet_index", tablets["types"], {"tablet_view": "rolls"}),
                        ("preset_index", tablets["presets"], {"tablet_view": "presets"}),
                        ("regex_index", tablets["regexes"], {"tablet_view": "regex"})),
        }
        for field, rows, view in selectors.get(self.tab, ()):
            for index, row in enumerate(rows):
                if self._text(row["label"]) == title:
                    setattr(self, field, index)
                    for key, value in view.items():
                        setattr(self, key, value)
                    self.page = 0
                    return

    def render(self, *, scroll=0, top_index=None):
        self.rendered_mode = self.mode
        self.rendered_language = self.get_language()
        self.rendered_tab = self.tab
        for parent in (self.nav, self.selectors, self.control_buttons):
            for child in parent.winfo_children():
                child.destroy()
        accent = self.tab_colors.get(self.tab, self.palette["gold"])
        modern = self.tab in {"progression", "quests", "tablets", "crafting"}
        self.scrollbar.colors(self.palette["control"], accent)
        self.text.tag_configure("heading",
                                foreground=accent if self.color_headings else self.palette["text"],
                                background=mix_color(self.palette["control"], accent, 0.18)
                                if self.tint_sections and not modern else "")
        self.text.tag_configure("decision", foreground=accent)
        self.text.tag_configure("atlas-card-line", background=mix_color(self.palette["control"], accent, 0.08)
                                if self.tint_sections else "")
        self.text.configure(state="normal", highlightthickness=0 if modern else self.card_border)
        self.quest_choices.clear()
        self.card_grids.clear()
        self.text.delete("1.0", "end")
        self.quest_steps.clear()
        self.boss_terms.clear()
        if self.data is None:
            self._load()
        if self.data is None:
            self._line("Atlas data could not be loaded.", "warning")
            self._button(self.controls, "Retry", self.render)
        else:
            self._focus_search_result()
            if self.embedded_navigation:
                self._render_tabs()
            {
                "progression": self._progression, "crafting": self._crafting,
                "affixes": lambda: self._crafting(affix_only=True),
                "tablets": self._tablets, "boss": self._boss, "quests": self._quests,
            }[self.tab]()
        self.text.delete("end-2c", "end-1c")
        self.text.configure(state="disabled")
        target, self.focus_title = self.focus_title, None
        index = self.text.search(target, "1.0", stopindex="end", nocase=True) if target else ""
        if self.tab == "quests" and self.quest_jump:
            index = self.quest_steps.get(self.quest_step, "1.0")
            self.quest_jump = False
        self._fit_card_grids()
        if index or top_index:
            self.text.yview(index or top_index)
        else:
            self.text.yview_moveto(scroll)
        self.control_buttons.reflow()
        self._schedule_fit()
