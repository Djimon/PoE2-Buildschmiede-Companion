"""Import affix weights per tier from PoE2DB into poe2.affix-weights.v1, and the modifiers that
the offline crafting catalogue does not know yet into poe2.craft-supplement.v1.

PoE2DB content is CC BY-NC-SA 3.0; its weights were compiled by Krakenbul (Prohibited Library)
from recombinator data. Every value keeps that provenance in the output file.

Usage (Python 3.10+, run with -I):
    python -I tools/import_poe2db_weights.py --profiles Boots_dex,Boots_str --out out
    python -I tools/import_poe2db_weights.py --all --out out --install

Polite by design, so a full run takes a while: one page at a time, a random pause of --delay to
2 x --delay seconds after every download, robots.txt is respected, and the run stops at the first
"slow down" or "forbidden" answer (HTTP 403/429/503) or lost connection instead of retrying.
Pages are cached under <out>/cache, so starting the same command again continues where it stopped.
Only the regular prefix/suffix pool ("normal") is imported; desecrated, essence and corruption
pools come later.

A modifier without a compiled weight carries DropChance 1 on PoE2DB. That is only the game client's
"can roll" flag, not a weight (compiled weights are 0 or at least 25). Such tiers never enter
"weights"; they are listed per page under "unweighted", and the crafting check shows no chance for them.

The rows name no modifier id, so a row is matched to the game's modifier list (poe2_lexicon_catalog)
by side, level and affix name, then by the full text with its value ranges, else by its spawn tags.

The supplement lists, per page, modifiers and tiers missing in poe2_craft_catalog ("families" and
"profiles") and catalogue tiers the page no longer rolls ("gone"). The catalogue itself belongs to
upstream and stays untouched. Once upstream updates it, run this again: the supplement shrinks by itself.

A general page such as "Staves" lists what any staff can roll. Where the game's spawn tags of the profile's
bases are known (poe2_lexicon_catalog items), the pool is narrowed to what they allow; that rule reproduces
every armour and weapon page exactly. Pages that vanished in 1.0 (shields) keep their previous weights,
their pool then comes from the spawn tags alone.

Missing pages (HTTP 404) are remembered in the cache as <page>.404 and not asked for again.
Variant profiles such as "Staves-ff59d998" (bases with a fixed spell implicit) have no page of
their own; they borrow the weights of the general page ("Staves"), and the output lists them
under "approximations" so the crafting check can say so.

--install also writes app/poe2_affix_weights.json.gz and app/poe2_craft_supplement.json.gz, where the
crafting check finds them on its own. Both data files are shared under CC BY-NC-SA 3.0 like its source; see DRITTANBIETER.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import html as html_lib
import json
from pathlib import Path
import random
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "https://poe2db.tw/us/"
ROBOTS_URL = "https://poe2db.tw/robots.txt"
USER_AGENT = "poe2-companion-weight-import/0.2"
MARKER = "new ModsView("
SIDES = {"1": "prefix", "2": "suffix"}
APP_DIR = Path(__file__).resolve().parents[1] / "app"
PLACEHOLDER = 1          # "can roll, weight unknown"
TAG = re.compile(r"<[^>]+>")
NUMBERS = re.compile(r"[+-]?\(?-?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?\))?%?")
VARIANT = re.compile(r"^(?P<page>.+)-[0-9a-f]{8}$")
STOP_CODES = {403, 429, 503}


class Blocked(RuntimeError):
    """The site asked us to slow down, refused us or is unreachable: stop the whole run."""


def robots() -> "RobotRules":
    # Read robots.txt with our own User-Agent: RobotFileParser.read() sends "Python-urllib", which the
    # site may refuse, and then silently treats every page as disallowed.
    request = Request(ROBOTS_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=30) as response:
            lines = response.read(200_000).decode("utf-8", "replace").splitlines()
    except HTTPError as error:
        if error.code == 404:
            lines = []
        else:
            raise Blocked(f"robots.txt: HTTP {error.code}; Abbruch, um nichts Unerlaubtes abzurufen.")
    except (URLError, TimeoutError, OSError) as error:
        raise Blocked(f"robots.txt nicht lesbar ({error}); Abbruch, um nichts Unerlaubtes abzurufen.")
    return RobotRules(lines)


class RobotRules:
    """Disallow/Allow rules for our User-Agent (or *), with the * and $ wildcards that
    urllib.robotparser does not understand. The longest matching rule wins, Allow on a tie."""

    def __init__(self, lines):
        groups, agents, rules, in_rules = [], [], [], False
        for raw in lines:
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            field, value = (part.strip() for part in line.split(":", 1))
            field = field.lower()
            if field == "user-agent":
                if in_rules:
                    groups.append((agents, rules))
                    agents, rules, in_rules = [], [], False
                agents.append(value.lower())
            elif field in ("allow", "disallow"):
                in_rules = True
                if value:
                    rules.append((field == "allow", value))
        if agents:
            groups.append((agents, rules))
        name = USER_AGENT.split("/")[0].lower()
        own = [rules for agents, rules in groups if any(agent != "*" and agent in name for agent in agents)]
        self.rules = own[0] if own else next((rules for agents, rules in groups if "*" in agents), [])

    @staticmethod
    def _pattern(path):
        anchored = path.endswith("$")
        body = re.escape(path.rstrip("$")).replace(r"\*", ".*")
        return re.compile(body + ("$" if anchored else ""))

    def can_fetch(self, _agent, url):
        path = "/" + url.split("://", 1)[-1].split("/", 1)[-1]
        best = (-1, True)
        for allow, rule in self.rules:
            if self._pattern(rule).match(path) and (len(rule), allow) > best:
                best = (len(rule), allow)
        return best[1]


def fetch(profile: str, cache: Path, delay: float, rules) -> tuple[str | None, bool]:
    """(page html or None, downloaded now). Cached pages cost no request."""
    path, gone = cache / f"{profile}.html", cache / f"{profile}.404"
    if path.exists():
        return path.read_text(encoding="utf-8"), False
    if gone.exists():
        return None, False
    url = BASE_URL + profile
    if not rules.can_fetch(USER_AGENT, url):
        print(f"  {profile}: laut robots.txt nicht erlaubt, übersprungen", file=sys.stderr)
        return None, False
    request = Request(url, headers={"User-Agent": USER_AGENT})
    html = None
    try:
        with urlopen(request, timeout=30) as response:
            html = response.read(8_000_000).decode("utf-8")
    except HTTPError as error:
        if error.code in STOP_CODES:
            raise Blocked(f"{profile}: HTTP {error.code}. Abbruch; später mit demselben Befehl fortsetzen.")
        print(f"  {profile}: HTTP {error.code}", file=sys.stderr)
        if error.code == 404:
            cache.mkdir(parents=True, exist_ok=True)
            gone.write_text("", encoding="utf-8")
    except (URLError, TimeoutError, OSError) as error:
        raise Blocked(f"{profile}: keine Verbindung ({error}). Abbruch; später mit demselben Befehl fortsetzen.")
    if html is not None:
        cache.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
    time.sleep(random.uniform(delay, 2 * delay))
    return html, True


def mods_view(html: str) -> dict:
    start = html.index(MARKER) + len(MARKER)
    data, _ = json.JSONDecoder().raw_decode(html[start:])
    if not isinstance(data, dict):
        raise ValueError("ModsView data is not an object")
    return data


def load_catalog(app: Path):
    with gzip.open(app / "poe2_lexicon_catalog.json.gz", "rt", encoding="utf-8") as stream:
        lexicon = json.load(stream)
    mods = {row["id"]: row for row in lexicon["mods"] if row}
    base_tags = {row["name"]: set(row.get("tags") or ()) for row in lexicon["items"]
                 if row and row.get("kind") != "unique"}
    with gzip.open(app / "poe2_craft_catalog.json.gz", "rt", encoding="utf-8") as stream:
        craft = json.load(stream)
    return mods, craft, base_tags


def profile_tiers(craft: dict, profile: str) -> dict[str, tuple[str, int, int]]:
    """Catalog tiers a profile can roll: mod id -> (family name, tier rank, required item level)."""
    tiers = {}
    for family_id in craft["profiles"].get(profile, ()):
        family = craft["families"][family_id]
        if family.get("source") != "Base":
            continue
        for tier_id, (rank, level) in family["tiers"].items():
            tiers[tier_id] = (family["name"], rank, level)
    return tiers


def plain(text: str) -> str:
    text = html_lib.unescape(TAG.sub("", re.sub(r"<br\s*/?>", " ", text)))
    return re.sub(r"\s+", " ", text.replace("—", "-").replace("–", "-")).strip().casefold()


def template(mod: dict) -> str:
    """The modifier's text without its values: tiers of one family share it."""
    return NUMBERS.sub("#", plain(" ".join(mod["stats"])))


