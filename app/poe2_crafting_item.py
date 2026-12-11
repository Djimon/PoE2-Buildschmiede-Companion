"""Read the game's advanced item text (Ctrl+Alt+C) into a crafting state.

The text names every explicit modifier with a header such as
``{ Prefix Modifier "Hellion's" (Tier: 1) — Speed }`` followed by its stat lines. Each modifier
is matched to its tier in the offline crafting catalogue so the crafting engine knows its group,
side and modifier level. English item text only for now; German text is rejected with a message
until real German copies have been checked.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re

DATA_DIR = Path(__file__).parent
SEPARATOR = re.compile(r"^-{4,}$")
HEADER = re.compile(r'^\{\s*(?P<kind>[^"{}]*?Modifier)(?:\s+"(?P<name>[^"]*)")?'
                    r'(?:\s*\((?:Tier|Rank):\s*(?P<tier>\d+)\))?[^{}]*\}\s*$')
LINE_TAG = re.compile(r"\s*\((?P<tag>implicit|enchant|rune|fractured|desecrated|crafted|augmented|unmet)\)\s*$",
                      re.I)
INLINE_RANGE = re.compile(r"(?P<value>[+-]?\d+(?:\.\d+)?)\((?P<low>[+-]?\d+(?:\.\d+)?)[-–](?P<high>[+-]?\d+(?:\.\d+)?)\)")
CATALOG_RANGE = re.compile(r"\((?P<low>[+-]?\d+(?:\.\d+)?)[-–](?P<high>[+-]?\d+(?:\.\d+)?)\)")
NUMBER = r"([+-]?\d+(?:\.\d+)?)"
SUPPLEMENT_FILE = DATA_DIR / "poe2_craft_supplement.json.gz"
GERMAN_MARKERS = ("Gegenstandsklasse:", "Seltenheit:", "Gegenstandsstufe:")
MAGIC_LIMIT = 1


class ItemTextError(ValueError):
    """The text is not an advanced item copy this parser can read."""


@dataclass
class ItemMod:
    side: str                      # "prefix", "suffix", "implicit" or "other"
    name: str
    lines: list[str]
    tier_rank: int | None = None
    fractured: bool = False
    desecrated: bool = False
    tier_id: str | None = None     # catalogue mod id of the matched tier, e.g. "IncreasedLife7"
    family_id: str | None = None
    group: str | None = None
    level: int | None = None       # modifier level of the matched tier

    @property
    def explicit(self):
        return self.side in ("prefix", "suffix")

    def label(self):
        return " / ".join(self.lines) or self.name


@dataclass
class CraftItem:
    item_class: str
    rarity: str
    name: str
    base: str
    item_level: int | None
    corrupted: bool
    mods: list[ItemMod]
    profile: str | None = None
    max_prefixes: int = 0
    max_suffixes: int = 0
    warnings: list[str] = field(default_factory=list)

    def explicit_mods(self):
        return [mod for mod in self.mods if mod.explicit]

    def count(self, side):
        return sum(1 for mod in self.mods if mod.side == side)

    def limit(self, side, rarity=None):
        rarity = rarity or self.rarity
        if rarity == "magic":
            return MAGIC_LIMIT
        if rarity == "rare":
            return self.max_prefixes if side == "prefix" else self.max_suffixes
        return 0


def apply_supplement(craft, data):
    """Add modifiers the upstream catalogue does not know yet (tools/import_poe2db_weights.py writes the file).

    Tiers that left the regular pool stay in their family, so older items are still read; ``craft["gone"]``
    tells the crafting engine to leave them out.
    """
    if data.get("schema") != "poe2.craft-supplement.v1":
        raise ValueError("Ergänzung im Format poe2.craft-supplement.v1 erwartet.")
    craft["families"].update(data["families"])
    craft["gone"] = {}
    for profile, change in data["profiles"].items():
        if profile in craft["profiles"]:
            replaced = set(change.get("replace", ()))
            craft["profiles"][profile] = [family for family in craft["profiles"][profile] if family not in replaced] \
                + change.get("add", [])
            craft["gone"][profile] = set(change.get("gone", ()))


@lru_cache(maxsize=1)
def catalogues():
    """(lexicon mods by id, crafting catalogue with our supplement)."""
    with gzip.open(DATA_DIR / "poe2_lexicon_catalog.json.gz", "rt", encoding="utf-8") as stream:
        mods = {row["id"]: row for row in json.load(stream)["mods"] if row}
    with gzip.open(DATA_DIR / "poe2_craft_catalog.json.gz", "rt", encoding="utf-8") as stream:
        craft = json.load(stream)
    if SUPPLEMENT_FILE.exists():
        with gzip.open(SUPPLEMENT_FILE, "rt", encoding="utf-8") as stream:
            apply_supplement(craft, json.load(stream))
    return mods, craft


def find_base(lines):
    """Base item named in the item's header lines: exact for rares, contained in a magic item's name."""
    bases = catalogues()[1]["bases"]
    for line in reversed(lines):
        if line in bases:
            return line
    joined = " ".join(lines)
    found = [base for base in bases if base in joined]
    return max(found, key=len) if found else ""


@lru_cache(maxsize=64)
def profile_tiers(profile):
    """Every catalogue tier a profile can carry: tier id -> (family id, family record, rank, level)."""
    craft = catalogues()[1]
    tiers = {}
    for family_id in craft["profiles"].get(profile, ()):
        family = craft["families"][family_id]
        for tier_id, (rank, level) in family["tiers"].items():
            # The same tier id can sit in a special family (essence, desecrated) too; the regular pool wins.
            if tier_id in tiers and tiers[tier_id][1].get("source") == "Base":
                continue
            tiers[tier_id] = (family_id, family, rank, level)
    return tiers


@lru_cache(maxsize=4096)
def _stat_rule(line):
    parts, offset, bounds = [], 0, []
    for match in CATALOG_RANGE.finditer(line):
        parts += [re.escape(line[offset:match.start()]), NUMBER]
        bounds.append(tuple(sorted((float(match["low"]), float(match["high"])))))
        offset = match.end()
    parts.append(re.escape(line[offset:]))
    return re.compile("".join(parts), re.I), tuple(bounds)


def _plain(line):
    """Item line without the inline roll range: '+130(120-149) to maximum Life' -> '+130 to maximum Life'."""
    return INLINE_RANGE.sub(lambda match: match["value"], line).strip()


def _lines_fit(item_lines, stats):
    if len(item_lines) != len(stats):
        return False
    for line, stat in zip(item_lines, stats):
        pattern, bounds = _stat_rule(stat)
        matched = pattern.fullmatch(_plain(line))
        if not matched:
            return False
        values = [float(value) for value in matched.groups()]
        if any(not low <= value <= high for value, (low, high) in zip(values, bounds)):
            return False
    return True


def _match(mod, profile):
    """Catalogue tier of a modifier: its stat lines and values decide, name and tier rank break ties."""
    mods = catalogues()[0]
    tiers = profile_tiers(profile)
    side = mod.side.capitalize()
    candidates = [tier for tier in tiers if mods.get(tier, {}).get("side") == side
                  and _lines_fit(mod.lines, mods[tier].get("stats", ()))]
    if not candidates:
        # Values outside the catalogue ranges (e.g. a newer patch): fall back to the affix name alone.
        candidates = [tier for tier in tiers if mods.get(tier, {}).get("side") == side
                      and mods[tier].get("name") == mod.name]
    for narrow in (lambda tier: mods[tier].get("name") == mod.name,
                   lambda tier: tiers[tier][2] == mod.tier_rank):
        if len(candidates) > 1:
            candidates = [tier for tier in candidates if narrow(tier)] or candidates
    if len(candidates) != 1:
        return False
    tier_id = candidates[0]
    family_id, family, _, level = tiers[tier_id]
    mod.tier_id, mod.family_id, mod.group, mod.level = tier_id, family_id, family["group"], level
    return True


def _side(kind):
    kind = kind.lower()
    if "prefix" in kind:
        return "prefix"
    if "suffix" in kind:
        return "suffix"
    if "implicit" in kind:
        return "implicit"
    return "other"


def parse_item(text):
    """Advanced item text -> CraftItem. Raises ItemTextError for text that is not an item copy."""
    if not isinstance(text, str) or not text.strip():
        raise ItemTextError("Die Zwischenablage enthält keinen Text.")
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    if any(line.startswith(GERMAN_MARKERS) for line in lines[:4]):
        raise ItemTextError("Deutscher Itemtext wird noch nicht unterstützt. Bitte den Spielclient auf Englisch stellen.")
    if not lines[0].startswith("Item Class:"):
        raise ItemTextError("Kein Itemtext: Die erste Zeile muss mit „Item Class:“ beginnen.")
    item_class = lines[0].partition(":")[2].strip()
    rarity = ""
    head, index = [], 1
    while index < len(lines) and not SEPARATOR.match(lines[index]):
        line = lines[index]
        if line.startswith("Rarity:"):
            rarity = line.partition(":")[2].strip().lower()
        elif line.strip():
            head.append(line.strip())
        index += 1
    if not rarity:
        raise ItemTextError("Die Seltenheit fehlt im Itemtext.")
    if rarity != "normal" and not any(line.startswith("{") for line in lines):
        # A normal item has no modifier headers in either copy, so only magic and rare items can tell.
        raise ItemTextError("Das ist der einfache Itemtext. Bitte mit Strg+Alt+C kopieren, nicht mit Strg+C.")

    item_level, corrupted, mods, current = None, False, [], None
    for line in lines[index:]:
        stripped = line.strip()
        if SEPARATOR.match(stripped):
            current = None
            continue
        header = HEADER.match(stripped)
        if header:
            kind = header["kind"]
            current = ItemMod(side=_side(kind), name=(header["name"] or "").strip(), lines=[],
                              tier_rank=int(header["tier"]) if header["tier"] else None,
                              fractured="fractured" in kind.lower(), desecrated="desecrated" in kind.lower())
            mods.append(current)
            continue
        if stripped.startswith("Item Level:"):
            value = stripped.partition(":")[2].strip()
            item_level = int(value) if value.isdigit() else None
        elif stripped == "Corrupted":
            corrupted = True
        elif current is not None and stripped:
            tag = LINE_TAG.search(stripped)
            if tag:
                stripped = stripped[:tag.start()].rstrip()
                current.fractured |= tag["tag"].lower() == "fractured"
                current.desecrated |= tag["tag"].lower() == "desecrated"
            current.lines.append(stripped)

    name = head[0] if head else ""
    base = find_base(head)
    item = CraftItem(item_class=item_class, rarity=rarity, name=name, base=base, item_level=item_level,
                     corrupted=corrupted, mods=mods)
    if not base:
        item.warnings.append("Basis nicht im Katalog gefunden; Chancen lassen sich nicht berechnen.")
        return item
    item.profile, item.max_prefixes, item.max_suffixes = catalogues()[1]["bases"][base]
    if item_level is None:
        item.warnings.append("Itemlevel fehlt im Itemtext.")
    for mod in item.explicit_mods():
        if not _match(mod, item.profile):
            item.warnings.append(f"Mod nicht eindeutig im Katalog gefunden: {mod.label()}")
    return item
