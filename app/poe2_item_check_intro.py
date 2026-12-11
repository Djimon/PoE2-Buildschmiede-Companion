"""The note before the tutorial that one key checks an item's price: an item as the game shows it, beside the
"Item prüfen" window with the listings it finds."""

import tkinter as tk
from types import SimpleNamespace

from poe2_build_art import build_icon
from poe2_build_interchange import _pob_item
from poe2_build_items import item_card, rarity_color, render_item_card
from poe2_market import market_unit_art

# The example as the game copies it; item_card shows its mods in the HUD's language.
SAMPLE_ITEM = """Item Class: Rings
Rarity: Rare
Doom Loop
Amethyst Ring
--------
Requires: Level 56
--------
Item Level: 81
--------
+153 to maximum Mana
+16% to all Elemental Resistances
+12% to Lightning Resistance"""
# Example listings: price in Exalted Orbs and whether the seller is online.
SAMPLE_OFFERS = ((2, True), (3, True), (3, True), (4, False))


def item_check_texts(key, language):
    """Title and message of the note for the key that opens "Item prüfen"."""
    if language == "en":
        return (f"Check prices with {key}",
                f"In game, hover over an item and press {key}. Runbook takes the item along and opens “Check item” "
                f"with matching listings from the official trade site, so you see right away what it is worth.\n\n"
                f"You can change the key in the options under Hotkeys.")
    return (f"Preise prüfen mit {key}",
            f"Fahre im Spiel mit der Maus über ein Item und drück {key}. Das Runbook übernimmt das Item und öffnet "
            f"„Item prüfen“ mit passenden Angeboten aus dem offiziellen Trade. So siehst du sofort, was es wert ist."
            f"\n\nDie Taste kannst du in den Optionen unter Hotkeys ändern.")


def build_item_check_example(parent, looks, theme, language, px, key, *, font=None):
    """The example in the prompt: the in-game item, an arrow with the key, and "Item prüfen" with its listings."""
    colors = looks.palette
    english = language == "en"

    def text(de, en):
        return en if english else de

    def label(holder, value, *, color=None, points=10, bold=False, family=None, **options):
        options = {"anchor": "w", "justify": "left", **options}
        return tk.Label(holder, text=value, bg=holder.cget("bg"), fg=color or colors.text,
                        font=(family or looks.family, points, "bold" if bold else "normal"), **options)

    gear = _pob_item(SimpleNamespace(text=SAMPLE_ITEM))
    card = item_card(gear, language)
    example = tk.Frame(parent, bg=colors.shell)
    example.columnconfigure(2, weight=1)

    game = tk.Frame(example, bg=colors.shell)
    game.grid(row=0, column=0, sticky="n")
    label(game, text("Im Spiel", "In game"), color=colors.muted, points=9, bold=True).pack(anchor="w",
                                                                                         pady=(0, px(6)))
    render_item_card(game, card, theme, px=px, font=font, language=language).pack(anchor="n")

    step = tk.Frame(example, bg=colors.shell)
    step.grid(row=0, column=1, padx=px(14))
    label(step, "→", color=colors.accent, points=22, bold=True, anchor="center").pack()
    chip = tk.Label(step, text=key, bg=colors.field, fg=colors.accent, font=(looks.family, 10, "bold"),
                    padx=px(9), pady=px(3), highlightthickness=1, highlightbackground=looks.edge_soft(colors.field))
    chip.pack(pady=(px(2), 0))

    # "Item prüfen" in miniature, in the colours of the real window.
    window = tk.Frame(example, bg=colors.shell, highlightthickness=1,
                      highlightbackground=looks.edge_soft(colors.shell))
    window.grid(row=0, column=2, sticky="nsew")
    bar = tk.Frame(window, bg=colors.bar, padx=px(12), pady=px(7))
    bar.pack(fill="x")
    label(bar, text("Item prüfen", "Check item"), points=11, bold=True, family=looks.heading_family).pack(side="left")
    tk.Frame(window, bg=looks.edge_soft(colors.bar), height=1).pack(fill="x")
    sheet = tk.Frame(window, bg=colors.card, padx=px(12), pady=px(10))
    sheet.pack(fill="both", expand=True, padx=px(8), pady=px(8))
    sheet.columnconfigure(1, weight=1)
    if card.icon and (art := build_icon(sheet, card.icon, px(40))):
        picture = tk.Label(sheet, bg=colors.field, image=art, bd=0, padx=px(3), pady=px(3))
        picture.image = art
        picture.grid(row=0, column=0, rowspan=2, padx=(0, px(9)), sticky="w")
    label(sheet, card.base, color=rarity_color(card.rarity), points=13, bold=True,
          family=looks.heading_family).grid(row=0, column=1, sticky="ew")
    label(sheet, f"{card.rarity_label} · {text('Gegenstandsstufe', 'Item level')} 81", color=colors.muted,
          points=8).grid(row=1, column=1, sticky="ew")
    label(sheet, text("Passende Angebote", "Matching listings"), bold=True).grid(
        row=2, column=0, columnspan=3, sticky="ew", pady=(px(12), px(2)))
    for index, (amount, online) in enumerate(SAMPLE_OFFERS, start=3):
        tk.Frame(sheet, bg=looks.edge_soft(colors.card), height=1).grid(row=index * 2 - 3, column=0, columnspan=3,
                                                                         sticky="ew", pady=(px(5), px(5)))
        row = tk.Frame(sheet, bg=colors.card)
        row.grid(row=index * 2 - 2, column=0, columnspan=3, sticky="ew")
        row.columnconfigure(1, weight=1)
        if card.icon and (art := build_icon(row, card.icon, px(26))):
            picture = tk.Label(row, bg=colors.field, image=art, bd=0, padx=px(1), pady=px(1))
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(8)))
        label(row, card.base, color=rarity_color(card.rarity), points=9, bold=True).grid(row=0, column=1, sticky="ew")
        label(row, "Online" if online else "Offline", color=colors.muted, points=8).grid(row=1, column=1,
                                                                                         sticky="ew")
        price = label(row, str(amount), bold=True)
        if unit := build_icon(row, market_unit_art("Exalted Orb"), px(18)):
            price.configure(image=unit, compound="right", padx=px(4))
            price.image = unit
        else:
            price.configure(text=f"{amount} {text('Erhabene', 'Exalted')}")
        price.grid(row=0, column=2, rowspan=2, sticky="e")
    return example