def mod_index(catalog_mods: dict) -> dict:
    index = {}
    for mod in catalog_mods.values():
        index.setdefault((mod["side"].lower(), str(mod["level"]), mod["name"]), []).append(mod)
    return index


def match_row(row: dict, index: dict, tiers: dict) -> list[str]:
    """Modifier ids a page row can be; one id when the match is certain."""
    text, tags = plain(str(row.get("str", ""))), set(row.get("spawn_no") or ())
    named = index.get((SIDES.get(str(row.get("ModGenerationTypeID"))), str(row.get("Level")), row.get("Name")), [])
    same_tags = [mod for mod in named if {tag for tag, _ in mod["weights"]} == tags]
    # The wording can differ in details ("0.2" / "0.20", "Use" / "Uses"): then name, level and tags must settle it.
    found = [mod for mod in named if plain(" ".join(mod["stats"])) == text] or same_tags
    for narrow in (lambda mod: mod in same_tags, lambda mod: mod["id"] in tiers):
        if len(found) > 1:
            found = [mod for mod in found if narrow(mod)] or found
    return [mod["id"] for mod in found]


def import_profile(profile: str, html: str, index: dict, tiers: dict, weights: dict, report: dict):
    """Weights of one page. Returns {modifier id: exclusive groups} of every row in the regular pool."""
    pool = {}
    for row in mods_view(html).get("normal", []):
        found = match_row(row, index, tiers)
        if len(found) != 1:
            report["unmatched"].append({"profile": profile, "name": row.get("Name"), "level": row.get("Level"),
                                        "text": plain(str(row.get("str", ""))), "candidates": found})
            continue
        ident = found[0]
        pool[ident] = list(row.get("ModFamilyList") or ())
        raw = str(row.get("DropChance", "")).strip()
        if raw.isdigit() and int(raw) != PLACEHOLDER:   # the others are listed under "unweighted" later
            weights.setdefault(ident, {})[profile] = int(raw)
    return pool


