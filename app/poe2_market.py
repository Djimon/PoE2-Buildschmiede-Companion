"""Compact market data from Buildschmiede's public market endpoint."""

from dataclasses import dataclass, field, replace
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import random
import re
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
from time import time
from urllib.parse import urlencode

from poe2_build_art import market_item_art_ref
from poe2_lexicon import FEATURED_TRADE_ITEMS
from poe2_lexicon import catalogue, lexicon_item_available
from poe2_overlay_lookup import CURRENCY_LEAGUES, item_league, item_scopes, make, search_text
from poe2_website_content import ContentError, MAX_BYTES, fetch
from poe2_files import replace_file


MARKET_URL = "https://buildschmiede.de/endgame-atlas/"
API_BASE = "https://buildschmiede.de/wp-json/buildschmiede/v1"
MARKET_ICON_PATH = re.compile(r"(?:shared-art/[a-z0-9_/-]+\.(?:png|webp)|"
                              r"modules/editor/art/gems/[a-z0-9_-]+\.webp)")
MARKET_TYPES = {
    "Currency": ("Währungen", "Currency", "Currency"),
    "Ritual": ("Omen", "Omens", "Omens"),
    "Fragments": ("Endgame-Fragmente", "Endgame Fragments", "Endgame Fragments"),
    "LineageSupportGems": ("Abstammungsgemmen", "Lineage Gems", "Lineage Gems"),
    "Runes": ("Runen", "Runes", "Runes"),
    "SoulCores": ("Seelenkerne", "Soul Cores", "Soul Cores"),
    "Essences": ("Essenzen", "Essences", "Essences"),
    "UncutGems": ("Ungeschnittene Gemmen", "Uncut Gems", "Uncut Gems"),
    "Abyss": ("Abgrund", "Abyss", "Abyss"),
    "Idols": ("Götzen", "Idols", "Idols"),
    "Expedition": ("Expedition", "Expedition", "Expedition"),
    "Delirium": ("Flüssige Emotionen", "Liquid Emotions", "Liquid Emotions"),
    "Breach": ("Katalysatoren", "Catalysts", "Catalysts"),
    "Verisium": ("Verisium", "Verisium", "Verisium"),
    "PrecursorTablets": ("Vorläufertafeln", "Precursor Tablets", "Precursor Tablets"),
    "UniqueTablets": ("Einzigartige Tafeln", "Unique Tablets", "Unique Tablets"),
}
MARKET_START_TYPES = ("Currency", "Ritual", "Fragments", "LineageSupportGems", "Runes")
TABLET_TYPES = {"PrecursorTablets", "UniqueTablets"}
MARKET_ICONS = {
    "Currency": "market_currency", "Ritual": "market_ritual",
    "Fragments": "market_endgame", "LineageSupportGems": "market_support",
    "Runes": "market_rune", "SoulCores": "market_soul_core", "Essences": "market_essence",
    "UncutGems": "market_uncut", "Abyss": "market_abyss", "Idols": "market_idol",
    "Expedition": "market_expedition", "Delirium": "market_delirium", "Breach": "market_catalyst",
    "Verisium": "market_verisium", "PrecursorTablets": "atlas_tablets", "UniqueTablets": "atlas_tablets",
}
MARKET_SEARCH_SCOPES = {
    "Currency": ("currency",),
    "Ritual": ("currency", "omen", "ritual"),
    "Fragments": ("currency", "fragment", "endgame"),
    "LineageSupportGems": ("skill", "support", "lineage"),
    "Runes": ("currency", "rune"),
    "SoulCores": ("currency", "soulcore"),
    "Essences": ("currency", "essence"),
    "UncutGems": ("currency", "uncut"),
    "Abyss": ("currency", "abyss"),
    "Idols": ("currency", "idol"),
    "Expedition": ("currency", "expedition"),
    "Delirium": ("currency", "delirium", "liquid-emotion"),
    "Breach": ("currency", "breach", "catalyst"),
    "Verisium": ("currency", "expedition", "verisium"),
    "PrecursorTablets": ("item", "tablet", "precursor-tablet", "endgame"),
    "UniqueTablets": ("item", "tablet", "unique", "unique-tablet", "endgame"),
}
FEATURED = {
    **FEATURED_TRADE_ITEMS,
    "Runes": (
        "Perfect Iron Rune", "Perfect Body Rune", "Perfect Glacial Rune", "Perfect Storm Rune",
        "Perfect Desert Rune", "Perfect Mind Rune", "Perfect Vision Rune", "Perfect Ward Rune",
        "Greater Iron Rune", "Greater Body Rune", "Aldur's Legacy", "Masterwork Rune",
    ),
    "SoulCores": (
        "Soul Core of Azcapa", "Soul Core of Tacati", "Soul Core of Tzamoto", "Soul Core of Opiloti",
        "Atziri's Soul Core of Alacrity", "Atziri's Soul Core of Devotion", "Atziri's Soul Core of Vitality",
        "Soul Core of Zalatl", "Soul Core of Citaqualotl", "Soul Core of Quipolatl",
    ),
    "Essences": (
        "Essence of Horror", "Essence of Hysteria", "Essence of Insanity", "Essence of Delirium",
        "Essence of the Abyss", "Essence of the Breach", "Perfect Essence of Electricity",
        "Perfect Essence of Sorcery", "Perfect Essence of Battle", "Perfect Essence of Haste",
    ),
    "UncutGems": (
        "Uncut Skill Gem (Level 20)", "Uncut Skill Gem (Level 19)", "Uncut Skill Gem (Level 18)",
        "Uncut Spirit Gem (Level 20)", "Uncut Spirit Gem (Level 19)", "Uncut Spirit Gem (Level 18)",
        "Uncut Support Gem (Level 5)", "Uncut Support Gem (Level 4)", "Uncut Support Gem (Level 3)",
    ),
    "Abyss": (
        "Omen of Light", "Omen of Abyssal Echoes", "Omen of the Liege", "Omen of the Sovereign",
        "Omen of the Blackblooded", "Omen of Putrefaction", "Omen of Dextral Necromancy",
        "Omen of Sinistral Necromancy", "Kulemak's Invitation", "Amanamu's Gaze",
        "Preserved Cranium", "Preserved Vertebrae", "Ancient Jawbone", "Ancient Rib", "Ancient Collarbone",
    ),
    "Idols": ("Idol of the Martyr", "Idol of the Pharisee", "Idol of the Sycophant", "Idol of Ralakesh",
              "Idol of Oak", "Idol of Maxarius", "Wolf Idol", "Stag Idol", "Ox Idol"),
    "Expedition": (
        "Expedition Logbook", "Olroth's Crest of the Sun", "Vorana's Crest of the Scythe",
        "Uhtred's Crest of the Chalice", "Medved's Crest of the Circle", "The Triskelion Reforged",
    ),
    "Delirium": (
        "Ancient Concentrated Liquid Fear", "Ancient Concentrated Liquid Isolation",
        "Ancient Concentrated Liquid Suffering", "Ancient Potent Liquid Contempt",
        "Ancient Potent Liquid Ferocity", "Ancient Potent Liquid Melancholy",
        "Concentrated Liquid Fear", "Concentrated Liquid Isolation", "Concentrated Liquid Suffering",
    ),
    "Breach": (
        "Refined Adaptive Catalyst", "Refined Carapace Catalyst", "Refined Flesh Catalyst",
        "Refined Neural Catalyst", "Refined Xoph's Catalyst", "Refined Tul's Catalyst",
        "Refined Esh's Catalyst", "Refined Uul-Netol's Catalyst", "Adaptive Catalyst",
    ),
    "Verisium": (
        "Exceptional Verisium", "Liquid Verisium", "Verisium", "Revered Starlit Ore", "Venerable Starlit Ore",
        "Transcendent Alloy", "The Runefather's Alloy", "The Runebinder's Alloy", "Perfect Flux",
    ),
    "PrecursorTablets": (),
    "UniqueTablets": (),
}
MARKET_FAMILIES = {"SoulCores": "Soul Cores", "UncutGems": "Uncut Gems", "Verisium": "Expedition"}
MARKET_UNITS = {
    "Divine Orb": "Göttliche Sphäre",
    "Exalted Orb": "Erhabene Sphäre",
    "Chaos Orb": "Chaossphäre",
    "Orb of Annulment": "Sphäre der Annullierung",
}
EXTRA_MARKET_UNITS = ("Chaos Orb", "Orb of Annulment")
REFRESH_SECONDS = 3600
HISTORY_SECONDS = 7 * 24 * REFRESH_SECONDS
HISTORY_INTERVAL = 4 * REFRESH_SECONDS
# Without any saved prices: five minutes between tries, spread by up to a minute per Runbook, so that many
# Runbooks on a new league do not ask the website together while it has no data yet.
EMPTY_RETRY_SECONDS = 300 + random.randrange(60)
MANUAL_RETRY_SECONDS = 15
PAGE_SIZE = 96
DEFAULT_ITEMS = 12


