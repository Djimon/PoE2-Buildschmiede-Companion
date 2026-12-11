"""The crafting workbench as its own window, in the look of the Blueprint planner.

Base on the left, the item in the middle, crafting on the right: the crafting helper suggests the next steps towards
the desired affixes, manual crafting applies any material the item allows. The rules are those of the website's
workbench (poe2_crafting_engine); every step rolls with the catalogue weights and can be undone.
"""

import random
import re
import tkinter as tk
from tkinter import ttk

from poe2_build_import_interface_controls import Notice, PlanLooks, PlanMenu, Pill, RoundCard
from poe2_build_import_interface_inventory import _ScrollColumn
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_build_items import SECTIONS, ItemCard, _display_line, _items, item_art_ref, render_item_card
import poe2_crafting_engine as engine
from poe2_overlay_theme_art import mix_color
from poe2_overlay_version import APP_NAME

ACCENT = "#e7bc83"  # the crafting accent of the website's rulebook
GOOD, NEW, LOST = "#afd391", "#c3e89b", "#ffa994"
SLOT_GROUPS = (
    ("weapons", "Waffen", "Weapons", ("main", "offhand")),
    ("armour", "Rüstung", "Armour", ("helm", "body", "gloves", "boots")),
    ("jewellery", "Schmuck", "Jewellery", ("ring", "amulet", "belt")),
    ("jewels", "Juwelen", "Jewels", ("jewel",)),
    ("other", "Sonstiges", "Other", ()),
)
ATTRIBUTES = (("str", "STR"), ("dex", "DEX"), ("int", "INT"))
CATEGORY_LABELS = {
    "Currency": ("Sphären", "Currency", "Orbs"), "Essences": ("Essenzen", "Essences", "Essences"),
    "Abyss": ("Entweihung", "Desecration", "Desecration"), "Ritual": ("Omen", "Omens", "Omens"),
    "Expedition": ("Legierungen", "Alloys", "Alloys"), "premium": ("Seltene und teure Materialien",
                                                                   "Rare and expensive materials",
                                                                   "Seltene und teure Materialien"),
}
STRATEGIES = (("auto", "Automatisch", "Automatic", "Automatisch"), ("prefix", "Präfixe zuerst", "Prefixes first",
                                                                     "Prefixes zuerst"),
              ("suffix", "Suffixe zuerst", "Suffixes first", "Suffixes zuerst"),
              ("target", "Wunschaffix treffen", "Hit target affix", "Wunschaffix treffen"))
STATUS_LABELS = {
    "guaranteed": ("Garantiert", "Guaranteed"), "reveal": ("Jetzt aufdecken", "Reveal now"),
    "revealRoll": ("Aufdecken · Zielwert zufällig", "Reveal · target value is random"),
    "random": ("Kann rollen", "Can roll"), "divine": ("Wert neu würfeln", "Reroll value"),
    "desecrate": ("Entweihen → aufdecken", "Desecrate → reveal"), "echo": ("Enthüllung neu würfeln", "Reroll reveal"),
    "setup": ("Kann den Weg freimachen", "Can make room"), "retryReveal": ("Enthüllen und neu ansetzen", "Reveal and retry"),
}
KIND_SUFFIX = {"crafted": " (crafted)", "fractured": " (fractured)", "desecrated": " (desecrated)"}
PLACEHOLDER = 97531


def _base_group(base):
    slot = base.get("slot")
    for key, _, _, slots in SLOT_GROUPS:
        if slot in slots:
            return key
    return "other"


