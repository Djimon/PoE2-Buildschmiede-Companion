"""Item clipboard interoperability and official Path of Exile 2 trade searches."""

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from functools import lru_cache
import gzip
from http.client import HTTPSConnection, HTTPException
import json
from math import isfinite
from pathlib import Path
import re
from threading import Lock, Thread
from time import monotonic
from urllib.parse import quote, urlencode, urlsplit

from poe2_build_items import (NUMBERS, RANGE, RARITY_HEADER, RUNE_LINE, SECTIONS, SOCKET_LINE,
                              _gear_data, _items, _parsed_source, _socketed_lines, canonical_base, imported_runes,
                              item_card)
from poe2_item_craft import english_imported_stats
from poe2_lexicon import catalogue, german_stat_translations
from poe2_overlay_version import BUILD_LABEL


TRADE_HOST = "www.pathofexile.com"
TRADE_SITE = f"https://{TRADE_HOST}/trade2/search/poe2"
TRADE_LEAGUE_PATH = "/api/trade2/data/leagues"
MARKET_HOST = "buildschmiede.de"
MARKET_OFFER_PATH = "/buildschmiede/v1/market-offers"
MARKET_PRICE_UNITS = ("exalted", "divine", "chaos", "annul")
MAX_OFFER_BYTES = 2_000_000
OFFER_PAGE_SIZE = 10
OFFER_CURSOR = re.compile(r"[a-zA-Z0-9]+:[1-9][0-9]{0,4}")
OFFLINE_TRADE_LEAGUES = ("Forbidden Rites", "HC Forbidden Rites", "Runes of Aldur", "HC Runes of Aldur",
                         "Standard", "Hardcore")
TRADE_STATS = Path(__file__).with_name("poe2_trade_stats.json.gz")
RARITIES = {"normal": "Normal", "magic": "Magic", "rare": "Rare", "unique": "Unique", "relic": "Relic"}
GAME_TAG = re.compile(r" (?P<tag>\((?:implicit|enchant|rune|fractured|crafted|desecrated|mutated)\))$")
NUMERIC = re.compile(r"[+-]?\d+(?:\.\d+)?")
LOCAL_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
ADVANCED_ROLL = re.compile(r"(?<=\d)" + RANGE.pattern)
TRADE_CATEGORY = {
    "Amulet": "accessory.amulet", "Belt": "accessory.belt", "Ring": "accessory.ring",
    "Body Armour": "armour.chest", "Helmet": "armour.helmet", "Gloves": "armour.gloves",
    "Boots": "armour.boots", "Shield": "armour.shield", "Focus": "armour.focus",
    "Buckler": "armour.buckler", "Quiver": "armour.quiver",
    "Bow": "weapon.bow", "Crossbow": "weapon.crossbow", "Claw": "weapon.claw",
    "Dagger": "weapon.dagger", "Spear": "weapon.spear", "Flail": "weapon.flail",
    "Talisman": "weapon.talisman", "Staff": "weapon.staff", "Quarterstaff": "weapon.warstaff",
    "Warstaff": "weapon.warstaff", "Wand": "weapon.wand", "Sceptre": "weapon.sceptre",
    "One Hand Sword": "weapon.onesword", "One Hand Axe": "weapon.oneaxe", "One Hand Mace": "weapon.onemace",
    "Two Hand Sword": "weapon.twosword", "Two Hand Axe": "weapon.twoaxe", "Two Hand Mace": "weapon.twomace",
    "Charm": "flask.charm", "Life Flask": "flask.life", "Mana Flask": "flask.mana", "Jewel": "jewel",
}
MARKET_CLASS_NAMES = {
    "accessory.amulet": ("Amulette", "amulets"), "accessory.belt": ("Gürtel", "belts"),
    "accessory.ring": ("Ringe", "rings"), "armour.chest": ("Körperrüstungen", "body armours"),
    "armour.helmet": ("Helme", "helmets"), "armour.gloves": ("Handschuhe", "gloves"),
    "armour.boots": ("Stiefel", "boots"), "armour.shield": ("Schilde", "shields"),
    "armour.focus": ("Fokusse", "foci"), "armour.buckler": ("Faustschilde", "bucklers"),
    "armour.quiver": ("Köcher", "quivers"), "weapon.bow": ("Bögen", "bows"),
    "weapon.crossbow": ("Armbrüste", "crossbows"), "weapon.claw": ("Klauen", "claws"),
    "weapon.dagger": ("Dolche", "daggers"), "weapon.spear": ("Speere", "spears"),
    "weapon.flail": ("Flegel", "flails"), "weapon.talisman": ("Talismane", "talismans"),
    "weapon.staff": ("Stäbe", "staves"), "weapon.warstaff": ("Kampfstäbe", "quarterstaves"),
    "weapon.wand": ("Zauberstäbe", "wands"), "weapon.sceptre": ("Zepter", "sceptres"),
    "weapon.onesword": ("Einhandschwerter", "one hand swords"), "weapon.oneaxe": ("Einhandäxte", "one hand axes"),
    "weapon.onemace": ("Einhandstreitkolben", "one hand maces"),
    "weapon.twosword": ("Zweihandschwerter", "two hand swords"), "weapon.twoaxe": ("Zweihandäxte", "two hand axes"),
    "weapon.twomace": ("Zweihandstreitkolben", "two hand maces"), "flask.charm": ("Phiolen", "charms"),
    "flask.life": ("Lebensfläschchen", "life flasks"), "flask.mana": ("Manafläschchen", "mana flasks"),
    "jewel": ("Juwelen", "jewels"),
}
EQUIPMENT_FILTERS = {"Armour": "ar", "Evasion Rating": "ev", "Evasion": "ev", "Energy Shield": "es",
                     "Spirit": "spirit", "Block Chance": "block"}
