"""What the crafting check window shows, without Tkinter: currency stages, icons, build targets, list rows.

Kept apart from the window so it can be tested and so the window only draws.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from poe2_craftcheck_engine import check, omen_options, rules
from poe2_crafting_item import CraftItem, catalogues, profile_tiers

STAGE_PREFIXES = ("greater_", "perfect_")
ROMAN = ("I", "II", "III")
CURRENCY_IDS = {"transmute": "orb-of-transmutation", "augment": "orb-of-augmentation", "regal": "regal-orb",
                "exalted": "exalted-orb", "chaos": "chaos-orb", "annulment": "orb-of-annulment",
                "alchemy": "orb-of-alchemy", "fracturing": "fracturing-orb", "vaal": "vaal-orb", "divine": "divine-orb"}
# Item class from the item text -> build loadout slots that hold such an item.
WEAPON_CLASSES = {"Bows", "Crossbows", "Wands", "Staves", "Quarterstaves", "Sceptres", "Spears", "Claws", "Daggers",
                  "Flails", "Talismans", "One Hand Maces", "Two Hand Maces", "One Hand Swords", "Two Hand Swords",
                  "One Hand Axes", "Two Hand Axes", "Traps"}
OFFHAND_CLASSES = {"Shields", "Bucklers", "Foci", "Quivers"}
SLOTS_BY_CLASS = {"Boots": ("boots",), "Gloves": ("gloves",), "Helmets": ("helm",), "Body Armours": ("body",),
                  "Amulets": ("amulet",), "Rings": ("ring1", "ring2"), "Belts": ("belt",)}


def slots_for(item_class):
    if item_class in SLOTS_BY_CLASS:
        return SLOTS_BY_CLASS[item_class]
    if item_class in WEAPON_CLASSES:
        return ("main1", "main2")
    if item_class in OFFHAND_CLASSES:
        return ("off1", "off2")
    return ()


def stage_families():
    """[(family key, [currency keys by stage])] in rule-table order, e.g. ("chaos", [chaos, greater_chaos, ...])."""
    families = {}
    for key in rules()["currencies"]:
        base = next((key[len(prefix):] for prefix in STAGE_PREFIXES if key.startswith(prefix)), key)
        families.setdefault(base, []).append(key)
    return list(families.items())


def stage_label(key, stage):
    return ROMAN[stage] if stage < len(ROMAN) else str(stage + 1)


@lru_cache(maxsize=1)
def _currency_rows():
    try:
        from poe2_shared_content import bundled
        return {row["currencyId"]: row for row in bundled("currency.v1.json")["items"]}
    except Exception:  # icons are optional decoration
        return {}


def icon_ref(currency_id):
    """Art reference for poe2_build_art.build_icon, or "" if unknown."""
    row = _currency_rows().get(currency_id)
    if not row:
        return ""
    try:
        from poe2_shared_game_data import native_ref
        return native_ref(row) or ""
    except Exception:
        return row.get("imageLocal", "")


def currency_description(key):
    """What a currency does, in the game's own words (German), plus its minimum modifier level."""
    rule = rules()["currencies"][key]
    family = next((key[len(prefix):] for prefix in STAGE_PREFIXES if key.startswith(prefix)), key)
    stage = next((prefix.rstrip("_") + "-" for prefix in STAGE_PREFIXES if key.startswith(prefix)), "")
    row = _currency_rows().get("currency." + stage + CURRENCY_IDS.get(family, family)) or {}
    description = row.get("description") or {}
    text = (description.get("de") or description.get("en") or "").replace("\n", " ").strip()
    if rule.get("minModLevel"):
        text += f" Neue Mods haben mindestens Modlevel {rule['minModLevel']}."
    return text.strip()


def currency_icon(family):
    return icon_ref("currency." + CURRENCY_IDS.get(family, family))


def omen_icon(omen_key):
    name = rules()["omens"][omen_key]["name"]
    return icon_ref("currency." + name.lower().replace(" ", "-"))


