"""Which item a permanent bonus of the game log came from (poe2_bonus_items.json, from the Path of Exile 2 wiki and
PoE2DB; game version 1.0).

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
def _all_rewards():
    try:
        return json.loads(DATA.read_text(encoding="utf-8")).get("rewards", [])
    except (OSError, ValueError):
        return []


def rewards():
    """The campaign's permanent rewards of the current game version: act, area, objective, reward, kind
    ("weapon_set": +2 Weapon Set Passive Skill Points, "bonus": every other permanent bonus), items, count;
    "unsure": the reward exists, but where it is handed over is not confirmed."""
    return [entry for entry in _all_rewards() if "removed" not in entry]


def area_hint(area, english=False):
    """What to do in an area for its permanent bonus, where the route data of the original does not say it."""
    hint = next((entry["hint"] for entry in rewards() if entry["area"] == area and "hint" in entry), None)
    return hint["en" if english else "de"] if hint else ""


def campaign_bonuses(char):
    """What the character found of the campaign's permanent rewards and what is missing.

    Weapon set points: the sum of the "+2 Weapon Set Passive Skill Points" the log shows, out of 24. The campaign's
    sources always give two; a single point is an endgame boon and does not count. Books may be used later, so two
    points in the endgame count as long as a source is open. Each one is put to the source whose area the character
    entered last before it; sources left over are the missing ones, so the sum and the list always agree. Other
    bonuses: by their item or place (item_for). Missing rewards in areas never entered are "unknown" (the log may be
    from another device).

    Before game version 1.0 the interludes gave four of the twelve weapon set rewards; acts 5 and 6 give them now.
    Points found in an interlude take one of those four off the list. Which one is not known: the rest of the four
    are then "unsure" and never shown as a real gap.

    Since version 1.0 the game logs no permanent bonuses (only skill points, and the Spirit skulls through Steam
    achievements): a bonus of an area entered on 1.0 that the log does not show is "unlogged", never a real gap."""
    stays = sorted((stay[0], stay[1], segment) for segment, stats in char.segments.items() for stay in stats.stays)
    entered = {name for _, name, _ in stays}

    def segment_at(ts):
        before = [segment for when, _, segment in stays if when <= ts]
        return before[-1] if before else None

    def last_visit(area, ts):
        return max((when for when, name, _ in stays if name == area and when <= ts), default=None)

    events = [(ts, text) for ts, kind, text in sorted(char.milestones) if kind == "bonus"]
    sources = [entry for entry in rewards() if entry["kind"] == "weapon_set"]
    retired = [entry for entry in _all_rewards() if entry["kind"] == "weapon_set" and "removed" in entry]
    open_sources = list(sources) + retired
    interludes_from = min((when for when, _, segment in stays if segment == "interlude"), default=None)
    points = from_interludes = 0
    for ts, text in events:
        found = _WEAPON_SET.search(text)
        if not found or int(found[1]) != 2:
            continue
        if segment_at(ts) == "endgame" and points >= 2 * len(sources):
            continue
        points += 2
        choice = [entry for entry in open_sources
                  if "removed" not in entry or interludes_from is not None and interludes_from <= ts]
        if not choice:
            continue
        best = max(choice, key=lambda entry: (last_visit(entry["area"], ts) is not None,
                                                    last_visit(entry["area"], ts) or 0))
        open_sources.remove(best)
        from_interludes += "removed" in best
    open_sources = [entry for entry in open_sources if "removed" not in entry]
    successors = [entry for entry in open_sources if entry["act"] in ("Akt 5", "Akt 6")]
    for entry in successors[max(0, len(successors) - from_interludes):]:
        open_sources.remove(entry)
    visited = [(when, name) for when, name, _ in stays]
    unlogged = getattr(char, "unlogged", set())
    bonuses = [entry for entry in rewards() if entry["kind"] == "bonus"]
    credited = {id(entry): 0 for entry in bonuses}
    for ts, text in events:
        if skill_points(text):
            continue
        item = item_for(text, ts, visited)
        # Items with the same bonus for the same reward (Molten One's Gift until 0.5, Mysterious Vial since 1.0):
        # no need to know which one it was.
        items = {item} if item else {entry["item"] for entry in _items() if _key(entry["grants"]) == _key(text)}
        for entry in bonuses:
            if items and items <= set(entry.get("items", ())):
                credited[id(entry)] = min(entry.get("count", 1), credited[id(entry)] + 1)
                break
    missing = []
    for entry in rewards():
        if entry["kind"] == "weapon_set":
            if entry in open_sources:
                unsure = entry.get("unsure", False) or bool(from_interludes and entry in successors)
                missing.append({**entry, "remaining": 1, "reached": entry["area"] in entered and not unsure,
                                "unsure": unsure})
        else:
            remaining = entry.get("count", 1) - credited[id(entry)]
            if remaining > 0:
                quiet = entry["area"] in unlogged
                missing.append({**entry, "remaining": remaining, "reached": entry["area"] in entered and not quiet,
                                "unlogged": quiet})
    return {"points": points, "points_total": 2 * len(sources),
            "bonuses": sum(credited.values()), "bonuses_total": sum(entry.get("count", 1) for entry in bonuses),
            "missing": missing}