PSEUDO_PATTERNS = {
    "# to maximum life": "+# total maximum Life",
    "# to maximum mana": "+# total maximum Mana",
    "# to strength": "+# total Strength",
    "# to dexterity": "+# total Dexterity",
    "# to intelligence": "+# total Intelligence",
    "#% to fire resistance": "+#% total Elemental Resistance",
    "#% to cold resistance": "+#% total Elemental Resistance",
    "#% to lightning resistance": "+#% total Elemental Resistance",
    "#% to all elemental resistances": "+#% total Elemental Resistance",
}


def trade_league_name(value):
    name = value.strip() if isinstance(value, str) else ""
    return name if len(name) <= 100 and name.isprintable() else ""


def _download_trade_leagues():
    """Read public trade league IDs in the order shown by the PoE2 trade site."""
    limit = 64 * 1024
    try:
        with closing(HTTPSConnection(TRADE_HOST, timeout=4)) as connection:
            connection.request("GET", TRADE_LEAGUE_PATH, headers={
                "Accept": "application/json", "User-Agent": f"Buildschmiede Runbook/{BUILD_LABEL}",
            })
            response = connection.getresponse()
            if response.status != 200:
                return ()
            body = response.read(limit + 1)
        if len(body) > limit:
            return ()
        data = json.loads(body)
    except (OSError, HTTPException, ValueError, RecursionError):
        return ()
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        return ()
    return tuple(dict.fromkeys(name for row in data["result"]
                               if isinstance(row, dict) and row.get("realm") == "poe2"
                               and (name := trade_league_name(row.get("id")))))


class TradeLeagues:
    """Refresh once in the background and reuse the last list for every dialog."""

    def __init__(self):
        self._leagues = OFFLINE_TRADE_LEAGUES
        self._refresh_at = 0
        self._pending = False
        self._lock = Lock()

    def snapshot(self, *, refresh=False):
        with self._lock:
            start = refresh and not self._pending and monotonic() >= self._refresh_at
            self._pending = self._pending or start
            result = self._leagues, self._pending
        if start:
            Thread(target=self._refresh, daemon=True).start()
        return result

    def _refresh(self):
        leagues = _download_trade_leagues()
        with self._lock:
            if leagues:
                self._leagues = leagues
            self._refresh_at = monotonic() + (3600 if leagues else 900)
            self._pending = False


trade_leagues = TradeLeagues()


def _raw_item(gear):
    raw = gear.get("sourceText")
    return raw.strip().replace("\r\n", "\n") if isinstance(raw, str) else ""