@dataclass
class BuildGoal:
    """Build targets for the hovered item's slot, or why there are none."""
    targets: list[str] = field(default_factory=list)   # "Group" or "Group:best rank"
    source: str = ""                                    # e.g. "Deadeye · Stiefel"
    reason: str = ""                                    # set when there are no targets
    base: str = ""                                      # base of the planned item, e.g. "Sekhema Sandals"

    def best(self, group):
        for target in self.targets:
            name, _, rank = target.partition(":")
            if name == group:
                return int(rank) if rank else None
        return None

    def wants(self, group):
        return any(target.partition(":")[0] == group for target in self.targets)

    def wanted_mod(self, mod):
        """A modifier on the item counts as wanted only from the build's minimum tier on (T1 is best)."""
        if not self.wants(mod.group):
            return False
        best = self.best(mod.group)
        return best is None or (mod.tier_rank is not None and mod.tier_rank <= best)


def goal_from_gear(item: CraftItem, gear_by_slot: dict, build_name="", language="de") -> BuildGoal:
    """Targets from the build's planned gear: its mods name catalogue families and tiers."""
    slots = slots_for(item.item_class)
    if not build_name:
        return BuildGoal(reason="Kein Build geladen.")
    if not slots:
        return BuildGoal(reason=f"Der Build kennt keinen Slot für {item.item_class}.")
    if not item.profile:
        return BuildGoal(reason="Basis unbekannt.")
    craft = catalogues()[1]
    tiers = profile_tiers(item.profile)
    gears = [gear_by_slot[slot] for slot in slots if gear_by_slot.get(slot)]
    if not gears:
        return BuildGoal(reason="Der Build hat für diesen Slot keine Ausrüstung hinterlegt.")
    # Prefer the planned item with the same base, then any with structured modifiers.
    gears.sort(key=lambda gear: (str(gear.get("base", "")) != item.base, not gear.get("mods")))
    gear = gears[0]
    targets = []
    for group, rank in _text_targets(gear, item.profile):
        if group not in [t.partition(":")[0] for t in targets]:
            targets.append(group + (f":{rank}" if rank else ""))
    for mod in gear.get("mods") or ():
        if not isinstance(mod, dict):
            continue
        family = craft["families"].get(str(mod.get("group", "")))
        if not family:
            continue
        tier_id = str(mod.get("tier", ""))
        rank = tiers[tier_id][2] if tier_id in tiers else (family["tiers"].get(tier_id) or [None])[0]
        target = family["group"] + (f":{rank}" if rank else "")
        if family["group"] not in [t.partition(":")[0] for t in targets]:
            targets.append(target)
    from poe2_build_loadout import slot_label
    source = f"{build_name} · {slot_label(slots[0], language)}"
    if not targets:
        hint = str(gear.get("goal") or gear.get("mod") or "").strip()
        return BuildGoal(source=source, reason="Der Build nennt für diesen Slot nur einen Text-Hinweis"
                                               + (f": {hint}" if hint else "") + ".")
    return BuildGoal(targets, source, base=str(gear.get("base") or ""))


@dataclass
class BuildFit:
    """Is the hovered item worth it for the build? The verdict view's content."""
    verdict: str                                           # "great", "usable", "weak", "no", "base", "unknown"
    headline: str
    hits: list = field(default_factory=list)               # ItemMod the build wants, at its tier or better
    low: list = field(default_factory=list)                # (ItemMod, best rank): right group, tier too low
    missing: list = field(default_factory=list)            # (group name, side or "") the item lacks
    free: dict = field(default_factory=dict)               # side -> open affix slots
    notes: list = field(default_factory=list)
    later_mods: list = field(default_factory=list)         # (ItemMod, LaterGoal): not wanted now, wanted later
    later: tuple | None = None                             # (LaterGoal, BuildFit) of a later phase that fits better


@dataclass
class LaterGoal:
    """The build's targets for the same slot in a later phase (cheap items early, the real goal later)."""
    label: str
    min_level: int
    goal: BuildGoal

    @property
    def caption(self):
        level = f"Level {self.min_level}" if self.min_level <= 100 else "Endgame"
        return f"ab {level} · {self.label}" if self.label else f"ab {level}"


