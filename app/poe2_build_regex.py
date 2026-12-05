"""One search text for the in-game stash and vendor search (Ctrl+F) from a build phase's planned items.

Every searchable modifier of every planned item in the phase is joined with "or": at the vendor or in the stash,
anything with at least one of them lights up. Only the modifiers count, so each one is reduced to the shortest
regex that matches it but no other modifier, no common item line and no base or unique name. Like poe2.re, a piece
may be two short parts joined by ".*", and pieces with the same ending are grouped: "(re|ld|ng) res". The game
accepts at most 250 characters.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
import re

from poe2_regex import CATALOG, LIMIT, escape, query_length

_SKIP = {"ItemLevel", "Quality", "Normal", "Magic", "Rare"}
_NUMBER = re.compile(r"\(?[+-]?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\)?")
_LETTERS = re.compile(r"[a-zäöüß]{2}")
MIN_PIECE = 3

# Lines every item shows besides its modifiers; a search piece must not light up items through them.
ITEM_LINES = {
    "en": ("item class: #", "rarity: normal", "rarity: magic", "rarity: rare", "rarity: unique", "quality: +#%",
           "armour: #", "evasion rating: #", "energy shield: #", "block chance: #%", "physical damage: #-#",
           "elemental damage: #-#", "chaos damage: #-#", "critical hit chance: #%", "attacks per second: #",
           "reload time: #", "spirit: #", "requires: level #, # str, # dex, # int", "item level: #",
           "sockets: s s s", "corrupted", "unidentified", "charm slots: #", "limited to: #", "stack size: #/#",
           "lasts # seconds", "consumes # of # charges on use", "currently has # charges", "right click to drink",
           "can only be used", "place into an allocated", "mirrored", "unmodifiable", "fractured item"),
    "de": ("gegenstandsklasse: #", "seltenheit: normal", "seltenheit: magisch", "seltenheit: selten",
           "seltenheit: einzigartig", "qualität: +#%", "rüstung: #", "ausweichwert: #", "energieschild: #",
           "blockchance: #%", "physischer schaden: #-#", "elementarschaden: #-#", "chaosschaden: #-#",
           "kritische trefferchance: #%", "angriffe pro sekunde: #", "nachladezeit: #", "geist: #",
           "erfordert: stufe #, # stä, # ges, # int", "gegenstandsstufe: #", "sockel: s s s", "verderbt",
           "nicht identifiziert", "talismanplätze: #", "begrenzt auf: #", "stapelgröße: #/#", "hält # sekunden an",
           "verbraucht # von # ladungen bei benutzung", "hat derzeit # ladungen", "rechtsklick zum trinken",
           "gespiegelt", "unveränderbar", "gebrochener gegenstand"),
}


@dataclass
class PhaseRegex:
    query: str = ""
    mods: list = field(default_factory=list)        # modifier texts in the search (client language), most wanted first
    dropped: list = field(default_factory=list)     # modifier texts left out to stay within 250 characters
    reason: str = ""


def _norm(text):
    return re.sub(r"\s+", " ", _NUMBER.sub("#", str(text).lower())).replace("+#", "#").strip()


def _template(text):
    """Item text as the search sees it, with every number as #."""
    return re.sub(r"\s+", " ", _NUMBER.sub("#", str(text).lower())).strip()


def _sample(template):
    return template.replace("#", "12")


@lru_cache(maxsize=1)
def _vendor_mods():
    """Modifier text -> catalogue row. The general row ("#% increased Movement Speed") wins over the catalogue's
    fixed-value rows ("35% increased Movement Speed") that share its text."""
    rows = {}
    for mod in CATALOG["Vendor"]["mods"]:
        if mod["id"] in _SKIP:
            continue
        key = _norm(mod["en"])
        if key not in rows or ("#" in mod["en"] and "#" not in rows[key]["en"]):
            rows[key] = mod
    return rows


@lru_cache(maxsize=2)
def _names(client):
    """Base and unique names the search would also see."""
    from poe2_crafting_item import catalogues
    from poe2_game_build import _item_names
    names = {name.lower() for name in catalogues()[1]["bases"]}
    for row in _item_names().values():
        name = row.get("de") if client == "de" else row.get("name")
        if name:
            names.add(str(name).lower())
    return tuple(names)


def _literal(part):
    return escape(part).replace("#", r"\d+")


def _pieces(text):
    """Literal parts of a modifier text worth trying: no outer spaces, at least two letters."""
    for size in range(MIN_PIECE - 1, min(len(text), 18) + 1):
        for start in range(len(text) - size + 1):
            part = text[start:start + size]
            if part == part.strip() and part.strip("#") == part and _LETTERS.search(part):
                yield start, part


