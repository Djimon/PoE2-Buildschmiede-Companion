r"""One search text for the in-game stash and vendor search (Ctrl+F) from a build phase's planned items.

Every searchable modifier of every planned item in the phase is joined with "or": at the vendor or in the stash,
anything with at least one of them lights up. Only the modifiers count, so each one is reduced to the shortest
regex that matches it but no other modifier, no common item line and no base or unique name. Like poe2.re, a piece
may be two short parts joined by ".*", and pieces with the same ending are grouped: "(re|ld|ng) res". The game
accepts at most 250 characters.

In the endgame every planned modifier gets a minimum: the lower bound of the tier its planned roll sits in on the
planned base, the same rule "Passt zum Build?" uses ("Build will T2+"). Without it every low roll of a wanted
modifier lights up and the vendor shows everything. The minimum is a number pattern before or after the piece:
"(7[1-9]|[89]\d|\d{3,}).*m en" = 71 or more maximum Energy Shield.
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
    minimums: dict = field(default_factory=dict)    # modifier text -> smallest value searched for (endgame)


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


def at_least(number, ceiling=None):
    r"""A regex for whole numbers >= number: 71 -> (\d{3,}|7[1-9]|[89]\d). A longer number always counts, so a
    match inside a bigger number (71 in 171) is no false hit. ceiling: the highest value the modifier can roll;
    below 10, 100 … the longer numbers are left out (resistances never reach 100)."""
    digits = str(int(number))
    options = []
    for index, digit in enumerate(digits):
        low = int(digit) + (0 if index == len(digits) - 1 else 1)
        if low > 9:
            continue
        span = str(low) if low == 9 else "89" if low == 8 else r"\d" if low == 0 else f"[{low}-9]"
        head = digits[:index] + (span if len(span) <= 2 and span != "89" else f"[{span}]" if span == "89" else span)
        options.append(head + r"\d" * (len(digits) - index - 1))
    if ceiling is None or ceiling >= 10 ** len(digits):
        options.append(r"\d{%d,}" % (len(digits) + 1))
    options.reverse()
    return options[0] if len(options) == 1 else "(" + "|".join(options) + ")"


def _with_minimum(piece, text, number, ceiling=None):
    r"""The piece, and the modifier's (first) number at least `number`, on the same line: the number pattern goes
    where the number stands in the text, before, between or after the piece's parts ("^verb.*keit$" with the
    number in the middle becomes "^verb.*(8|9|\d{2,}).*keit$")."""
    pattern = at_least(number, ceiling)
    if r"\d+" in piece:
        return piece.replace(r"\d+", pattern, 1)
    head = "^" if piece.startswith("^") else ""
    tail = "$" if piece.endswith("$") and not piece.endswith(r"\$") else ""
    parts = piece[len(head):len(piece) - len(tail)].split(".*")
    where = text.find("#")
    position, gap = 0, len(parts)              # gap: index of the part the number stands before
    for index, part in enumerate(parts):
        found = text.find(part.replace("\\", ""), position)
        if found < 0:
            break
        if where < found:
            gap = index
            break
        position = found + len(part.replace("\\", ""))
    if gap == 0 and head:                      # anchored at the start: the number cannot stand before it
        gap = 1
    if gap == len(parts) and tail:             # anchored at the end: the number cannot stand after it
        gap = len(parts) - 1
    joined = parts[:gap] + [pattern] + parts[gap:]
    return head + ".*".join(joined) + tail


def planned_lines(gear, structured=True):
    """Modifier lines of a planned item. Pasted item text (PoB, Mobalytics, .build) first; guides from the website
    carry no text but the planned groups of the item they were made from (clipboard) and, with structured=True,
    their modifiers as catalogue tiers with the build's rolls ("IncreasedLife6", [90] -> "+90 to maximum Life")."""
    lines = str(gear.get("sourceText") or "").splitlines()[1:]
    if lines:
        return lines
    found = []
    clipboard = gear.get("clipboard")
    if isinstance(clipboard, dict):
        for group in clipboard.get("groups") or ():
            if isinstance(group, dict) and group.get("kind") == "explicit" and group.get("planned", True):
                found += [line for line in group.get("lines") or () if isinstance(line, str)]
    if structured:
        from poe2_crafting_item import CATALOG_RANGE, catalogues
        mods = catalogues()[0]
        for mod in gear.get("mods") or ():
            if not isinstance(mod, dict):
                continue
            rolls = [roll for roll in mod.get("rolls") or () if isinstance(roll, (int, float))]
            for stat in mods.get(str(mod.get("tier") or ""), {}).get("stats") or ():
                def fill(match):                     # the build's roll, else the tier's lower bound
                    value = rolls.pop(0) if rolls else float(match["low"])
                    return f"{value:g}"
                found.append(CATALOG_RANGE.sub(fill, stat))
    return found