VERDICT_RANK = {"unknown": 0, "no": 0, "weak": 1, "base": 1, "usable": 2, "great": 3}


def later_want(mod, later):
    """The first later phase that wants this modifier at its tier, if any."""
    return next((phase for phase in later if phase.goal.wanted_mod(mod)), None)


def build_fit(item: CraftItem, goal: BuildGoal, later=()) -> BuildFit:
    """Compare the item with the build's planned item for the same slot, and with the later phases' items."""
    fit = _fit_now(item, goal)
    hits = {id(mod) for mod in fit.hits}
    for mod in item.explicit_mods():
        if id(mod) not in hits and (phase := later_want(mod, later)):
            fit.later_mods.append((mod, phase))
    best = None
    for phase in later:
        candidate = _fit_now(item, phase.goal)
        if VERDICT_RANK[candidate.verdict] > VERDICT_RANK[(best[1] if best else fit).verdict]:
            best = (phase, candidate)
    fit.later = best
    return fit


def _fit_now(item: CraftItem, goal: BuildGoal) -> BuildFit:
    if not goal.targets:
        return BuildFit("unknown", goal.reason or "Keine Build-Ziele für dieses Item.")
    mods = item.explicit_mods()
    hits = [mod for mod in mods if goal.wanted_mod(mod)]
    low = [(mod, goal.best(mod.group)) for mod in mods if goal.wants(mod.group) and not goal.wanted_mod(mod)]
    present = {mod.group for mod in mods}
    families = {}   # group -> (readable name, side) on this base
    if item.profile:
        for _, family, _, _ in profile_tiers(item.profile).values():
            families.setdefault(family["group"], (family.get("name") or family["group"], family.get("side", "")))
    groups = [target.partition(":")[0] for target in goal.targets]
    missing = [families.get(group, (group, "")) for group in groups if group not in present]
    free = {side: max(0, item.limit(side) - item.count(side)) for side in ("prefix", "suffix")}
    notes = []
    if goal.base and item.base and goal.base != item.base:
        notes.append(f"Andere Basis als im Build geplant ({goal.base}).")
    if item.corrupted:
        notes.append("Verderbt: Das Item lässt sich nicht mehr craften.")
    elif missing and item.rarity in ("magic", "rare") and any(side and free.get(side) for _, side in missing):
        notes.append(f"Platz für fehlende Build-Mods: {free['prefix']} Präfix, {free['suffix']} Suffix frei.")
    total = len(goal.targets)
    if not mods:
        if item.corrupted:
            return BuildFit("no", "Weiße, verderbte Basis: Hier ist nichts mehr zu holen.", missing=missing, notes=notes)
        same = not goal.base or goal.base == item.base
        headline = "Passende Basis zum Craften." if same else "Basis zum Craften, aber nicht die geplante."
        return BuildFit("base" if same else "weak", headline, missing=missing, free=free, notes=notes)
    if len(hits) == total:
        verdict, headline = "great", f"Passt sehr gut: alle {total} Build-Mods drauf."
    elif len(hits) * 2 >= total:
        verdict, headline = "usable", f"Brauchbar: {len(hits)} von {total} Build-Mods."
    elif hits or low:
        verdict, headline = "weak", f"Eher schwach: {len(hits)} von {total} Build-Mods" + (
            f", {len(low)} weitere mit zu niedrigem Tier." if low else ".")
    else:
        verdict, headline = "no", f"Passt nicht: keiner der {total} Build-Mods."
    return BuildFit(verdict, headline, hits, low, missing, free, notes)