@lru_cache(maxsize=1)
def _english_stat_patterns():
    reverse = defaultdict(dict)
    general = catalogue()["germanRollPatterns"]
    for english, german in general.items():
        if english.count("#") == german.count("#"):
            reverse[_comparison_text(german)][_comparison_text(english)] = english
    for english, german in german_stat_translations().items():
        if RANGE.search(english) and RANGE.search(german):
            if len(RANGE.findall(english)) != len(RANGE.findall(german)):
                continue
            english, german = RANGE.sub("#", english), RANGE.sub("#", german)
        if english.count("#") == german.count("#"):
            reverse[_comparison_text(german)][_comparison_text(english)] = english
    return {german: next(iter(options.values())) for german, options in reverse.items() if len(options) == 1}


def _known_english_stat(line, patterns):
    if RANGE.search(line):
        return line
    if known := patterns.get(_comparison_text(line)):
        return known
    template = patterns.get(_comparison_text(LOCAL_NUMBER.sub("#", line)))
    rolls = LOCAL_NUMBER.findall(line)
    if not template or template.count("#") != len(rolls):
        return line
    values = iter(rolls)

    def substitute(match):
        value = next(values).replace(",", ".")
        return "+" + value if match[0].startswith("+") and value[0] not in "+-" else value

    return re.sub(r"\+?#", substitute, template)


def _english_sections(gear, card, base):
    raw = _raw_item(gear)
    if not raw:
        sections = dict(card.sections)
        return {key: list(sections.get(labels[1], ())) for key, labels in SECTIONS.items()}
    lines = []
    for line in raw.splitlines():
        if match := GAME_TAG.search(line):
            # The older PoB exporter uses braces; character clipboard text uses suffixes.
            line = "{" + match["tag"][1:-1] + "}" + line[:match.start()]
        lines.append(line)
    normalized = {**gear, "sourceText": "\n".join(lines)}
    affixes = []
    groups = _parsed_source(normalized, card.title, base, affix_rows=affixes)
    german = re.search(r"^Seltenheit:", raw, re.M | re.I)
    verified = english_imported_stats(normalized, affixes) if german else {}
    if german:
        patterns = _english_stat_patterns()
        for key in ("explicit", "desecrated", "implicit", "rune", "enchant"):
            for line in groups[key]:
                verified.setdefault((key, line), _known_english_stat(line, patterns))
            groups[key] = [verified.get((key, line), line) for line in groups[key]]
    for _, group, line, tags in affixes:
        flag = next((tag for tag in tags if tag in ("crafted", "fractured", "mutated")), None)
        canonical = verified.get((group, line), line)
        if flag and group == "explicit" and canonical in groups[group]:
            groups[group].remove(canonical)
            groups[flag].append(canonical)
    groups["rune"].extend(_socketed_lines(gear, imported_runes(gear)))
    return groups


