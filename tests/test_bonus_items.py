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


if __name__ == "__main__":
    unittest.main()
