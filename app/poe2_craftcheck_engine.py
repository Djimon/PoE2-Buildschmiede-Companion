"""Crafting odds for one item and one currency, with omens, targets and a reason for every 0 %.

Inputs: a ``CraftItem`` from ``poe2_crafting_item``, the rule table ``poe2_crafting_rules.json`` and the
optional weight table ``poe2_affix_weights.json(.gz)`` (format ``poe2.affix-weights.v1``, see
``tools/import_poe2db_weights.py``). Without weights every result still says which modifiers and tiers
are possible and why the others are not; only the percentages stay empty.

Model, as far as the rules are known (each rule carries its status in the result):
- An added modifier is drawn from the regular pool of the base: its side needs a free slot, its group
  must not be on the item yet, its modifier level must not exceed the item level (and must reach a
  currency's minimum modifier level). Chance = tier weight / sum of all possible tier weights.
- Nobody publishes weights; the community measures them. A modifier without a measured weight (new in a patch)
  has no chance of its own and is missing in the sum, so the other chances are upper bounds. They are shown as
  approximate, and not at all when fewer than half of the possible tiers have a weight.
- A removal picks uniformly among the removable explicit modifiers (community model, not confirmed).
- A Divine Orb rerolls every value inside its range; each value of the range is taken as equally likely.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
import gzip
import json
from pathlib import Path

from poe2_crafting_item import INLINE_RANGE, CraftItem, catalogues

DATA_DIR = Path(__file__).parent
RULES_FILE = DATA_DIR / "poe2_crafting_rules.json"
WEIGHT_FILES = ("poe2_affix_weights.json.gz", "poe2_affix_weights.json")
RARITY_WORDS = {"normal": "normalen", "magic": "magischen", "rare": "seltenen", "unique": "einzigartigen"}
SIDE_WORDS = {"prefix": "Präfix", "suffix": "Suffix"}
UNKNOWN_WEIGHT = "Gewicht unbekannt"
UNIFORM_REMOVAL = "Annahme: Jeder entfernbare Mod wird gleich wahrscheinlich entfernt (Community-Modell)."
UNIFORM_VALUES = "Annahme: Jeder Wert einer Spanne ist gleich wahrscheinlich; ein höherer Wert gilt als besser."
UNIFORM_FRACTURE = "Annahme: Jeder Mod wird gleich wahrscheinlich brüchig (zufällig laut Spieltext)."
SEQUENTIAL_ADDS = "Annahme: Mehrere neue Mods werden nacheinander gewürfelt, jeder nach den Gewichten des " \
                  "verbleibenden Pools (Community-Modell)."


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
class ValueRoll:
    """One modifier line under a Divine Orb: where its value sits and what a reroll does to it."""
    index: int          # explicit modifier index
    side: str
    line: str
    position: float     # 0 = lowest, 1 = highest value of the range (several values: their sum)
    better: float
    same: float
    worse: float
    best: float         # chance to roll the top value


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
    fractures: list[Removal] = field(default_factory=list)   # Fracturing Orb: chance per modifier to be locked
    info: list[str] = field(default_factory=list)            # Vaal Orb: possible outcomes, without chances
    values: list[ValueRoll] = field(default_factory=list)    # Divine Orb: each line's reroll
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
    gone = craft.get("gone", {}).get(profile, ())
    pool = []
    for family_id in craft["profiles"].get(profile, ()):
        family = craft["families"][family_id]
        if family.get("source") != "Base":
            continue
        tiers = sorted(((tier_id, rank, level, mods[tier_id].get("stats", []))
                        for tier_id, (rank, level) in family["tiers"].items() if tier_id in mods and tier_id not in gone),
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
                reasons[tier_id] = UNKNOWN_WEIGHT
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


def _step(constraint, steps, index):
    """Constraint for one add of several; ``steps`` forces a side per add (Omen of Sinistral/Dextral Alchemy)."""
    if not steps:
        return constraint
    return dict(constraint, sides=[steps[index]] if index < len(steps) else None)


def _adds(item, slots, rarity, constraint, weights, count, targets, steps=None):
    """Sequential adds. Returns (appear chance per tier, chance of hitting any target, first reasons, missing).

    Whether a later add can roll a family depends only on the groups already on the item, not on their tiers.
    The walk therefore branches per group and remembers each state, which keeps four adds (Alchemy) fast.
    """
    chances, reasons, missing = _add_once(item, slots, rarity, _step(constraint, steps, 0), weights)
    if weights is None:
        return chances, None, reasons, missing
    if count <= 1:
        return chances, sum(chance for tier, chance in chances.items() if tier in targets), reasons, missing
    info = _tier_info(item.profile)
    shares, memo = {}, {}

    def walk(extra, step):
        key = (extra, step)
        if key in memo:
            return memo[key]
        state = slots + [(side, group, None, "") for side, group in extra]
        found, _, lost = _add_once(item, state, rarity, _step(constraint, steps, step), weights)
        missing.update(lost)
        groups = {}
        for tier, chance in found.items():
            side, group, _ = info[tier]
            entry = groups.setdefault((side, group), [0.0, 0.0, []])
            entry[0] += chance
            entry[1] += chance if tier in targets else 0.0
            entry[2].append((tier, chance))
        appear, miss = {}, 0.0 if groups else 1.0
        for name, (chance, hit, tiers) in groups.items():
            for tier, tier_chance in tiers:
                shares[tier] = tier_chance / chance   # the same whenever the group can roll
            appear[name] = appear.get(name, 0.0) + chance
            if step + 1 < count:
                follow, follow_miss = walk(tuple(sorted(extra + (name,))), step + 1)
                for other, other_chance in follow.items():
                    appear[other] = appear.get(other, 0.0) + chance * other_chance
                miss += (chance - hit) * follow_miss
            else:
                miss += chance - hit
        memo[key] = appear, miss
        return memo[key]

    group_appear, miss = walk((), 0)
    appear = {tier: group_appear.get(info[tier][:2], 0.0) * share for tier, share in shares.items()}
    return appear, 1.0 - miss, reasons, missing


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
    return reason.startswith(("Erst ab Itemlevel", "Mindest-Modlevel", "Auf dieser Basis", UNKNOWN_WEIGHT))


def tiers_chance(tiers):
    """Summed chance of tier rows; None when none has a chance but one could roll with an unknown weight."""
    known = sum(tier.chance or 0.0 for tier in tiers)
    return None if not known and any(tier.reason == UNKNOWN_WEIGHT for tier in tiers) else known


def _unknown_note(item, missing, weights, shown):
    families = sum(1 for _, _, tiers in _pool(item.profile) if any(tier[0] in missing for tier in tiers))
    version = weights.source.get("poolVersion")
    if not shown:
        return "Näherung nicht möglich: Für die meisten Mods dieser Basis hat noch niemand Gewichte ermittelt."
    return (f"Näherung: {families} mögliche Mods haben noch kein bekanntes Gewicht"
            + (f" (Stand {version})" if version else "")
            + ". Die Prozente rechnen ohne sie und sind deshalb eher zu hoch.")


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


def _target_mods(item, targets):
    """Indexes of the item's explicit modifiers that a build target names (at or above its tier)."""
    chosen = set()
    for index, mod in enumerate(item.explicit_mods()):
        for target in targets:
            group, _, rank = str(target).partition(":")
            if mod.group == group and (not rank or (mod.tier_rank is not None and mod.tier_rank <= int(rank))):
                chosen.add(index)
    return chosen


