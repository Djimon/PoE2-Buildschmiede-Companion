import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import poe2_variante as variante  # noqa: E402


class CampaignHiddenTest(unittest.TestCase):
    def test_follows_the_in_game_view_setting(self):
        self.assertFalse(variante.campaign_hidden({}, "maps"))
        self.assertFalse(variante.campaign_hidden({"hidden_hud_tabs": ["endgame"]}, "maps"))
        self.assertTrue(variante.campaign_hidden({"hidden_hud_tabs": ["quest"]}, "campaign"))

    def test_beginners_always_keep_the_campaign(self):
        # The in-game view settings do not offer hiding tabs for "I'm new to PoE 2".
        self.assertFalse(variante.campaign_hidden({"hidden_hud_tabs": ["quest"]}, "first_steps"))


class BonusHintTest(unittest.TestCase):
    CLUES = [
        {"id": "a1-manor-route", "kind": "Pflichtweg", "cue": "Weg zum Boss", "target": "Count Geonor"},
        {"id": "a1-candlemass", "kind": "Permanenter Bonus", "cue": "Candlemass für Leben", "target": "+20 Maximum Life"},
        {"id": "a4-halls-yama", "kind": "Permanente Boni und Questkette", "cue": "Yama → Silver Coin",
         "target": "Trial of the Ancestors"},
    ]

    def test_only_permanent_bonuses_count(self):
        self.assertEqual([c["id"] for c in variante.permanent_bonuses(self.CLUES)], ["a1-candlemass", "a4-halls-yama"])

    def test_hint_text(self):
        text = variante.bonus_hint(self.CLUES)
        self.assertTrue(text.startswith("Dauerhafter Bonus hier: Candlemass für Leben → +20 Maximum Life"))
        self.assertIn("Yama → Silver Coin → Trial of the Ancestors", text)
        self.assertNotIn("Count Geonor", text)
        self.assertTrue(variante.bonus_hint(self.CLUES, english=True).startswith("Permanent bonus here: "))

    def test_no_bonus_no_hint(self):
        self.assertEqual(variante.bonus_hint(self.CLUES[:1]), "")
        self.assertEqual(variante.bonus_hint([]), "")

    def test_every_bundled_bonus_area_gets_a_hint(self):
        import server
        bonuses = variante.permanent_bonuses(server.BUNDLED_CLUES.values())
        self.assertGreaterEqual(len(bonuses), 20)
        for clue in bonuses:
            self.assertTrue(variante.bonus_hint([clue]), clue["id"])


if __name__ == "__main__":
    unittest.main()
