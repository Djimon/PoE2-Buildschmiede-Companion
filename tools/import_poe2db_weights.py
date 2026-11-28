"""Import affix weights per tier from PoE2DB into poe2.affix-weights.v1.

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

Missing pages (HTTP 404) are remembered in the cache as <page>.404 and not asked for again.
Variant profiles such as "Staves-ff59d998" (bases with a fixed spell implicit) have no page of
their own; they borrow the weights of the general page ("Staves"), and the output lists them
under "approximations" so the crafting check can say so.

--install also writes app/poe2_affix_weights.json.gz, where the crafting check finds it on its own.
That file is git-ignored: PoE2DB content is CC BY-NC-SA, so it stays local until that is settled.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
from pathlib import Path
import random
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import Request, urlopen

BASE_URL = "https://poe2db.tw/us/"
ROBOTS_URL = "https://poe2db.tw/robots.txt"
USER_AGENT = "poe2-companion-weight-import/0.2"
MARKER = "new ModsView("
HOVER_ID = re.compile(r"Data[\\/]Mods[\\/]([A-Za-z0-9_]+)$")
SIDES = {"1": "prefix", "2": "suffix"}
APP_DIR = Path(__file__).resolve().parents[1] / "app"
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


def mod_id(row: dict) -> str | None:
    match = HOVER_ID.search(unquote(str(row.get("hover", ""))))
    return match[1] if match else None


def load_catalog(app: Path):
    with gzip.open(app / "poe2_lexicon_catalog.json.gz", "rt", encoding="utf-8") as stream:
        mods = {row["id"]: row for row in json.load(stream)["mods"] if row}
    with gzip.open(app / "poe2_craft_catalog.json.gz", "rt", encoding="utf-8") as stream:
        craft = json.load(stream)
    return mods, craft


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


def import_profile(profile: str, html: str, catalog_mods: dict, tiers: dict, weights: dict, report: dict):
    rows = mods_view(html).get("normal", [])
    seen = set()
    for row in rows:
        ident = mod_id(row)
        if not ident:
            # Some rows link a cached hover page instead of the mod id. Match family + level, only if unique.
            families, level = set(row.get("ModFamilyList") or ()), str(row.get("Level"))
            matches = [tier for tier in tiers if catalog_mods.get(tier, {}).get("group") in families
                       and str(catalog_mods[tier]["level"]) == level]
            if len(matches) != 1:
                report["no_id"].append({"profile": profile, "name": row.get("Name"), "candidates": matches})
                continue
            ident = matches[0]
            report["matched_by_family_level"].append({"profile": profile, "name": row.get("Name"), "id": ident})
        seen.add(ident)
        if ident not in catalog_mods:
            report["unknown_ids"].append({"profile": profile, "id": ident, "name": row.get("Name")})
            continue
        raw = str(row.get("DropChance", "")).strip()
        if not raw.isdigit():
            report["no_weight"].append({"profile": profile, "id": ident})
            continue
        side = SIDES.get(str(row.get("ModGenerationTypeID")))
        expected = catalog_mods[ident]["side"].lower()
        if side and side != expected:
            report["side_mismatch"].append({"profile": profile, "id": ident, "poe2db": side, "catalog": expected})
        if str(row.get("Level")) != str(catalog_mods[ident]["level"]):
            report["level_mismatch"].append({"profile": profile, "id": ident, "poe2db": row.get("Level"),
                                             "catalog": catalog_mods[ident]["level"]})
        weights.setdefault(ident, {})[profile] = int(raw)
    report["catalog_tiers_without_weight"].extend(
        {"profile": profile, "id": ident, "family": name, "tier": rank}
        for ident, (name, rank, _) in sorted(tiers.items()) if ident not in seen)
    return len(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", type=Path, default=APP_DIR, help="Companion app folder with the catalogs")
    pages = parser.add_mutually_exclusive_group(required=True)
    pages.add_argument("--profiles", help="Comma-separated PoE2DB page names, e.g. Boots_dex")
    pages.add_argument("--all", action="store_true", help="every base profile of the crafting catalog")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--delay", type=float, default=8.0, help="pause after a download: delay to 2 x delay seconds")
    parser.add_argument("--install", action="store_true", help="also write app/poe2_affix_weights.json.gz")
    parser.add_argument("--game-version", default="0.5")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    catalog_mods, craft = load_catalog(args.app)
    profiles = sorted(craft["profiles"]) if args.all else [p.strip() for p in args.profiles.split(",") if p.strip()]
    cache = args.out / "cache"
    todo = sum(1 for profile in profiles
               if not (cache / f"{profile}.html").exists() and not (cache / f"{profile}.404").exists())
    print(f"{len(profiles)} Seiten, davon {todo} noch nicht im Cache; geschätzt "
          f"{round(todo * args.delay * 1.5 / 60)} Minuten bei {args.delay:g}–{2 * args.delay:g} s Pause.", flush=True)

    weights, unknown_pages, counts, stopped = {}, [], {}, ""
    report = {key: [] for key in ("no_id", "matched_by_family_level", "unknown_ids", "no_weight", "side_mismatch",
                                  "level_mismatch", "catalog_tiers_without_weight")}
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
        counts[profile] = import_profile(profile, html, catalog_mods, profile_tiers(craft, profile), weights, report)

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
        counts[profile] = import_profile(profile, html, catalog_mods, profile_tiers(craft, profile), weights, report)
        approximations[profile] = general
        unknown_pages.remove(profile)

    output = {
        "schema": "poe2.affix-weights.v1",
        "source": {"name": "PoE2DB", "url": "https://poe2db.tw/us/weightings", "license": "CC BY-NC-SA 3.0",
                   "compiledBy": "Krakenbul (Prohibited Library)", "fetched": dt.date.today().isoformat(),
                   "gameVersion": args.game_version, "pool": "normal"},
        "weights": dict(sorted(weights.items())),
        "unknown": unknown_pages,
        "approximations": approximations,
        "complete": not stopped,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "poe2_affix_weights.json").write_text(json.dumps(output, ensure_ascii=False, indent=1) + "\n",
                                                      encoding="utf-8")
    (args.out / "import_report.json").write_text(json.dumps({"rows": counts, **report}, ensure_ascii=False,
                                                            indent=1) + "\n", encoding="utf-8")
    if args.install:
        with gzip.open(args.app / "poe2_affix_weights.json.gz", "wt", encoding="utf-8") as stream:
            json.dump(output, stream, ensure_ascii=False, separators=(",", ":"))
        print(f"installiert: {args.app / 'poe2_affix_weights.json.gz'}")
    if approximations:
        print(f"approximations: {approximations}")
    print(f"pages imported: {len(counts)} of {len(profiles)} | tiers with weight: {len(weights)} "
          f"| unknown pages: {unknown_pages}")
    for key, items in report.items():
        print(f"{key}: {len(items)}")
    if stopped:
        sys.exit(2)


if __name__ == "__main__":
    main()