def _text_targets(gear, profile):
    """(group, rank) for each stat line of a planned item's text (PoB, Mobalytics, .build, a guide's item).

    The line's value picks the tier: the build's roll becomes the minimum tier. A line that fits a
    modifier's wording but none of its ranges still names the group, without a minimum.
    """
    from poe2_crafting_item import _plain, _stat_rule
    from poe2_build_regex import planned_lines
    lines = [line.strip() for line in planned_lines(gear, structured=False) if line.strip()]
    if not lines:
        return []
    mods = catalogues()[0]
    tiers = profile_tiers(profile)
    found = []
    for line in lines:
        plain = _plain(line)
        exact, loose = [], []
        for tier_id, (_, family, rank, _) in tiers.items():
            stats = mods.get(tier_id, {}).get("stats", ())
            if len(stats) != 1:
                continue  # hybrid modifiers need both lines; a single line cannot name them
            pattern, bounds = _stat_rule(stats[0])
            matched = pattern.fullmatch(plain)
            if not matched:
                continue
            values = [float(value) for value in matched.groups()]
            inside = all(low <= value <= high for value, (low, high) in zip(values, bounds))
            (exact if inside else loose).append((family["group"], rank))
        groups = {group for group, _ in exact} or {group for group, _ in loose}
        if len(groups) != 1:
            continue  # unknown or ambiguous wording (e.g. local and global variants)
        group = groups.pop()
        ranks = [rank for g, rank in exact if g == group]
        found.append((group, min(ranks) if ranks else None))
    return found


@dataclass
class Overview:
    """Everything one render needs."""
    result: object
    unwanted: float | None = None      # chance of an unwanted outcome (one add: exact; several: at least one)
    multi: bool = False
    loss_risk: float = 0.0             # chance to lose a modifier the build wants
    group_target: float | None = None  # chance for the clicked target in "all" mode


def overview(item, currency, omens, goal: BuildGoal, target_group=None, weights="auto") -> Overview:
    targets = goal.targets if goal.targets else []
    result = check(item, currency, omens, targets, weights=weights)
    data = Overview(result)
    if not result.applicable:
        return data
    explicit = item.explicit_mods()
    candidates = [row for row in result.removals if row.chance]
    wanted = [row for row in candidates if row.index < len(explicit) and goal.wanted_mod(explicit[row.index])]
    if wanted:
        # k of n removable modifiers go; chance that at least one of the w wanted ones is among them.
        from math import comb
        n, w = len(candidates), len(wanted)
        k = min(n, round(candidates[0].chance * n))
        data.loss_risk = 1.0 - comb(n - w, k) / comb(n, k)
    total = sum(row.chance or 0.0 for row in result.outcomes)
    data.multi = total > 1.001
    if result.weights_status != "missing" and total:
        if data.multi:
            others = [row.group for row in result.outcomes if row.chance and not goal.wants(row.group)]
            data.unwanted = check(item, currency, omens, others, weights=weights).target_chance if others else 0.0
        else:
            wanted = 0.0
            for row in result.outcomes:
                if goal.wants(row.group):
                    best = goal.best(row.group)
                    wanted += sum(t.chance or 0.0 for t in row.tiers if best is None or t.rank <= best)
            # A wanted modifier without a known weight makes "anything else" unknown as well.
            if not any(row.chance is None and goal.wants(row.group) for row in result.outcomes):
                data.unwanted = max(0.0, total - wanted)
    if target_group:
        data.group_target = check(item, currency, omens, [target_group], weights=weights).target_chance
    return data


def applicable_omens(item, currency):
    """[(omen key, name, usable, reason)] for the omen row."""
    rows = []
    for key, name, _ in omen_options(currency):
        result = check(item, currency, [key], weights=None)
        rows.append((key, name, result.applicable, result.reason))
    return rows


def percent(value):
    if value is None:
        return "–"
    if value <= 0:
        return "0 %"
    if value < .001:
        return "<0,1 %"
    return f"{value * 100:.{1 if value < .1 else 0}f} %".replace(".", ",")


def tier_values(stats):
    """'+(120-149) to maximum Life' -> '+(120-149)'; the modifier name is shown in the row above."""
    import re
    values = [(re.match(r"^[^A-Za-z]*", line)[0] or "").strip() for line in stats]
    return " / ".join(values) if all(values) else " / ".join(stats)
