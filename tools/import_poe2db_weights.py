"""Import affix weights per tier from PoE2DB into poe2.affix-weights.v1.

PoE2DB content is CC BY-NC-SA 3.0; its weights were compiled by Krakenbul (Prohibited Library)
from recombinator data. Every value keeps that provenance in the output file.

Usage (Python 3.10+, run with -I):
    python -I tools/import_poe2db_weights.py --app app --profiles Boots_dex,Boots_str --out out

Pages are cached under <out>/cache, so a rerun does not fetch them again. Only the regular
prefix/suffix pool ("normal") is imported; desecrated, essence and corruption pools come later.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import unquote
from urllib.request import Request, urlopen

BASE_URL = "https://poe2db.tw/us/"
USER_AGENT = "poe2-companion-weight-import/0.1"
MARKER = "new ModsView("
HOVER_ID = re.compile(r"Data[\\/]Mods[\\/]([A-Za-z0-9_]+)$")
SIDES = {"1": "prefix", "2": "suffix"}
DELAY_SECONDS = 1.5


def fetch(profile: str, cache: Path) -> str | None:
    path = cache / f"{profile}.html"
    if path.exists():
        return path.read_text(encoding="utf-8")
    request = Request(BASE_URL + profile, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=30) as response:
            html = response.read(8_000_000).decode("utf-8")
    except HTTPError as error:
        print(f"  {profile}: HTTP {error.code}", file=sys.stderr)
        return None
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    time.sleep(DELAY_SECONDS)
    return html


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
    parser.add_argument("--app", type=Path, required=True, help="Companion app folder with the catalogs")
    parser.add_argument("--profiles", required=True, help="Comma-separated PoE2DB page names, e.g. Boots_dex")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--game-version", default="0.5")
    args = parser.parse_args(argv)

    catalog_mods, craft = load_catalog(args.app)
    weights, unknown_pages = {}, []
    report = {key: [] for key in ("no_id", "matched_by_family_level", "unknown_ids", "no_weight", "side_mismatch",
                                  "level_mismatch", "catalog_tiers_without_weight")}
    counts = {}
    for profile in filter(None, (p.strip() for p in args.profiles.split(","))):
        if profile not in craft["profiles"]:
            print(f"  {profile}: not a profile in the crafting catalog", file=sys.stderr)
        html = fetch(profile, args.out / "cache")
        if html is None or MARKER not in html:
            unknown_pages.append(profile)
            continue
        counts[profile] = import_profile(profile, html, catalog_mods, profile_tiers(craft, profile), weights, report)

    output = {
        "schema": "poe2.affix-weights.v1",
        "source": {"name": "PoE2DB", "url": "https://poe2db.tw/us/weightings", "license": "CC BY-NC-SA 3.0",
                   "compiledBy": "Krakenbul (Prohibited Library)", "fetched": dt.date.today().isoformat(),
                   "gameVersion": args.game_version, "pool": "normal"},
        "weights": dict(sorted(weights.items())),
        "unknown": unknown_pages,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "poe2_affix_weights.json").write_text(json.dumps(output, ensure_ascii=False, indent=1) + "\n",
                                                      encoding="utf-8")
    (args.out / "import_report.json").write_text(json.dumps({"rows": counts, **report}, ensure_ascii=False,
                                                            indent=1) + "\n", encoding="utf-8")
    print(f"rows per page: {counts}")
    print(f"tiers with weight: {len(weights)} | unknown pages: {unknown_pages}")
    for key, items in report.items():
        print(f"{key}: {len(items)}")


if __name__ == "__main__":
    main()