def item_clipboard_text(gear):
    """Keep original English item text when available, or emit a PoB clipboard item."""
    raw = _raw_item(gear)
    header = RARITY_HEADER.search(raw)
    if header and header[0].startswith("Rarity:") and header[1].casefold() in RARITIES and (
            not gear.get("editedImport") and not gear.get("socketed")):
        prefix = raw[:header.start()].strip()
        if not prefix or (prefix.startswith("Item Class:") and "\n" not in prefix):
            return raw

    card = item_card(gear, "en")
    base = canonical_base(card.base or card.title)
    base_record = _gear_data()["bases"].get(base, {})
    if not base or (not base_record and base not in _items()):
        return ""

    groups = _english_sections(gear, card, base)
    modifier_groups = ("explicit", "implicit", "enchant", "rune", "desecrated", "crafted", "fractured", "mutated")
    lines = [line for group in modifier_groups for line in groups.get(group, ()) if not RUNE_LINE.match(line)]
    if any(RANGE.search(line) or "#" in line for line in lines):
        return ""  # A catalogue roll range is insufficient to export a concrete item.
    rarity = card.rarity
    if rarity == "unknown" and raw and not header and not gear.get("rarity"):
        first_line = raw.split("\n", 1)[0].strip()
        if canonical_base(first_line) == base and lines and all(_known_guide_stat(line) for line in lines):
            # Game build exports give the base and exact mod values but omit the original rarity.
            rarity = base_record.get("rarity")
    if rarity not in RARITIES:
        return ""
    result = [f"Rarity: {RARITIES[rarity]}"]
    if rarity in ("rare", "unique", "relic"):
        result.extend([card.title, base])
    else:
        result.append(base)

    properties = []
    for line in groups.get("properties", ()):
        if not line.startswith(("Item Level:", "Rune:")) and (
                not gear.get("editedImport") or line.startswith("Quality:")):
            properties.append(line)
    if properties:
        result.extend(["--------", *properties])
    requirements = []
    attributes = []
    for line in groups.get("requirements", ()):
        for word, internal, short in (("Level", "LevelReq", "Level"), ("Strength", "StrReq", "Str"),
                                      ("Dexterity", "DexReq", "Dex"), ("Intelligence", "IntReq", "Int")):
            if re.fullmatch(rf"(?:{word} |{internal}: )\d+", line):
                amount = line.rsplit(" ", 1)[1]
                attributes.append(f"Level {amount}" if short == "Level" else f"{amount} {short}")
                break
        else:
            if line.startswith(("Requires ", "Requires:")):
                requirements.append(line.replace("Requires ", "Requires: ", 1))
    if attributes and not requirements:
        requirements.append("Requires: " + ", ".join(attributes))
    if requirements:
        result.extend(["--------", *requirements])

    runes = imported_runes(gear)
    socketed = gear.get("socketed")
    socketed = socketed if isinstance(socketed, (list, tuple)) else ()
    sockets = SOCKET_LINE.search(raw)
    socket_values = sockets[1] if sockets else ""
    socket_count = max(socket_values.count("S"), len(runes), len(socketed))
    if socket_count > socket_values.count("S"):
        socket_values = " ".join("S" for _ in range(socket_count))
    if socket_values:
        result.extend(["--------", f"Sockets: {socket_values}"])
        for index in range(socket_values.count("S")):
            name = runes[index] if index < len(runes) else ""
            selected = socketed[index] if index < len(socketed) and isinstance(socketed[index], dict) else {}
            if name != "?":
                result.append(f"Rune: {name or selected.get('name') or 'None'}")
    level = next((line for line in groups.get("properties", ()) if line.startswith("Item Level: ")), "")
    if not level and type(gear.get("level")) is int:
        level = f"Item Level: {gear['level']}"
    if level:
        result.extend(["--------", level])
    for group, suffix in (("enchant", " (enchant)"), ("rune", " (rune)"), ("implicit", " (implicit)")):
        modifiers = [line + suffix for line in groups.get(group, ()) if not RUNE_LINE.match(line)]
        if modifiers:
            result.extend(["--------", *modifiers])
    modifiers = [line + (f" ({group})" if group != "explicit" else "")
                 for group in ("explicit", "desecrated", "crafted", "fractured", "mutated")
                 for line in groups.get(group, ())]
    if modifiers:
        result.extend(["--------", *modifiers])
    if groups.get("status"):
        result.extend(["--------", *groups["status"]])
    return "\n".join(result)


def _stat_template(value):
    return " ".join(NUMBERS.sub("#", value).casefold().replace("+#", "#").split())


@lru_cache(maxsize=1)
def _gear_stat_templates():
    return {_stat_template(line) for family in _gear_data()["tiers"].values()
            for tier in family.values() for line in tier}


def _known_guide_stat(line):
    template = _stat_template(line)
    return template in _gear_stat_templates() or template in _trade_stats()


def _comparison_text(value):
    return re.sub(r"\+(?=[#\d])", "", " ".join(value.casefold().split()))


@lru_cache(maxsize=2048)
def _trade_matcher(template):
    return re.compile(re.escape(_comparison_text(template)).replace(r"\#", NUMERIC.pattern))


@lru_cache(maxsize=1)
def _trade_stats():
    index = defaultdict(dict)
    try:
        with gzip.open(TRADE_STATS, "rt", encoding="utf-8") as file:
            stats = json.load(file)["stats"]
    except (OSError, ValueError, KeyError):
        return index
    for ident, name in stats:
        entries = index[_stat_template(name)]
        group = ident.split(".", 1)[0]
        entries[group] = (*entries.get(group, ()), (ident, name))
    return index


@dataclass(frozen=True)
class TradeFilter:
    id: str
    text: str
    value: str = ""
    group: str = "stat"
    selected: bool = False
    alternatives: tuple[str, ...] = ()
    inverted: bool = False


@dataclass(frozen=True)
class TradeItem:
    title: str
    base: str
    category: str
    unique: str
    filters: tuple[TradeFilter, ...]
    unmatched: int
    league: str
    market_modifiers: tuple[tuple[str, str], ...] | None = None


