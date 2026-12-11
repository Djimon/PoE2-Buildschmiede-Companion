"""Developer command line for the crafting check backend (no overlay yet).

Examples (from the app folder):
    python poe2_crafting_check.py --item ../tests/fixtures/rare_boots_en.txt
    python poe2_crafting_check.py --item item.txt --currency chaos --omen whittling --target IncreasedLife:3
    python poe2_crafting_check.py --clipboard --currency exalted            (item copied with Ctrl+Alt+C before)
    python poe2_crafting_check.py --capture --delay 3 --currency exalted    (hover an item in game within 3 s)

Without ``--currency`` it lists which currencies apply to the item. ``--tiers`` shows the tier rows of
every possible modifier (all of them with ``--all``), ``--json`` prints the raw result.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from poe2_craftcheck_engine import check, currency_options, load_weights, omen_options
from poe2_crafting_item import ItemTextError, parse_item
from poe2_item_capture import WindowsClipboard, capture_item


def percent(value):
    return "    –" if value is None else f"{value * 100:5.1f} %"


def item_text(args):
    if args.item:
        return Path(args.item).read_text(encoding="utf-8")
    if args.clipboard:
        return WindowsClipboard().read_text() or ""
    for second in range(args.delay, 0, -1):
        print(f"Maus über ein Item im Spiel halten … {second}", file=sys.stderr)
        time.sleep(1)
    capture = capture_item()
    if capture.text is None:
        raise SystemExit(capture.reason)
    return capture.text


def show(item, result, args):
    print(f"{item.name} · {item.base} · {item.rarity} · Itemlevel {item.item_level} · "
          f"Präfix {item.count('prefix')}/{item.limit('prefix')} · Suffix {item.count('suffix')}/{item.limit('suffix')}")
    print(f"{result.currency_name}" + (f" + {', '.join(result.omens)}" if result.omens else "")
          + f"  (Regeln: {', '.join(f'{k}={v}' for k, v in result.rule_status.items())})")
    if not result.applicable:
        print(f"Nicht anwendbar: {result.reason}")
        return
    if result.removals:
        print("\nVorhandene Mods:")
        for removal in result.removals:
            print(f"  {percent(removal.chance)} entfernt  {removal.label}" + (f"  – {removal.reason}" if removal.reason else ""))
    if result.outcomes:
        print(f"\nNeuer Mod (Gewichte: {result.weights_status}):")
        for family in result.outcomes:
            if family.reason and not args.all:
                continue
            mark = "*" if family.target else " "
            print(f" {mark}{percent(family.chance)}  {family.side:6}  {family.name}" + (f"  – {family.reason}" if family.reason else ""))
            if args.tiers:
                for tier in family.tiers:
                    stats = " / ".join(tier.stats)
                    print(f"           T{tier.rank:<2} ab {tier.level:>3}  {percent(tier.chance)}  {stats}"
                          + (f"  – {tier.reason}" if tier.reason else "") + (f"  ({tier.note})" if tier.note else ""))
        hidden = sum(1 for family in result.outcomes if family.reason)
        if hidden and not args.all:
            print(f"  … {hidden} weitere mit 0 % (mit --all anzeigen)")
    if result.target_chance is not None:
        attempts = f" · im Schnitt {result.expected_attempts:.1f} Versuche" if result.expected_attempts else ""
        print(f"\nChance auf ein Ziel: {percent(result.target_chance).strip()}{attempts}")
    for note in result.notes + item.warnings:
        print(f"Hinweis: {note}")
    if result.missing_weights:
        print(f"Hinweis: {len(result.missing_weights)} mögliche Tiers ohne Gewicht.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Crafting-Check (Backend-Test)")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--item", help="Datei mit dem erweiterten Itemtext (Strg+Alt+C)")
    source.add_argument("--clipboard", action="store_true", help="Itemtext aus der Zwischenablage lesen")
    source.add_argument("--capture", action="store_true", help="Item im Spiel per Strg+Alt+C erfassen")
    parser.add_argument("--delay", type=int, default=3, help="Sekunden bis zur Erfassung (mit --capture)")
    parser.add_argument("--currency", help="z. B. exalted, chaos, greater_chaos, annulment")
    parser.add_argument("--omen", action="append", default=[], help="Omen-Schlüssel, mehrfach möglich")
    parser.add_argument("--target", action="append", default=[], help="Ziel-Gruppe, optional mit bestem Tier: IncreasedLife:3")
    parser.add_argument("--weights", help="Gewichtsdatei (Standard: poe2_affix_weights.json(.gz) im App-Ordner)")
    parser.add_argument("--tiers", action="store_true", help="Tiers je Mod anzeigen")
    parser.add_argument("--all", action="store_true", help="auch Mods mit 0 % anzeigen")
    parser.add_argument("--json", action="store_true", help="Ergebnis als JSON")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        item = parse_item(item_text(args))
    except ItemTextError as error:
        raise SystemExit(str(error))
    if not args.currency:
        print(f"{item.name} · {item.base} · {item.rarity} · Itemlevel {item.item_level}")
        for key, name, usable, reason in currency_options(item):
            omens = ", ".join(omen for omen, _, _ in omen_options(key))
            print(f"  {'✓' if usable else '✗'} {key:14} {name:22} {reason}" + (f"   Omen: {omens}" if usable and omens else ""))
        return
    weights = load_weights(args.weights) if args.weights else "auto"
    result = check(item, args.currency, args.omen, args.target, weights=weights)
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=1))
    else:
        show(item, result, args)


if __name__ == "__main__":
    main()
