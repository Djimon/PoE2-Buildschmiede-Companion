"""Tests for the crafting check backend. Run from the repository root:

    python -m unittest discover -s tests -v

The item texts in tests/fixtures are constructed from the catalogue, not copied from the game; replace
them with real Ctrl+Alt+C copies once available. Weights here are synthetic (1000 per tier), so the
tests do not depend on the PoE2DB import. The clipboard test touches the real Windows clipboard and
only runs with POE2_CLIPBOARD_TEST=1; it puts the previous text back.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from poe2_craftcheck_engine import Weights, _pool, _tier_info, check, currency_options, load_weights  # noqa: E402
from poe2_crafting_item import ItemTextError, apply_supplement, catalogues, parse_item  # noqa: E402
from poe2_item_capture import capture_item  # noqa: E402
from poe2_crafting_view import BuildGoal, goal_from_gear, overview  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
MAGIC_BOOTS = """Item Class: Boots
Rarity: Magic
Gazelle's Laced Boots
--------
Item Level: 30
--------
{ Prefix Modifier "Gazelle's" (Tier: 3) — Speed }
25% increased Movement Speed
"""

NORMAL_BOOTS = """Item Class: Boots
Rarity: Normal
Laced Boots
--------
Item Level: 82
"""

def flat_weights(profile):
    return Weights({tier_id: {profile: 1000} for _, _, tiers in _pool(profile) for tier_id, *_ in tiers}, {})


def assert_minimum_level(test, result, level, item_level):
    """Tiers below the minimum only roll as the one fallback tier of a group with nothing at or above it."""
    test.assertTrue(result.applicable, result.reason)
    rolled_any = False
    for family in result.outcomes:
        rolled = [tier for tier in family.tiers if tier.chance]
        rolled_any |= bool(rolled)
        low = [tier for tier in rolled if tier.level < level]
        if not low:
            for tier in family.tiers:
                if tier.level < level and family.chance:
                    test.assertEqual(tier.chance, 0.0)
                    test.assertIn(f"Mindest-Modlevel {level}", tier.reason)
            continue
        reachable = [tier.level for tier in family.tiers if tier.level <= item_level]
        test.assertEqual(len(rolled), 1, family.group)
        test.assertEqual(rolled[0].level, max(reachable), family.group)
        test.assertIn("höchstes mögliches Tier", rolled[0].note)
    test.assertTrue(rolled_any)


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.item = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))

    def test_reads_header_and_matches_every_mod(self):
        item = self.item
        self.assertEqual((item.base, item.profile, item.rarity, item.item_level), ("Laced Boots", "Boots_dex", "rare", 64))
        self.assertEqual((item.max_prefixes, item.max_suffixes), (3, 3))
        self.assertEqual([mod.tier_id for mod in item.mods],
                         ["MovementVelocity4", "IncreasedLife3", "LocalIncreasedEvasionRating3", "ColdResist3"])
        self.assertTrue(item.mods[0].fractured)
        self.assertEqual(item.warnings, [])

    def test_magic_item_base_inside_name(self):
        item = parse_item(MAGIC_BOOTS)
        self.assertEqual((item.base, item.rarity, item.limit("prefix")), ("Laced Boots", "magic", 1))
        self.assertEqual(item.mods[0].tier_id, "MovementVelocity4")

    def test_rejects_simple_copy_and_german_text(self):
        with self.assertRaisesRegex(ItemTextError, "Strg\\+Alt\\+C"):
            parse_item("Item Class: Boots\nRarity: Rare\nStorm Stride\nLaced Boots\n--------\nItem Level: 64\n")
        with self.assertRaisesRegex(ItemTextError, "Deutscher"):
            parse_item("Gegenstandsklasse: Stiefel\nSeltenheit: Selten\n")
        with self.assertRaises(ItemTextError):
            parse_item("hello")


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.item = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))
        self.weights = flat_weights(self.item.profile)

    def family(self, result, group):
        return next(row for row in result.outcomes if row.group == group)

    def test_exalted_only_suffixes_when_prefixes_full(self):
        result = check(self.item, "exalted", weights=self.weights)
        self.assertTrue(result.applicable)
        self.assertAlmostEqual(sum(row.chance for row in result.outcomes), 1.0)
        self.assertEqual(self.family(result, "IncreasedLife").reason, "Kein Präfix-Platz mehr offen")
        self.assertEqual(self.family(result, "ColdResistance").reason, "Gruppe schon auf dem Item")
        self.assertTrue(all(row.side == "suffix" for row in result.outcomes if row.chance))

    def test_item_level_blocks_high_tiers(self):
        result = check(self.item, "exalted", weights=self.weights)
        stun = self.family(result, "StunThreshold")
        blocked = [tier for tier in stun.tiers if tier.level > 64]
        self.assertTrue(blocked)
        for tier in blocked:
            self.assertEqual((tier.chance, tier.reason), (0.0, f"Erst ab Itemlevel {tier.level}"))

    def test_chaos_protects_fractured_and_removes_uniformly(self):
        result = check(self.item, "chaos", weights=self.weights)
        self.assertEqual([round(row.chance, 4) for row in result.removals], [0.0, 0.3333, 0.3333, 0.3333])
        self.assertIn("fractured", result.removals[0].reason)
        self.assertAlmostEqual(sum(row.chance for row in result.outcomes), 1.0)
        self.assertEqual(self.family(result, "MovementVelocity").reason, "Gruppe bleibt (fractured)")
        self.assertGreater(self.family(result, "ColdResistance").chance, 0)  # can come back after its removal

    def test_whittling_removes_lowest_modifier_level(self):
        result = check(self.item, "chaos", ["whittling"], weights=self.weights)
        removed = [row.label for row in result.removals if row.chance]
        self.assertEqual(len(removed), 2)  # Life and Evasion share the lowest level 16
        self.assertIn("Whittling", result.removals[3].reason)

    def test_perfect_chaos_minimum_modifier_level(self):
        assert_minimum_level(self, check(self.item, "perfect_chaos", weights=self.weights), 50, 64)

    def test_minimum_level_never_excludes_a_group(self):
        # Rarity on boots has no tier at level 50 or above: its highest tier stays in the pool.
        result = check(self.item, "perfect_exalted", weights=self.weights)
        rarity = self.family(result, "ItemFoundRarityIncrease")
        self.assertGreater(rarity.chance, 0)
        rolled = [tier for tier in rarity.tiers if tier.chance]
        self.assertEqual(len(rolled), 1)
        self.assertLess(rolled[0].level, 50)

    def test_minimum_level_respects_item_level(self):
        # GGG's example: on a low item the tier above the minimum may need a higher item level than the item has.
        text = (FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8").replace("Item Level: 64", "Item Level: 50")
        item = parse_item(text)
        result = check(item, "perfect_exalted", weights=flat_weights(item.profile))
        regen = self.family(result, "LifeRegeneration")
        rolled = [tier for tier in regen.tiers if tier.chance]
        self.assertEqual([(tier.rank, tier.level) for tier in rolled], [(2, 47)])  # T1 needs item level 58
        assert_minimum_level(self, result, 50, 50)

    def test_greater_exaltation_adds_two_and_target_odds(self):
        single = check(self.item, "exalted", targets=["LightningResistance"], weights=self.weights)
        double = check(self.item, "exalted", ["greater_exaltation"], ["LightningResistance"], weights=self.weights)
        self.assertAlmostEqual(sum(row.chance for row in double.outcomes), 2.0)
        self.assertGreater(double.target_chance, single.target_chance)
        self.assertAlmostEqual(single.expected_attempts, 1 / single.target_chance)

    def test_target_with_best_tier(self):
        result = check(self.item, "chaos", targets=["IncreasedLife:3"], weights=self.weights)
        life = self.family(result, "IncreasedLife")
        expected = sum(tier.chance for tier in life.tiers if tier.rank <= 3)
        self.assertTrue(math.isclose(result.target_chance, expected))

    def test_omen_conflicts_and_full_side(self):
        clash = check(self.item, "exalted", ["sinistral_exaltation", "dextral_exaltation"], weights=self.weights)
        self.assertFalse(clash.applicable)
        self.assertIn("schließen sich aus", clash.reason)
        full = check(self.item, "exalted", ["sinistral_exaltation"], weights=self.weights)
        self.assertFalse(full.applicable)
        self.assertIn("kein Präfix-Platz frei", full.reason)
        wrong = check(self.item, "chaos", ["greater_exaltation"], weights=self.weights)
        self.assertFalse(wrong.applicable)

    def test_without_weights_reasons_stay_but_no_percentages(self):
        result = check(self.item, "exalted", weights=None)
        self.assertEqual(result.weights_status, "missing")
        self.assertTrue(all(row.chance is None for row in result.outcomes))
        self.assertEqual(self.family(result, "IncreasedLife").reason, "Kein Präfix-Platz mehr offen")

    def test_borrowed_weights_are_marked(self):
        plain = check(self.item, "exalted", weights=self.weights)
        self.assertFalse(any("Näherung" in note for note in plain.notes))
        borrowed = Weights(self.weights.table, {}, {self.item.profile: "Boots"})
        result = check(self.item, "exalted", weights=borrowed)
        self.assertTrue(any("„Boots“" in note for note in result.notes))

    def test_currency_applicability(self):
        options = {key: (usable, reason) for key, _, usable, reason in currency_options(self.item)}
        self.assertFalse(options["regal"][0])
        self.assertTrue(options["chaos"][0])
        magic = parse_item(MAGIC_BOOTS)
        magic_options = {key: usable for key, _, usable, _ in currency_options(magic)}
        self.assertTrue(magic_options["augment"] and magic_options["regal"])
        self.assertFalse(magic_options["exalted"])
        regal = check(magic, "regal", weights=flat_weights(magic.profile))
        self.assertAlmostEqual(sum(row.chance for row in regal.outcomes), 1.0)


class UnknownWeightTests(unittest.TestCase):
    """Modifiers nobody has measured yet (new in a patch) never get an invented chance."""

    def setUp(self):
        self.item = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))
        self.full = flat_weights(self.item.profile)

    def without(self, *groups):
        info = _tier_info(self.item.profile)
        return Weights({tier: row for tier, row in self.full.table.items() if info[tier][1] not in groups}, {})

    def family(self, result, group):
        return next(row for row in result.outcomes if row.group == group)

    def test_unknown_modifier_is_possible_but_has_no_chance(self):
        plain = check(self.item, "exalted", targets=["LightningResistance"], weights=self.full)
        result = check(self.item, "exalted", targets=["LightningResistance"], weights=self.without("FireResistance"))
        fire = self.family(result, "FireResistance")
        self.assertEqual((fire.chance, fire.reason), (None, ""))
        self.assertTrue(all(tier.chance is None for tier in fire.tiers if tier.level <= 64))
        self.assertEqual(result.weights_status, "partial")
        self.assertTrue(any(note.startswith("Näherung: 1 mögliche") for note in result.notes))
        self.assertAlmostEqual(sum(row.chance or 0 for row in result.outcomes), 1.0)
        self.assertGreater(result.target_chance, plain.target_chance)     # an upper bound

    def test_target_without_weight_has_no_chance_instead_of_zero(self):
        result = check(self.item, "exalted", targets=["FireResistance"], weights=self.without("FireResistance"))
        self.assertIsNone(result.target_chance)
        self.assertIsNone(result.expected_attempts)
        goal = BuildGoal(["FireResistance"], "Test")
        self.assertIsNone(overview(self.item, "exalted", [], goal, weights=self.without("FireResistance")).unwanted)

    def test_mostly_unknown_pool_shows_no_percentages(self):
        for weights in (Weights({}, {}), Weights({tier: row for tier, row in self.full.table.items()
                                                  if tier.startswith("LightningResist")}, {})):
            result = check(self.item, "exalted", targets=["LightningResistance"], weights=weights)
            self.assertEqual(result.weights_status, "missing")
            self.assertIsNone(result.target_chance)
            self.assertFalse(any(row.chance for row in result.outcomes))
            self.assertIsNone(self.family(result, "LightningResistance").chance)
            self.assertEqual(self.family(result, "IncreasedLife").reason, "Kein Präfix-Platz mehr offen")


class SupplementTests(unittest.TestCase):
    """Our additions to the upstream crafting catalogue (modifiers of game version 1.0)."""

    def test_replaces_adds_and_marks_gone_tiers(self):
        craft = {"profiles": {"Boots": ["old", "keep"], "Rings": ["old"]}, "families": {"old": {}, "keep": {}}}
        apply_supplement(craft, {"schema": "poe2.craft-supplement.v1", "families": {"new": {"name": "x"}}, "profiles": {
            "Boots": {"replace": ["old"], "add": ["new"], "gone": ["T1"]}, "Unbekannt": {"add": ["new"]}}})
        self.assertEqual(craft["profiles"], {"Boots": ["keep", "new"], "Rings": ["old"]})
        self.assertEqual(craft["gone"], {"Boots": {"T1"}})
        self.assertIn("old", craft["families"])          # builds may still name it

    def test_shipped_data_is_consistent(self):
        mods, craft = catalogues()
        weights = load_weights()
        placeholders = [tier for tier, row in weights.table.items() if 1 in row.values()]
        self.assertEqual(placeholders, [])               # 1 only means "can roll", it is no weight
        for profile, families in craft["profiles"].items():
            self.assertEqual(len(families), len(set(families)), profile)
            self.assertTrue(all(family in craft["families"] for family in families), profile)
            tiers = [tier[0] for _, _, rows in _pool(profile) for tier in rows]
            self.assertEqual(len(tiers), len(set(tiers)), profile)
        self.assertIn("FireResist8", [tier[0] for _, _, rows in _pool("Body_Armours_int") for tier in rows])
        self.assertIn("MoreSpellDamageOnWeapon1", [tier[0] for _, _, rows in _pool("Wands") for tier in rows])


class StageTests(unittest.TestCase):
    """Greater and Perfect currencies: same action, higher minimum modifier level."""

    def setUp(self):
        self.item = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))
        self.weights = flat_weights(self.item.profile)

    def test_greater_and_perfect_exalted(self):
        for currency, level in (("greater_exalted", 35), ("perfect_exalted", 50)):
            result = check(self.item, currency, weights=self.weights)
            assert_minimum_level(self, result, level, 64)
            self.assertAlmostEqual(sum(row.chance for row in result.outcomes), 1.0)

    def test_exaltation_omens_work_with_every_stage(self):
        result = check(self.item, "perfect_exalted", ["greater_exaltation"], weights=self.weights)
        self.assertTrue(result.applicable, result.reason)
        self.assertAlmostEqual(sum(row.chance for row in result.outcomes), 2.0)

    def test_greater_and_perfect_transmutation_on_normal_item(self):
        normal = parse_item(NORMAL_BOOTS)
        self.assertEqual((normal.rarity, normal.mods), ("normal", []))
        weights = flat_weights(normal.profile)
        for currency, level in (("greater_transmute", 55), ("perfect_transmute", 70)):
            assert_minimum_level(self, check(normal, currency, weights=weights), level, 82)

    def test_greater_augment_on_magic_item(self):
        magic = parse_item(MAGIC_BOOTS)
        result = check(magic, "greater_augment", weights=flat_weights(magic.profile))
        self.assertTrue(result.applicable, result.reason)
        self.assertTrue(all(row.side == "suffix" for row in result.outcomes if row.chance))


class BuildGoalTests(unittest.TestCase):
    """Build targets from planned gear text, as PoB, Mobalytics and .build imports store it."""

    GEAR = {"boots": {"base": "Laced Boots", "sourceText": "\n".join((
        "Some Boots", "+41% to Fire Resistance", "35% increased Movement Speed", "+25 to Intelligence",
        "+52 to maximum Energy Shield"))}}

    def setUp(self):
        self.item = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))

    def test_targets_from_gear_text(self):
        goal = goal_from_gear(self.item, self.GEAR, "Test", "de")
        groups = [target.partition(":")[0] for target in goal.targets]
        self.assertEqual(groups[:2], ["FireResistance", "MovementVelocity"])
        self.assertNotIn("LocalEnergyShield", groups)        # dex boots cannot roll energy shield
        self.assertEqual(goal.source, "Test · Stiefel")
        self.assertTrue(all(":" in target for target in goal.targets))  # the roll sets a minimum tier

    def test_reasons_without_targets(self):
        self.assertIn("Kein Build", goal_from_gear(self.item, self.GEAR, "").reason)
        self.assertIn("keine Ausrüstung", goal_from_gear(self.item, {}, "Test").reason)
        text_only = {"boots": {"goal": "Tempo-Stiefel mit Widerständen"}}
        self.assertIn("Text-Hinweis: Tempo-Stiefel", goal_from_gear(self.item, text_only, "Test").reason)

    def test_wanted_mod_respects_minimum_tier(self):
        goal = BuildGoal(["IncreasedLife:3", "ColdResistance"], "Test")
        life, cold = self.item.mods[1], self.item.mods[3]     # Life T7, Cold Resistance T6
        self.assertFalse(goal.wanted_mod(life))
        self.assertTrue(goal.wanted_mod(cold))

    def test_overview_loss_risk_and_unwanted(self):
        weights = flat_weights(self.item.profile)
        goal = BuildGoal(["ColdResistance", "LightningResistance"], "Test")
        data = overview(self.item, "chaos", [], goal, weights=weights)
        self.assertAlmostEqual(data.loss_risk, 1 / 3)
        wanted = sum(row.chance for row in data.result.outcomes if row.group in ("ColdResistance", "LightningResistance"))
        self.assertAlmostEqual(data.unwanted, 1 - wanted)
        double = overview(self.item, "exalted", ["greater_exaltation"], goal, weights=weights)
        self.assertTrue(double.multi)
        # Two new suffixes, but only Lightning Resistance is wanted and free: one of them is surely unwanted.
        self.assertAlmostEqual(double.unwanted, 1.0)


class NewCurrencyTests(unittest.TestCase):
    def setUp(self):
        self.mask = parse_item((FIXTURES / "normal_helmet_en.txt").read_text(encoding="utf-8"))
        self.boots = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))
        self.weights = flat_weights(self.mask.profile)

    def test_normal_copy_without_mod_headers_parses(self):
        self.assertEqual((self.mask.rarity, self.mask.base, self.mask.item_level), ("normal", "Tribal Mask", 41))
        self.assertEqual(self.mask.profile, "Helmets_dex_int")

    def test_alchemy_adds_four_modifiers(self):
        result = check(self.mask, "alchemy", [], ["IncreasedLife"], weights=self.weights)
        self.assertTrue(result.applicable)
        self.assertAlmostEqual(sum(row.chance for row in result.outcomes if row.chance), 4.0)
        for row in result.outcomes:
            self.assertLessEqual(row.chance or 0.0, 1.0 + 1e-9)
        self.assertGreater(result.target_chance, 0.0)
        self.assertLess(result.target_chance, 1.0)

    def test_alchemy_omen_fills_the_prefixes(self):
        result = check(self.mask, "alchemy", ["sinistral_alchemy"], weights=self.weights)
        prefixes = sum(row.chance for row in result.outcomes if row.chance and row.side == "prefix")
        self.assertAlmostEqual(prefixes, 3.0)

    def test_alchemy_replaces_a_magic_items_modifiers(self):
        text = (FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8").replace("Rarity: Rare", "Rarity: Magic")
        magic = parse_item(text)
        result = check(magic, "alchemy", [], weights=flat_weights(magic.profile))
        self.assertTrue(result.applicable)
        self.assertTrue(all(row.chance == 1.0 for row in result.removals))

    def test_regal_stages_carry_minimum_levels(self):
        currencies = {key for key, *_ in currency_options(self.mask)}
        self.assertTrue({"greater_regal", "perfect_regal", "alchemy", "fracturing"} <= currencies)
        from poe2_craftcheck_engine import rules
        self.assertEqual(rules()["currencies"]["greater_regal"]["minModLevel"], 35)
        self.assertEqual(rules()["currencies"]["perfect_regal"]["minModLevel"], 50)

    def test_fracturing_needs_four_mods_and_no_fractured_one(self):
        result = check(self.boots, "fracturing", [], weights=self.weights)
        self.assertFalse(result.applicable)          # the fixture's movement speed is already fractured
        clean = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8").replace(" (fractured)", ""))
        result = check(clean, "fracturing", [], ["ColdResistance"], weights=self.weights)
        self.assertTrue(result.applicable)
        self.assertEqual([round(row.chance, 3) for row in result.fractures], [.25] * 4)
        self.assertAlmostEqual(result.target_chance, .25)
        three = parse_item("\n".join(line for line in (FIXTURES / "rare_boots_en.txt").read_text(
            encoding="utf-8").replace(" (fractured)", "").splitlines() if "Cold" not in line and "Narwhal" not in line))
        self.assertIn("mindestens 4", check(three, "fracturing", [], weights=self.weights).reason)


class DivineTests(unittest.TestCase):
    def setUp(self):
        self.boots = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))

    def test_value_position_and_chances(self):
        result = check(self.boots, "divine", [])
        self.assertTrue(result.applicable)
        life = next(row for row in result.values if "Life" in row.line)    # +32(30-39): 10 values
        self.assertEqual(life.line, "+32 to maximum Life")
        self.assertAlmostEqual(life.better, .7)
        self.assertAlmostEqual(life.same, .1)
        self.assertAlmostEqual(life.worse, .2)
        self.assertAlmostEqual(life.best, .1)
        self.assertAlmostEqual(life.position, 2 / 9)
        self.assertFalse(any("Movement" in row.line for row in result.values))   # no range in the text

    def test_two_values_use_their_sum(self):
        text = (FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8").replace(
            "+32(30-39) to maximum Life", "Adds 1(1-2) to 3(3-4) Fire Damage")
        row = next(r for r in check(parse_item(text), "divine", []).values if "Fire" in r.line)
        self.assertAlmostEqual(row.worse, 0.0)
        self.assertAlmostEqual(row.same, .25)
        self.assertAlmostEqual(row.better, .75)

    def test_build_target_keeps_all_wanted_values(self):
        result = check(self.boots, "divine", [], ["ColdResistance", "IncreasedLife"])
        life = next(row for row in result.values if "Life" in row.line)
        cold = next(row for row in result.values if "Cold" in row.line)
        self.assertAlmostEqual(result.target_chance, (life.better + life.same) * (cold.better + cold.same))

    def test_needs_ranges(self):
        mask = parse_item((FIXTURES / "normal_helmet_en.txt").read_text(encoding="utf-8"))
        self.assertFalse(check(mask, "divine", []).applicable)


class VaalTests(unittest.TestCase):
    def test_outcomes_follow_item_class_and_rarity(self):
        mask = parse_item((FIXTURES / "normal_helmet_en.txt").read_text(encoding="utf-8"))
        result = check(mask, "vaal", [])
        self.assertTrue(result.applicable)
        self.assertTrue(any("Sockel" in text for text in result.info))
        self.assertFalse(any("neu gewürfelt" in text for text in result.info))   # a normal item has no mods
        boots = parse_item((FIXTURES / "rare_boots_en.txt").read_text(encoding="utf-8"))
        self.assertTrue(any("neu gewürfelt" in text for text in check(boots, "vaal", []).info))

    def test_nothing_happens_is_always_listed(self):
        mask = parse_item((FIXTURES / "normal_helmet_en.txt").read_text(encoding="utf-8"))
        plain = check(mask, "vaal", []).info
        omen = check(mask, "vaal", ["corruption"]).info
        self.assertTrue(plain[0].startswith("Nichts passiert"))
        self.assertTrue(omen[0].startswith("Nichts passiert"))
        self.assertIn("Omen of Corruption", omen[0])

    def test_corrupted_item_is_final(self):
        text = (FIXTURES / "normal_helmet_en.txt").read_text(encoding="utf-8") + "--------\nCorrupted\n"
        self.assertFalse(check(parse_item(text), "vaal", []).applicable)


class FakeClipboard:
    def __init__(self, text):
        self.text, self.counter = text, 1

    def has_only_text(self):
        return True

    def read_text(self):
        return self.text

    def write_text(self, text):
        self.text, self.counter = text, self.counter + 1

    def sequence(self):
        return self.counter


class CaptureTests(unittest.TestCase):
    ITEM = "Item Class: Boots\nRarity: Rare\n"

    def test_restores_previous_text(self):
        board = FakeClipboard("mein Chattext")
        capture = capture_item(timeout=.2, clipboard=board, send_copy=lambda: board.write_text(self.ITEM))
        self.assertEqual(capture.text, self.ITEM)
        self.assertEqual(board.text, "mein Chattext")

    def test_empties_when_nothing_was_there(self):
        board = FakeClipboard(None)
        capture_item(timeout=.2, clipboard=board, send_copy=lambda: board.write_text(self.ITEM))
        self.assertIsNone(board.text)

    def test_no_item_under_cursor(self):
        board = FakeClipboard("mein Chattext")
        capture = capture_item(timeout=.1, clipboard=board, send_copy=lambda: None)
        self.assertIsNone(capture.text)
        self.assertTrue(capture.reason.startswith("Kein Item unter der Maus"))
        self.assertEqual(board.text, "mein Chattext")

    def test_german_text_reaches_the_parser(self):
        board = FakeClipboard("mein Chattext")
        german = "Gegenstandsklasse: Helme\nSeltenheit: Normal\n"
        capture = capture_item(timeout=.2, clipboard=board, send_copy=lambda: board.write_text(german))
        self.assertEqual(capture.text, german)

    def test_other_text_is_not_an_item(self):
        board = FakeClipboard(None)
        capture = capture_item(timeout=.2, clipboard=board, send_copy=lambda: board.write_text("hallo"))
        self.assertIsNone(capture.text)
        self.assertIn("keinen Itemtext", capture.reason)

    @unittest.skipUnless(sys.platform == "win32" and os.environ.get("POE2_CLIPBOARD_TEST") == "1",
                         "touches the real clipboard; set POE2_CLIPBOARD_TEST=1")
    def test_real_windows_clipboard_round_trip(self):
        from poe2_item_capture import WindowsClipboard

        board = WindowsClipboard()
        if not board.has_only_text():
            self.skipTest("Zwischenablage enthält kein reines Textformat; nicht überschreiben.")
        before = board.read_text()
        capture = capture_item(timeout=.5, clipboard=board, send_copy=lambda: board.write_text(self.ITEM + "äöü"))
        self.assertEqual(capture.text, self.ITEM + "äöü")
        self.assertEqual(board.read_text(), before)


if __name__ == "__main__":
    unittest.main()