def _trade_category(base):
    base_record = _items().get(base, {}).get("item", {})
    kind = base_record.get("type") or _gear_data()["bases"].get(base, {}).get("type")
    if kind == "Staff" and base_record.get("subType") == "Warstaff":
        kind = "Warstaff"
    return TRADE_CATEGORY.get(kind, "")


def trade_item(gear):
    card = item_card(gear, "en")
    base = canonical_base(card.base or card.title)
    if not base or (base not in _gear_data()["bases"] and base not in _items()):
        return None
    category = _trade_category(base)
    unique = card.title if card.rarity in ("unique", "relic") else ""
    if unique and card.title not in _gear_data()["uniques"] and _items().get(card.title, {}).get("kind") != "unique":
        unique = ""
    groups = _english_sections(gear, card, base)
    filters = []
    seen = set()
    if _raw_item(gear) and not gear.get("editedImport"):
        for line in groups.get("properties", ()):
            prop, sep, value = line.partition(": ")
            filter_id = EQUIPMENT_FILTERS.get(prop)
            match = NUMERIC.match(value)
            if sep and filter_id and match and filter_id not in seen:
                filters.append(TradeFilter(filter_id, line, match[0], "equipment", True))
                seen.add(filter_id)

    defined = _trade_stats()
    unmatched = 0
    pseudo_totals = defaultdict(Decimal)
    matched = []
    market_modifiers = []
    for group in ("explicit", "implicit", "enchant", "rune", "desecrated", "crafted", "fractured", "mutated"):
        for line in groups.get(group, ()):
            if RUNE_LINE.match(line):
                continue
            market_modifiers.append((group, line))
            if RANGE.search(line):
                unmatched += 1
                continue
            key = _stat_template(line)
            candidates = defined.get(key, {})
            text = _comparison_text(line)
            ids = {ident for ident, name in candidates.get("explicit" if group == "mutated" else group, ())
                   if _trade_matcher(name).fullmatch(text)}
            values = NUMERIC.findall(line)
            value = values[0] if len(values) == 1 and Decimal(values[0]) > 0 else ""
            pseudo = PSEUDO_PATTERNS.get(key)
            if pseudo and value and group in ("explicit", "implicit", "desecrated", "crafted", "fractured", "mutated"):
                pseudo_totals[pseudo] += Decimal(value) * (3 if key == "#% to all elemental resistances" else 1)
            if len(ids) != 1:
                unmatched += 1
                continue
            ident = ids.pop()
            if ident not in seen:
                matched.append((TradeFilter(ident, line, value), pseudo))
                seen.add(ident)

    pseudo_enabled = set()
    for name, value in pseudo_totals.items():
        ids = [ident for ident, template in defined.get(_stat_template(name), {}).get("pseudo", ())
               if _comparison_text(template) == _comparison_text(name)]
        if len(ids) == 1:
            sign = "%" if "%" in name else ""
            display = name.replace("#" + sign, f"{value:f}{sign}")
            filters.append(TradeFilter(ids[0], display, str(value), selected=True))
            pseudo_enabled.add(name)
    for row, pseudo in matched:
        # Prefer aggregate targets where available, with a few distinct modifiers as defaults.
        selected = not unique and pseudo not in pseudo_enabled and sum(f.selected for f in filters) < 8
        filters.append(TradeFilter(row.id, row.text, row.value, selected=selected))

    league = re.search(r"^League: ([^\r\n]+)", _raw_item(gear), re.M)
    return TradeItem(card.title, base, category, unique, tuple(filters), unmatched,
                     league[1].strip() if league else "", tuple(market_modifiers))


def minimum_roll(value, percentage):
    """Return the minimum sent to Trade, or None if the filter has no minimum."""
    if not value or not percentage:
        return None
    precision = Decimal("0.01") if "." in value else Decimal("1")
    roll = Decimal(value)
    minimum = (roll * percentage / 100).quantize(precision, rounding=ROUND_FLOOR)
    if not minimum and roll > 0:
        minimum = min(roll, precision)
    return int(minimum) if precision == 1 else float(minimum)


