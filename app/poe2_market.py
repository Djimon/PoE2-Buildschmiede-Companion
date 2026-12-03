"""Compact market data from Buildschmiede's public market endpoint."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
from time import time
from urllib.parse import urlencode

from poe2_lexicon import FEATURED_TRADE_ITEMS
from poe2_lexicon import catalogue, lexicon_item_available
from poe2_overlay_lookup import make, search_text
from poe2_website_content import ContentError, MAX_BYTES, fetch
from poe2_files import replace_file


MARKET_URL = "https://buildschmiede.de/endgame-atlas/"
API_BASE = "https://buildschmiede.de/wp-json/buildschmiede/v1"
MARKET_TYPES = {
    "Currency": ("Währungen", "Currency", "Currency"),
    "Ritual": ("Omen", "Omens", "Omens"),
    "Fragments": ("Endgame", "Endgame", "Endgame"),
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
        "Omen of Light", "Omen of Abyssal Echoes", "Kulemak's Invitation", "Amanamu's Gaze",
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
}
REFRESH_SECONDS = 3600
EMPTY_RETRY_SECONDS = 60
MANUAL_RETRY_SECONDS = 15
PAGE_SIZE = 96
DEFAULT_ITEMS = 12


@dataclass(frozen=True)
class MarketLeague:
    id: str
    name: str


FALLBACK_LEAGUES = (
    MarketLeague("Forbidden Rites", "Forbidden Rites"),
    MarketLeague("HC Forbidden Rites", "HC Forbidden Rites"),
    MarketLeague("Standard", "Standard"),
    MarketLeague("Hardcore", "Hardcore"),
)


def market_league_options(available, language, *, selected=""):
    active, *remaining = available or FALLBACK_LEAGUES
    english = language == "en"
    current_name = "Current league" if english else "Aktuelle Liga"
    softcore = f"{active.name if available else current_name} · Softcore"
    current_hardcore = next((league for league in remaining if league.id.casefold() == f"hc {active.id.casefold()}"), None)
    leagues = {league.id: league for league in remaining}
    result = [MarketLeague("", softcore)]
    if current_hardcore:
        result.append(MarketLeague(current_hardcore.id, f"{active.name if available else current_name} · Hardcore"))
    for ident, mode in (("Standard", "Softcore"), ("Hardcore", "Hardcore")):
        result.append(MarketLeague(ident, f"Standard · {mode}"))
    listed = {league.id for league in result}
    result.extend(league for ident, league in leagues.items() if ident not in listed)
    if selected and not any(league.id == selected for league in result):
        result.append(MarketLeague(selected, selected))
    return tuple(result)


def market_url(language, category, league):
    query = {"sprache": language, "marketType": category}
    if league:
        query["marketLeague"] = league
    return f"{MARKET_URL}?{urlencode(query)}#atlas-marktpreise"

@dataclass(frozen=True)
class MarketRow:
    id: str
    name: str
    name_de: str
    value: float | None
    volume: float = 0
    variant: str = ""

    def label(self, language):
        name = self.name_de if language == "de" else self.name
        return f"{name} · {self.variant}" if self.variant else name


@dataclass(frozen=True)
class MarketSnapshot:
    league: str
    timestamp: int
    rate_timestamp: int
    unit: str
    rates: tuple[tuple[str, float], ...]
    rows: tuple[MarketRow, ...]

    def quote(self, row, unit):
        rate = 1 if unit == self.unit else dict(self.rates).get(unit)
        return row.value / rate if rate and row.value is not None else None


@dataclass(frozen=True)
class MarketState:
    snapshot: MarketSnapshot | None = None
    status: str = "unavailable"


def _refresh_due(checked, snapshot, now):
    interval = REFRESH_SECONDS if snapshot is not None else EMPTY_RETRY_SECONDS
    return not 0 <= now - checked < interval


def _number(value, minimum=0, maximum=1e12):
    return type(value) in (int, float) and minimum <= value <= maximum


def _timestamp(value):
    return type(value) is int and 946684800 <= value <= 4102444799


def _name(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160


def validate_snapshot(data, *, expected_league=""):
    if not isinstance(data, dict) or data.get("available") is not True:
        raise ContentError("Market data is unavailable")
    league, timestamp, unit = data.get("league"), data.get("time"), data.get("unit")
    if not _name(league) or not _timestamp(timestamp) or not isinstance(unit, str) or unit not in MARKET_UNITS:
        raise ContentError("Invalid market snapshot")
    if expected_league and data.get("leagueId", league) != expected_league:
        raise ContentError("Wrong league in market snapshot")
    rates, rows = data.get("rates"), data.get("rows")
    rate_time = data.get("rateTime")
    if not isinstance(rates, dict) or not isinstance(rows, list) or len(rows) > 3000:
        raise ContentError("Invalid market rates or rows")
    rates = tuple((name, rates[name]) for name in MARKET_UNITS
                  if _timestamp(rate_time) and _number(rates.get(name), 1e-12))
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
        result.append(MarketRow(ident, name.strip(), german.strip() if _name(german) else name.strip(), amount,
                                volume if _number(volume) else 0, variant.strip() if _name(variant) else ""))
    if rows and not result:
        raise ContentError("No valid market prices")
    return MarketSnapshot(league.strip(), timestamp, rate_time if _timestamp(rate_time) else timestamp,
                          unit, rates, tuple(result))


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
    currencies = (item for item in data["items"] if item.get("kind") == "currency"
                  and lexicon_item_available(item))
    gems = (item for item in data["supports"].values() if "Lineage" in item.get("tags", "").split(", "))
    return {search_text(item["name"]): item for item in (*currencies, *gems)}


def market_art(row):
    item = _market_catalogue().get(search_text(row.name), {})
    return item.get("imageLocal") or item.get("icon", "")


def _offline_rows(category, highlights):
    for name, item in _market_catalogue().items():
        family = item.get("currencyFamily")
        is_verisium = family == "Expedition" and any(term in name.split() for term in ("verisium", "alloy", "flux", "ore"))
        include = (
            name in highlights
            or (category == "Ritual" and name.startswith("omen of "))
            or (category == "Verisium" and is_verisium)
            or (category != "Verisium" and MARKET_FAMILIES.get(category, category) == family
                and (category != "Expedition" or not is_verisium))
            or (category == "LineageSupportGems" and family is None)
        )
        if include:
            ident = item.get("currencyId", name)
            yield MarketRow(ident, item["name"], item.get("de") or item["name"], None)


def market_rows(category, snapshot, query, *, show_all=False):
    priority = {search_text(name): rank for rank, name in enumerate(FEATURED[category])}
    known = {(row.id if category in TABLET_TYPES else search_text(row.name)): row
             for row in snapshot.rows} if snapshot else {}
    if not known or category == "Fragments":
        for row in _offline_rows(category, priority):
            name = search_text(row.name)
            if snapshot is None or not snapshot.rows or name in priority:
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
        ranked = featured or ranked[:DEFAULT_ITEMS]
    return tuple(ranked)


def format_price(value, language, unit="Divine Orb"):
    if value is None:
        return "—"
    digits = 0 if unit == "Exalted Orb" else 2
    number = f"{value:,.{digits}f}"
    if value > 0 and number in {"0", "0.00"}:
        number = "<1" if digits == 0 else "<0.01"
    elif digits:
        number = number.rstrip("0").rstrip(".")
    return number.translate(str.maketrans(",.", ".,")) if language != "en" else number


@lru_cache(maxsize=64)
def market_search_entries(category, snapshot, language):
    prefix = "Price" if language == "en" else "Preis"
    return tuple(
        make("market", f"{prefix} · {row.label(language)}", (category, row.label("en")),
             aliases=(row.label("de"), row.label("en"), f"Marktpreis {row.label('de')}", f"price {row.label('en')}"),
             favorite_ref=("market", category, row.id))
        for row in market_rows(category, snapshot, "", show_all=True)
    )


class MarketStore:
    """Fetch and cache market prices independently for each league and category."""

    def __init__(self, directory):
        self.directory = Path(directory) / "website" / "market"
        self.lock = Lock()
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
            if not league and self.league_catalogue:
                league = self.league_catalogue[0].id
            snapshots = {}
            for category in MARKET_TYPES:
                state = self.states.get((category, league)) or self.states.get((category, ""))
                if state and state.snapshot and (not league or state.snapshot.league == league):
                    snapshots[category] = state.snapshot
        for category in MARKET_TYPES:
            yield from market_search_entries(category, snapshots.get(category), language)

    def get(self, category, *, online, league="", current=False, refresh=False):
        if category not in MARKET_TYPES:
            raise ValueError("Unknown market category")
        if league and not _name(league):
            raise ValueError("Invalid market league")
        key = (category, league)
        with self.lock:
            state = self.states.get(key)
            if current and league and (category, "") in self.pending:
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
                return MarketState(state.snapshot if state else None, "loading")
            return state

    def get_leagues(self, *, online, refresh=False):
        with self.lock:
            now = time()
            last_manual = self.leagues_manual_checked
            manual = refresh and (last_manual is None or not 0 <= now - last_manual < MANUAL_RETRY_SECONDS)
            if not self.leagues_pending and (manual or self.leagues_checked is None or online
                    and _refresh_due(self.leagues_checked, self.league_catalogue, now)):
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
            if online and (manual or _refresh_due(checked, catalogue, now)):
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
            return validate_snapshot(payload, expected_league=league)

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
                    or previous.snapshot.league == snapshot.league and previous.snapshot.timestamp > snapshot.timestamp):
                payload, snapshot, fallback = None, previous.snapshot, previous.status == "cached"
            self.states[key] = MarketState(snapshot, "loading")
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
                    if snapshot and validated.league == snapshot.league:
                        if validated.timestamp < snapshot.timestamp or (snapshot.rows and not validated.rows):
                            raise ContentError("Market snapshot has no newer prices")
                    payload, snapshot, fallback = fresh, validated, False
                except (OSError, HTTPException, ValueError):
                    fallback = True
                if payload is not None or snapshot is None:
                    self._write(path, checked, payload, fallback)
        finally:
            status = ("cached" if fallback else "ready") if snapshot is not None else "unavailable"
            with self.lock:
                self.states[key] = MarketState(snapshot, status)
                self.checked[key] = checked
                self.pending.discard(key)
