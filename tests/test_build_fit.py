import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))

from poe2_crafting_item import parse_item  # noqa: E402
from poe2_crafting_view import BuildGoal, LaterGoal, build_fit  # noqa: E402


def item(name):
    return parse_item((HERE / "fixtures" / name).read_text(encoding="utf-8"))


class BuildFitTest(unittest.TestCase):
    """The rare boots carry Movement Speed T3, Life T7, Evasion T5 (all 3 prefixes) and Cold Resistance T6 (1 of 3
    suffixes)."""

    def test_all_build_mods_on_the_item(self):
        goal = BuildGoal(["MovementVelocity:3", "IncreasedLife:7", "ColdResistance:6"], "Test · Stiefel", base="Laced Boots")
        fit = build_fit(item("rare_boots_en.txt"), goal)
        self.assertEqual(fit.verdict, "great")
        self.assertEqual(len(fit.hits), 3)
        self.assertEqual(fit.missing, [])

    def test_some_missing_and_some_too_low(self):
        goal = BuildGoal(["MovementVelocity:3", "IncreasedLife:2", "FireResistance", "LightningResistance"], "Test")
        fit = build_fit(item("rare_boots_en.txt"), goal)
        self.assertEqual(fit.verdict, "weak")
        self.assertEqual([mod.group for mod in fit.hits], ["MovementVelocity"])
        self.assertEqual([(mod.group, best) for mod, best in fit.low], [("IncreasedLife", 2)])
        self.assertEqual([name for name, _ in fit.missing], ["Fire Resistance", "Lightning Resistance"])
        self.assertTrue(all(side == "suffix" for _, side in fit.missing))
        self.assertEqual(fit.free, {"prefix": 0, "suffix": 2})
        self.assertTrue(any("2 Suffix frei" in note for note in fit.notes))

    def test_half_is_usable(self):
        goal = BuildGoal(["MovementVelocity", "IncreasedLife", "FireResistance", "LightningResistance"], "Test")
        self.assertEqual(build_fit(item("rare_boots_en.txt"), goal).verdict, "usable")

    def test_nothing_the_build_wants(self):
        goal = BuildGoal(["FireResistance", "LightningResistance"], "Test")
        fit = build_fit(item("rare_boots_en.txt"), goal)
        self.assertEqual(fit.verdict, "no")
        self.assertIn("keiner der 2", fit.headline)

    def test_other_base_is_mentioned(self):
        goal = BuildGoal(["MovementVelocity"], "Test", base="Sekhema Sandals")
        fit = build_fit(item("rare_boots_en.txt"), goal)
        self.assertTrue(any("Sekhema Sandals" in note for note in fit.notes))

    def test_white_base(self):
        helmet = item("normal_helmet_en.txt")
        self.assertEqual(build_fit(helmet, BuildGoal(["IncreasedLife"], "Test", base="Tribal Mask")).verdict, "base")
        self.assertEqual(build_fit(helmet, BuildGoal(["IncreasedLife"], "Test", base="Horned Crown")).verdict, "weak")

    def test_mods_for_a_later_phase(self):
        """Early phases plan cheap mods, a later one the real goal: the item already has it."""
        now = BuildGoal(["ColdResistance", "FireResistance"], "Test")
        later = [LaterGoal("Kelari", 21, BuildGoal(["ColdResistance", "LightningResistance"], "Test")),
                 LaterGoal("Archon", 40, BuildGoal(["MovementVelocity:3", "IncreasedLife:7", "ColdResistance:6"], "Test")),
                 LaterGoal("Puppet", 65, BuildGoal(["MovementVelocity:1", "IncreasedLife:7"], "Test"))]
        fit = build_fit(item("rare_boots_en.txt"), now, later)
        self.assertEqual(fit.verdict, "usable")
        self.assertEqual([(mod.group, phase.label) for mod, phase in fit.later_mods],
                         [("MovementVelocity", "Archon"), ("IncreasedLife", "Archon")])
        phase, later_fit = fit.later
        self.assertEqual((phase.label, later_fit.verdict), ("Archon", "great"))
        self.assertEqual(phase.caption, "ab Level 40 · Archon")

    def test_no_later_hint_when_now_is_as_good(self):
        now = BuildGoal(["MovementVelocity", "IncreasedLife"], "Test")
        later = [LaterGoal("Archon", 40, BuildGoal(["MovementVelocity", "ColdResistance"], "Test")),
                 LaterGoal("Trade", 101, BuildGoal(["Intelligence"], "Test"))]
        fit = build_fit(item("rare_boots_en.txt"), now, later)
        self.assertIsNone(fit.later)
        self.assertEqual([phase.label for _, phase in fit.later_mods], ["Archon"])
        self.assertEqual(later[1].caption, "ab Endgame · Trade")

    def test_no_goal_no_verdict(self):
        fit = build_fit(item("rare_boots_en.txt"), BuildGoal(reason="Kein Build geladen."))
        self.assertEqual(fit.verdict, "unknown")
        self.assertEqual(fit.headline, "Kein Build geladen.")


if __name__ == "__main__":
    unittest.main()
