"""What the Well of Souls can offer for an item whose desecrated modifier is still hidden.

The game copies such an item with a placeholder line ("Desecrated Suffix") and shows the three offers only in
its own window, so they cannot be copied one by one. This module lists the whole pool the offers come from:
the crafting simulator's reveal rules (`_reveal_pool`), minus the modifier groups the item already carries.
"""

from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
import re

import poe2_crafting_engine as engine
from poe2_build_items import _display_line
from poe2_item_actions import _affix_template, _market_modifier, _stat_template, market_affix_side
from poe2_lexicon import catalogue
from poe2_trade_interest import desirable


VEILED = {"desecrated prefix": "prefix", "desecrated suffix": "suffix",
          "entweihtes präfix": "prefix", "entweihtes suffix": "suffix"}
SHOWN = 3
# A roll range in either language, "(6-6.9)" or "(6—6,9)".
RANGE = re.compile(r"\(([+-]?\d+(?:[.,]\d+)?)\s*[-–—]\s*([+-]?\d+(?:[.,]\d+)?)\)")
# The data has no real spawn weight for the lich-bound desecrated rows, only a placeholder of 1.
UNKNOWN_WEIGHT = 1


VALUE = re.compile(RANGE.pattern + r"|[+-]?\d+(?:[.,]\d+)?")


def tier_values(lines):
    """The roll values of a tier in short: "16–20", "5–6 / 9–11" or a fixed "3"."""
    values = [f"{match[1]}–{match[2]}" if match[1] else match[0].lstrip("+")
              for line in lines for match in VALUE.finditer(line)]
    return " / ".join(values)


def veiled_side(line):
    """"prefix" or "suffix" for the game's placeholder of a hidden desecrated modifier, else ""."""
    return VEILED.get(" ".join(line.casefold().split()), "")


def veiled_sides(item):
    """Sides of the hidden desecrated modifiers of a parsed item, in item order."""
    return tuple(side for _, line in item.market_modifiers or () if (side := veiled_side(line)))


@lru_cache(maxsize=32)
def _line_groups(profile):
    """{stat template: modifier groups} for the base, from the game's English and German tier texts."""
    db = engine.bench()
    by_tier = {}
    index = defaultdict(set)
    for ident in db.profiles.get(profile, ()):
        family = db.family(ident)
        for tier in family["tiers"]:
            by_tier[str(tier["id"])] = family["group"]
            for line in tier["lines"]:
                index[_stat_template(line)].add(family["group"])
    record = catalogue().get("profiles", {}).get(profile)
    for _, _, families in record[4] if record else ():
        for _, variants in families:
            for variant in variants:
                if group := by_tier.get(str(variant[8])):
                    for line in (*variant[4], *variant[5]):
                        index[_stat_template(line)].add(group)
    return index


@lru_cache(maxsize=32)
def _german_lines(profile):
    """{tier id: German tier lines} from the affix database, for the tiers it lists."""
    record = catalogue().get("profiles", {}).get(profile)
    return {str(variant[8]): tuple(variant[5]) for _, _, families in (record[4] if record else ())
            for _, variants in families for variant in variants if variant[5]}


def _occupied(item, profile):
    """(side, group) for each other explicit modifier whose text names exactly one group of the base."""
    groups = _line_groups(profile)
    sides = {(side.casefold(), line) for _, side, _, _, line in item.headers if side}
    rows = {}
    for kind, line in item.market_modifiers or ():
        if kind not in ("explicit", "desecrated", "crafted", "fractured") or veiled_side(line):
            continue
        found = groups.get(_affix_template(line), set())
        if len(found) != 1:
            continue
        side = next((side for side, text in sides if text == line), "") or market_affix_side(item, line).casefold()
        rows.setdefault(next(iter(found)), side)
    return rows


def shown_chances(weights):
    """Chance that each group is among the offers: three weighted draws without putting a group back."""
    total = sum(weights)
    chances = [0.0] * len(weights)

    def draw(chance, rest, taken, left):
        for index, weight in enumerate(weights):
            if index in taken or not weight:
                continue
            share = chance * weight / rest
            chances[index] += share
            if left > 1 and rest - weight > 0:
                draw(share, rest - weight, taken | {index}, left - 1)

    if total > 0:
        draw(1.0, total, frozenset(), min(SHOWN, sum(1 for weight in weights if weight)))
    return chances


def reveal_outlook(item, side, language="en", floor=0):
    """The groups the Well of Souls can offer for one hidden side, most likely first.

    Each entry carries the group's tiers for the item level (best first), its chance to be among the three
    offers and a trade filter where the market knows the stat. `floor` is the minimum tier level of an
    Ancient bone (40); the ordinary bones use 0.
    """
    db = engine.bench()
    base = db.bases.get(item.base)
    if not base or not item.item_level or side not in engine.SIDES:
        return ()
    profile = base.get("profile")
    members = defaultdict(list)
    for ident in db.profiles.get(profile, ()):
        members[db.family(ident)["group"]].append(ident)
    mods = [{"group": members[group][0], "tier": "", "t": None, "side": row_side, "kind": "explicit", "rolls": []}
            for group, row_side in _occupied(item, profile).items() if row_side in engine.SIDES and members[group]]
    draft = {"base": item.base, "level": item.item_level, "rarity": "rare", "mods": mods, "omens": [],
             "pending": None, "quality": 0}
    groups = defaultdict(list)
    for row in engine._reveal_pool(draft, db, side, floor, False):
        groups[db.family(row["group"])["group"]].append(row)
    if not groups:
        return ()
    keys = tuple(groups)
    weights = [sum(row["tier"].get("weight") or 0 for row in groups[key]) for key in keys]
    chances = shown_chances(weights)
    german = _german_lines(profile) if language == "de" else {}
    outlook = []
    for key, weight, chance in zip(keys, weights, chances):
        rows = sorted(groups[key], key=lambda row: (row["tier"]["t"], -row["tier"]["ilvl"]))
        tiers = []
        for row in rows:
            tier = row["tier"]
            lines = german.get(str(tier["id"])) or tuple(_display_line(line, language) for line in tier["lines"])
            tiers.append({"t": tier["t"], "ilvl": tier["ilvl"], "weight": tier.get("weight") or 0,
                          "lines": tuple(" ".join(line.split()) for line in lines)})
        english = rows[0]["tier"]["lines"]
        trade = _market_modifier("explicit", english[0], item.category) if len(english) == 1 else None
        if trade is not None and ("|" in trade.id or trade.alternatives):
            trade = None
        label = " / ".join(" ".join(RANGE.sub("#", line).split()) for line in tiers[0]["lines"])
        unknown = all(row["tier"].get("weight") == UNKNOWN_WEIGHT for row in rows)
        name = db.family(rows[0]["group"])["name"]
        words = " ".join((name, label, *english, *(line for tier in tiers for line in tier["lines"])))
        outlook.append({"group": key, "name": name, "label": label, "search": " ".join(words.casefold().split()),
                        "desecrated": all(row["source"] == "Desecrated Modifiers" for row in rows),
                        # Buyers of this item class look for it first (the item check's interest matrix).
                        "desirable": desirable(item.category, " ".join(english)),
                        "weight": weight, "chance": None if unknown else chance, "tiers": tuple(tiers),
                        "trade": replace(trade, text=label) if trade else None})
    outlook.sort(key=lambda entry: (entry["chance"] is None, -(entry["chance"] or 0), entry["label"].casefold()))
    return tuple(outlook)