def _piece(text, blob):
    """The shortest regex that finds `text` but nothing in `blob` (other modifiers, item lines, names)."""
    single = [(len(_literal(part)), _literal(part)) for _, part in _pieces(text)
              if len(part) >= MIN_PIECE and part not in blob]
    # Anchored at the end or the start of the line, as poe2.re does: "t speed$" is not inside "... cast speed if".
    lines = "\n" + blob + "\n"
    for start, part in _pieces(text):
        if start + len(part) == len(text) and part + "\n" not in lines:
            single.append((len(_literal(part)) + 1, _literal(part) + "$"))
        if start == 0 and "\n" + part not in lines:
            single.append((len(_literal(part)) + 1, "^" + _literal(part)))
    best = min(single, default=None)
    if best is None or best[0] > 6:
        parts = [(start, part) for start, part in _pieces(text) if len(part) <= 5]
        for start, first in parts:
            for later, second in parts:
                if later < start + len(first) + 1:
                    continue
                pattern = _literal(first) + ".*" + _literal(second)
                if best is not None and len(pattern) >= best[0]:
                    continue
                if not re.search(re.escape(first) + r"[^\n]*" + re.escape(second), blob):
                    best = (len(pattern), pattern)
    if best is None or best[0] > 12:
        # Start and end of the line with anything between: "^\d+% i.*t chance$" for a text that other lines contain.
        for head in range(1, min(len(text), 10) + 1):
            for tail in range(2, min(len(text) - head, 12) + 1):
                first, last = text[:head], text[-tail:]
                if first != first.rstrip() or last != last.lstrip() or not _LETTERS.search(first + last):
                    continue
                pattern = "^" + _literal(first) + ".*" + _literal(last) + "$"
                if best is not None and len(pattern) >= best[0]:
                    continue
                if not re.search("(?m)^" + re.escape(first) + ".*" + re.escape(last) + "$", blob):
                    best = (len(pattern), pattern)
    return best[1] if best else "^" + _literal(text) + "$"     # the whole line: never inside a longer one


def _grouped(pieces):
    """'re res|ld res|ng res' -> '(re|ld|ng) res': literal pieces sharing their last word."""
    groups = defaultdict(list)
    rest = []
    for piece in pieces:
        head, space, tail = piece.rpartition(" ")
        if space and head and re.fullmatch(r"[\w%+\\-]+", head) and tail:
            groups[tail].append(head)
        else:
            rest.append(piece)
    out = []
    for tail, heads in groups.items():
        out.append(f"({'|'.join(heads)}) {tail}" if len(heads) > 1 else f"{heads[0]} {tail}")
    return out + rest


def _query(pieces):
    return '"' + "|".join(_grouped(pieces)) + '"' if pieces else ""


def _planned_mods(gear_by_slot):
    """Searchable catalogue rows of all planned items, most wanted first; uniques by name."""
    counts, rows, uniques = Counter(), {}, []
    for gear in gear_by_slot.values():
        if not isinstance(gear, dict):
            continue
        if gear.get("unique"):
            uniques.append(str(gear["unique"]))
            continue
        seen = set()
        for line in str(gear.get("sourceText") or "").splitlines()[1:]:
            mod = _vendor_mods().get(_norm(line))
            if mod is not None and mod["en"] not in seen:
                seen.add(mod["en"])
                rows[mod["en"]] = mod
                counts[mod["en"]] += 1
    return [rows[key] for key, _ in counts.most_common()], uniques


def phase_regex(gear_by_slot, client="en", limit=LIMIT):
    """Anything with at least one planned modifier of the phase, within the game's limit."""
    mods, uniques = _planned_mods(gear_by_slot)
    if not mods and not uniques:
        return PhaseRegex(reason="Die Phase nennt keine suchbaren Modifikatoren.")
    texts = [_template(mod[client]) for mod in mods]
    wanted = set(texts)
    catalogue = {_template(row[client]) for row in _vendor_mods().values()}
    blocked = [text for text in catalogue if text not in wanted] + list(ITEM_LINES[client]) + list(_names(client))
    blob = "\n".join(blocked)
    entries = [(text, _piece(text, blob)) for text in texts]
    from poe2_game_build import _item_names
    for name in uniques:
        row = _item_names().get(name) or {}
        shown = str((row.get("de") if client == "de" else row.get("name")) or name).lower()
        entries.append((shown, escape(shown)))
    result = PhaseRegex()
    chosen = []
    for text, piece in entries:
        if piece in chosen:
            result.mods.append(text)
            continue
        if query_length(_query([*chosen, piece])) > limit:
            result.dropped.append(text)
            continue
        chosen.append(piece)
        result.mods.append(text)
    result.query = _query(chosen)
    return result


def matches(query, item_text):
    """How the game's search treats one quoted term: some line of the item must match it (case ignored)."""
    pattern = query.strip().strip('"')
    lines = [line.strip().lower() for line in item_text.splitlines() if line.strip()]
    return any(re.search(pattern, line) for line in lines)


_CACHE = {}


def cached_phase_regex(gear_by_slot, client="en"):
    """The search is worked out once per phase and client language; building it takes a few tenths of a second."""
    import json
    key = (json.dumps(gear_by_slot, sort_keys=True, default=str), client)
    if key not in _CACHE:
        _CACHE.clear() if len(_CACHE) > 32 else None
        _CACHE[key] = phase_regex(gear_by_slot, client)
    return _CACHE[key]