def trade_url(item, league, selected, percentage=80, *, exact_base=True):
    """Build the percent-encoded search URL used by the official website."""
    league = trade_league_name(league)
    if not league:
        raise ValueError("invalid_league")
    if not 0 <= percentage <= 100:
        raise ValueError("invalid_percentage")
    query = {"status": {"option": "securable"}, "stats": [{"type": "and", "filters": []}], "filters": {}}
    if exact_base or not item.category or item.unique:
        query["type"] = item.base
    else:
        query["filters"]["type_filters"] = {"filters": {"category": {"option": item.category}}}
    if item.unique:
        query["name"] = item.unique
    equipment = {}
    for row in item.filters:
        if row.id not in selected:
            continue
        minimum = minimum_roll(row.value, percentage)
        limit = {"min": minimum} if minimum is not None else {}
        if row.group == "equipment":
            if limit:
                equipment[row.id] = limit
        else:
            ident, separator, option = row.id.partition("|")
            if separator:
                limit = {"option": int(option) if option.isdecimal() else option}
            query["stats"][0]["filters"].append({"id": ident, **({"value": limit} if limit else {})})
    if equipment:
        query["filters"]["equipment_filters"] = {"filters": equipment}
    payload = {"query": query, "sort": {"price": "asc"}}
    return f"{TRADE_SITE}/{quote(league, safe='')}?{urlencode({'q': json.dumps(payload, separators=(',', ':'))})}"


def _market_base_name(name):
    plain = re.sub(r" \([^()]+\)$", "", name)
    if plain != name and plain in _gear_data()["bases"] and _trade_category(plain) == _trade_category(name):
        return plain
    return name


@lru_cache(maxsize=128)
def market_trade_bases(item, language):
    """Return selectable Trade bases and their display labels for the item's class."""
    names = _gear_data()["deNames"] if language == "de" else {}
    def label(base):
        return names.get(base) or (_items().get(base, {}).get("de") if language == "de" else "") or base

    if not item.category or item.unique:
        return ((item.base, label(item.base)),)
    bases = {_market_base_name(base) for base, record in _gear_data()["bases"].items()
             if record.get("release") != "unreleased" and _trade_category(base) == item.category}
    bases.add(_market_base_name(item.base))
    labels = sorted(((base, label(base)) for base in bases), key=lambda option: (option[1].casefold(), option[0]))
    german, english = MARKET_CLASS_NAMES[item.category]
    return (("", f"Alle {german}" if language != "en" else f"All {english}"), *labels)


@lru_cache(maxsize=1)
def _market_stat_patterns():
    index = defaultdict(list)
    for row in _gear_data().get("marketStatPatterns", ()):
        english, german, references, option, inverted = row
        for spelling in dict.fromkeys((english, german)):
            if spelling:
                index[_stat_template(spelling)].append((spelling, references, option, bool(inverted)))
    return index


def _market_roll_text(line):
    return ADVANCED_ROLL.sub("", line.replace("−", "-"))


def _market_modifier(group, printed, category):
    line = RANGE.sub("1", _market_roll_text(printed))
    key = _stat_template(line)
    group = "explicit" if group == "mutated" else group
    text = _comparison_text(line)
    direct = {ident for ident, pattern in _trade_stats().get(key, {}).get(group, ())
              if _trade_matcher(pattern).fullmatch(text)}
    curated = {(refs[group], option, inverted) for pattern, refs, option, inverted in _market_stat_patterns().get(key, ())
               if group in refs and _trade_matcher(pattern).fullmatch(text)}
    if category == "weapon.sceptre" and key in ("#% increased spirit", "#% erhöhter wille"):
        candidates = direct | {ident for ident, _, _ in curated}
        if len(candidates) > 1:
            ids = tuple(sorted(candidates))
            return TradeFilter(ids[0], printed, selected=True, alternatives=ids)
    if len(direct) == 1:
        ident = next(iter(direct))
        curated = {row for row in curated if row[0] == ident}
        if not curated:
            return TradeFilter(ident, printed, selected=True)
    if len(curated) != 1:
        return None
    ident, option, inverted = next(iter(curated))
    key = f"{ident}|{option}" if option is not None else ident
    return TradeFilter(key, printed, selected=True, inverted=inverted)


@lru_cache(maxsize=128)
def market_trade_filters(item):
    """Expose the actual item modifiers supported by the marketplace proxy."""
    if item.market_modifiers is None:
        return tuple(TradeFilter(row.id, row.text, row.value, row.group, True)
                     for row in item.filters if row.group == "stat" and not row.id.startswith("pseudo."))
    filters = {}
    for group, line in item.market_modifiers:
        if row := _market_modifier(group, line, item.category):
            filters.setdefault(row.id, row)
    return tuple(filters.values())


