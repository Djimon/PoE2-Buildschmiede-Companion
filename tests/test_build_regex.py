import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from poe2_build_regex import (ITEM_LINES, _names, _planned_mods, _sample, _template, _vendor_mods,  # noqa: E402
                              matches, phase_regex)
from poe2_regex import LIMIT, query_length  # noqa: E402


def phases():
    build = json.loads((ROOT / "app" / "guides" / "varashta.json").read_text(encoding="utf-8"))["build"]
    return [(phase["id"], phase["setup"]["gear"]) for phase in build["phases"]]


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

    def test_nothing_to_search(self):
        result = phase_regex({"charm1": {"base": "Thawing Charm", "sourceText": "Thawing Charm"}}, "en")
        self.assertEqual(result.query, "")
        self.assertTrue(result.reason)


if __name__ == "__main__":
    unittest.main()
