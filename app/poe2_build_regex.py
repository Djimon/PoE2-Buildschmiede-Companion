"""Search text for the in-game stash and vendor search, made from a build's planned item for one slot.

Uses the native port of the Buildschmiede search generator (poe2_regex), so the result matches what the website's
tool would produce for the same item class and modifiers. The game accepts at most 250 characters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import re

from poe2_regex import CATALOG, LIMIT, fresh, query_length, search_query

ROUND_FROM = 10          # rolls of 10 and more become multiples of ten, so near-equal items match too
_SKIP = {"ItemLevel", "Quality", "Normal", "Magic", "Rare"}
_NUMBER = re.compile(r"\(?[+-]?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\)?")


@dataclass
class SlotRegex:
    query: str = ""
    item_class: str = ""
    mods: list = field(default_factory=list)        # modifier texts in the search, e.g. "+# to maximum Life"
    dropped: list = field(default_factory=list)     # modifier texts left out to stay within 250 characters
    without_minimum: bool = False                   # minimum values removed to stay within 250 characters
    reason: str = ""                                # why there is no search text


def _norm(text):
    return re.sub(r"\s+", " ", _NUMBER.sub("#", str(text).lower())).replace("+#", "#").strip()


def _classes(mod):
    value = mod.get("classes")
    if isinstance(value, str):      # some catalogue rows store the list as its Python text
        value = re.findall(r"'([^']+)'", value)
    return set(value or ())


@lru_cache(maxsize=1)
def _vendor_mods():
    """Modifier text -> catalogue row. The general row ("#% increased Movement Speed") wins over the catalogue's
    fixed-value rows ("35% increased Movement Speed") that share its text."""
    rows = {}
    for mod in CATALOG["Vendor"]["mods"]:
        if mod["id"] in _SKIP:
            continue
        key = _norm(mod["en"])
        if key not in rows or ("#" in mod["en"] and "#" not in rows[key]["en"]):
            rows[key] = mod
    return rows


def unique_regex(gear, client="en"):
    """A unique is found by its name, in the game client's language."""
    from poe2_game_build import _item_names
    name = str(gear.get("unique") or "")
    row = _item_names().get(name) or {}
    shown = (row.get("de") if client == "de" else row.get("name")) or name
    from poe2_regex import escape
    return f'"{escape(shown.lower())}"'


def item_class(gear):
    """The vendor search's item class for a planned item (from its base type)."""
    from poe2_crafting_item import catalogues
    base = str(gear.get("base") or gear.get("sourceName") or "")
    profile = (catalogues()[1]["bases"].get(base) or [""])[0]
    classes = CATALOG["Vendor"]["classes"]
    return max((key for key in classes if profile == key or profile.startswith(key + "_")), key=len, default="")


def _rules(gear, cls):
    lines = [line.strip() for line in str(gear.get("sourceText") or "").splitlines()[1:] if line.strip()]
    rules, seen = [], set()
    for line in lines:
        mod = _vendor_mods().get(_norm(line))
        if mod is None or mod["en"] in seen or (_classes(mod) and cls not in _classes(mod)):
            continue
        seen.add(mod["en"])
        numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", line)]
        value = int(numbers[0]) if numbers else 0
        minimum = value // 10 * 10 if value >= ROUND_FROM else value
        rules.append({"key": mod["en"], "use": "want", "min": minimum if mod.get("enMinimum") else 0})
    return rules


def slot_regex(gear, client="en", limit=LIMIT):
    """Items of the slot's class with at least one of the planned modifiers, within the game's limit."""
    if not isinstance(gear, dict):
        return SlotRegex(reason="Kein geplantes Item.")
    if gear.get("unique"):
        return SlotRegex(query=unique_regex(gear, client), mods=[str(gear["unique"])])
    cls = item_class(gear)
    if not cls:
        return SlotRegex(reason="Für diesen Slot gibt es keine Händler-Suche (z. B. Fläschchen und Charms).")
    rules = _rules(gear, cls)
    if not rules:
        return SlotRegex(item_class=cls, reason="Das geplante Item nennt keine suchbaren Modifikatoren.")
    profile = fresh("Vendor")
    profile.update(types=[cls], mode="any")
    result = SlotRegex(item_class=cls)

    def query(chosen):
        profile["rules"] = chosen
        return search_query(profile, client)

    text = query(rules)
    if query_length(text) > limit and any(rule["min"] for rule in rules):
        rules = [{**rule, "min": 0} for rule in rules]
        result.without_minimum = True
        text = query(rules)
    while query_length(text) > limit and len(rules) > 1:
        result.dropped.insert(0, rules.pop()["key"])
        text = query(rules)
    if query_length(text) > limit:
        return SlotRegex(item_class=cls, reason=f"Selbst ein Modifikator passt nicht in {limit} Zeichen.")
    result.query, result.mods = text, [rule["key"] for rule in rules]
    return result
