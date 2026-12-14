import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from poe2_playtime import MAP_RUNS, Tracker, merged, segment_of, is_passive  # noqa: E402

P = "2026/11/12 {} 1 a [INFO Client 1] "
D = "2026/11/12 {} 1 a [DEBUG Client 1] "


def log(*rows, choices=None):
    tracker = Tracker(choices)
    for time, text in rows:
        prefix = (D if text.startswith("Generating") else P).format(time)
        tracker.feed("2026/11/12 " + time + " ***** LOG FILE OPENING *****" if text == "OPEN" else prefix + text)
    return tracker


def enter(time, level, area_id, name):
    return [(time, f'Generating level {level} area "{area_id}" with seed 1'), (time, "[SCENE] Set Source [(null)]"),
            (time, f"[SCENE] Set Source [{name}]")]


LOGIN = "Async connecting to fra.login.pathofexile2.com:21267"
INSTANCE = "Got Instance Details from login server"


def at(time):
    """The timestamp of a test line at this time of day."""
    from datetime import datetime
    return int(datetime.strptime("2026/11/12 " + time, "%Y/%m/%d %H:%M:%S").timestamp())


class PlaytimeTest(unittest.TestCase):
    def test_act_6_ends_the_campaign_without_an_interlude(self):
        tracker = log(*enter("10:00:00", 60, "G5_16", "Square of the Saviour"), ("10:01:00", ": Anna (Witch) is now level 60"),
                      *enter("10:05:00", 64, "G6_6_2", "Nexus of Nightmare"),
                      *enter("10:10:00", 65, "G_Endgame_Town", "The Ziggurat Refuge"),
                      *enter("10:12:00", 65, "MapTrail", "Trail"))
        char = tracker.characters["Anna"]
        kinds = [kind for _, kind, _ in char.milestones]
        self.assertIn("done:act5", kinds)
        self.assertIn("done:act6", kinds)
        self.assertNotIn("interlude", char.segments)
        self.assertFalse(any("interlude" in kind for kind in kinds))

    def test_areas_belong_to_acts_towns_are_passive(self):
        self.assertEqual(segment_of("G3_14"), "act3")
        self.assertEqual(segment_of("P2_1"), "interlude")
        # Acts 5 and 6 as the game client 1.0 names them, and the areas of the Conquerors league.
        tips = Path(__file__).resolve().parents[1] / "app" / "poe2_campaign_tips.json"
        areas = json.loads(tips.read_text(encoding="utf-8"))["clientAreaIds"]
        late = [area for area in areas if area.startswith(("G5_", "G6_"))]
        self.assertEqual(len(late), 26)
        for area in late:
            self.assertEqual(segment_of(area, "act1"), f"act{area[1]}", area)
            self.assertEqual(is_passive(area), area.endswith("town"), area)
        self.assertEqual(segment_of("Conquerors_ForestCamp", "act1"), "act1")
        for area in ("Conquerors_ForestCamp_Endgame", "Conquerors_Village_Offense_Endgame_Story",
                     "Conquerors_Castle_Karui", "Conquerors_Endgame_Recruit"):
            self.assertEqual(segment_of(area, "act4"), "endgame", area)
        self.assertEqual(segment_of("MapRustbowl"), "endgame")
        self.assertEqual(segment_of("HideoutDivine", "act4"), "act4")
        self.assertTrue(is_passive("G1_town") and is_passive("HideoutCanal") and is_passive("P3_Town"))
        self.assertFalse(is_passive("G1_1"))

    def test_new_character_active_passive_afk_and_acts(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:05", 1, "G1_1", "The Riverbank"),
                      ("20:04:05", ": Test (Druid) is now level 2"),
                      ("20:08:05", ": Test has been slain."),
                      *enter("20:10:05", 15, "G1_town", "Clearfell Encampment"),
                      ("20:12:05", ": AFK mode is now ON. Autoreply \"x\""),
                      ("20:30:05", ": AFK mode is now OFF."),
                      ("20:31:05", "tick"),
                      *enter("20:32:05", 22, "G2_1", "Vastiri Outskirts"),
                      ("20:36:05", ": Test (Oracle) is now level 3"))
        char = tracker.characters["Test"]
        act1 = char.segments["act1"]
        self.assertEqual(act1.areas["The Riverbank"].active, 600)          # 20:00:05 -> 20:10:05, before the name
        self.assertEqual(act1.areas["The Riverbank"].deaths, 1)
        self.assertEqual(act1.areas["Clearfell Encampment"].passive, 120 + 60 + 60)   # AFK 20:12-20:30 not counted
        self.assertEqual(act1.active, 600)
        self.assertEqual(char.segments["act2"].active, 240)
        kinds = [kind for _, kind, _ in char.milestones]
        self.assertIn("done:act1", kinds)
        self.assertIn("start:act2", kinds)
        self.assertIn("ascend", kinds)
        played = {kind: char.played_at[(ts, kind)] for ts, kind, _ in char.milestones}
        self.assertEqual(played["created"], 240)                         # the first area until the name showed
        self.assertEqual(played["done:act1"], 600 + 240)                 # play time, not wall time (AFK left out)

    def test_stays_one_by_one_for_the_history(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 15, "G1_town", "Clearfell Encampment"),
                      ("20:00:01", ": Test (Druid) is now level 15"),
                      *enter("20:02:00", 16, "G1_3", "Clearfell"), ("20:05:00", ": Test has been slain."),
                      *enter("20:06:00", 15, "G1_town", "Clearfell Encampment"),
                      *enter("20:07:00", 16, "G1_3", "Clearfell"), ("20:09:00", "tick"))
        stays = tracker.characters["Test"].segments["act1"].stays
        self.assertEqual([(s[1], s[4], s[5], s[6]) for s in stays],
                         [("Clearfell Encampment", 0.0, 120.0, 0), ("Clearfell", 240.0, 0.0, 1),
                          ("Clearfell Encampment", 0.0, 60.0, 0), ("Clearfell", 120.0, 0.0, 0)])
        areas = tracker.characters["Test"].segments["act1"].areas
        self.assertEqual((areas["Clearfell"].visits, areas["Clearfell"].active), (2, 360.0))   # the sum view

    def test_campaign_keeps_every_stay_endgame_the_last(self):
        from poe2_playtime import STAYS
        rows = [("20:00:00", "OPEN"), *enter("20:00:00", 15, "G1_town", "Clearfell Encampment"),
                ("20:00:01", ": Test (Druid) is now level 15")]
        for index in range(STAYS + 30):                                     # back and forth: act 1, then a map
            minute = f"{20 + index // 60:02d}:{index % 60:02d}"
            rows += enter(minute + ":10", 16, "G1_3", "Clearfell") + enter(minute + ":40", 30, f"Map{index}", f"Map {index}")
        segments = log(*rows).characters["Test"].segments
        self.assertEqual(len(segments["act1"].stays), STAYS + 31)            # the campaign: all of them
        self.assertEqual(len(segments["endgame"].stays), STAYS)              # the endgame: only the last

    def test_after_the_game_started_time_counts_from_the_first_real_area(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:00:01", ": Test (Lich) is now level 80"),
                      *enter("20:01:00", 80, "MapSavanna", "Savannah"), *enter("20:05:00", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:06:00", "OPEN"), *enter("20:06:10", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:08:00", "tick"))
        char = tracker.characters["Test"]
        self.assertNotIn("act1", char.segments)                         # no "Akt 1" for an endgame character
        self.assertEqual(char.segments["endgame"].active, 240)
        self.assertEqual(char.segments["endgame"].passive, 60)           # the hideout after the map: endgame
        self.assertIsNone(tracker.area[3])                               # after the restart: waiting
        self.assertEqual(tracker.now_spent(tracker.last_ts + 30), 0.0)

    def test_a_confirmed_character_gets_the_time_from_its_login_on(self):
        rows = [("20:00:00", "OPEN"), ("20:00:01", LOGIN), *enter("20:00:05", 65, "HideoutCanal", "Canal Hideout"),
                ("20:00:06", ": Alt (Witch) is now level 30"),
                ("21:00:00", "OPEN"), ("21:00:10", LOGIN), *enter("21:00:20", 65, "HideoutCanal", "Canal Hideout"),
                *enter("21:01:00", 82, "MapSavanna", "Savannah"), ("21:05:00", ": Main has been slain."),
                ("21:09:00", "tick")]
        guessed = log(*rows)                                             # no answer: Alt was the last one named
        self.assertNotIn("endgame", guessed.characters["Alt"].segments)   # (a level 82 map is too high for Alt)
        tracker = log(*rows, choices={at("21:00:10"): "Main"})
        main = tracker.characters["Main"]
        self.assertEqual(main.segments["endgame"].active, 480)          # the map, before any level-up of Main
        self.assertEqual(main.deaths, 1)
        self.assertNotIn("endgame", tracker.characters["Alt"].segments)
        self.assertTrue(tracker.confirmed)

    def test_a_new_character_chosen_at_login_is_named_by_its_first_level_up(self):
        tracker = log(("20:00:00", "OPEN"), ("20:00:01", LOGIN), *enter("20:00:05", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:00:06", ": Alt (Witch) is now level 80"), ("20:30:00", LOGIN),
                      *enter("20:31:00", 1, "G1_1", "The Riverbank"), ("20:35:00", ": Neu (Monk) is now level 2"),
                      ("20:36:00", "tick"), choices={at("20:30:00"): ""})
        self.assertEqual(tracker.characters["Neu"].segments["act1"].active, 300)
        self.assertNotIn("act1", tracker.characters["Alt"].segments)
        self.assertEqual(tracker.characters["Neu"].level, 2)

    def test_the_login_hook_can_answer_before_the_choice_is_looked_up(self):
        tracker = Tracker()
        seen = []
        tracker.on_login = lambda login, entered: (seen.append(entered), tracker.choices.setdefault(int(login), "Main"))
        for time, text in (("20:00:00", "OPEN"), ("20:00:01", LOGIN), ("20:00:20", INSTANCE),
                           ("20:00:22", ": Main (Lich) is now level 91")):
            tracker.feed(("2026/11/12 " + time + " ***** LOG FILE OPENING *****") if text == "OPEN"
                         else P.format(time) + text)
        self.assertEqual(seen, [at("20:00:20")])                       # asked when the character came in
        self.assertEqual(tracker.current, "Main")
        self.assertEqual(tracker.characters["Main"].level, 91)
        self.assertFalse(any(kind.startswith("level") for _, kind, _ in tracker.characters["Main"].milestones))

    def test_live_answers_bind_to_logins_and_survive_a_restart(self):
        import json
        import tempfile
        import time
        from poe2_playtime import LivePlaytime

        def wait(condition, seconds=10):
            end = time.time() + seconds
            while time.time() < end and not condition():
                time.sleep(0.05)
            return condition()

        now = time.time()

        def line(offset, text):
            stamp = time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(now + offset))
            return (f"{stamp} ***** LOG FILE OPENING *****" if text == "OPEN"
                    else f"{stamp} 1 a [{'DEBUG' if text.startswith('Generating') else 'INFO'} Client 1] {text}")

        with tempfile.TemporaryDirectory() as folder:
            log_path, answers = Path(folder) / "Client.txt", Path(folder) / "playtime_choices.json"
            log_path.write_text("\n".join([line(-700, "OPEN"), line(-699, LOGIN),
                                           line(-698, ": Alt (Witch) is now level 30"),
                                           line(-600, "OPEN"), line(-599, LOGIN),
                                           line(-590, 'Generating level 65 area "HideoutCanal" with seed 1'),
                                           line(-589, "[SCENE] Set Source [Canal Hideout]"), ""]), encoding="utf-8")
            live = LivePlaytime(lambda: log_path, None, answers).start()
            try:
                self.assertTrue(wait(lambda: live.ready))
                self.assertEqual(live.proposal(), "Alt")
                # The session is running: the answer binds to its login, the log is read again.
                self.assertEqual(live.choose("Main", now=now - 580), "bound")
                self.assertTrue(wait(lambda: live.confirmed() == "Main"))
                saved = json.loads(answers.read_text(encoding="utf-8"))["choices"]
                self.assertEqual([entry["name"] for entry in saved], ["Main"])
                # Answered before the next login: it applies to that login, no question.
                self.assertEqual(live.choose("Alt", now=now + 4000), "pending")
                with open(log_path, "a", encoding="utf-8") as stream:
                    stream.write("\n".join([line(4010, "OPEN"), line(4011, LOGIN), line(4020, INSTANCE), ""]))
                self.assertTrue(wait(lambda: live.confirmed() == "Alt"))
                self.assertIsNone(live.take_login())
                # The character select alone (a login without a character coming in) asks nothing ...
                with open(log_path, "a", encoding="utf-8") as stream:
                    stream.write(line(4050, LOGIN) + "\n")
                time.sleep(1.5)
                self.assertIsNone(live.take_login())
                # ... the chosen character coming into the world does.
                with open(log_path, "a", encoding="utf-8") as stream:
                    stream.write(line(4060, INSTANCE) + "\n")
                self.assertTrue(wait(lambda: bool(live.logins)))
                self.assertIsNotNone(live.take_login())
            finally:
                live.stop.set()
            # A restart of the companion: the answers are read again.
            again = LivePlaytime(lambda: log_path, None, answers).start()
            try:
                self.assertTrue(wait(lambda: again.ready and again.tracker.characters.get("Main") is not None))
                self.assertEqual(sorted(again.choices.values()), ["Alt", "Main"])
            finally:
                again.stop.set()

    def test_symbol_of_the_base_class_portrait_of_the_ascendancy(self):
        import poe2_class_symbols as classes
        self.assertEqual(classes.base_class("Oracle"), "Druid")
        self.assertEqual(classes.base_class("Druid"), "Druid")
        self.assertTrue(classes.ascended("Disciple of Varashta"))
        self.assertFalse(classes.ascended("Witch"))
        art = classes.ART
        for name in ("Druid", "Oracle", "Disciple of Varashta", "Mercenary"):
            self.assertTrue((art / "symbols" / f"{classes.slug(classes.base_class(name))}_16.png").is_file(), name)
        for base in ("Druid", "Huntress", "Mercenary", "Monk", "Ranger", "Sorceress", "Warrior", "Witch"):
            self.assertTrue((art / "portraits" / f"{classes.slug(base)}.png").is_file(), base)   # before ascending
        for ascendancy in classes._ascendancies():
            key = classes.PORTRAIT_ALIASES.get(classes.slug(ascendancy), classes.slug(ascendancy))
            self.assertTrue((art / "portraits" / f"{key}.png").is_file(), ascendancy)
            self.assertTrue((art / "portraits" / f"{key}_s.png").is_file(), ascendancy)

    def test_the_classes_of_1_0_in_every_spelling(self):
        import poe2_class_symbols as classes
        from poe2_ascendancies import ascendancies
        new = {"Master at Arms": "Duelist", "Knight": "Duelist", "Assassin": "Shadow", "Infiltrator": "Shadow"}
        for ascendancy, base in new.items():               # the interchange data and the passive tree agree
            self.assertEqual(classes.base_class(ascendancy), base)
            row = ascendancies()[ascendancy]
            self.assertEqual(row["class"], base)
            self.assertEqual(classes.slug(row["de"]), classes.slug(ascendancy))
        for name in ("Master at Arms", "Master-at-Arms", "Waffenmeister"):
            self.assertEqual(classes.base_class(name), "Duelist")
            self.assertTrue(classes.ascended(name))
            self.assertEqual(classes.slug(name), "master-at-arms")
            self.assertTrue((classes.ART / "portraits" / f"{classes.slug(name)}.png").is_file())
        self.assertFalse(classes.ascended("Shadow"))
        self.assertTrue((classes.ART / "portraits" / "shadow.png").is_file())
        for base in ("duelist", "shadow"):
            for size in ("", "_s"):
                self.assertTrue((classes.ART / "portraits" / f"{base}{size}.png").is_file(), base + size)
        for base in ("duelist", "shadow"):
            self.assertTrue((classes.ART / "symbols" / f"{base}_16.png").is_file(), base)
        for name in ("Master at Arms", "Master-at-Arms", "Knight"):
            tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 1, "G1_1", "The Riverbank"),
                          ("20:01:00", ": Test (Duelist) is now level 2"),
                          ("20:02:00", f": Test ({name}) is now level 3"))
            char = tracker.characters["Test"]
            self.assertEqual((char.ascendancy, char.level), (name, 3))
            self.assertTrue(any(kind == "ascend" for _, kind, _ in char.milestones))

    def test_the_timer_bar_follows_the_map_being_played_in_the_endgame(self):
        from poe2_playtime import LivePlaytime

        def live(*rows):
            playtime = LivePlaytime(lambda: None)        # never started: the test feeds the tracker itself
            playtime.tracker = log(("20:00:00", "OPEN"), ("20:00:00", LOGIN),
                                   *enter("20:00:00", 65, "HideoutCanal", "Canal Hideout"),
                                   ("20:00:01", ": Test (Lich) is now level 80"), *rows)
            return playtime

        map_and_portal = [*enter("20:01:00", 80, "MapSavanna", "Savannah"),
                          *enter("20:05:00", 65, "HideoutCanal", "Canal Hideout"),
                          *enter("20:06:00", 80, "MapSavanna", "Savannah")]   # back through the portal: same run
        playing = live(*map_and_portal)
        # In the map: its time ticks, the visits before the portal included, as in the analysis' table.
        self.assertEqual(playing.current_run(now=at("20:07:30")), ("Savannah", "MapSavanna", 330.0, True, 0.0))
        self.assertEqual(playing.tracker.characters["Test"].map_runs[-1][3], 240.0)
        waiting = live(*map_and_portal, *enter("20:08:00", 65, "HideoutCanal", "Canal Hideout"))
        # In the hideout: the map's time stands still; the passive time counts from leaving the map.
        self.assertEqual(waiting.current_run(now=at("20:09:00")), ("Savannah", "MapSavanna", 360.0, False, 60.0))
        # No map since the login, or an active area that is no run: the bar shows the endgame's sums as before.
        self.assertIsNone(live().current_run(now=at("20:01:00")))
        again = live(*map_and_portal, *enter("20:08:00", 65, "HideoutCanal", "Canal Hideout"),
                     ("20:10:00", LOGIN), ("20:10:01", INSTANCE),
                     *enter("20:10:05", 65, "HideoutCanal", "Canal Hideout"))
        self.assertIsNone(again.current_run(now=at("20:10:30")))
        league = live(*map_and_portal, *enter("20:08:00", 70, "Conquerors_Castle_Ezomyte", "Rathmire"))
        self.assertIsNone(league.current_run(now=at("20:08:30")))

    def test_trials_belong_to_their_act_and_leave_no_trace_in_the_endgame(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:00:01", ": Test (Lich) is now level 80"),
                      *enter("20:01:00", 80, "MapSavanna", "Savannah"),
                      *enter("20:05:00", 65, "HideoutCanal", "Canal Hideout"),
                      *enter("20:06:00", 22, "G2_13", "Trial of the Sekhemas"),
                      *enter("20:07:00", 61, "Sanctum_2_Foyer_3", "Trial of the Sekhemas"),
                      *enter("20:11:00", 65, "HideoutCanal", "Canal Hideout"),
                      *enter("20:12:00", 65, "G3_10_Airlock", "The Temple of Chaos"),
                      *enter("20:13:00", 75, "G3_10", "The Trial of Chaos"),
                      *enter("20:17:00", 65, "HideoutCanal", "Canal Hideout"), ("20:19:00", "tick"))
        char = tracker.characters["Test"]
        self.assertEqual(char.segments["act2"].active, 60 + 240)             # antechamber and rooms
        self.assertEqual(char.segments["act3"].active, 240)                  # the Trial of Chaos
        self.assertEqual(char.segments["act3"].passive, 60)                  # its antechamber stays passive
        # the hideouts after the trials stay in the endgame (the first one, right after the start, waits)
        self.assertEqual(char.segments["endgame"].passive, 60 + 60 + 120)
        self.assertEqual(char.segments["endgame"].active, 240)
        self.assertEqual([run[1] for run in char.map_runs], ["Savannah"])  # trials are no endgame runs
        self.assertNotIn("Trial of Chaos", char.endgame["mechanic"])
        self.assertNotIn("Sekhemas", char.endgame["mechanic"])
        kinds = [kind for _, kind, _ in char.milestones]
        self.assertNotIn("start:act2", kinds)                                # no campaign milestones from trials
        self.assertNotIn("start:act3", kinds)

    def test_trials_in_the_campaign_count_for_their_act(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 30, "G2_1", "Vastiri Outskirts"),
                      ("20:00:01", ": Test (Druid) is now level 30"),
                      *enter("20:02:00", 22, "G2_13", "Trial of the Sekhemas"),
                      *enter("20:05:00", 32, "G2_town", "The Ardura Caravan"), ("20:06:00", "tick"))
        segments = tracker.characters["Test"].segments
        self.assertEqual(segments["act2"].active, 120 + 180)
        self.assertEqual(segments["act2"].passive, 60)

    def test_pause_and_game_restart_are_not_play(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 30, "G2_1", "Vastiri Outskirts"),
                      ("20:00:10", ": Test (Druid) is now level 30"),
                      ("21:00:10", "tick"),                                # an hour without lines: 5 min at most
                      ("21:00:20", "OPEN"), ("21:30:00", "tick"))
        self.assertEqual(tracker.characters["Test"].segments["act2"].active, 10 + 300 + 10)   # +10 s until the restart

    def test_map_runs_portal_back_and_limit(self):
        rows = [("20:00:00", "OPEN"), *enter("20:00:00", 70, "HideoutCanal", "Canal Hideout"),
                ("20:00:01", ": Test (Lich) is now level 70")]
        rows += [*enter("20:01:00", 70, "MapRustbowl", "Rustbowl"), *enter("20:05:00", 70, "HideoutCanal", "Canal Hideout"),
                 *enter("20:06:00", 70, "MapRustbowl", "Rustbowl"), ("20:09:00", ": Test has been slain."),
                 *enter("20:10:00", 70, "HideoutCanal", "Canal Hideout")]
        tracker = log(*rows)
        runs = tracker.characters["Test"].map_runs
        self.assertEqual(len(runs), 1)                                       # back through the portal: same run
        self.assertEqual(runs[0][1], "Rustbowl")
        self.assertEqual(runs[0][3], 240 + 240)
        self.assertEqual(runs[0][4], 1)
        many = [("20:00:00", "OPEN"), ("20:00:01", ": Test (Lich) is now level 70")]
        for index in range(MAP_RUNS + 10):
            minute = f"{20 + index // 60:02d}:{index % 60:02d}:30"
            many += enter(minute, 70, f"Map{index}", f"Map {index}")
        self.assertEqual(len(log(*many).characters["Test"].map_runs), MAP_RUNS)

    def test_high_maps_before_a_level_up_are_someone_else(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 10, "G1_3", "Clearfell"),
                      ("20:00:01", ": Test (Druid) is now level 10"),
                      *enter("20:01:00", 80, "MapSlash", "Slash"), ("20:05:00", ": Test has been slain."),
                      ("20:09:00", "tick"))
        char = tracker.characters["Test"]
        self.assertNotIn("endgame", char.segments)
        self.assertEqual(char.deaths, 0)

    def test_weapon_set_points_not_twice_as_passive_points(self):
        def bonuses(*rows):
            tracker = log(("20:00:00", "OPEN"), ("20:00:01", ": Test (Druid) is now level 20"), *rows)
            return [text for _, kind, text in tracker.characters["Test"].milestones if kind == "bonus"]
        weapon = ": You have received 2 Weapon Set Passive Skill Points."
        plain = ": You have received 2 Passive Skill Points."
        self.assertEqual(bonuses(("20:01:00", plain), ("20:01:00", weapon)), ["+2 Weapon Set Passive Skill Points"])
        self.assertEqual(bonuses(("20:01:00", weapon), ("20:01:01", plain)), ["+2 Weapon Set Passive Skill Points"])
        self.assertEqual(bonuses(("20:01:00", plain)), ["+2 Passive Skill Points"])       # alone: it stays
        self.assertEqual(bonuses(("20:01:00", ": You have received a Passive Skill Point."), ("20:01:00", weapon)),
                         ["+1 Passive Skill Point", "+2 Weapon Set Passive Skill Points"])  # other number: stays

    def test_endgame_runs_kinds_mechanics_levels_and_kills(self):
        def gen(time, level, area_id, seed):
            return (time, f'Generating level {level} area "{area_id}" with seed {seed}')
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 65, "G_Endgame_Town", "The Ziggurat Refuge"),
                      ("20:00:01", ": Test (Lich) is now level 80"),
                      gen("20:01:00", 80, "MapSavanna", 11), ("20:01:00", "[SCENE] Set Source [Savannah]"),
                      ("20:02:00", "Delwyn: The Spirit is near."),
                      ("20:03:00", "Sondar, The Stormbinder: Thunder!"),
                      ("20:04:00", "Failed to create ruleset 12 (RitualRules)"),
                      gen("20:05:00", 65, "HideoutCanal", 1), ("20:05:00", "[SCENE] Set Source [Canal Hideout]"),
                      gen("20:06:00", 80, "MapSavanna", 11), ("20:06:00", "[SCENE] Set Source [Savannah]"),
                      gen("20:09:00", 82, "MapUberBoss_Monolith", 5), ("20:09:00", "[SCENE] Set Source [The Burning Monolith]"),
                      ("20:10:00", "The Arbiter of Ash: The Mother Soul..."),
                      gen("20:12:00", 82, "Abyss_Pinnacle", 7), ("20:12:00", "[SCENE] Set Source [The Well of Souls]"),
                      ("20:13:00", ": You have received 6 Abyss Atlas Skill Points."),
                      ("20:14:00", ": You have received 2 Genesis Tree Ring Skill Points."))
        char = tracker.characters["Test"]
        runs = char.map_runs
        self.assertEqual([(run[1], run[6], run[8]) for run in runs],
                         [("Savannah", "map", 2), ("The Burning Monolith", "boss", 1), ("The Well of Souls", "boss", 1)])
        self.assertEqual(runs[0][7], [])                                 # no guessing from voices or RitualRules
        self.assertEqual(runs[2][7], ["Abyss"])                          # the area says so
        self.assertEqual(char.endgame["level"], {80: [1, 420.0, 0]})      # 4 + 3 min; only maps count by area level
        self.assertEqual(set(char.endgame["mechanic"]), {"Abyss"})        # only the league area, by its id
        texts = [text for _, _, text in char.milestones]
        self.assertIn("Besiegt: Kulemak (+6 Abyss-Atlaspunkte)", texts)
        self.assertFalse(any(text.startswith("Begegnung") for text in texts))   # boss voices: no milestones
        self.assertFalse(any("Genesis Tree" in text for _, _, text in char.milestones))   # atlas tree: no bonus

    def test_league_hubs_are_no_runs(self):
        from poe2_playtime import run_kind
        for hub in ("ChayulaLeague", "Abyss_Hub", "IncursionHubEndgame", "G3_10_Airlock"):
            self.assertIsNone(run_kind(hub), hub)
            self.assertTrue(is_passive(hub), hub)
        self.assertEqual(run_kind("Abyss_Pinnacle"), "boss")             # The Well of Souls as Kulemak's arena
        self.assertEqual(run_kind("ExpeditionSubArea_OlrothBoss"), "boss")
        self.assertEqual(run_kind("ChayulaLeague_Tower"), "league")
        self.assertEqual(segment_of("G3_10_Airlock", "endgame"), "act3")          # Trial of Chaos: act 3
        self.assertEqual(segment_of("G2_13", "endgame"), "act2")                  # Sekhemas: act 2, from anywhere
        self.assertEqual(segment_of("Sanctum_2_Foyer_3", "endgame"), "act2")
        self.assertEqual(segment_of("G2_13", "act2"), "act2")
        self.assertEqual(run_kind("G3_10"), "trial")                     # Trial of Chaos: a trial, no league
        self.assertEqual(run_kind("Sanctum_2_Foyer_3"), "trial")
        from poe2_playtime import mechanic_group
        self.assertEqual(mechanic_group("Trial of Chaos"), "trial")
        self.assertEqual(mechanic_group("Abyss"), "league")
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:00:01", ": Test (Lich) is now level 80"), *enter("20:00:30", 80, "MapSavanna", "Savannah"),
                      *enter("20:01:00", 22, "Abyss_Hub", "The Well of Souls"),
                      *enter("20:03:00", 82, "Abyss_Pinnacle", "The Well of Souls"), ("20:08:00", "tick"))
        areas = tracker.characters["Test"].segments["endgame"].areas
        self.assertEqual(areas["The Well of Souls (Hub)"].passive, 120)   # the hub: passive, its own row
        self.assertEqual(areas["The Well of Souls"].active, 300)          # Kulemak's arena: active

    def test_a_new_character_starts_clean(self):
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 65, "HideoutCanal", "Canal Hideout"),
                      *enter("20:01:00", 79, "MapSlash", "Slash"), *enter("20:20:00", 65, "HideoutCanal", "Canal Hideout"),
                      *enter("20:22:00", 1, "G1_1", "The Riverbank"), ("20:25:00", ": Neu (Druid) is now level 2"))
        char = tracker.characters["Neu"]
        self.assertEqual(set(char.segments), {"act1"})                   # the maps before were someone else's
        self.assertEqual(char.played, 180)
        self.assertEqual(char.played_at[(char.milestones[0][0], "created")], 180)

    def test_unique_maps_gold_hub_maps_passive(self):
        from poe2_playtime import RUN_KINDS, run_kind, unique_map
        self.assertNotIn("special", RUN_KINDS)                           # no "Sondermaps" kind any more
        for area_id in ("MapUniqueReactor_02", "MapPrecursorTower", "MapSavanna"):
            self.assertEqual(run_kind(area_id), "map", area_id)          # map runs ...
        self.assertTrue(unique_map("MapUniqueReactor_02") and unique_map("MapPrecursorTower"))   # ... in gold
        self.assertFalse(unique_map("MapSavanna"))
        for area_id in ("MapMothersoul", "MapVaalVault", "Map_HildaCampsite"):
            self.assertIsNone(run_kind(area_id), area_id)                # peaceful hub maps: no run ...
            self.assertTrue(is_passive(area_id), area_id)                # ... passive like a town
            self.assertFalse(unique_map(area_id), area_id)
        tracker = log(("20:00:00", "OPEN"), *enter("20:00:00", 65, "HideoutCanal", "Canal Hideout"),
                      ("20:00:01", ": Test (Lich) is now level 80"), *enter("20:00:30", 80, "MapSavanna", "Savannah"),
                      *enter("20:01:00", 80, "Map_HildaCampsite", "Hilda's Campsite"), ("20:05:00", "tick"))
        char = tracker.characters["Test"]
        self.assertEqual(char.segments["endgame"].areas["Hilda's Campsite"].passive, 240)
        self.assertEqual(len(char.map_runs), 1)                          # only the Savannah

    def test_two_logs_add_up(self):
        first = log(("20:00:00", "OPEN"), *enter("20:00:00", 5, "G1_2", "Clearfell"),
                    ("20:00:01", ": Test (Druid) is now level 5"), ("20:05:00", "tick"))
        second = log(("20:00:00", "OPEN"), *enter("20:00:00", 5, "G1_2", "Clearfell"),
                     ("20:00:01", ": Test (Druid) is now level 6"), ("20:03:00", "tick"))
        char = merged([first, second])["Test"]
        self.assertEqual(char.segments["act1"].areas["Clearfell"].active, 300 + 180)
        self.assertEqual(char.level, 6)
        self.assertEqual(sum(1 for _, kind, _ in char.milestones if kind == "start:act1"), 1)

    def test_milestone_play_time_counts_the_other_log_too(self):
        deck = log(("19:00:00", "OPEN"), *enter("19:00:00", 5, "G1_2", "Clearfell"),
                   ("19:00:01", ": Test (Druid) is now level 5"), ("19:05:00", "tick"))
        pc = log(("21:00:00", "OPEN"), *enter("21:00:00", 14, "G1_town", "Clearfell Encampment"),
                 ("21:00:01", ": Test (Druid) is now level 14"), *enter("21:03:00", 22, "G2_1", "Vastiri Outskirts"))
        char = merged([deck, pc])["Test"]
        done = next(ts for ts, kind, _ in char.milestones if kind == "done:act1")
        self.assertEqual(char.played_at[(done, "done:act1")], 300 + 180)   # 5 min on the deck, 3 min on the PC
        self.assertEqual(char.played, 300 + 180)


    def test_version_1_0_achievements_and_bonuses_the_log_does_not_name(self):
        # As in a 1.0 log: the client's version at the start, Steam achievements (each line twice), no bonus lines.
        tracker = log(("19:00:00", "OPEN"), ("19:00:00", "[HTTP2] User agent: PoE poe2_production/tags/1.0.0 Windows x64"),
                      *enter("19:00:00", 1, "G1_1", "The Riverbank"), ("19:01:00", ": Anna (Witch) is now level 2"),
                      *enter("19:10:00", 8, "G1_12", "Freythorn"),
                      ("19:12:00", "Achivement stored: FRGemSkull1"), ("19:12:00", "Achivement stored: FRGemSkull1"),
                      *enter("19:20:00", 15, "G1_15", "Ogham Manor"),
                      ("19:30:00", "Achivement stored: FRAct1Complete"), ("19:30:00", "Achivement stored: FRAct1Complete"),
                      *enter("19:40:00", 16, "G1_town", "Clearfell Encampment"),
                      *enter("19:50:00", 16, "G2_1", "Vastiri Outskirts"),
                      *enter("20:00:00", 28, "G2_13", "Trial of the Sekhemas"),
                      ("20:05:00", "Achivement stored: FRAscend1"), ("20:05:00", "Achivement stored: FRAscend1"),
                      ("20:20:00", ": Anna (Infernalist) is now level 29"),
                      *enter("20:30:00", 38, "G3_10", "Trial of Chaos"), ("20:35:00", "Achivement stored: FRAscend2"))
        char = tracker.characters["Anna"]
        kinds = {kind: (ts, text) for ts, kind, text in char.milestones}
        self.assertEqual(kinds["done:act1"], (at("19:30:00"), "Akt 1 abgeschlossen"))   # not only on entering act 2
        self.assertEqual(kinds["ascend"], (at("20:05:00"), "Aufstieg: Witch → Infernalist (Level 2)"))
        self.assertEqual(kinds["ascend2"], (at("20:35:00"), "2. Aufstieg (Level 29)"))
        self.assertEqual(len([m for m in char.milestones if m[1] == "ascend"]), 1)
        self.assertEqual([(ts, text) for ts, kind, text in char.milestones if kind == "bonus"],
                         [(at("19:12:00"), "+30 to Maximum Spirit")])                 # once, the Gembloom Skull
        self.assertTrue({"The Riverbank", "Freythorn", "Ogham Manor"} <= char.unlogged)
        self.assertEqual(merged([tracker])["Anna"].unlogged, char.unlogged)

    def test_before_1_0_the_log_names_the_bonuses(self):
        tracker = log(("19:00:00", "OPEN"), ("19:00:00", "[HTTP2] User agent: PoE poe2_production/tags/0.5.5h Windows x64"),
                      *enter("19:00:00", 1, "G1_1", "The Riverbank"), ("19:01:00", ": Anna (Witch) is now level 2"))
        self.assertEqual(tracker.characters["Anna"].unlogged, set())
        tracker = log(("19:00:00", "OPEN"), ("19:00:00", "[HTTP2] User agent: PoE poe2_production/tags/4.5.5 Windows x64"),
                      *enter("19:00:00", 1, "G1_1", "The Riverbank"), ("19:01:00", ": Anna (Witch) is now level 2"))
        self.assertEqual(tracker.characters["Anna"].unlogged, set())                    # the old numbering (0.4)

    def test_without_achievements_the_area_change_decides_as_before(self):
        tracker = log(("19:00:00", "OPEN"), *enter("19:00:00", 1, "G1_1", "The Riverbank"),
                      ("19:01:00", ": Anna (Witch) is now level 2"), *enter("19:50:00", 16, "G2_1", "Vastiri Outskirts"),
                      ("20:20:00", ": Anna (Infernalist) is now level 29"))
        kinds = {kind: (ts, text) for ts, kind, text in tracker.characters["Anna"].milestones}
        self.assertEqual(kinds["done:act1"][0], at("19:50:00"))
        self.assertEqual(kinds["ascend"], (at("20:20:00"), "Aufstieg: Witch → Infernalist (Level 29)"))


if __name__ == "__main__":
    unittest.main()