def market_trade_unmatched(item):
    return (len(item.market_modifiers) - len(market_trade_filters(item))
            if item.market_modifiers is not None else item.unmatched)


def _market_number(value):
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).replace(",", "."))
        if not number.is_finite() or not isfinite(float(number)):
            raise ValueError("invalid_value")
    except (InvalidOperation, OverflowError) as error:
        raise ValueError("invalid_value") from error
    return number


def _market_json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def market_trade_bounds(row, tolerance=10):
    """Apply the website's symmetric tolerance, rounded inward to the displayed precision."""
    if "|" in row.id:
        return None, None
    percent = _market_number(tolerance)
    if percent is None or not 0 <= percent <= 100:
        raise ValueError("invalid_percentage")
    # Advanced clipboard text can attach the tier bounds to an already rolled value.
    printed = _market_roll_text(row.text)
    ranges = RANGE.findall(printed)
    if len(ranges) == 1:
        lower, upper = map(Decimal, ranges[0])
        if row.inverted:
            lower, upper = -upper, -lower
        return _market_json_number(lower), _market_json_number(upper)
    numbers = NUMERIC.findall(printed)
    if ranges or not numbers:
        return None, None
    roll = sum(map(Decimal, numbers)) / len(numbers)
    if row.inverted:
        roll = -roll
    places = 2 if len(numbers) > 1 else len(numbers[0].partition(".")[2])
    precision = Decimal(1).scaleb(-places)
    delta = abs(roll) * percent / 100
    minimum = (roll - delta).quantize(precision, rounding=ROUND_CEILING)
    maximum = (roll + delta).quantize(precision, rounding=ROUND_FLOOR)
    return _market_json_number(minimum), _market_json_number(maximum)


def _market_bounds(minimum, maximum):
    lower, upper = _market_number(minimum), _market_number(maximum)
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("invalid_bounds")
    return {key: _market_json_number(value) for key, value in (("min", lower), ("max", upper)) if value is not None}


def market_search_payload(item, selected, tolerance=10, *, base=None, status="any", bounds=None,
                          currency="", minimum=None, maximum=None, sort="asc"):
    """Build the same trade query for marketplace results and the official Trade link."""
    if status not in ("any", "online") or sort not in ("asc", "desc"):
        raise ValueError("invalid_search")
    percent = _market_number(tolerance)
    if percent is None or not 0 <= percent <= 100:
        raise ValueError("invalid_percentage")
    query = {"status": {"option": status}, "stats": [{"type": "and", "filters": []}]}
    names = dict(market_trade_bases(item, "en"))
    exact = next(iter(names)) if base is None else base
    if exact not in names:
        raise ValueError("invalid_base")
    if exact:
        query["type"] = _market_base_name(exact)
    if item.unique:
        query["name"] = item.unique
    filters = {}
    if item.category and not item.unique:
        filters["type_filters"] = {"filters": {"category": {"option": item.category}}}
    if currency:
        if currency not in MARKET_PRICE_UNITS:
            raise ValueError("invalid_currency")
        price = _market_bounds(minimum, maximum)
        if any(value < 0 for value in price.values()):
            raise ValueError("invalid_price")
        filters["trade_filters"] = {"filters": {"price": {"option": currency, **price}}}
    if filters:
        query["filters"] = filters
    for row in market_trade_filters(item):
        if row.id not in selected:
            continue
        ident, separator, option = row.id.partition("|")
        if separator:
            value = {"option": int(option) if option.isdecimal() else option}
        else:
            override = bounds.get(row.id) if bounds else None
            limits = override if override is not None else market_trade_bounds(row, percent)
            value = _market_bounds(*limits)
        if row.alternatives:
            query["stats"].append({"type": "count", "value": {"min": 1}, "filters": [
                {"id": alternative, **({"value": value} if value else {})} for alternative in row.alternatives
            ]})
        else:
            query["stats"][0]["filters"].append({"id": ident, **({"value": value} if value else {})})
    return {"query": query, "sort": {"price": sort}}


def _market_league(value):
    name = trade_league_name(value)
    if not name or len(name.encode("utf-8")) > 90 or "/" in name or "\\" in name:
        raise ValueError("invalid_league")
    return name


