import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from poe2_bonus_items import item_for, skill_points  # noqa: E402


class BonusItemTest(unittest.TestCase):
    def test_the_item_by_its_bonus_text(self):
        self.assertEqual(item_for("+10% to Cold Resistance"), "Head of the Winter Wolf")
        self.assertEqual(item_for("+20 to maximum Life"), "Candlemass' Essence")      # "maximum" either way
        self.assertEqual(item_for("+1 Charm Slot"), "Ancient Vows")                  # a place, no item
        self.assertEqual(item_for("+2 Passive Skill Points"), "")                    # quests, no item
        self.assertEqual(item_for("something new"), "")

    def test_same_bonus_two_items_the_area_entered_last_decides(self):
        visited = [(100, "Freythorn"), (500, "The Azak Bog")]
        self.assertEqual(item_for("+30 to Spirit", 200, visited), "Gembloom Skull")
        self.assertEqual(item_for("+30 to Spirit", 600, visited), "Gemrot Skull")
        self.assertEqual(item_for("+30 to Spirit", 50, visited), "")                 # neither area seen yet

    def test_skill_points(self):
        self.assertTrue(skill_points("+2 Weapon Set Passive Skill Points"))
        self.assertFalse(skill_points("+30 to Spirit"))


class CampaignBonusesTest(unittest.TestCase):
    def character(self, stays, bonuses, endgame_stays=()):
        from poe2_playtime import Character
        char = Character("Test")
        for ts, name in stays:
            char.segment("act1").stays.append([ts, name, "G1_x", 1, 0.0, 0.0, 0])
        for ts, name in endgame_stays:
            char.segment("endgame").stays.append([ts, name, "Map", 80, 0.0, 0.0, 0])
        for ts, text in bonuses:
            char.milestone(ts, "bonus", text)
        return char

    def test_totals_are_24_points_and_17_bonuses(self):
        from poe2_bonus_items import campaign_bonuses
        result = campaign_bonuses(self.character([], []))
        self.assertEqual((result["points_total"], result["bonuses_total"]), (24, 17))
        self.assertEqual(len(result["missing"]), 12 + 15)        # the tattoos are one entry with 3 to get
        self.assertFalse(any(entry["reached"] for entry in result["missing"]))

    def test_found_points_and_bonuses_take_their_source_off_the_list(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Clearfell"), (20, "Hunting Grounds"), (30, "Clearfell Encampment")],
                              [(25, "+2 Weapon Set Passive Skill Points"), (31, "+10% to Cold Resistance")])
        result = campaign_bonuses(char)
        self.assertEqual((result["points"], result["bonuses"]), (2, 1))
        areas = [entry["area"] for entry in result["missing"]]
        self.assertNotIn("Hunting Grounds", areas)                 # the point went to the area entered last
        self.assertNotIn("Clearfell", areas)                       # Head of the Winter Wolf
        self.assertEqual(len([e for e in result["missing"] if e["kind"] == "weapon_set"]), 11)

    def test_endgame_points_do_not_count(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Clearfell")], [(50, "+1 Weapon Set Passive Skill Point")],
                              endgame_stays=[(40, "Savannah")])
        self.assertEqual(campaign_bonuses(char)["points"], 0)

    def test_choices_count_once_tattoos_three_times(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Valley of the Titans"), (20, "Halls of the Dead")],
                              [(11, "+1 Charm Slot"), (12, "30% increased Charm Charges gained"),
                               (21, "+5% to Cold Resistance"), (22, "+5 to Strength")])
        result = campaign_bonuses(char)
        self.assertEqual(result["bonuses"], 3)                      # Ancient Vows once, two of three tattoos
        tattoos = next(e for e in result["missing"] if e["objective"] == "Obtain Ancestral Tattoos")
        self.assertEqual((tattoos["remaining"], tattoos["reached"]), (1, True))


if __name__ == "__main__":
    unittest.main()