class CraftingWindow:
    def __init__(self, app):
        self.app = app
        self.language = app.language
        self.db = engine.bench()
        self.rng = random.Random()
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = plan_palette(app.theme)
        self.window = tk.Toplevel(app.root)
        self.window.title(f"{self.text('Crafting-Werkbank', 'Crafting workbench')} · {APP_NAME}")
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None))
        self.px = self.looks.px
        self.family = chrome_family(app)
        width = min(self.window.winfo_screenwidth() - 40, self.px(1320))
        height = min(self.window.winfo_screenheight() - 80, self.px(820))
        x = (self.window.winfo_screenwidth() - width) // 2
        y = max(0, (self.window.winfo_screenheight() - height - 34) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.minsize(min(width, self.px(980)), min(height, self.px(560)))
        self.window.configure(bg=self.palette.shell)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        state = getattr(app, "crafting_bench_state", None) or {}
        self.item = state.get("item")
        self.wishes = state.get("wishes", {})
        self.plans = state.get("plans", {})
        self.mode = state.get("mode", "helper")
        self.group = state.get("group", "armour")
        self.attributes = set(state.get("attributes", ()))
        self.undo, self.redo = list(state.get("undo", ())), list(state.get("redo", ()))
        self.options_open = False
        self.last_change = None
        self.build()
        self.refresh()
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # ------------------------------------------------------------------ helpers

    def text(self, de, en, hybrid=None):
        if self.language == "en":
            return en
        if self.language == "hybrid" and hybrid is not None:
            return hybrid
        return de

    def label(self, labels):
        return self.text(*labels)

    def font(self, size=10, weight="normal"):
        return (self.family, size, weight)

    def material_name(self, name):
        record = self.db.currencies.get(name) or {}
        return record.get("de") or name if self.language == "de" else name

    def base_name(self, name):
        if self.language != "de":
            return name
        return (_items().get(name) or {}).get("de") or name

    def line(self, text):
        return _display_line(text, self.language)

    def template(self, text):
        """A tier line with its ranges, translated: the ranges stand in as numbers through the translation."""
        ranges = []

        def hold(match):
            ranges.append(match.group(0))
            return str(PLACEHOLDER + len(ranges) - 1)

        held = engine.RANGE.sub(hold, text)
        translated = self.line(held)
        for index, value in enumerate(ranges):
            translated = translated.replace(str(PLACEHOLDER + index), value, 1)
        return translated

    def wish_text(self, wish):
        family = self.db.family(wish["id"])
        text = self.template(engine.wish_label(family, wish.get("rank")))
        if wish.get("rank"):
            text += f" · T{wish['rank']}" + (self.text(" oder besser", " or better") if wish.get("minimum") else "")
        if wish.get("value") is not None:
            text += " · ≥ " + engine._plain(wish["value"])
        return text

    def key(self):
        return self.item["base"] if self.item else ""

    def plan(self):
        plan = self.plans.get(self.key())
        if plan is None:
            plan = self.plans[self.key()] = engine.Plan()
        return plan

    def remember(self):
        self.app.crafting_bench_state = {"item": self.item, "wishes": self.wishes, "plans": self.plans,
                                         "mode": self.mode, "group": self.group, "attributes": sorted(self.attributes),
                                         "undo": self.undo[-50:], "redo": self.redo[-50:]}

    def close(self):
        self.remember()
        self.window.destroy()

    def notify(self, text):
        self.notice.show(text, seconds=4)

    def error_text(self, code):
        return {
            "level": self.text("Gib eine ganze Gegenstandsstufe von 1 bis 100 ein.", "Enter a whole item level from 1 to 100."),
            "tier-level": self.text("Die gewählten Affixe erfordern eine höhere Gegenstandsstufe.",
                                    "The selected affixes require a higher item level."),
            "capacity": self.text("Für diesen Mod ist kein Platz frei. Prüfe Seltenheit und Affixseite.",
                                  "No slot is free for this modifier. Check rarity and affix side."),
            "group": self.text("Diese Modgruppe liegt schon auf dem Item.", "This modifier group is already on the item."),
            "rarity": self.text("Die Seltenheit passt nicht zu diesem Craft.", "The rarity does not allow this craft."),
            "pool": self.text("Kein passender Mod im Pool.", "No eligible modifier in the pool."),
        }.get(code, self.text("Dieser Craft ist im aktuellen Itemzustand nicht möglich.",
                              "This craft is not possible in the current item state."))

    # ------------------------------------------------------------------ layout

    def build(self):
        colors, px = self.palette, self.px
        content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        bar = tk.Frame(content, bg=colors.bar, padx=px(12), pady=px(8))
        bar.pack(fill="x")
        tk.Label(bar, text=self.text("Crafting-Werkbank", "Crafting workbench"), bg=colors.bar, fg=ACCENT,
                 font=(self.looks.heading_family, 15, "bold")).pack(side="left")
        self.mode_pills = {}
        for key, de, en in (("helper", "Crafting-Helfer", "Crafting helper"), ("manual", "Manuell craften", "Manual crafting")):
            pill = Pill(bar, self.text(de, en), lambda key=key: self.set_mode(key), looks=self.looks, ground=colors.bar)
            pill.pack(side="left", padx=(px(12) if key == "helper" else px(4), 0))
            self.mode_pills[key] = pill
        self.redo_pill = Pill(bar, self.text("Wiederholen", "Redo"), self.redo_step, looks=self.looks, ground=colors.bar)
        self.redo_pill.pack(side="right")
        self.undo_pill = Pill(bar, self.text("Rückgängig", "Undo"), self.undo_step, looks=self.looks, ground=colors.bar)
        self.undo_pill.pack(side="right", padx=(0, px(4)))
        Pill(bar, self.text("Neu beginnen", "Start over"), self.restart, looks=self.looks,
             ground=colors.bar).pack(side="right", padx=(0, px(12)))
        tk.Frame(content, bg=colors.line, height=1).pack(fill="x")
        body = tk.Frame(content, bg=colors.shell)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, minsize=px(290))
        body.columnconfigure(1, weight=5, uniform="bench")
        body.columnconfigure(2, weight=6, uniform="bench")
        body.rowconfigure(0, weight=1)
        self.build_bases(body)
        self.centre = _ScrollColumn(body, colors.shell)
        self.centre.frame.grid(row=0, column=1, sticky="nsew", padx=(px(12), px(6)), pady=px(10))
        self.right = _ScrollColumn(body, colors.shell)
        self.right.frame.grid(row=0, column=2, sticky="nsew", padx=(px(6), px(12)), pady=px(10))

    def build_bases(self, parent):
        colors, px = self.palette, self.px
        rail = tk.Frame(parent, bg=colors.rail, padx=px(10), pady=px(10))
        rail.grid(row=0, column=0, sticky="nsew")
        tk.Label(rail, text=self.text("Basis wählen", "Choose a base"), bg=colors.rail, fg=colors.text,
                 font=self.font(11, "bold"), anchor="w").pack(fill="x")
        self.search = tk.StringVar()
        entry = ttk.Entry(rail, textvariable=self.search, style=self.looks.entry(colors.rail), font=self.font(10))
        entry.pack(fill="x", pady=(px(6), px(6)))
        self.search.trace_add("write", lambda *_: self.fill_bases())
        groups = tk.Frame(rail, bg=colors.rail)
        groups.pack(fill="x")
        self.group_pills = {}
        for index, (key, de, en, _) in enumerate(SLOT_GROUPS):
            pill = Pill(groups, self.text(de, en), lambda key=key: self.set_group(key), looks=self.looks, size=9,
                        ground=colors.rail, padx=6, pady=2)
            pill.grid(row=index // 3, column=index % 3, sticky="ew", padx=(0, px(3)), pady=(0, px(3)))
            self.group_pills[key] = pill
        for column in range(3):
            groups.columnconfigure(column, weight=1)
        attributes = tk.Frame(rail, bg=colors.rail)
        attributes.pack(fill="x", pady=(0, px(6)))
        self.attribute_pills = {}
        for key, label in ATTRIBUTES:
            pill = Pill(attributes, label, lambda key=key: self.toggle_attribute(key), looks=self.looks, size=9,
                        ground=colors.rail, padx=6, pady=2)
            pill.pack(side="left", fill="x", expand=True, padx=(0, px(3)))
            self.attribute_pills[key] = pill
        self.base_list = _ScrollColumn(rail, colors.rail)
        self.base_list.frame.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ state changes

    def set_mode(self, mode):
        self.mode = mode
        self.refresh()

    def set_group(self, key):
        self.group = key
        self.fill_bases()

    def toggle_attribute(self, key):
        self.attributes ^= {key}
        self.fill_bases()

    def change(self, item, note=""):
        if item is None:
            return
        self.undo.append(self.item)
        self.redo.clear()
        self.last_change = (self.item, item)
        self.item = item
        self.refresh()
        if note:
            self.notify(note)

    def undo_step(self):
        if self.undo:
            self.redo.append(self.item)
            self.item = self.undo.pop()
            self.last_change = None
            self.refresh()

    def redo_step(self):
        if self.redo:
            self.undo.append(self.item)
            self.item = self.redo.pop()
            self.last_change = None
            self.refresh()

    def restart(self):
        if self.item:
            self.change(engine.new_item(self.item["base"], self.item["level"], self.db))

    def choose_base(self, name):
        level = self.item["level"] if self.item else 82
        level = max(level, self.db.bases[name].get("dropLevel") or 1)
        self.change(engine.new_item(name, level, self.db))

    def set_level(self, value):
        try:
            level = int(value)
            self.change(engine.set_level(self.item, self.db, level))
        except ValueError:
            self.notify(self.error_text("level"))
            self.refresh()
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))
            self.refresh()

    def run(self, action):
        try:
            result = action.apply(self.rng)
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))
            return
        self.change(result, self.material_name(action.name) if action.step != "reveal" else "")

    # ------------------------------------------------------------------ rendering

    def refresh(self):
        for key, pill in self.mode_pills.items():
            pill.set_tone("selected" if key == self.mode else "plain")
        self.undo_pill.button.state(["!disabled"] if self.undo else ["disabled"])
        self.redo_pill.button.state(["!disabled"] if self.redo else ["disabled"])
        self.fill_bases()
        for column in (self.centre, self.right):
            for child in column.body.winfo_children():
                child.destroy()
        self.draw_item(self.centre.body)
        if self.item:
            (self.draw_helper if self.mode == "helper" else self.draw_manual)(self.right.body)
        for column in (self.centre, self.right):
            column.canvas.yview_moveto(0)
            column.bind_wheel(column.body)
        self.remember()

    def fill_bases(self):
        colors, px = self.palette, self.px
        for key, pill in self.group_pills.items():
            pill.set_tone("selected" if key == self.group else "plain")
        for key, pill in self.attribute_pills.items():
            pill.set_tone("selected" if key in self.attributes else "plain")
        body = self.base_list.body
        for child in body.winfo_children():
            child.destroy()
        query = self.search.get().strip().casefold()
        rows = []
        for name, base in self.db.bases.items():
            if base.get("release", "released") != "released" or base.get("hidden"):
                continue
            if query:
                if query not in name.casefold() and query not in self.base_name(name).casefold():
                    continue
            elif _base_group(base) != self.group:
                continue
            if self.attributes and not self.attributes <= set(base.get("attrs") or ()):
                continue
            rows.append((base.get("type", ""), base.get("dropLevel") or 0, name))
        rows.sort()
        current_type = None
        for kind, level, name in rows[:400]:
            if kind != current_type:
                current_type = kind
                tk.Label(body, text=kind, bg=colors.rail, fg=colors.muted, font=self.font(9, "bold"),
                         anchor="w").pack(fill="x", pady=(px(6), px(1)))
            selected = self.item and self.item["base"] == name
            fill = colors.tones["selected" if selected else "plain"][0]
            button = tk.Button(body, text=f"{self.base_name(name)}  ·  {level}", anchor="w", relief="flat", bd=0,
                               bg=fill, fg=ACCENT if selected else colors.text, activebackground=colors.tones["plain"][3],
                               activeforeground=colors.text, font=self.font(9), cursor="hand2", padx=px(6), pady=px(2),
                               command=lambda name=name: self.choose_base(name))
            button.pack(fill="x", pady=(0, 1))
        if not rows:
            tk.Label(body, text=self.text("Keine passende Basis gefunden.", "No matching base found."), bg=colors.rail,
                     fg=colors.muted, font=self.font(9), anchor="w").pack(fill="x")
        self.base_list.canvas.yview_moveto(0)
        self.base_list.bind_wheel(body)

    def card(self):
        item, db = self.item, self.db
        base = db.bases[item["base"]]
        sections = []
        if base.get("implicit"):
            sections.append((SECTIONS["implicit"][0], [self.template(line) for line in base["implicit"]]))
        lines = []
        for row in item["mods"]:
            suffix = KIND_SUFFIX.get(row["kind"], "")
            if row.get("pendingReveal"):
                lines.append(self.text("Unenthüllter Modifikator", "Unrevealed modifier") + suffix)
                continue
            for text in engine.row_lines(row, db):
                lines.append(self.line(text) + suffix)
        if lines:
            sections.append((SECTIONS["explicit"][0], lines))
        status = [f"{self.text('Gegenstandsstufe', 'Item Level')}: {item['level']}"]
        if item.get("quality"):
            status.insert(0, f"{self.text('Qualität', 'Quality')}: +{item['quality']}%")
        sections.insert(0, (SECTIONS["properties"][0], status))
        if item.get("omens"):
            sections.append((SECTIONS["status"][0], [self.text("Aktive Omen: ", "Active omens: ")
                                                     + ", ".join(self.material_name(n) for n in item["omens"])]))
        rarity = item["rarity"]
        title = self.base_name(item["base"])
        label = {"normal": ("Normal", "Normal"), "magic": ("Magisch", "Magic"), "rare": ("Selten", "Rare")}[rarity]
        return ItemCard(title, self.text(*label), rarity, item_art_ref(item["base"], item["base"]), tuple(sections),
                        self.text(*label))

    def draw_item(self, parent):
        colors, px = self.palette, self.px
        if not self.item:
            tk.Label(parent, text=self.text("Wähle links eine Basis. Danach craftest du hier Schritt für Schritt mit den "
                                            "Regeln und Gewichten der Website-Werkbank.",
                                            "Choose a base on the left. Then craft it here step by step with the rules "
                                            "and weights of the website's workbench."),
                     bg=colors.shell, fg=colors.muted, font=self.font(10), justify="left", wraplength=px(380),
                     anchor="w").pack(fill="x", pady=px(20))
            return
        item, db = self.item, self.db
        base = db.bases[item["base"]]
        holder = tk.Frame(parent, bg=colors.shell)
        holder.pack(fill="x")
        render_item_card(holder, self.card(), self.theme, px=px, font=lambda size, weight="normal": self.font(size, weight),
                         language=self.language).pack(fill="x")
        row = tk.Frame(parent, bg=colors.shell)
        row.pack(fill="x", pady=(px(8), 0))
        tk.Label(row, text="iLvl", bg=colors.shell, fg=colors.text, font=self.font(10, "bold")).pack(side="left")
        level = tk.StringVar(value=str(item["level"]))
        spin = ttk.Spinbox(row, from_=1, to=100, width=4, textvariable=level, style=self.looks.spinbox(colors.shell),
                           font=self.font(10), command=lambda: self.set_level(level.get()))
        spin.pack(side="left", padx=(px(6), px(12)))
        spin.bind("<Return>", lambda _e: self.set_level(level.get()))
        spin.bind("<FocusOut>", lambda _e: level.get() != str(self.item["level"]) and self.set_level(level.get()))
        info = engine.inspect(item, db)
        free = []
        for side, count in (("Prefix", info["freePrefixes"]), ("Suffix", info["freeSuffixes"])):
            if count == 0:
                free.append(side + self.text("seite voll", " side full"))
        if free:
            tk.Label(row, text=" · ".join(free), bg=colors.shell, fg=colors.muted, font=self.font(9)).pack(side="left")
        if base.get("profile") in ("Traps", "Daggers"):
            self.note(parent, self.text("1.0-Crafting-Daten für Fallen und Dolche", "1.0 crafting data for traps and daggers"),
                      self.text("Für diese Basis fehlen bestätigte 1.0-Mod-Pools und Gewichte.",
                                "Verified 1.0 modifier pools and weights are pending for this base."))
        if self.mode == "manual":
            self.draw_affix_rows(parent)
        if self.last_change:
            self.draw_delta(parent)

    def note(self, parent, title, text):
        colors, px = self.palette, self.px
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(px(10), 0))
        tk.Label(card.body, text=title, bg=colors.card, fg=ACCENT, font=self.font(10, "bold"), anchor="w",
                 justify="left").pack(fill="x")
        if text:
            tk.Label(card.body, text=text, bg=colors.card, fg=colors.text, font=self.font(9), anchor="w", justify="left",
                     wraplength=px(420)).pack(fill="x", pady=(px(3), 0))
        return card

    def draw_delta(self, parent):
        before, after = self.last_change
        if not before or not after or before["base"] != after["base"]:
            return
        old = {(r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) for r in before["mods"]}
        new = {(r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) for r in after["mods"]}
        added = [r for r in after["mods"] if (r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) not in old]
        removed = [r for r in before["mods"] if (r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) not in new]
        if not added and not removed:
            return
        colors, px = self.palette, self.px
        box = tk.Frame(parent, bg=colors.shell)
        box.pack(fill="x", pady=(px(8), 0))
        for rows, color, label in ((added, NEW, self.text("Neu", "New")), (removed, LOST, self.text("Entfernt", "Removed"))):
            for row in rows:
                text = (self.text("Unenthüllter Modifikator", "Unrevealed modifier") if row.get("pendingReveal")
                        else " / ".join(self.line(line) for line in engine.row_lines(row, self.db)))
                tk.Label(box, text=f"{label} · {text}", bg=colors.shell, fg=color, font=self.font(9), anchor="w",
                         justify="left", wraplength=px(420)).pack(fill="x")

    def draw_affix_rows(self, parent):
        colors, px = self.palette, self.px
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(px(10), 0))
        head = tk.Frame(card.body, bg=colors.card)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Affixe", "Affixes"), bg=colors.card, fg=colors.text,
                 font=self.font(10, "bold")).pack(side="left")
        for side, de, en in (("suffix", "+ Suffix", "+ Suffix"), ("prefix", "+ Präfix", "+ Prefix")):
            Pill(head, self.text(de, en), lambda side=side: self.pick_affix(side), looks=self.looks, size=9,
                 ground=colors.card, padx=6, pady=2).pack(side="right", padx=(px(4), 0))
        for row in engine.rows(self.item, self.db):
            line = tk.Frame(card.body, bg=colors.card)
            line.pack(fill="x", pady=(px(3), 0))
            side = "P" if row["side"] == "prefix" else "S"
            text = (self.text("Unenthüllter Modifikator", "Unrevealed modifier") if row.get("pendingReveal")
                    else " / ".join(self.line(t) for t in engine.row_lines(row, self.db)))
            tier = f"T{row['t']} · " if row.get("t") else ""
            tk.Label(line, text=f"{side} · {tier}{text}", bg=colors.card, fg=colors.text, font=self.font(9), anchor="w",
                     justify="left", wraplength=px(360)).pack(side="left", fill="x", expand=True)
            if row["editable"]:
                tk.Button(line, text="×", relief="flat", bd=0, bg=colors.card, fg=colors.muted, cursor="hand2",
                          activebackground=colors.card, activeforeground=LOST, font=self.font(10, "bold"),
                          command=lambda index=row["index"]: self.remove_affix(index)).pack(side="right")

    def remove_affix(self, index):
        try:
            self.change(engine.manual_remove(self.item, self.db, index))
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))

    def pick_affix(self, side):
        families = engine.family_list(self.item, self.db, side, manual=False)
        if not families:
            self.notify(self.error_text("capacity"))
            return
        choices = []
        for entry in families:
            for tier in entry["tiers"]:
                label = f"T{tier['t']} · iLvl {tier['ilvl']} · " + " / ".join(self.template(l) for l in tier["lines"])
                choices.append((label, entry["id"], tier))

        def add(choice):
            _, group, tier = choice
            try:
                self.change(engine.manual_add(self.item, self.db, group, tier["id"], tier["t"]))
            except engine.CraftError as error:
                self.notify(self.error_text(str(error)))

        title = self.text("Präfix hinzufügen", "Add prefix") if side == "prefix" else self.text("Suffix hinzufügen",
                                                                                                 "Add suffix")
        Picker(self, title, choices, add)

    # ------------------------------------------------------------------ crafting helper

    def section(self, parent, title):
        colors, px = self.palette, self.px
        tk.Label(parent, text=title, bg=colors.shell, fg=colors.text, font=self.font(11, "bold"),
                 anchor="w").pack(fill="x", pady=(px(10), px(4)))

    def draw_helper(self, parent):
        colors, px = self.palette, self.px
        item, db = self.item, self.db
        wishes = self.wishes.setdefault(self.key(), [])
        plan = self.plan()
        head = tk.Frame(parent, bg=colors.shell)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Item craften", "Craft item"), bg=colors.shell, fg=ACCENT,
                 font=(self.looks.heading_family, 14, "bold")).pack(side="left")
        open_wishes = [wish for wish in wishes if not engine.wish_reached(item, db, wish)]
        if wishes and not open_wishes:
            tk.Label(head, text=self.text("Crafting-Ziel erreicht", "Crafting target reached"), bg=colors.shell, fg=GOOD,
                     font=self.font(10, "bold")).pack(side="left", padx=(px(10), 0))
        self.section(parent, self.text("Wunschaffixe", "Desired affixes"))
        for index, wish in enumerate(wishes):
            reached = engine.wish_reached(item, db, wish)
            row = tk.Frame(parent, bg=colors.shell)
            row.pack(fill="x", pady=(0, px(2)))
            tk.Label(row, text="✓" if reached else "○", bg=colors.shell, fg=GOOD if reached else colors.muted,
                     font=self.font(10, "bold"), width=2).pack(side="left")
            side = "P" if db.family(wish["id"])["side"] == "prefix" else "S"
            tk.Label(row, text=f"{side} · {self.wish_text(wish)}", bg=colors.shell, fg=colors.text, font=self.font(9),
                     anchor="w", justify="left", wraplength=px(400)).pack(side="left", fill="x", expand=True)
            tk.Button(row, text="×", relief="flat", bd=0, bg=colors.shell, fg=colors.muted, cursor="hand2",
                      activebackground=colors.shell, activeforeground=LOST, font=self.font(10, "bold"),
                      command=lambda index=index: self.drop_wish(index)).pack(side="right")
        Pill(parent, self.text("Wunschaffix wählen", "Choose a desired affix"), self.pick_wish, looks=self.looks,
             tone="manage", ground=colors.shell).pack(anchor="w", pady=(px(4), 0))
        self.draw_plan(parent, plan, wishes)
        if not wishes:
            self.note(parent, self.text("Wähle zuerst ein Wunschaffix.", "Choose a desired affix first."), "")
            return
        wish = engine.pick_wish(item, db, wishes, plan)
        if wish is None:
            return
        keep = [index for index, row in enumerate(item["mods"])
                if any(engine.matches_target(row, w["id"], db) and engine.wish_reached({**item, "mods": [row]}, db, w)
                       for w in wishes)]
        routes = engine.recommend(item, db, wish, plan, self.language, keep=keep)
        self.section(parent, self.text("Empfohlener Schritt", "Recommended step") + " · " + self.wish_text(wish))
        if not routes:
            self.note(parent, self.text("Kein passender Craft mit den freigegebenen Materialien.",
                                        "No matching craft with the allowed materials."),
                      self.text("Prüfe die Crafting-Optionen oder die Basis.", "Check the crafting options or the base."))
            return
        for index, route in enumerate(routes):
            self.draw_route(parent, route, primary=index == 0, keep=keep)

    def draw_route(self, parent, route, *, primary, keep):
        colors, px = self.palette, self.px
        action, info = route["action"], route["info"]
        edge = GOOD if route["status"] in ("guaranteed", "reveal") else None
        card = RoundCard(parent, self.looks, fill=colors.card, edge=edge, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(0, px(6)))
        names = " + ".join(self.material_name(name) for name in route["names"]) or action.name
        title = tk.Frame(card.body, bg=colors.card)
        title.pack(fill="x")
        tk.Label(title, text=names, bg=colors.card, fg=colors.text, font=self.font(10, "bold"), anchor="w",
                 justify="left", wraplength=px(330)).pack(side="left", fill="x", expand=True)
        Pill(title, self.text("Anwenden", "Apply"), lambda: self.run(action), looks=self.looks,
             tone="primary" if primary else "plain", ground=colors.card, size=9, padx=8, pady=2).pack(side="right")
        facts = [self.text(*STATUS_LABELS.get(route["status"], ("", "")))]
        if info["chance"] is not None:
            facts.append(self.text("Modellchance ", "Model chance ") + f"{info['chance']:.1f} %".replace(".", ","
                                                                                                    if self.language == "de"
                                                                                                    else "."))
        elif route["status"] == "random":
            facts.append(self.text("Zielchance offen", "Target chance open"))
        if info["sides"]:
            facts.append(" / ".join("Prefix" if side == "prefix" else "Suffix" for side in info["sides"]))
        tk.Label(card.body, text=" · ".join(filter(None, facts)), bg=colors.card, fg=ACCENT, font=self.font(9),
                 anchor="w").pack(fill="x", pady=(px(2), 0))
        threatened = [index for index in info["threatened"] if index in keep]
        risk = ""
        if threatened:
            risk = self.text("Gefährdet ein erreichtes Wunschaffix.", "Threatens a reached desired affix.")
        elif route["risk"]:
            risk = self.text("Möglicher Verlust eines vorhandenen Mods.", "May lose an existing modifier.")
        if risk:
            tk.Label(card.body, text=risk, bg=colors.card, fg=LOST, font=self.font(9), anchor="w").pack(fill="x")
        if action.detail:
            tk.Label(card.body, text=action.detail, bg=colors.card, fg=colors.muted, font=self.font(9), anchor="w",
                     justify="left", wraplength=px(420)).pack(fill="x", pady=(px(2), 0))

    def draw_plan(self, parent, plan, wishes):
        colors, px = self.palette, self.px
        toggle = Pill(parent, self.text("Crafting-Vorschläge anpassen", "Adjust crafting suggestions")
                      + (" ▴" if self.options_open else " ▾"), self.toggle_options, looks=self.looks, ground=colors.shell)
        toggle.pack(anchor="w", pady=(px(10), 0))
        if not self.options_open:
            return
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(px(6), 0))
        tk.Label(card.body, text=self.text("Was soll der Helfer priorisieren?", "What should the helper prioritise?"),
                 bg=colors.card, fg=colors.text, font=self.font(9, "bold"), anchor="w").pack(fill="x")
        row = tk.Frame(card.body, bg=colors.card)
        row.pack(fill="x", pady=(px(3), px(6)))
        for key, de, en, hybrid in STRATEGIES:
            Pill(row, self.text(de, en, hybrid), lambda key=key: self.set_plan(plan, strategy=key), looks=self.looks,
                 tone="selected" if plan.strategy == key else "plain", ground=colors.card, size=9, padx=6,
                 pady=2).pack(side="left", padx=(0, px(3)))
        if len(wishes) > 1 and plan.strategy == "target":
            tk.Label(card.body, text=self.text("Vorrangiges Wunschaffix", "Priority affix"), bg=colors.card,
                     fg=colors.text, font=self.font(9, "bold"), anchor="w").pack(fill="x")
            for wish in wishes:
                Pill(card.body, self.wish_text(wish), lambda ident=wish["id"]: self.set_plan(plan, target=ident),
                     looks=self.looks, tone="selected" if plan.target == wish["id"] else "plain", ground=colors.card,
                     size=9, padx=6, pady=2).pack(anchor="w", pady=(0, px(2)))
        tk.Label(card.body, text=self.text("Welche Materialien darf der Helfer vorschlagen?",
                                           "Which materials may the helper suggest?"), bg=colors.card, fg=colors.text,
                 font=self.font(9, "bold"), anchor="w").pack(fill="x", pady=(px(4), 0))
        grid = tk.Frame(card.body, bg=colors.card)
        grid.pack(fill="x", pady=(px(3), 0))
        for index, key in enumerate(engine.CATEGORIES):
            Pill(grid, self.label(CATEGORY_LABELS[key]), lambda key=key: self.flip(plan, key), looks=self.looks,
                 tone="selected" if key in plan.enabled else "plain", ground=colors.card, size=9, padx=6,
                 pady=2).grid(row=index // 3, column=index % 3, sticky="ew", padx=(0, px(3)), pady=(0, px(3)))
        for column in range(3):
            grid.columnconfigure(column, weight=1)

    def toggle_options(self):
        self.options_open = not self.options_open
        self.refresh()

    def set_plan(self, plan, **changes):
        for key, value in changes.items():
            setattr(plan, key, value)
        self.refresh()

    def flip(self, plan, key):
        plan.enabled = [k for k in plan.enabled if k != key] if key in plan.enabled else [*plan.enabled, key]
        self.refresh()

    def drop_wish(self, index):
        wishes = self.wishes.get(self.key(), [])
        if 0 <= index < len(wishes):
            del wishes[index]
            self.refresh()

    def pick_wish(self):
        choices = []
        for ident, family in engine.wish_families(self.item, self.db):
            side = "P" if family["side"] == "prefix" else "S"
            source = "" if family["source"] == "Base" else f" · {family['source']}"
            choices.append((f"{side} · {self.template(engine.wish_label(family))}{source}", ident, None))
            for tier in family["tiers"]:
                if tier["ilvl"] <= self.item["level"] and (tier.get("weight") or 0) > 0 or family["source"] != "Base":
                    text = " / ".join(self.template(line) for line in tier["lines"])
                    choices.append((f"{side} · T{tier['t']} {self.text('oder besser', 'or better')} · {text}", ident, tier))

        def add(choice):
            _, ident, tier = choice
            wish = {"id": ident}
            if tier:
                wish.update(rank=tier["t"], minimum=True)
            wishes = self.wishes.setdefault(self.key(), [])
            if any(other["id"] == ident for other in wishes):
                self.notify(self.text("Dieses Wunschaffix steht schon auf der Liste.", "This affix is already listed."))
                return
            wishes.append(wish)
            self.refresh()

        Picker(self, self.text("Wunschaffix wählen", "Choose a desired affix"), choices, add)

    # ------------------------------------------------------------------ manual crafting

    def draw_manual(self, parent):
        colors, px = self.palette, self.px
        tk.Label(parent, text=self.text("Manuell craften", "Manual crafting"), bg=colors.shell, fg=ACCENT,
                 font=(self.looks.heading_family, 14, "bold"), anchor="w").pack(fill="x")
        actions = engine.choices(self.item, self.db, self.language)
        if not actions:
            self.note(parent, self.text("Dieser Craft ist im aktuellen Itemzustand nicht möglich.",
                                        "This craft is not possible in the current item state."), "")
            return
        order = ("Abyss", "Currency", "Essences", "Ritual", "Expedition")
        groups = {}
        for action in actions:
            groups.setdefault(action.category, []).append(action)
        for category in sorted(groups, key=lambda key: order.index(key) if key in order else len(order)):
            self.section(parent, self.label(CATEGORY_LABELS.get(category, (category, category))))
            for action in groups[category]:
                self.draw_material(parent, action)

    def draw_material(self, parent, action):
        colors, px = self.palette, self.px
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=10, pady=6)
        card.pack(fill="x", pady=(0, px(4)))
        top = tk.Frame(card.body, bg=colors.card)
        top.pack(fill="x")
        name = action.name if action.step == "reveal" else self.material_name(action.name)
        if action.step == "reveal":
            name = " / ".join(self.line(line) for line in name.split(" / "))
        tk.Label(top, text=name, bg=colors.card, fg=colors.disabled if action.disabled else colors.text,
                 font=self.font(9, "bold"), anchor="w", justify="left", wraplength=px(330)).pack(side="left", fill="x",
                                                                                                 expand=True)
        pill = Pill(top, self.text("Anwenden", "Apply"), lambda: self.run(action), looks=self.looks, ground=colors.card,
                    size=9, padx=6, pady=1)
        pill.pack(side="right")
        if action.disabled:
            pill.button.state(["disabled"])
        if action.detail:
            tk.Label(card.body, text=self.detail(action.detail), bg=colors.card, fg=colors.muted, font=self.font(8),
                     anchor="w", justify="left", wraplength=px(420)).pack(fill="x")

    def detail(self, text):
        return re.sub(r"[+]?\(?[\d.]+(?:—|–|-)[\d.]+\)?[^·/]*", lambda m: self.template(m.group(0)), text) \
            if self.language == "de" else text


