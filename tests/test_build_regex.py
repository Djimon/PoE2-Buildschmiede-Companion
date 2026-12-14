import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from poe2_build_regex import (ITEM_LINES, _names, _planned_mods, _sample, _template, _vendor_mods,  # noqa: E402
                              at_least, matches, phase_regex, planned_lines)
from poe2_regex import LIMIT, query_length  # noqa: E402


def phases(endgame=None):
    """(id, gear) of the bundled build's phases; endgame=True only those from level 65 on, False only the others."""
    build = json.loads((ROOT / "tests" / "fixtures" / "varashta.json").read_text(encoding="utf-8"))["build"]
    return [(phase["id"], phase["setup"]["gear"]) for phase in build["phases"]
            if endgame is None or (int(phase.get("min_level") or 0) >= 65) == endgame]


class PhaseRegexTest(unittest.TestCase):
    PLAN = {
        "boots": {"base": "Sekhema Sandals", "sourceText": "Sekhema Sandals\n+32 to maximum Life\n"
                  "+18% to Fire Resistance\n30% increased Movement Speed\nGrants the Moon of Zarokh"},
        "ring1": {"base": "Ruby Ring", "sourceText": "Ruby Ring\n+20% to Cold Resistance\n+12 to maximum Life"},
        "boots2": {"unique": "The Infinite Pursuit", "sourceName": "The Infinite Pursuit"},
    }

    def test_only_mods_no_item_class(self):
        query = phase_regex(self.PLAN, "en").query
        self.assertTrue(query.startswith('"') and query.endswith('"'))
        self.assertNotIn("item class", query)
        self.assertNotIn("zarokh", query)            # not a searchable modifier
        self.assertLess(query_length(query), 80)

    def test_lights_up_items_with_any_planned_mod(self):
        query = phase_regex(self.PLAN, "en").query
        self.assertTrue(matches(query, "Item Class: Gloves\nRarity: Rare\nGrim Grip\nRiveted Gloves\n"
                                       "--------\n+41 to maximum Life"))
        self.assertTrue(matches(query, "Item Class: Belts\n--------\n+33% to Cold Resistance"))
        self.assertTrue(matches(query, "Item Class: Boots\nRarity: Unique\nThe Infinite Pursuit\nBronze Greaves"))
        self.assertFalse(matches(query, "Item Class: Boots\nRarity: Rare\nStorm Stride\nLaced Boots\n--------\n"
                                        "Requires: Level 33, 20 Dex\nItem Level: 64\n--------\n+55 to Evasion Rating"))

    def test_german_client(self):
        result = phase_regex(self.PLAN, "de")
        self.assertTrue(matches(result.query, "Gegenstandsklasse: Gürtel\n--------\n+30 zu maximalem Leben"))
        self.assertTrue(matches(result.query, "Gegenstandsklasse: Stiefel\nDas endlose Streben\nBronzebeinschienen"))

    def test_every_phase_finds_its_mods_and_nothing_else(self):
        for phase, gear in phases():
            for client in ("de", "en"):
                result = phase_regex(gear, client)
                self.assertLessEqual(query_length(result.query), LIMIT, (phase, client))
                pattern = re.compile(result.query.strip('"'))
                mods, _ = _planned_mods(gear)
                wanted = {_template(mod[client]) for mod in mods}
                for text in wanted - set(result.dropped):
                    self.assertTrue(pattern.search(_sample(text)), (phase, client, text))
                catalogue = {_template(row[client]) for row in _vendor_mods().values()}
                for text in [*(catalogue - wanted), *ITEM_LINES[client], *_names(client)]:
                    if text not in result.mods:
                        self.assertFalse(pattern.search(_sample(text)), (phase, client, text))

    def test_at_least_matches_exactly_the_numbers_from_the_minimum_up(self):
        for number in range(2, 300):
            for ceiling in (None, 45, 99, 150):
                if ceiling is not None and ceiling < number:
                    continue
                pattern = re.compile(at_least(number, ceiling))
                for value in range(0, (ceiling or 400) + 1):
                    self.assertEqual(bool(pattern.fullmatch(str(value))), value >= number, (number, ceiling, value))
        self.assertEqual(at_least(21, 45), r"(2[1-9]|[3-9]\d)")          # a resistance never reaches 100

    def test_endgame_search_only_from_the_planned_tier_up(self):
        phases_seen = 0
        for phase, gear in phases(endgame=True):
            phases_seen += 1
            for client in ("de", "en"):
                result = phase_regex(gear, client, minimums=True)
                self.assertLessEqual(query_length(result.query), LIMIT, (phase, client))
                self.assertTrue(result.minimums, (phase, client))
                for text, number in result.minimums.items():
                    at = text.replace("#", str(number))
                    below = text.replace("#", str(number - 1))
                    self.assertTrue(matches(result.query, at), (phase, client, text, number))
                    self.assertFalse(matches(result.query, below), (phase, client, text, number - 1))
        self.assertGreaterEqual(phases_seen, 2)

    def test_campaign_search_unchanged(self):
        for phase, gear in phases(endgame=False):
            for client in ("de", "en"):
                plain = phase_regex(gear, client)
                self.assertEqual(plain.minimums, {}, (phase, client))
                self.assertNotIn(r"\d{", plain.query, (phase, client))

    def test_guides_without_item_text_use_their_planned_groups_and_tiers(self):
        # Website guides since Runbook 1.2: no sourceText, only the item's planned groups and catalogue tiers.
        gear = {
            "body": {"base": "Desert Buckler", "mods": [
                {"group": "x", "tier": "IncreasedLife6", "rolls": [90]},
                {"group": "y", "tier": "FireResist5"}]},          # no roll: the tier's lower bound
            "main1": {"base": "Mechanised Trap", "mods": [], "clipboard": {"groups": [
                {"kind": "implicit", "lines": ["Skills which Throw Traps have +1 Cooldown Uses"]},
                {"kind": "explicit", "planned": False, "lines": ["+10 to Strength"]},
                {"kind": "explicit", "planned": True, "lines": ["Adds 25 to 45 Physical Damage"]}]}},
        }
        self.assertEqual(planned_lines(gear["body"]), ["+90 to maximum Life", "+26% to Fire Resistance"])
        self.assertEqual(planned_lines(gear["main1"]), ["Adds 25 to 45 Physical Damage"])
        self.assertEqual(planned_lines(gear["body"], structured=False), [])
        text = {"base": "Ruby Ring", "sourceText": "Ruby Ring\n+20% to Cold Resistance", "mods": [
            {"tier": "IncreasedLife6", "rolls": [90]}]}
        self.assertEqual(planned_lines(text), ["+20% to Cold Resistance"])          # the item's text wins
        result = phase_regex(gear, "en", minimums=True)
        self.assertTrue(result.query)
        self.assertTrue(matches(result.query, "Item Class: Body Armours\n+92 to maximum Life"))
        self.assertFalse(matches(result.query, "Item Class: Body Armours\n+60 to maximum Life"))   # below the tier
        self.assertTrue(matches(result.query, "Item Class: One Hand Maces\nAdds 25 to 45 Physical Damage"))

    def test_nothing_to_search(self):
        result = phase_regex({"charm1": {"base": "Thawing Charm", "sourceText": "Thawing Charm"}}, "en")
        self.assertEqual(result.query, "")
        self.assertTrue(result.reason)


if __name__ == "__main__":
    unittest.main()
