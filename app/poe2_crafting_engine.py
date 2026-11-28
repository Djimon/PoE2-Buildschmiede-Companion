"""Crafting odds for one item and one currency, with omens, targets and a reason for every 0 %.

Inputs: a ``CraftItem`` from ``poe2_crafting_item``, the rule table ``poe2_crafting_rules.json`` and the
optional weight table ``poe2_affix_weights.json(.gz)`` (format ``poe2.affix-weights.v1``, see
``tools/import_poe2db_weights.py``). Without weights every result still says which modifiers and tiers
are possible and why the others are not; only the percentages stay empty.

Model, as far as the rules are known (each rule carries its status in the result):
- An added modifier is drawn from the regular pool of the base: its side needs a free slot, its group
  must not be on the item yet, its modifier level must not exceed the item level (and must reach a
  currency's minimum modifier level). Chance = tier weight / sum of all possible tier weights.
- A removal picks uniformly among the removable explicit modifiers (community model, not confirmed).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
import gzip
import json
from pathlib import Path

from poe2_crafting_item import CraftItem, catalogues

DATA_DIR = Path(__file__).parent
RULES_FILE = DATA_DIR / "poe2_crafting_rules.json"
WEIGHT_FILES = ("poe2_affix_weights.json.gz", "poe2_affix_weights.json")
RARITY_WORDS = {"normal": "normalen", "magic": "magischen", "rare": "seltenen", "unique": "einzigartigen"}
SIDE_WORDS = {"prefix": "Präfix", "suffix": "Suffix"}
UNIFORM_REMOVAL = "Annahme: Jeder entfernbare Mod wird gleich wahrscheinlich entfernt (Community-Modell)."


@lru_cache(maxsize=1)
def rules():
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))


@dataclass
class Weights:
    table: dict
    source: dict
    approximations: dict = field(default_factory=dict)   # profile -> general page whose weights it borrows

    def get(self, tier_id, profile):
        value = self.table.get(tier_id, {}).get(profile)
        return value if isinstance(value, int) and value >= 0 else None


def load_weights(path=None):
    """The weight table, or None when no file is installed."""
    paths = [Path(path)] if path else [DATA_DIR / name for name in WEIGHT_FILES]
    for candidate in paths:
        if not candidate.exists():
            continue
        opener = gzip.open if candidate.suffix == ".gz" else open
        with opener(candidate, "rt", encoding="utf-8") as stream:
            data = json.load(stream)
        if data.get("schema") != "poe2.affix-weights.v1" or not isinstance(data.get("weights"), dict):
            raise ValueError(f"{candidate.name}: Gewichtsdatei im Format poe2.affix-weights.v1 erwartet.")
        return Weights(data["weights"], data.get("source", {}), data.get("approximations") or {})
    return None


@dataclass
class TierOutcome:
    tier_id: str
    rank: int
    level: int
    stats: list[str]
    weight: int | None
    chance: float | None
    reason: str = ""
    note: str = ""                       # why a tier below the minimum modifier level can still roll


@dataclass
class FamilyOutcome:
    family_id: str
    name: str
    group: str
    side: str
    chance: float | None
    reason: str
    target: bool
    tiers: list[TierOutcome]


@dataclass
class Removal:
    index: int
    label: str
    side: str
    chance: float
    reason: str = ""


@dataclass
class CheckResult:
    currency: str
    currency_name: str
    omens: list[str]
    applicable: bool
    reason: str = ""
    removals: list[Removal] = field(default_factory=list)
    outcomes: list[FamilyOutcome] = field(default_factory=list)
    target_chance: float | None = None
    expected_attempts: float | None = None
    weights_status: str = "missing"      # "ok", "partial" (some possible tiers lack a weight) or "missing"
    missing_weights: list[str] = field(default_factory=list)
    rule_status: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


# A modifier slot in a hypothetical item state: (side, group, level, protection)
def _slots(item):
    return [(mod.side, mod.group, mod.level, "fractured" if mod.fractured else "desecrated" if mod.desecrated else "")
            for mod in item.explicit_mods()]


@lru_cache(maxsize=64)
def _pool(profile):
    """Regular pool of a profile: [(family_id, family, [(tier_id, rank, level, stats)])]."""
    mods, craft = catalogues()
    pool = []
    for family_id in craft["profiles"].get(profile, ()):
        family = craft["families"][family_id]
        if family.get("source") != "Base":
            continue
        tiers = sorted(((tier_id, rank, level, mods[tier_id].get("stats", []))
                        for tier_id, (rank, level) in family["tiers"].items() if tier_id in mods),
                       key=lambda tier: tier[1])
        if tiers:
            pool.append((family_id, family, tiers))
    return pool


def _limit(item, side, rarity):
    return item.limit(side, rarity)


def _floor_tiers(item, tiers, min_level, weights):
    """Tier ids a minimum modifier level lets through, or None without a minimum.

    The minimum never excludes a modifier type entirely (game tooltip and GGG, see the rule table): if no tier
    the item can roll reaches the minimum, the highest tier it can roll stays in the pool.
    """
    if not min_level:
        return None
    rollable = [(tier_id, level) for tier_id, _, level, _ in tiers
                if (item.item_level is None or level <= item.item_level)
                and not (weights and weights.get(tier_id, item.profile) == 0)]
    above = {tier_id for tier_id, level in rollable if level >= min_level}
    if above or not rollable:
        return above
    top = max(level for _, level in rollable)
    return {tier_id for tier_id, level in rollable if level == top}


def _add_once(item, slots, rarity, constraint, weights):
    """One added modifier from a state. Returns ({tier: chance or None}, {tier: reason}, missing tiers)."""
    counts = {side: sum(1 for slot in slots if slot[0] == side) for side in SIDE_WORDS}
    present = {}
    for side, group, _, protection in slots:
        if group:
            present.setdefault(group, protection)
    weighted, reasons, missing = {}, {}, set()
    for family_id, family, tiers in _pool(item.profile):
        side = family["side"]
        reason = ""
        if constraint.get("sides") and side not in constraint["sides"]:
            reason = f"Omen: nur {' oder '.join(SIDE_WORDS[s] + 'e' for s in constraint['sides'])}"
        elif counts[side] >= _limit(item, side, rarity):
            reason = f"Kein {SIDE_WORDS[side]}-Platz mehr offen"
        elif family["group"] in present:
            protection = present[family["group"]]
            reason = f"Gruppe bleibt ({protection})" if protection else "Gruppe schon auf dem Item"
        allowed = _floor_tiers(item, tiers, constraint.get("min_level", 0), weights)
        for tier_id, _, level, _ in tiers:
            tier_reason = reason
            if not tier_reason and item.item_level is not None and level > item.item_level:
                tier_reason = f"Erst ab Itemlevel {level}"
            elif not tier_reason and allowed is not None and tier_id not in allowed:
                tier_reason = f"Mindest-Modlevel {constraint['min_level']} ({constraint['currency_name']})"
            if tier_reason:
                reasons[tier_id] = tier_reason
                continue
            weight = weights.get(tier_id, item.profile) if weights else None
            if weight is None:
                missing.add(tier_id)
                reasons[tier_id] = "Gewicht unbekannt"
            elif weight == 0:
                reasons[tier_id] = "Auf dieser Basis nicht möglich (Gewicht 0)"
            else:
                weighted[tier_id] = weight
    total = sum(weighted.values())
    if weights is None:
        chances = {tier: None for tier in missing}
    else:
        chances = {tier: weight / total for tier, weight in weighted.items()} if total else {}
    return chances, reasons, missing


@lru_cache(maxsize=None)
def _tier_info(profile):
    return {tier_id: (family["side"], family["group"], level)
            for _, family, tiers in _pool(profile) for tier_id, _, level, _ in tiers}


def _adds(item, slots, rarity, constraint, weights, count, targets):
    """Sequential adds. Returns (appear chance per tier, chance of hitting any target, first reasons, missing)."""
    chances, reasons, missing = _add_once(item, slots, rarity, constraint, weights)
    if weights is None:
        return chances, None, reasons, missing
    hit = sum(chance for tier, chance in chances.items() if tier in targets)
    if count <= 1:
        return chances, hit, reasons, missing
    appear = dict(chances)
    hit = 0.0
    info = _tier_info(item.profile)
    for first, chance in chances.items():
        side, group, level = info[first]
        follow, follow_hit, _, follow_missing = _adds(item, slots + [(side, group, level, "")], rarity, constraint,
                                                      weights, count - 1, targets)
        missing |= follow_missing
        for tier, second in follow.items():
            appear[tier] = appear.get(tier, 0.0) + chance * (second or 0.0)
        hit += chance * (1.0 if first in targets else (follow_hit or 0.0))
    return appear, hit, reasons, missing


def _removals(item, rule, omen_rules):
    """Removal chance per explicit modifier, with the reason a modifier stays."""
    explicit = item.explicit_mods()
    protected = set(rule.get("protected", ()))
    only = next((omen.get("removeOnly") for omen in omen_rules if omen.get("removeOnly")), None)
    sides = next((omen.get("removeSides") for omen in omen_rules if omen.get("removeSides")), None)
    lowest = any(omen.get("removeLowestLevel") for omen in omen_rules)
    count = max([rule.get("remove", 0)] + [omen.get("remove", 0) for omen in omen_rules])
    reasons = {}
    for index, mod in enumerate(explicit):
        flags = {"fractured": mod.fractured, "desecrated": mod.desecrated}
        if only:
            if not flags.get(only):
                reasons[index] = f"Omen: nur {only}-Mods"
        elif any(flags[kind] for kind in protected):
            reasons[index] = f"Bleibt ({'fractured' if mod.fractured else 'desecrated'})"
        elif sides and mod.side not in sides:
            reasons[index] = f"Omen: nur {SIDE_WORDS[sides[0]]}e"
    candidates = [index for index in range(len(explicit)) if index not in reasons]
    notes = []
    if lowest and candidates:
        levels = [explicit[index].level for index in candidates]
        if None in levels:
            notes.append("Whittling: Nicht jeder Mod hat ein bekanntes Modlevel; niedrigstes Level unsicher.")
        known = [level for level in levels if level is not None]
        if known:
            minimum = min(known)
            for index in candidates:
                if explicit[index].level is not None and explicit[index].level > minimum:
                    reasons[index] = f"Whittling: nicht das niedrigste Modlevel ({explicit[index].level} > {minimum})"
            candidates = [index for index in candidates if index not in reasons]
    share = min(1.0, count / len(candidates)) if candidates else 0.0
    removals = [Removal(index, mod.label(), mod.side, share if index in candidates else 0.0, reasons.get(index, ""))
                for index, mod in enumerate(explicit)]
    return removals, candidates, notes


def _fixed_reason(reason):
    return reason.startswith(("Erst ab Itemlevel", "Mindest-Modlevel", "Auf dieser Basis", "Gewicht unbekannt"))


def _target_tiers(item, targets):
    """Targets like 'IncreasedLife' or 'IncreasedLife:3' (tier 3 or better) -> set of tier ids."""
    chosen = set()
    for target in targets:
        key, _, rank = str(target).partition(":")
        best = int(rank) if rank.isdigit() else None
        for family_id, family, tiers in _pool(item.profile):
            if key in (family_id, family["group"]):
                chosen |= {tier_id for tier_id, tier_rank, _, _ in tiers if best is None or tier_rank <= best}
    return chosen


def currency_options(item):
    """Every currency in the rule table with whether it can be used on this item and why not."""
    return [(key, rule["name"], *_applicable(item, key, rule)) for key, rule in rules()["currencies"].items()]


def omen_options(currency):
    return [(key, omen["name"], omen["status"]) for key, omen in rules()["omens"].items()
            if currency in omen.get("currencies", ())]


def _applicable(item, key, rule):
    if item.corrupted:
        return False, "Item ist verderbt"
    if item.rarity not in rule["rarity"]:
        return False, "Nur auf " + " oder ".join(RARITY_WORDS[r] for r in rule["rarity"]) + " Items"
    if not item.profile:
        return False, "Basis unbekannt"
    explicit = item.explicit_mods()
    if rule.get("remove"):
        protected = set(rule.get("protected", ()))
        if not any(not ((mod.fractured and "fractured" in protected) or (mod.desecrated and "desecrated" in protected))
                   for mod in explicit):
            return False, "Kein entfernbarer Mod"
    elif rule.get("add"):
        rarity = rule.get("becomes", item.rarity)
        if all(item.count(side) >= item.limit(side, rarity) for side in SIDE_WORDS):
            return False, "Kein Platz frei"
    return True, ""


def check(item: CraftItem, currency: str, omens=(), targets=(), weights="auto") -> CheckResult:
    """Odds of one currency use on this item."""
    if weights == "auto":
        weights = load_weights()
    rule = rules()["currencies"].get(currency)
    if rule is None:
        raise KeyError(f"Unbekannte Währung: {currency}")
    omen_rules = []
    result = CheckResult(currency, rule["name"], list(omens), True,
                         rule_status={currency: rule["status"]})
    for key in omens:
        omen = rules()["omens"].get(key)
        if omen is None:
            raise KeyError(f"Unbekanntes Omen: {key}")
        result.rule_status[key] = omen["status"]
        if currency not in omen.get("currencies", ()):
            result.applicable, result.reason = False, f"{omen['name']} wirkt nicht auf {rule['name']}"
            return result
        clash = set(omen.get("excludes", ())) & set(omens)
        if clash:
            other = rules()["omens"][sorted(clash)[0]]["name"]
            result.applicable, result.reason = False, f"{omen['name']} und {other} schließen sich aus"
            return result
        omen_rules.append(omen)
    result.applicable, result.reason = _applicable(item, currency, rule)
    if not result.applicable:
        return result
    if any(mod.explicit and not mod.tier_id for mod in item.mods):
        result.notes.append("Nicht jeder Mod wurde im Katalog erkannt; Gruppen-Sperren können fehlen.")

    target_tiers = _target_tiers(item, targets)
    sides = next((omen.get("addSides") for omen in omen_rules if omen.get("addSides")), None)
    if sides and not rule.get("remove"):
        rarity_after = rule.get("becomes", item.rarity)
        if all(item.count(side) >= item.limit(side, rarity_after) for side in sides):
            omen = next(omen for omen in omen_rules if omen.get("addSides"))
            result.applicable = False
            result.reason = f"{omen['name']}: kein {SIDE_WORDS[sides[0]]}-Platz frei"
            return result
    constraint = {"sides": sides, "min_level": rule.get("minModLevel", 0), "currency_name": rule["name"]}
    adds = max([rule.get("add", 0)] + [omen.get("add", 0) for omen in omen_rules])
    rarity = rule.get("becomes", item.rarity)
    slots = _slots(item)

    if rule.get("remove"):
        result.removals, candidates, notes = _removals(item, rule, omen_rules)
        result.notes += notes
        result.notes.append(UNIFORM_REMOVAL)
        scenarios = [(1.0 / len(candidates), [slot for i, slot in enumerate(slots) if i != index])
                     for index in candidates] if adds else []
    else:
        scenarios = [(1.0, slots)] if adds else []
    if not scenarios:
        result.weights_status = "ok" if weights else "missing"
        return result

    appear, reasons, missing, hit = {}, {}, set(), 0.0
    for share, state in scenarios:
        chances, scenario_hit, scenario_reasons, scenario_missing = _adds(item, state, rarity, constraint, weights,
                                                                          adds, target_tiers)
        missing |= scenario_missing
        for tier, chance in chances.items():
            appear[tier] = None if chance is None else (appear.get(tier) or 0.0) + share * chance
        for tier, reason in scenario_reasons.items():
            # A reason that holds in every scenario (item level, minimum level, weight) explains a 0 % best.
            if tier not in reasons or (_fixed_reason(reason) and not _fixed_reason(reasons[tier])):
                reasons[tier] = reason
        hit = None if scenario_hit is None or hit is None else hit + share * scenario_hit
    if rule.get("remove"):
        reasons = {tier: reason.replace("mehr offen", "frei, auch nach dem Entfernen") for tier, reason in reasons.items()}

    result.weights_status = "missing" if weights is None else ("partial" if missing else "ok")
    borrowed = weights.approximations.get(item.profile) if weights is not None else None
    if borrowed:
        result.notes.append(f"Näherung: Für diese Basis gibt es keine eigene Gewichtsseite; die Gewichte stammen "
                            f"von der allgemeinen Seite „{borrowed}“. Die feste Implicit kann den Pool leicht ändern.")
    result.missing_weights = sorted(missing)
    if weights is not None and target_tiers:
        result.target_chance = hit
        result.expected_attempts = (1.0 / hit) if hit else None
    min_level = constraint["min_level"]
    for family_id, family, tiers in _pool(item.profile):
        tier_rows = []
        for tier_id, rank, level, stats in tiers:
            chance = appear.get(tier_id) if tier_id in appear else (None if weights is None else 0.0)
            reason = "" if chance else reasons.get(tier_id, "")
            note = (f"Unter Mindest-Modlevel {min_level}, bleibt aber als höchstes mögliches Tier der Gruppe"
                    if level < min_level and (chance or (chance is None and not reason)) else "")
            tier_rows.append(TierOutcome(tier_id, rank, level, stats,
                                         weights.get(tier_id, item.profile) if weights else None, chance, reason, note))
        known = [row.chance for row in tier_rows if row.chance is not None]
        family_chance = sum(known) if weights is not None else None
        possible = any(row.chance or (row.chance is None and row.reason in ("", "Gewicht unbekannt"))
                       for row in tier_rows)
        family_reason = "" if possible or family_chance else next((row.reason for row in tier_rows if row.reason), "")
        result.outcomes.append(FamilyOutcome(family_id, family["name"], family["group"], family["side"],
                                             family_chance, family_reason,
                                             any(row.tier_id in target_tiers for row in tier_rows), tier_rows))
    result.outcomes.sort(key=lambda row: (bool(row.reason), -(row.chance or 0.0), row.name))
    return result