def readable(stats: list[str]) -> str:
    names = [re.sub(r"\s+", " ", NUMBERS.sub("", line)).strip() for line in stats]
    return " / ".join(name[3:] if name.startswith("to ") else name for name in names)


def tag_pool(tags: set, catalog_mods: dict, names: dict) -> dict:
    """Modifiers a base can roll by the game's own rule: the first tag of a modifier that the base carries decides.

    Used for base variants without a page ("Gelid Staff" cannot roll fire, chaos ... spell modifiers).
    ``names`` maps the game's group names to PoE2DB's, which the crafting catalogue uses.
    """
    return {ident: names.get(mod["group"], [mod["group"]]) for ident, mod in catalog_mods.items()
            if mod["category"] == "equipment" and next((value for tag, value in mod["weights"] if tag in tags), 0)}


def supplement(profile: str, pool: dict, craft: dict, catalog_mods: dict, families: dict) -> dict:
    """What the crafting catalogue lacks for one profile: {"add": family ids, "replace": family ids, "gone": tiers}."""
    owned = {family_id: craft["families"][family_id] for family_id in craft["profiles"][profile]
             if craft["families"][family_id].get("source") == "Base"}
    known = {tier for family in owned.values() for tier in family["tiers"]}
    grown, fresh = {}, {}
    for ident, groups in pool.items():
        if ident in known:
            continue
        mod = catalog_mods[ident]
        side, text = mod["side"].lower(), template(mod)
        home = next((family_id for family_id, family in owned.items()
                     if family["side"] == side and family["group"] in groups
                     and any(tier in catalog_mods and template(catalog_mods[tier]) == text
                             for tier in family["tiers"])), None)
        if home:
            grown.setdefault(home, []).append(ident)
        else:
            fresh.setdefault((groups[0], side, text), []).append(ident)
    add, replace = [], []

    def store(record, tier_ids):
        ordered = sorted(tier_ids, key=lambda tier: -catalog_mods[tier]["level"])
        record["tiers"] = {tier: [rank, catalog_mods[tier]["level"]] for rank, tier in enumerate(ordered, 1)}
        raw = json.dumps(record, sort_keys=True).encode("utf-8")
        family_id = "s" + hashlib.sha1(raw).hexdigest()[:16]
        families[family_id] = record
        add.append(family_id)

    for family_id, tier_ids in grown.items():
        family = owned[family_id]
        replace.append(family_id)
        # Catalogue ids like "2FireResistance" name no real modifier: the page's own tiers take their place.
        store({key: family[key] for key in ("name", "group", "side", "source", "tags")},
              [tier for tier in family["tiers"] if tier in catalog_mods] + tier_ids)
    for (group, side, _), tier_ids in fresh.items():
        mod = catalog_mods[tier_ids[0]]
        store({"name": readable(mod["stats"]), "group": group, "side": side, "source": "Base",
               "tags": list(mod["tags"])}, tier_ids)
    left = sorted(tier for tier in known if tier in catalog_mods and tier not in pool)
    return {key: value for key, value in (("add", add), ("replace", replace), ("gone", left)) if value}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", type=Path, default=APP_DIR, help="Companion app folder with the catalogs")
    pages = parser.add_mutually_exclusive_group(required=True)
    pages.add_argument("--profiles", help="Comma-separated PoE2DB page names, e.g. Boots_dex")
    pages.add_argument("--all", action="store_true", help="every base profile of the crafting catalog")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--delay", type=float, default=8.0, help="pause after a download: delay to 2 x delay seconds")
    parser.add_argument("--install", action="store_true", help="also write both files into the app folder")
    parser.add_argument("--game-version", default="0.5", help="game version the compiled weights stem from")
    parser.add_argument("--previous", type=Path, help="earlier weight file whose values pages without data keep "
                        "(default: the installed one)")
    parser.add_argument("--pool-version", default="1.0", help="game version of the pages' modifier pool")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    catalog_mods, craft, base_tags = load_catalog(args.app)
    index = mod_index(catalog_mods)
    profiles = sorted(craft["profiles"]) if args.all else [p.strip() for p in args.profiles.split(",") if p.strip()]
    cache = args.out / "cache"
    todo = sum(1 for profile in profiles
               if not (cache / f"{profile}.html").exists() and not (cache / f"{profile}.404").exists())
    print(f"{len(profiles)} Seiten, davon {todo} noch nicht im Cache; geschätzt "
          f"{round(todo * args.delay * 1.5 / 60)} Minuten bei {args.delay:g}–{2 * args.delay:g} s Pause.", flush=True)

    weights, unweighted, pools, unknown_pages, stopped = {}, {}, {}, [], ""
    report = {"unmatched": [], "variant_without_tags": []}
    try:
        rules = robots() if todo else None
    except Blocked as error:
        stopped, profiles = str(error), []
        print(stopped, file=sys.stderr)
    for number, profile in enumerate(profiles, 1):
        if profile not in craft["profiles"]:
            print(f"  {profile}: not a profile in the crafting catalog", file=sys.stderr)
        try:
            html, downloaded = fetch(profile, cache, args.delay, rules)
        except Blocked as error:
            stopped = str(error)
            print(stopped, file=sys.stderr)
            break
        if downloaded:
            print(f"[{number}/{len(profiles)}] {profile}", flush=True)
        if html is None or MARKER not in html:
            unknown_pages.append(profile)
            continue
        pools[profile] = import_profile(profile, html, index, profile_tiers(craft, profile), weights,
                                        report)
    names = {catalog_mods[ident]["group"]: groups for pool in pools.values() for ident, groups in pool.items()}

    def tags_of(profile):
        return next((base_tags[name] for name, row in craft["bases"].items() if row[0] == profile
                     and base_tags.get(name)), None)

    for profile, pool in pools.items():
        tags = tags_of(profile)
        if tags and all(catalog_mods[ident]["category"] == "equipment" for ident in pool):
            allowed = tag_pool(tags, catalog_mods, names)
            pools[profile] = {ident: groups for ident, groups in pool.items() if ident in allowed}

    # Variant profiles without a page of their own borrow the general page, marked as an approximation.
    approximations = {}
    for profile in list(unknown_pages):
        match = VARIANT.match(profile)
        general = match and match["page"]
        page = cache / f"{general}.html" if general else None
        if not page or not page.exists():
            continue
        html = page.read_text(encoding="utf-8")
        if MARKER not in html:
            continue
        general_pool = import_profile(profile, html, index, profile_tiers(craft, profile), weights,
                                      {"unmatched": []})
        approximations[profile] = general
        unknown_pages.remove(profile)
        tags = tags_of(profile)
        if tags is None:
            report["variant_without_tags"].append(profile)
            continue
        pools[profile] = {ident: groups for ident, groups in tag_pool(tags, catalog_mods, names).items()
                          if ident in general_pool}

    # Pages without data in this run: their earlier weights stay, the spawn tags give the pool.
    previous_path = args.previous or args.app / "poe2_affix_weights.json.gz"
    previous = {}
    if previous_path.exists():
        with gzip.open(previous_path, "rt", encoding="utf-8") as stream:
            previous = json.load(stream).get("weights", {})
    kept = {}
    for profile in list(unknown_pages):
        tags = tags_of(profile)
        old = {ident: row[profile] for ident, row in previous.items()
               if row.get(profile, PLACEHOLDER) != PLACEHOLDER}
        if tags is None or not old:
            continue
        unknown_pages.remove(profile)
        pools[profile] = tag_pool(tags, catalog_mods, names)
        for ident, value in old.items():
            if ident in pools[profile]:
                weights.setdefault(ident, {})[profile] = value
        kept[profile] = previous_path.name
    report["kept_previous_weights"] = sorted(kept)
    for profile, pool in pools.items():
        unweighted[profile] = sorted(ident for ident in pool if profile not in weights.get(ident, {}))
        for ident, row in weights.items():
            if ident not in pool:
                row.pop(profile, None)
    weights = {ident: row for ident, row in weights.items() if row}

    families = {}
    changes = {profile: change for profile, pool in pools.items() if profile in craft["profiles"]
               and (change := supplement(profile, pool, craft, catalog_mods, families))}
    licence = {"name": "PoE2DB", "url": "https://poe2db.tw/us/weightings", "license": "CC BY-NC-SA 3.0",
               "fetched": dt.date.today().isoformat(), "poolVersion": args.pool_version}
    extra = {"schema": "poe2.craft-supplement.v1", "source": licence, "families": families, "profiles": changes}

    output = {
        "schema": "poe2.affix-weights.v1",
        "source": {**licence, "compiledBy": "Krakenbul (Prohibited Library)", "gameVersion": args.game_version,
                   "pool": "normal"},
        "weights": dict(sorted(weights.items())),
        "unweighted": {profile: tiers for profile, tiers in sorted(unweighted.items()) if tiers},
        "previous": kept,
        "unknown": unknown_pages,
        "approximations": approximations,
        "complete": not stopped,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in (("poe2_affix_weights", output), ("poe2_craft_supplement", extra),
                       ("import_report", {"rows": {profile: len(pool) for profile, pool in pools.items()}, **report})):
        (args.out / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.install and stopped:
        print("nicht installiert: Der Lauf ist unvollständig.")
    elif args.install:
        for name, data in (("poe2_affix_weights", output), ("poe2_craft_supplement", extra)):
            with open(args.app / f"{name}.json.gz", "wb") as raw, gzip.GzipFile("", "wb", fileobj=raw, mtime=0) as stream:
                stream.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            print(f"installiert: {args.app / name}.json.gz")
    if approximations:
        print(f"approximations: {approximations}")
    print(f"pages imported: {len(pools)} of {len(profiles)} | tiers with weight: {len(weights)} "
          f"| unknown pages: {unknown_pages}")
    for key, items in report.items():
        print(f"{key}: {len(items)}")
    if stopped:
        sys.exit(2)


if __name__ == "__main__":
    main()
