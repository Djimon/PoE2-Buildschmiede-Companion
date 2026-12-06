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


# -- the campaign's permanent rewards: found and missing -------------------------------------------------------------

_WEAPON_SET = re.compile(r"\+(\d+) Weapon Set Passive Skill Points?", re.I)


@lru_cache(maxsize=1)
def rewards():
    """The campaign's permanent rewards (wiki: List of quest rewards): act, area, objective, reward, kind
    ("weapon_set": +2 Weapon Set Passive Skill Points, "bonus": every other permanent bonus), items, count."""
    try:
        return json.loads(DATA.read_text(encoding="utf-8")).get("rewards", [])
    except (OSError, ValueError):
        return []


def campaign_bonuses(char):
    """What the character found of the campaign's permanent rewards and what is missing.

    Weapon set points: the sum of the "+N Weapon Set Passive Skill Points" the log shows in the campaign (not in the
    endgame), out of 24. Each one is put to the source whose area the character entered last before it; sources left
    over are the missing ones, so the sum and the list always agree. Other bonuses: by their item or place
    (item_for). Missing rewards in areas never entered are "unknown" (the log may be from another device)."""
    stays = sorted((stay[0], stay[1], segment) for segment, stats in char.segments.items() for stay in stats.stays)
    entered = {name for _, name, _ in stays}

    def segment_at(ts):
        before = [segment for when, _, segment in stays if when <= ts]
        return before[-1] if before else None

    def last_visit(area, ts):
        return max((when for when, name, _ in stays if name == area and when <= ts), default=None)

    events = [(ts, text) for ts, kind, text in sorted(char.milestones)
              if kind == "bonus" and segment_at(ts) != "endgame"]
    sources = [entry for entry in rewards() if entry["kind"] == "weapon_set"]
    open_sources = list(sources)
    points = 0
    for ts, text in events:
        found = _WEAPON_SET.search(text)
        if not found:
            continue
        points += int(found[1])
        if not open_sources:
            continue
        best = max(open_sources, key=lambda entry: (last_visit(entry["area"], ts) is not None,
                                                    last_visit(entry["area"], ts) or 0))
        open_sources.remove(best)
    visited = [(when, name) for when, name, _ in stays]
    bonuses = [entry for entry in rewards() if entry["kind"] == "bonus"]
    credited = {id(entry): 0 for entry in bonuses}
    for ts, text in events:
        if skill_points(text):
            continue
        item = item_for(text, ts, visited)
        for entry in bonuses:
            if item and item in entry.get("items", ()):
                credited[id(entry)] = min(entry.get("count", 1), credited[id(entry)] + 1)
                break
    missing = []
    for entry in rewards():
        if entry["kind"] == "weapon_set":
            if entry in open_sources:
                missing.append({**entry, "remaining": 1, "reached": entry["area"] in entered})
        else:
            remaining = entry.get("count", 1) - credited[id(entry)]
            if remaining > 0:
                missing.append({**entry, "remaining": remaining, "reached": entry["area"] in entered})
    return {"points": points, "points_total": 2 * len(sources),
            "bonuses": sum(credited.values()), "bonuses_total": sum(entry.get("count", 1) for entry in bonuses),
            "missing": missing}
