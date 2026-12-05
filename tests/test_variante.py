import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import poe2_variante as variante  # noqa: E402


class SwitchTest(unittest.TestCase):
    def test_everything_is_on_by_default(self):
        for feature in variante.FEATURES:
            self.assertTrue(variante.enabled({}, feature))
            self.assertTrue(variante.enabled({"variant_features": None}, feature))

    def test_switching_off_and_on(self):
        prefs = {variante.PREF_KEY: variante.with_feature({}, "campaign_help", False)}
        self.assertFalse(variante.enabled(prefs, "campaign_help"))
        self.assertTrue(variante.enabled(prefs, "crafting_check"))
        prefs = {variante.PREF_KEY: variante.with_feature(prefs, "campaign_help", True)}
        self.assertEqual(prefs[variante.PREF_KEY], {})

    def test_unknown_switch_is_refused(self):
        with self.assertRaises(KeyError):
            variante.with_feature({}, "nope", False)

    def test_crafting_hotkey_follows_its_switch(self):
        off = {variante.PREF_KEY: {"crafting_check": False}}
        self.assertFalse(variante.hotkey_enabled(off, 99))
        self.assertTrue(variante.hotkey_enabled(off, 1))
        self.assertTrue(variante.hotkey_enabled({}, 99))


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