def market_trade_url(league, payload):
    query = urlencode({"q": json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))})
    return f"{TRADE_SITE}/{quote(_market_league(league), safe='')}?{query}"


@dataclass(frozen=True)
class TradeOffer:
    id: str
    text: str
    sockets: tuple[str | None, ...]
    amount: float
    currency: str
    online: bool
    trade_url: str


@dataclass(frozen=True)
class TradeOfferPage:
    offers: tuple[TradeOffer, ...]
    next_cursor: str | None


class TradeOfferError(ValueError):
    """Service error suitable for a localized message at the existing Trade button."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _offer_label(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _offer_trade_url(value, league):
    if not _offer_label(value, 16_000):
        return ""
    try:
        url = urlsplit(value)
    except ValueError:
        return ""
    base = f"/trade2/search/poe2/{quote(league, safe='')}"
    if url.scheme == "https" and url.netloc == TRADE_HOST:
        is_listing = url.path.startswith(base + "/") and re.fullmatch(r"[a-zA-Z0-9]+", url.path[len(base) + 1:])
        if is_listing or url.path == base and url.query.startswith("q="):
            return value
    return ""


def _offer_record(record, league):
    if not isinstance(record, dict):
        return None
    ident, text, price = record.get("id"), record.get("text"), record.get("price")
    if not (_offer_label(ident, 128) and isinstance(text, str) and 0 < len(text) <= 32_000
            and RARITY_HEADER.search(text) and isinstance(price, dict)):
        return None
    amount, currency = price.get("amount"), price.get("currency")
    if type(amount) not in (int, float) or not 0 < amount < float("inf") or not _offer_label(currency, 128):
        return None
    sockets = record.get("sockets")
    sockets = tuple(name if _offer_label(name, 180) else None for name in sockets[:5]) if isinstance(sockets, list) else ()
    return TradeOffer(ident, text, sockets, amount, currency, record.get("online") is True,
                      _offer_trade_url(record.get("tradeUrl"), league))


def fetch_trade_offers(league, payload, cursor=None):
    """Read an offer page from the same first-party service used by the site."""
    league = _market_league(league)
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if (len(body.encode("utf-8")) > 16_000
            or cursor is not None and (not isinstance(cursor, str) or not OFFER_CURSOR.fullmatch(cursor))):
        raise TradeOfferError("query")
    params = {"rest_route": MARKET_OFFER_PATH, "league": league, "q": body}
    if cursor:
        params["cursor"] = cursor
    status_errors = {400: "query", 403: "disabled", 404: "disabled", 410: "expired", 429: "busy"}
    try:
        with closing(HTTPSConnection(MARKET_HOST, timeout=15)) as connection:
            connection.request("GET", "/?" + urlencode(params), headers={
                "Accept": "application/json", "User-Agent": f"Buildschmiede Runbook/{BUILD_LABEL}",
            })
            response = connection.getresponse()
            status = response.status
            raw = response.read(MAX_OFFER_BYTES + 1)
        if status != 200:
            error = status_errors.get(status, "source_unavailable")
            if status == 503 and len(raw) <= MAX_OFFER_BYTES:
                details = json.loads(raw)
                if isinstance(details, dict) and details.get("code") == "bs_market_source_access":
                    error = "source_access"
            raise TradeOfferError(error)
        if len(raw) > MAX_OFFER_BYTES:
            raise TradeOfferError("source_unavailable")
        data = json.loads(raw)
    except TradeOfferError:
        raise
    except (OSError, HTTPException, ValueError, RecursionError) as error:
        raise TradeOfferError("source_unavailable") from error
    if not isinstance(data, dict) or data.get("league") != league:
        raise TradeOfferError("source_unavailable")
    records = data.get("offers")
    if not isinstance(records, list) or len(records) > OFFER_PAGE_SIZE:
        raise TradeOfferError("source_unavailable")
    next_cursor = data.get("nextCursor")
    if next_cursor is not None and (not isinstance(next_cursor, str) or not OFFER_CURSOR.fullmatch(next_cursor)):
        raise TradeOfferError("source_unavailable")
    offers = tuple(offer for record in records if (offer := _offer_record(record, league)))
    if records and not offers:
        raise TradeOfferError("source_unavailable")
    return TradeOfferPage(offers, next_cursor)