@dataclass(frozen=True)
class MarketLeague:
    id: str
    name: str


FALLBACK_LEAGUES = (
    MarketLeague("Conquerors of Wraeclast", "Conquerors of Wraeclast"),
    MarketLeague("HC Conquerors of Wraeclast", "HC Conquerors of Wraeclast"),
    MarketLeague("Standard", "Standard"),
    MarketLeague("Hardcore", "Hardcore"),
)


def market_active_league(available):
    for league in available or ():
        ident = league.id.casefold()
        if ident not in ("runes of aldur", "standard", "hardcore") and not ident.startswith(("hc ", "hardcore ")):
            return league
    return None


def market_league_options(available):
    leagues = available or FALLBACK_LEAGUES
    active = market_active_league(leagues)
    options = []
    if active:
        options.append(MarketLeague("", f"{active.name} · Softcore"))
        hardcore_ids = {f"{prefix} {active.id.casefold()}" for prefix in ("hc", "hardcore")}
        hardcore = next((league for league in leagues if league.id.casefold() in hardcore_ids), None)
        if hardcore:
            options.append(MarketLeague(hardcore.id, f"{active.name} · Hardcore"))
    return (*options, MarketLeague("Standard", "Standard · Softcore"), MarketLeague("Hardcore", "Standard · Hardcore"))