def _uniform(low, high, scale):
    steps = range(round(low * scale), round(high * scale) + 1)
    return {value: 1.0 / len(steps) for value in steps}


def _convolve(first, second):
    out = {}
    for a, pa in first.items():
        for b, pb in second.items():
            out[a + b] = out.get(a + b, 0.0) + pa * pb
    return out


def value_rolls(item):
    """Divine Orb outlook for every explicit modifier line that shows its range in the item text."""
    rows = []
    for index, mod in enumerate(item.explicit_mods()):
        for line in mod.lines:
            found = list(INLINE_RANGE.finditer(line))
            if not found:
                continue
            numbers = [(float(m["value"]), *sorted((float(m["low"]), float(m["high"])))) for m in found]
            decimals = max(len(text.partition(".")[2]) for m in found for text in (m["low"], m["high"], m["value"]))
            scale = 10 ** decimals
            spread = {0: 1.0}
            for _, low, high in numbers:
                spread = _convolve(spread, _uniform(low, high, scale))
            current = round(sum(min(max(value, low), high) for value, low, high in numbers) * scale)
            lowest, highest = min(spread), max(spread)
            better = sum(p for value, p in spread.items() if value > current)
            same = spread.get(current, 0.0)
            position = (current - lowest) / (highest - lowest) if highest > lowest else 1.0
            plain = INLINE_RANGE.sub(lambda m: m["value"], line)
            rows.append(ValueRoll(index, mod.side, plain, position, better, same, max(0.0, 1.0 - better - same),
                                  spread[highest]))
    return rows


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
    if rule.get("outcomes"):
        return True, ""   # outcome list only: needs no base profile or weights
    if rule.get("rerollValues"):
        if not value_rolls(item):
            return False, "Kein Mod mit Wertespanne (Item mit Strg+Alt+C kopieren)"
        return True, ""
    if not item.profile:
        return False, "Basis unbekannt"
    explicit = item.explicit_mods()
    if rule.get("fracture"):
        if any(mod.fractured for mod in explicit):
            return False, "Item hat schon einen brüchigen Mod"
        if len(explicit) < rule.get("minMods", 1):
            return False, f"Braucht mindestens {rule.get('minMods')} Mods (hat {len(explicit)})"
    elif rule.get("reset"):
        pass  # every modifier is replaced, so there is always room
    elif rule.get("remove"):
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

    if rule.get("rerollValues"):
        result.values = value_rolls(item)
        result.weights_status = "none"
        result.notes.append(UNIFORM_VALUES)
        if target_values := [row for row in result.values if row.index in _target_mods(item, targets)]:
            result.target_chance = 1.0
            for row in target_values:
                result.target_chance *= row.better + row.same
        return result
    if rule.get("outcomes"):
        skip_nothing = any(omen.get("removesNothing") for omen in omen_rules)
        # "Nothing happens" always stays in the list: the omen removes it only for most items, and a reroll can
        # still land on the same modifier.
        result.info = [row["text"] + (" Mit Omen of Corruption bei den meisten Items ausgeschlossen, aber nicht bei "
                                      "allen; auch ein neu gewürfelter Mod kann wieder derselbe sein."
                                      if skip_nothing and row.get("nothing") else "")
                       for row in rule["outcomes"]
                       if item.rarity in row.get("rarity", (item.rarity,))
                       and item.item_class in row.get("classes", (item.item_class,))]
        result.weights_status = "none"
        result.notes.append("Wahrscheinlichkeiten veröffentlicht GGG nicht. Liste nach "
                            f"{rule.get('sourceDate', 'Fanseite')}; kann sich mit jedem Patch ändern.")
        return result
    target_tiers = _target_tiers(item, targets)
    if rule.get("fracture"):
        explicit = item.explicit_mods()
        share = 1.0 / len(explicit)
        result.fractures = [Removal(index, mod.label(), mod.side, share, "") for index, mod in enumerate(explicit)]
        result.notes.append(UNIFORM_FRACTURE)
        result.weights_status = "ok"
        if target_tiers:
            result.target_chance = sum(share for mod in explicit if mod.tier_id in target_tiers)
        return result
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
    steps = None
    forced = next((omen.get("alchemySides") for omen in omen_rules if omen.get("alchemySides")), None)
    if forced:
        other = "suffix" if forced == "prefix" else "prefix"
        most = min(adds, item.limit(forced, rarity))
        steps = [forced] * most + [other] * (adds - most)
    if adds > 1:
        result.notes.append(SEQUENTIAL_ADDS)

    if rule.get("reset"):
        # Alchemy replaces the item's modifiers: every current one is lost, the new ones roll on an empty item.
        result.removals = [Removal(index, mod.label(), mod.side, 1.0, "") for index, mod in
                           enumerate(item.explicit_mods())]
        slots = []
        scenarios = [(1.0, slots)]
    elif rule.get("remove"):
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
                                                                          adds, target_tiers, steps)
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

    known = {tier for tier, chance in appear.items() if chance}
    blank = weights is not None and len(missing) > len(known)   # too few weights for any honest percentage
    if weights is not None and missing:
        result.notes.append(_unknown_note(item, missing, weights, not blank))
    if blank:
        appear.update(dict.fromkeys(known, None))
        hit = None
    elif not target_tiers & known and target_tiers & missing:
        hit = None
    result.weights_status = "missing" if weights is None or blank else ("partial" if missing else "ok")
    borrowed = weights.approximations.get(item.profile) if weights is not None else None
    if borrowed and not blank:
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
            chance = appear.get(tier_id) if tier_id in appear else (None if weights is None or tier_id in missing else 0.0)
            reason = "" if chance else UNKNOWN_WEIGHT if blank and tier_id in known else reasons.get(tier_id, "")
            note = (f"Unter Mindest-Modlevel {min_level}, bleibt aber als höchstes mögliches Tier der Gruppe"
                    if level < min_level and (chance or (chance is None and reason in ("", UNKNOWN_WEIGHT))) else "")
            tier_rows.append(TierOutcome(tier_id, rank, level, stats,
                                         weights.get(tier_id, item.profile) if weights else None, chance, reason, note))
        family_chance = tiers_chance(tier_rows) if weights is not None else None
        possible = any(row.chance or (row.chance is None and row.reason in ("", UNKNOWN_WEIGHT))
                       for row in tier_rows)
        family_reason = "" if possible or family_chance else next((row.reason for row in tier_rows if row.reason), "")
        result.outcomes.append(FamilyOutcome(family_id, family["name"], family["group"], family["side"],
                                             family_chance, family_reason,
                                             any(row.tier_id in target_tiers for row in tier_rows), tier_rows))
    result.outcomes.sort(key=lambda row: (bool(row.reason), -(row.chance or 0.0), row.name))
    return result