class Picker:
    """A searchable list in the window's look; choosing an entry calls back and closes."""

    def __init__(self, owner, title, choices, callback):
        self.owner, self.choices, self.callback = owner, choices, callback
        colors, px = owner.palette, owner.px
        top = self.top = tk.Toplevel(owner.window)
        top.title(title)
        top.transient(owner.window)
        top.configure(bg=colors.shell)
        top.geometry(f"{px(620)}x{px(520)}+{owner.window.winfo_rootx() + px(80)}+{owner.window.winfo_rooty() + px(60)}")
        frame = tk.Frame(top, bg=colors.shell, padx=px(12), pady=px(12))
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=title, bg=colors.shell, fg=ACCENT, font=owner.font(12, "bold"), anchor="w").pack(fill="x")
        self.query = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.query, style=owner.looks.entry(colors.shell), font=owner.font(10))
        entry.pack(fill="x", pady=(px(6), px(6)))
        self.query.trace_add("write", lambda *_: self.fill())
        holder = tk.Frame(frame, bg=colors.shell)
        holder.pack(fill="both", expand=True)
        self.box = tk.Listbox(holder, bg=colors.field, fg=colors.text, selectbackground=mix_color(colors.field, ACCENT, .35),
                              selectforeground=colors.text, highlightthickness=0, bd=0, relief="flat", activestyle="none",
                              font=owner.font(9))
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.box.yview)
        self.box.configure(yscrollcommand=scroll.set)
        self.box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.box.bind("<Double-Button-1>", self.choose)
        self.box.bind("<Return>", self.choose)
        entry.bind("<Return>", self.choose)
        entry.bind("<Down>", lambda _e: (self.box.focus_set(), self.box.selection_set(0)))
        top.bind("<Escape>", lambda _e: top.destroy())
        buttons = tk.Frame(frame, bg=colors.shell)
        buttons.pack(fill="x", pady=(px(8), 0))
        Pill(buttons, owner.text("Übernehmen", "Add"), self.choose, looks=owner.looks, tone="primary",
             ground=colors.shell).pack(side="right")
        Pill(buttons, owner.text("Abbrechen", "Cancel"), top.destroy, looks=owner.looks,
             ground=colors.shell).pack(side="right", padx=(0, px(6)))
        self.visible = []
        self.fill()
        owner.looks.dress(top, caption=colors.bar)
        entry.focus_set()

    def fill(self):
        query = self.query.get().strip().casefold()
        words = query.split()
        self.visible = [choice for choice in self.choices if all(word in choice[0].casefold() for word in words)]
        self.box.delete(0, "end")
        for choice in self.visible[:1500]:
            self.box.insert("end", choice[0])
        if self.visible:
            self.box.selection_set(0)

    def choose(self, _event=None):
        selection = self.box.curselection()
        if not selection:
            return
        choice = self.visible[selection[0]]
        self.top.destroy()
        self.callback(choice)
