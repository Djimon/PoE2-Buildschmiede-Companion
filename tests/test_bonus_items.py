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

    def test_totals_are_24_points_and_16_bonuses(self):
        from poe2_bonus_items import campaign_bonuses
        result = campaign_bonuses(self.character([], []))
        self.assertEqual((result["points_total"], result["bonuses_total"]), (24, 16))
        self.assertEqual(len(result["missing"]), 12 + 14)        # the tattoos are one entry with 3 to get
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

    def test_a_bonus_of_an_area_entered_on_1_0_is_unknown_not_missing(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Clearfell"), (20, "Freythorn")], [(21, "+30 to Maximum Spirit")])
        char.unlogged = {"Clearfell", "Freythorn"}                 # 1.0 logs no bonuses, only the Spirit skulls
        result = campaign_bonuses(char)
        self.assertEqual(result["bonuses"], 1)
        clearfell = next(entry for entry in result["missing"] if entry["area"] == "Clearfell")
        self.assertEqual((clearfell["reached"], clearfell["unlogged"]), (False, True))
        self.assertNotIn("Freythorn", [entry["area"] for entry in result["missing"] if entry["kind"] == "bonus"])

    def test_endgame_points_do_not_count(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Clearfell")], [(50, "+1 Weapon Set Passive Skill Point")],
                              endgame_stays=[(40, "Savannah")])
        self.assertEqual(campaign_bonuses(char)["points"], 0)

    def test_a_book_used_in_the_endgame_counts(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Nexus of Nightmare")], [(50, "+2 Weapon Set Passive Skill Points")],
                              endgame_stays=[(40, "The Ziggurat Refuge")])
        result = campaign_bonuses(char)
        self.assertEqual(result["points"], 2)
        self.assertNotIn("Nexus of Nightmare", [entry["area"] for entry in result["missing"]])

    def test_acts_5_and_6(self):
        from poe2_bonus_items import campaign_bonuses, item_for
        char = self.character([(10, "The Cisterns"), (20, "The Grand Arena"), (30, "Blighted Crypt"),
                               (40, "Den of Pleasure"), (50, "Nexus of Nightmare")],
                              [(15, "5% increased maximum Life"), (25, "+2 Weapon Set Passive Skill Points"),
                               (35, "+40 to Spirit")])
        result = campaign_bonuses(char)
        self.assertEqual((result["points"], result["bonuses"]), (2, 2))
        reached = [entry["area"] for entry in result["missing"] if entry["reached"]]
        self.assertEqual(reached, ["Den of Pleasure"])     # the Beast's book: place not confirmed, never a real gap
        visited = [(10, "The Cisterns")]
        self.assertEqual(item_for("5% increased maximum Life", 15, visited), "Mysterious Vial")
        self.assertEqual(item_for("5% increased maximum Life", 15, [(10, "The Khari Crossing")]), "Molten One's Gift")

    def test_an_older_character_keeps_its_interlude_rewards(self):
        from poe2_bonus_items import campaign_bonuses, rewards
        char = self.character([], [(11, "+2 Weapon Set Passive Skill Points"), (12, "5% increased maximum Life"),
                                   (21, "+40 to Spirit")])
        for ts, name in ((10, "The Khari Crossing"), (20, "Kriar Village")):
            char.segment("interlude").stays.append([ts, name, "P2_1", 60, 0.0, 0.0, 0])
        for ts, name in ((90, "The Cisterns"), (91, "The Grand Arena"), (92, "Den of Pleasure")):
            char.segment("act5").stays.append([ts, name, "G5_3_1", 60, 0.0, 0.0, 0])
        result = campaign_bonuses(char)
        self.assertEqual((result["points"], result["bonuses"]), (2, 2))
        missing = [entry["area"] for entry in result["missing"]]
        self.assertNotIn("The Cisterns", missing)
        self.assertNotIn("Blighted Crypt", missing)
        self.assertEqual(len([e for e in result["missing"] if e["kind"] == "weapon_set"]), 11)
        # One of the four act 5/6 books is settled, which one is unknown: none is claimed to be missing.
        self.assertFalse(any(e["reached"] for e in result["missing"]))
        self.assertFalse(any(entry["act"] == "Interludium" for entry in rewards()))

    def test_kingsmarch_before_any_interlude_is_the_act_4_town(self):
        from poe2_bonus_items import campaign_bonuses
        char = self.character([(10, "Journey's End"), (20, "Kingsmarch")],
                              [(21, "+2 Weapon Set Passive Skill Points")])
        self.assertNotIn("Journey's End", [entry["area"] for entry in campaign_bonuses(char)["missing"]])

    def test_every_reward_area_is_a_name_of_the_game(self):
        import json
        from poe2_bonus_items import rewards
        tips = Path(__file__).resolve().parents[1] / "app" / "poe2_campaign_tips.json"
        names = set(json.loads(tips.read_text(encoding="utf-8"))["clientAreaIds"].values())
        self.assertEqual({entry["area"] for entry in rewards()} - names, set())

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