def _minimums(gear_by_slot):
    """Modifier text (catalogue, English) -> (lower bound of the tier each planned roll sits in on its planned base,
    highest value any tier of it can roll there). Several slots with the same modifier: the smallest minimum counts.
    Unknown bases or wordings get none."""
    from poe2_crafting_item import _plain, _stat_rule, catalogues, profile_tiers
    mods, craft = catalogues()
    found = {}
    for gear in gear_by_slot.values():
        if not isinstance(gear, dict) or gear.get("unique"):
            continue
        base = craft["bases"].get(str(gear.get("base") or ""))
        if not base:
            continue
        tiers = profile_tiers(base[0])
        for line in planned_lines(gear):
            row = _vendor_mods().get(_norm(line))
            if row is None:
                continue
            plain = _plain(line.strip())
            lows, highest = set(), 0.0
            for tier_id in tiers:
                stats = mods.get(tier_id, {}).get("stats", ())
                if len(stats) != 1:
                    continue
                pattern, bounds = _stat_rule(stats[0])
                matched = pattern.fullmatch(plain)
                if matched and bounds:
                    highest = max(highest, bounds[0][1])
                    if all(low <= float(value) <= high for value, (low, high) in zip(matched.groups(), bounds)):
                        lows.add(bounds[0][0])
            if len(lows) == 1:                       # one tier for this roll: its lower bound is the minimum
                low = int(lows.pop())
                if low > 1:
                    old = found.get(row["en"])
                    found[row["en"]] = (min(old[0], low), max(old[1], highest)) if old else (low, highest)
    return found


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
        for line in planned_lines(gear):
            mod = _vendor_mods().get(_norm(line))
            if mod is not None and mod["en"] not in seen:
                seen.add(mod["en"])
                rows[mod["en"]] = mod
                counts[mod["en"]] += 1
    return [rows[key] for key, _ in counts.most_common()], uniques


def phase_regex(gear_by_slot, client="en", limit=LIMIT, minimums=False):
    """Anything with at least one planned modifier of the phase, within the game's limit. minimums=True (endgame):
    only rolls from the planned tier up."""
    mods, uniques = _planned_mods(gear_by_slot)
    if not mods and not uniques:
        return PhaseRegex(reason="Die Phase nennt keine suchbaren Modifikatoren.")
    texts = [_template(mod[client]) for mod in mods]
    wanted = set(texts)
    catalogue = {_template(row[client]) for row in _vendor_mods().values()}
    blocked = [text for text in catalogue if text not in wanted] + list(ITEM_LINES[client]) + list(_names(client))
    blob = "\n".join(blocked)
    lowest = _minimums(gear_by_slot) if minimums else {}
    if lowest:
        # With minimums a piece must not hit another wanted modifier either: its own minimum would then let a low
        # roll of the other one light up ("m en" for maximum Energy Shield and for another Energy Shield line).
        entries = [(text, _piece(text, "\n".join([blob, *(other for other in texts if other != text)])))
                   for text in texts]
    else:
        entries = [(text, _piece(text, blob)) for text in texts]
    floors = {}
    for index, mod in enumerate(mods):
        if mod["en"] in lowest:
            number, ceiling = lowest[mod["en"]]
            text, piece = entries[index]
            entries[index] = (text, _with_minimum(piece, text, number, ceiling))
            floors[text] = number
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
    result.minimums = {text: number for text, number in floors.items() if text in result.mods}
    return result


def matches(query, item_text):
    """How the game's search treats one quoted term: some line of the item must match it (case ignored)."""
    pattern = query.strip().strip('"')
    lines = [line.strip().lower() for line in item_text.splitlines() if line.strip()]
    return any(re.search(pattern, line) for line in lines)


_CACHE = {}


def cached_phase_regex(gear_by_slot, client="en", minimums=False):
    """The search is worked out once per phase and client language; building it takes a few tenths of a second."""
    import json
    key = (json.dumps(gear_by_slot, sort_keys=True, default=str), client, minimums)
    if key not in _CACHE:
        _CACHE.clear() if len(_CACHE) > 32 else None
        _CACHE[key] = phase_regex(gear_by_slot, client, minimums=minimums)
    return _CACHE[key]