def market_league_matrix(leagues):
    """Pair the original selection IDs under each league label."""
    current_name = next((league.name.removesuffix(" · Softcore") for league in leagues if not league.id), None)
    groups = {}
    for league in leagues:
        ident = league.id.casefold()
        label = league.name.removesuffix(" · Softcore").removesuffix(" · Hardcore")
        prefix, _, suffix = ident.partition(" ")
        hardcore = ident == "hardcore" or prefix in ("hc", "hardcore")
        if ident in ("standard", "hardcore"):
            key, label = ("standard",), "Standard"
        elif not ident or (label == current_name and league.name.endswith(" · Hardcore")):
            key = ("current",)
        else:
            key = ("league", suffix if hardcore else ident)
            if hardcore and label.casefold().startswith(("hc ", "hardcore ")):
                label = label.split(" ", 1)[1]
        column = 2 if hardcore else 1
        group = groups.setdefault(key, [label, None, None])
        if group[column] is not None:
            group = groups.setdefault(("alias", league.id), [label, None, None])
        group[column] = league
        if not hardcore:
            group[0] = label
    standard = groups.pop(("standard",), None)
    rows = list(groups.values())
    if standard is not None:
        rows.append(standard)
    return tuple(tuple(row) for row in rows)


def market_url(language, category, league):
    query = {"sprache": language, "marketType": category}
    if league:
        query["marketLeague"] = league
    return f"{MARKET_URL}?{urlencode(query)}#atlas-marktpreise"

@dataclass(frozen=True)
class MarketPricePoint:
    timestamp: int
    value: float
    unit: str
    rates: tuple[tuple[str, float], ...]

    def quote(self, unit):
        rate = 1 if unit == self.unit else dict(self.rates).get(unit)
        return self.value / rate if rate else None


@dataclass(frozen=True)
class MarketRow:
    id: str
    name: str
    name_de: str
    value: float | None
    volume: float = 0
    variant: str = ""
    historical: bool = False
    icon: str = ""
    history: tuple[MarketPricePoint, ...] = field(default=(), hash=False)

    def label(self, language):
        name = self.name_de if language == "de" else self.name
        return f"{name} · {self.variant}" if self.variant else name

    def trend(self, unit):
        return tuple((point.timestamp, quote) for point in self.history
                     if (quote := point.quote(unit)) is not None)


@dataclass(frozen=True)
class MarketSnapshot:
    league: str
    timestamp: int
    rate_timestamp: int
    unit: str
    rates: tuple[tuple[str, float], ...]
    rows: tuple[MarketRow, ...]
    league_id: str = ""

    def rate(self, unit):
        return 1 if unit == self.unit else dict(self.rates).get(unit)

    def quote(self, row, unit):
        rate = self.rate(unit)
        return row.value / rate if rate and row.value is not None else None

    def reference_rates(self, unit):
        basis = self.rate(unit)
        if basis is None:
            return ()
        return tuple((target, basis / rate) for target in MARKET_UNITS
                     if target != unit and (rate := self.rate(target)) is not None)


