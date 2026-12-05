import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from poe2_build_regex import item_class, slot_regex  # noqa: E402
from poe2_regex import LIMIT, query_length  # noqa: E402


def guide_gear():
    build = json.loads((ROOT / "app" / "guides" / "varashta.json").read_text(encoding="utf-8"))["build"]
    for phase in build["phases"]:
        for slot, gear in phase["setup"]["gear"].items():
            yield phase["id"], slot, gear


class SlotRegexTest(unittest.TestCase):
    BOOTS = {"base": "Sekhema Sandals", "sourceText": "Sekhema Sandals\n+32 to maximum Life\n"
             "+18% to Fire Resistance\n30% increased Movement Speed\nGrants the Moon of Zarokh"}

    def test_boots_with_minimums(self):
        result = slot_regex(self.BOOTS, "en")
        self.assertEqual(result.item_class, "Boots")
        self.assertTrue(result.query.startswith('"item class: (boots)$" '))
        self.assertIn("maximum life", result.query)
        self.assertIn("movement speed", result.query)
        self.assertNotIn("zarokh", result.query)            # not a searchable modifier
        self.assertIn(r"\b(30|3[1-9]", result.query)         # +32 Life rounded down to 30
        self.assertFalse(result.without_minimum)

    def test_german_client(self):
        result = slot_regex(self.BOOTS, "de")
        self.assertTrue(result.query.startswith('"gegenstandsklasse: (stiefel)$" '))
        self.assertIn("maximalem leben", result.query)

    def test_movement_speed_is_not_a_fixed_value(self):
        result = slot_regex({"base": "Sekhema Sandals", "sourceText": "x\n35% increased Movement Speed"}, "en")
        self.assertNotIn("^35%", result.query)

    def test_unique_by_name(self):
        gear = {"unique": "The Infinite Pursuit", "sourceName": "The Infinite Pursuit"}
        self.assertEqual(slot_regex(gear, "en").query, '"the infinite pursuit"')
        self.assertEqual(slot_regex(gear, "de").query, '"das endlose streben"')

    def test_no_search_for_charms_without_name(self):
        result = slot_regex({"base": "Thawing Charm", "sourceText": "Thawing Charm\n+1 Charm Charges"}, "en")
        self.assertEqual(result.query, "")
        self.assertTrue(result.reason)

    def test_bases_map_to_vendor_classes(self):
        self.assertEqual(item_class({"base": "Divine Crown"}), "Helmets")
        self.assertEqual(item_class({"base": "Omen Sceptre"}), "Sceptres")
        self.assertEqual(item_class({"base": "Lapis Amulet"}), "Amulets")

    def test_every_planned_item_fits_the_game_limit(self):
        made = 0
        for phase, slot, gear in guide_gear():
            for client in ("de", "en"):
                result = slot_regex(gear, client)
                self.assertLessEqual(query_length(result.query), LIMIT, (phase, slot, client))
                made += bool(result.query)
        self.assertGreater(made, 150)


if __name__ == "__main__":
    unittest.main()
