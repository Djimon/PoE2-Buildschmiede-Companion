"""Which item a permanent bonus of the game log came from (poe2_bonus_items.json, from the Path of Exile 2 wiki).

The log only says "X has received +10% to Cold Resistance", where the item was used (often a town). The item is
found by its bonus text; where two items give the same bonus (+30 Spirit: Gembloom Skull in Freythorn, Gemrot Skull
in The Azak Bog), the one whose area the character entered last before the bonus counts. Skill points come from
quests, not items: they get no item.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

DATA = Path(__file__).with_name("poe2_bonus_items.json")


def _key(text):
    """"+30 to Maximum Spirit" and "+30 to Spirit" alike: lower case, without to/maximum/global/grants."""
    text = re.sub(r"\b(grants|to|maximum|global)\b", " ", str(text).casefold())
    return " ".join(text.replace(".", " ").split())


@lru_cache(maxsize=1)
def _items():
    try:
        return json.loads(DATA.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        return []


def skill_points(text):
    return "skill point" in str(text).casefold()


def item_for(text, ts=None, visited=()):
    """The item behind a bonus text, or "" if none is known. visited: (time, area name) of the character's stays,
    to tell items with the same bonus apart."""
    if skill_points(text):
        return ""
    key = _key(text)
    matches = [entry for entry in _items() if _key(entry["grants"]) == key]
    if len(matches) == 1:
        return matches[0]["item"]
    if not matches:
        return ""
    last = {}
    for when, area in visited:
        if ts is None or when <= ts:
            for entry in matches:
                if area in entry["areas"]:
                    last[entry["item"]] = max(last.get(entry["item"], 0), when)
    return max(last, key=last.get) if last else ""