@dataclass(frozen=True)
class MarketState:
    snapshot: MarketSnapshot | None = None
    status: str = "unavailable"


def _refresh_due(checked, snapshot, now):
    interval = REFRESH_SECONDS if snapshot is not None else EMPTY_RETRY_SECONDS
    return not 0 <= now - checked < interval


def _leagues_refresh_due(checked, catalogue, now):
    # At a league launch the list can briefly hold only Standard; ask again within minutes, not after an hour.
    return _refresh_due(checked, catalogue if market_active_league(catalogue) else None, now)


def _number(value, minimum=0, maximum=1e12):
    return type(value) in (int, float) and minimum <= value <= maximum


def _timestamp(value):
    return type(value) is int and 946684800 <= value <= 4102444799


def _name(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160


def validate_snapshot(data, *, expected_league="", category=""):
    if not isinstance(data, dict) or data.get("available") is not True:
        raise ContentError("Market data is unavailable")
    league, timestamp, unit = data.get("league"), data.get("time"), data.get("unit")
    if not _name(league) or not _timestamp(timestamp) or not isinstance(unit, str) or unit not in MARKET_UNITS:
        raise ContentError("Invalid market snapshot")
    league_id = data.get("leagueId", league)
    if not _name(league_id) or (expected_league and league_id != expected_league):
        raise ContentError("Wrong league in market snapshot")
    rates, rows = data.get("rates"), data.get("rows")
    rate_time = data.get("rateTime")
    if not isinstance(rates, dict) or not isinstance(rows, list) or len(rows) > 3000:
        raise ContentError("Invalid market rates or rows")
    rates_fresh = _timestamp(rate_time) and abs(timestamp - rate_time) <= REFRESH_SECONDS
    rates = tuple((name, rates[name]) for name in MARKET_UNITS
                  if rates_fresh and _number(rates.get(name), 1e-12))
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        ident, name, german, amount = (row.get(field) for field in ("id", "name", "nameDe", "value"))
        if type(ident) is int and 0 <= ident <= 1e12:
            ident = str(ident)
        if not _name(ident) or ident in seen or not _name(name) or not _number(amount):
            continue
        seen.add(ident)
        volume = row.get("volume")
        if not _number(volume):
            volume = row.get("listings")
        variant = row.get("variant")
        icon = row.get("icon")
        if not isinstance(icon, str) or not MARKET_ICON_PATH.fullmatch(icon):
            icon = ""
        result.append(MarketRow(ident, name.strip(), german.strip() if _name(german) else name.strip(), amount,
                                volume if _number(volume) else 0, variant.strip() if _name(variant) else "",
                                bool(row.get("lastSeen")), icon))
    if rows and not result:
        raise ContentError("No valid market prices")
    snapshot = MarketSnapshot(league.strip(), timestamp, rate_time if rates_fresh else timestamp,
                              unit, rates, tuple(result), league_id)
    return _add_currency_rates(snapshot, snapshot) if category == "Currency" else snapshot


def _add_currency_rates(snapshot, currency):
    if snapshot.league_id != currency.league_id or abs(snapshot.timestamp - currency.timestamp) > REFRESH_SECONDS:
        return snapshot
    required = {snapshot.unit, *EXTRA_MARKET_UNITS}
    prices = dict(currency.rates)
    prices[currency.unit] = 1
    for row in currency.rows:
        if row.name in required and not row.variant and not row.historical and _number(row.value, 1e-12):
            prices.setdefault(row.name, row.value)
    basis = prices.get(snapshot.unit)
    if basis is None:
        return snapshot
    added = []
    for unit in EXTRA_MARKET_UNITS:
        if snapshot.rate(unit) is None and unit in prices:
            rate = prices[unit] / basis
            if _number(rate, 1e-12):
                added.append((unit, rate))
    if not added:
        return snapshot
    return replace(snapshot, rate_timestamp=currency.timestamp, rates=(*snapshot.rates, *added))


def validate_leagues(data):
    options = data.get("leagues") if isinstance(data, dict) else None
    if not isinstance(options, list) or not 1 <= len(options) <= 30:
        raise ContentError("Invalid market league list")
    result = {}
    for row in options:
        if not isinstance(row, dict) or not _name(row.get("id")) or not _name(row.get("name")):
            raise ContentError("Invalid market league")
        league = MarketLeague(row["id"].strip(), row["name"].strip())
        if league.id not in result:
            result[league.id] = league
    if next(iter(result)).casefold().startswith(("hc ", "hardcore")):
        raise ContentError("Invalid current Softcore league")
    return tuple(result.values())


def matching_rows(rows, query):
    if not query.strip():
        return rows
    query = search_text(query)
    if not query:
        return ()
    matches = []
    for row in rows:
        names = (search_text(row.label("en")), search_text(row.label("de")), search_text(row.id))
        if any(query in name or all(term in name for term in query.split()) for name in names):
            matches.append((query not in names, row))
    return tuple(row for _, row in sorted(matches, key=lambda match: match[0]))


@lru_cache(maxsize=1)
def _market_catalogue():
    data = catalogue()
    items = (item for item in data["items"] if item.get("kind") in {"currency", "tablet"}
             and lexicon_item_available(item))
    gems = (item for item in data["supports"].values() if "Lineage" in item.get("tags", "").split(", "))
    return {search_text(item["name"]): item for item in (*items, *gems)}


def market_unit_art(name, *, source=""):
    key = search_text(name)
    if artwork := market_item_art_ref(key, source):
        return artwork
    item = _market_catalogue().get(key, {})
    return item.get("imageLocal") or item.get("icon", "")


def market_art(row):
    return market_unit_art(row.name, source=row.icon)


def _abyss_omen(name):
    return name.startswith("omen of ") and _market_catalogue().get(name, {}).get("currencyFamily") == "Abyss"


def _with_abyss_omens(abyss, omens):
    if abyss is None or omens is None or abyss.league_id != omens.league_id:
        return abyss
    if abs(abyss.timestamp - omens.timestamp) > REFRESH_SECONDS:
        return abyss
    names = {search_text(row.name) for row in abyss.rows}
    additions = []
    for row in omens.rows:
        name = search_text(row.name)
        if name in names or not _abyss_omen(name):
            continue
        price = omens.quote(row, abyss.unit)
        if price is None and (rate := abyss.rate(omens.unit)) is not None:
            price = row.value * rate if row.value is not None else None
        if price is not None:
            additions.append(replace(row, value=price))
            names.add(name)
    return replace(abyss, rows=(*abyss.rows, *additions)) if additions else abyss


def _offline_rows(category, highlights):
    for name, item in _market_catalogue().items():
        if item.get("kind") == "tablet" and category != "PrecursorTablets":
            continue
        family = item.get("currencyFamily")
        is_verisium = family == "Expedition" and any(term in name.split() for term in ("verisium", "alloy", "flux", "ore"))
        include = (
            name in highlights
            or (category == "Ritual" and name.startswith("omen of "))
            or (category == "Verisium" and is_verisium)
            or (category != "Verisium" and MARKET_FAMILIES.get(category, category) == family
                and (category != "Expedition" or not is_verisium))
            or (category == "LineageSupportGems" and family is None)
            or (category == "PrecursorTablets" and item.get("kind") == "tablet")
        )
        if include:
            ident = item.get("currencyId", name)
            yield MarketRow(ident, item["name"], item.get("de") or item["name"], None)


@lru_cache(maxsize=1)
def _market_category_index():
    index = {}
    for category in MARKET_TYPES:
        highlights = {search_text(name) for name in FEATURED[category]}
        for row in _offline_rows(category, highlights):
            name = search_text(row.name)
            # The Omens market lists only Omens, even though other Ritual items share the family.
            if category != "Ritual" or name.startswith("omen of "):
                index.setdefault(name, category)
    return index


def market_category_for(name):
    """Market category that lists the item, or an empty string for items without a market price."""
    return _market_category_index().get(search_text(name or ""), "")


def market_rows(category, snapshot, query, *, show_all=False):
    priority = {search_text(name): rank for rank, name in enumerate(FEATURED[category])}
    known = {(row.id if category in TABLET_TYPES else search_text(row.name)): row
             for row in snapshot.rows} if snapshot else {}
    offline = not known
    if offline or category in {"Abyss", "Fragments"}:
        for row in _offline_rows(category, priority):
            name = search_text(row.name)
            if offline or (category == "Fragments" and name in priority) or (category == "Abyss" and _abyss_omen(name)):
                known.setdefault(name, row)
    if category == "Ritual":
        known = {name: row for name, row in known.items() if name.startswith("omen of ")}
    ranked = sorted(known.values(), key=lambda row: (
        priority.get(search_text(row.name), len(priority)), -row.volume, row.name.casefold()
    ))
    if query.strip():
        return matching_rows(ranked, query)
    if not show_all:
        featured = [row for row in ranked if search_text(row.name) in priority]
        if category == "Abyss":
            ranked = ranked[:max(DEFAULT_ITEMS, len(featured))]
        else:
            ranked = featured or ranked[:DEFAULT_ITEMS]
    return tuple(ranked)


def market_category_league(category):
    # The Omens market groups items from several sources, including the Abyss.
    return "" if category == "Ritual" else CURRENCY_LEAGUES.get(MARKET_FAMILIES.get(category, category), "")


def format_price(value, language, unit="Divine Orb"):
    """Market prices use German separators in all interface languages."""
    if value is None:
        return "—"
    whole = unit in {"Exalted Orb", "Chaos Orb"}
    rounded = Decimal(str(value)).quantize(Decimal("1" if whole else "0.1"), rounding=ROUND_HALF_UP)
    if not rounded:
        return ("<1" if whole else "<0,1") if value > 0 else "0"
    return f"{rounded:,}".removesuffix(".0").translate(str.maketrans(",.", ".,"))


@lru_cache(maxsize=64)
def market_search_entries(category, snapshot, language):
    prefix = "Price" if language == "en" else "Preis"
    records = _market_catalogue()
    category_league = market_category_league(category)
    entries = []
    for row in market_rows(category, snapshot, "", show_all=True):
        english, german = row.label("en"), row.label("de")
        scopes = set(MARKET_SEARCH_SCOPES[category])
        record = records.get(search_text(row.name), {})
        if record.get("kind") == "currency" or (record.get("kind") == "tablet" and category == "PrecursorTablets"):
            scopes.update(item_scopes(record["kind"], record, complete=True))
        league = item_league(record.get("kind"), record) if record else category_league
        entries.append(make("market", f"{prefix} · {row.label(language)}", (category, english),
                            aliases=(german, english, record.get("de"), f"Marktpreis {german}", f"price {english}"),
                            favorite_ref=("market", category, row.id), scopes=scopes, artwork=market_art(row), league=league))
    return tuple(entries)


class MarketStore:
    """Fetch and cache market prices independently for each league and category."""

    def __init__(self, directory):
        self.directory = Path(directory) / "website" / "market"
        self.lock = Lock()
        self.history_lock = Lock()
        self.states = {}
        self.checked = {}
        self.pending = set()
        self.manual_checked = {}
        self.league_catalogue = None
        self.leagues_checked = None
        self.leagues_pending = False
        self.leagues_manual_checked = None

    def search_entries(self, language, league):
        # A global search uses the league's already loaded quotes and the offline catalogue.
        with self.lock:
            options = market_league_options(self.league_catalogue)
            if league not in {option.id for option in options}:
                league = ""
            if not league and self.league_catalogue:
                active = market_active_league(self.league_catalogue)
                league = active.id if active else "Standard"
            snapshots = {}
            for category in MARKET_TYPES:
                state = self.states.get((category, league)) or self.states.get((category, ""))
                snapshot = state.snapshot if state else None
                if snapshot and (snapshot.league_id == league if league else
                                 market_active_league((MarketLeague(snapshot.league_id, snapshot.league),))):
                    snapshots[category] = snapshot
        snapshots["Abyss"] = _with_abyss_omens(snapshots.get("Abyss"), snapshots.get("Ritual"))
        for category in MARKET_TYPES:
            yield from market_search_entries(category, snapshots.get(category), language)

    def get(self, category, *, online, league="", current=False, refresh=False, unit=""):
        if category not in MARKET_TYPES:
            raise ValueError("Unknown market category")
        if league and not _name(league):
            raise ValueError("Invalid market league")
        key = (category, league)
        with self.lock:
            state = self.states.get(key)
            if current and league:
                default_key = (category, "")
                default = self.states.get(default_key)
                if state is None and default and default.snapshot and default.snapshot.league_id == league:
                    state = default
                    if default_key not in self.pending:
                        self.states[key] = state
                        self.checked[key] = self.checked.get(default_key, 0)
                        if default_key in self.manual_checked:
                            self.manual_checked[key] = self.manual_checked[default_key]
                if default_key in self.pending:
                    return MarketState(state.snapshot if state else None, "loading")
            now = time()
            last_manual = self.manual_checked.get(key)
            manual = refresh and (last_manual is None or not 0 <= now - last_manual < MANUAL_RETRY_SECONDS)
            if key not in self.pending and (manual or state is None
                    or online and _refresh_due(self.checked.get(key, 0), state.snapshot, now)):
                self.pending.add(key)
                if manual:
                    self.manual_checked[key] = now
                Thread(target=self._load, args=(category, league, online, current, manual),
                       name=f"market-{category}", daemon=True).start()
            if key in self.pending:
                state = MarketState(state.snapshot if state else None, "loading")
        snapshot = state.snapshot if state else None
        if category != "Currency" and snapshot:
            needs_rate = unit in EXTRA_MARKET_UNITS and snapshot.rate(unit) is None
            if needs_rate:
                currency = self.get("Currency", online=online, league=snapshot.league_id, refresh=refresh)
            else:
                with self.lock:
                    currency = self.states.get(("Currency", snapshot.league_id)) or self.states.get(("Currency", ""))
            if currency and currency.snapshot:
                state = replace(state, snapshot=_add_currency_rates(snapshot, currency.snapshot))
            if needs_rate and currency.status == "loading" and state.snapshot.rate(unit) is None:
                state = replace(state, status="loading")
        if category == "Abyss" and snapshot:
            omens = self.get("Ritual", online=online, league=snapshot.league_id, current=current, refresh=refresh)
            snapshot = _with_abyss_omens(state.snapshot, omens.snapshot)
            state = replace(state, snapshot=snapshot, status="loading" if omens.status == "loading" else state.status)
        return state

    def get_leagues(self, *, online, refresh=False):
        with self.lock:
            now = time()
            last_manual = self.leagues_manual_checked
            manual = refresh and (last_manual is None or not 0 <= now - last_manual < MANUAL_RETRY_SECONDS)
            if not self.leagues_pending and (manual or self.leagues_checked is None or online
                    and _leagues_refresh_due(self.leagues_checked, self.league_catalogue, now)):
                self.leagues_pending = True
                if manual:
                    self.leagues_manual_checked = now
                Thread(target=self._load_leagues, args=(online, manual), name="market-leagues", daemon=True).start()
            return self.league_catalogue

    def _read(self, path, validate):
        try:
            with path.open("rb") as cached:
                raw = cached.read(MAX_BYTES + 1024)
            envelope = json.loads(raw)
            if not isinstance(envelope, dict):
                raise ContentError("Invalid market cache")
            checked = envelope.get("checked")
            payload = envelope.get("payload")
            snapshot = validate(payload) if payload is not None else None
            return checked if _number(checked) else 0, payload, snapshot, envelope.get("fallback") is True
        except (OSError, ValueError):
            return 0, None, None, False

    def _write(self, path, checked, payload, fallback):
        temporary = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump({"checked": checked, "payload": payload, "fallback": fallback}, stream,
                          ensure_ascii=False, separators=(",", ":"))
            replace_file(temporary, path)
        except OSError:
            if temporary:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def _attach_history(self, category, snapshot, previous):
        league = sha256(snapshot.league_id.encode()).hexdigest()
        path = self.directory / f"{category}-{league}-history.json"
        cutoff = snapshot.timestamp - HISTORY_SECONDS
        with self.history_lock:
            _, stored, samples, _ = self._read(path, lambda payload: payload if isinstance(payload, list) else [])
            samples = {sample[0]: sample for sample in samples or ()
                       if isinstance(sample, list) and len(sample) == 4 and _timestamp(sample[0])
                       and sample[0] >= cutoff and isinstance(sample[1], str) and sample[1] in MARKET_UNITS
                       and isinstance(sample[2], dict) and isinstance(sample[3], dict)}
            for source in (previous, snapshot):
                if source is not None and source.league_id == snapshot.league_id and source.timestamp >= cutoff:
                    prices = {row.id: row.value for row in source.rows if row.value is not None and not row.historical}
                    if prices:
                        samples[source.timestamp] = [source.timestamp, source.unit, dict(source.rates), prices]
            ordered = sorted(samples.values(), key=lambda sample: sample[0])
            if ordered:
                # Four-hour samples plus the latest two retain the start of a new history at hourly resolution.
                newest = ordered[-1][0]
                buckets = {sample[0] // HISTORY_INTERVAL: sample for sample in ordered[:-2]
                           if sample[0] >= newest - HISTORY_SECONDS}
                ordered = [*buckets.values(), *ordered[-2:]]
            if ordered and ordered != stored:
                self._write(path, snapshot.timestamp, ordered, False)

        by_item = {}
        visible_ids = {row.id for row in snapshot.rows}
        for timestamp, unit, stored_rates, prices in ordered:
            if timestamp > snapshot.timestamp:
                continue
            rates = tuple((name, stored_rates[name]) for name in MARKET_UNITS
                          if _number(stored_rates.get(name), 1e-12))
            for ident in visible_ids & prices.keys():
                amount = prices[ident]
                if _number(amount):
                    by_item.setdefault(ident, []).append(MarketPricePoint(timestamp, amount, unit, rates))
        return replace(snapshot, rows=tuple(replace(row, history=tuple(by_item.get(row.id, ())))
                                            for row in snapshot.rows))

    def _load_leagues(self, online, manual):
        path = self.directory / "leagues.json"
        checked, payload, catalogue, fallback = self._read(path, validate_leagues)
        with self.lock:
            if self.league_catalogue is not None and (catalogue is None or (self.leagues_checked or 0) > checked):
                catalogue, payload = self.league_catalogue, None
            checked = max(checked, self.leagues_checked or 0)
            self.league_catalogue = catalogue
        try:
            now = time()
            if online and (manual or _leagues_refresh_due(checked, catalogue, now)):
                checked = now
                try:
                    fresh = fetch("market-leagues", base=API_BASE)
                    catalogue = validate_leagues(fresh)
                except (OSError, HTTPException, ValueError):
                    fallback = True
                else:
                    payload, fallback = fresh, False
                if payload is not None or catalogue is None:
                    self._write(path, checked, payload, fallback)
        finally:
            with self.lock:
                self.leagues_checked = checked
                self.league_catalogue = catalogue
                self.leagues_pending = False

    def _load(self, category, league, online, current, manual):
        key = (category, league)
        legacy_path = self.directory / f"{category}.json"
        suffix = sha256(league.encode()).hexdigest() if league else ""
        path = self.directory / f"{category}-{suffix}.json" if league else legacy_path

        def validate(payload):
            return validate_snapshot(payload, expected_league=league, category=category)

        checked, payload, snapshot, fallback = self._read(path, validate)
        if league:
            legacy_checked, legacy_payload, legacy_snapshot, legacy_fallback = self._read(legacy_path, validate)
            if legacy_snapshot and (snapshot is None or legacy_snapshot.timestamp > snapshot.timestamp):
                checked = max(checked, legacy_checked)
                payload, snapshot, fallback = legacy_payload, legacy_snapshot, legacy_fallback
        with self.lock:
            previous = self.states.get(key)
            checked = max(checked, self.checked.get(key, 0))
            if previous and previous.snapshot and (snapshot is None
                    or previous.snapshot.league_id == snapshot.league_id and previous.snapshot.timestamp > snapshot.timestamp):
                payload, snapshot, fallback = None, previous.snapshot, previous.status == "cached"
            elif previous and previous.snapshot and snapshot and previous.snapshot.league_id == snapshot.league_id and (
                    previous.snapshot.timestamp == snapshot.timestamp):
                snapshot = previous.snapshot
            self.states[key] = MarketState(snapshot, "loading")
        previous_snapshot = snapshot
        try:
            now = time()
            if online and (manual or _refresh_due(checked, snapshot, now)):
                checked = now
                try:
                    params = {"type": category}
                    if league and not current:
                        params["league"] = league
                    fresh = fetch("market?" + urlencode(params), base=API_BASE)
                    validated = validate(fresh)
                    if snapshot and validated.league_id == snapshot.league_id:
                        if validated.timestamp < snapshot.timestamp or (snapshot.rows and not validated.rows):
                            raise ContentError("Market snapshot has no newer prices")
                    payload, snapshot, fallback = fresh, validated, False
                except (OSError, HTTPException, ValueError):
                    fallback = True
                if payload is not None or snapshot is None:
                    self._write(path, checked, payload, fallback)
        finally:
            if snapshot is not None:
                snapshot = self._attach_history(category, snapshot, previous_snapshot)
            status = ("cached" if fallback else "ready") if snapshot is not None else "unavailable"
            with self.lock:
                self.states[key] = MarketState(snapshot, status)
                self.checked[key] = checked
                self.pending.discard(key)
