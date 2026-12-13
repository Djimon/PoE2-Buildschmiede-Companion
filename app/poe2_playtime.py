"""Play time per character, act and area, read from the game's Client.txt.

Active time is spent in areas where you fight (campaign areas, maps, trials), passive time in towns and hideouts.
AFK time counts as neither, and so do gaps of more than five minutes without any log line (game closed, paused).
Milestones: character start, each act reached and finished, ascendancy, first map, permanent bonuses, level marks.

Since game version 1.0 the log no longer names permanent bonuses ("X has received +10% to Cold Resistance"); only skill
points are still there. Instead, a Steam client logs some of its achievements ("Achivement stored: FRAct1Complete"):
the moment an act is complete, each ascension, the Spirit skulls. They are probably stored once per Steam account,
so a later character (or a client without Steam) has none; then the area changes decide as before.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime
import re

# The interludes filled the gap between act 4 and the endgame until game version 1.0: only older characters have them.
SEGMENTS = ("act1", "act2", "act3", "act4", "interlude", "act5", "act6", "endgame")
SEGMENT_LABELS = {"act1": ("Akt 1", "Act 1"), "act2": ("Akt 2", "Act 2"), "act3": ("Akt 3", "Act 3"),
                  "act4": ("Akt 4", "Act 4"), "act5": ("Akt 5", "Act 5"), "act6": ("Akt 6", "Act 6"),
                  "interlude": ("Interludium", "Interlude"), "endgame": ("Endgame", "Endgame")}
GAP = 300                  # seconds; a longer silence in the log is a pause, not play
LEVEL_MARKS = (65, 80, 90, 100)
MAP_RUNS = 50              # endgame: the last map runs one by one; older ones only count in the totals per map
STAYS = 200                # endgame only: the last stays one by one for the "Verlauf" view; the campaign keeps all

LINE = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) ")
OPENING = "***** LOG FILE OPENING *****"
GENERATED = re.compile(r'Generating level (\d+) area "([^"]+)"(?: with seed (\d+))?')
SCENE = re.compile(r"\[SCENE\] Set Source \[(.+)\]$")
ENTERED = re.compile(r"\] : (?:You have entered|Ihr habt) (.+?)(?: betreten)?\.$")
NO_AREA = {"(null)", "(unknown)"}
LEVEL_UP = re.compile(r"\] : (\S+) \(([^)]+)\) (?:is now level (\d{1,3})|hat Stufe (\d{1,3}) erreicht)")
SLAIN = re.compile(r"\] : (\S+) (?:has been slain|wurde getötet)")
RECEIVED = re.compile(r"\] : (\S+) (?:has received|hat erhalten:?) (.+?)\.?$")
# Connecting to the login server: at every game start and every return from the character select (also after a
# lost connection). From here on the character may be another one; the log does not say which.
LOGIN = re.compile(r"Async connecting to \S*login\.pathofexile")
# A character comes into the world: only after a login (a character chosen), not on area changes. The login line
# above already appears when the character select opens, so the player is asked only from this line on.
ENTERED_WORLD = "Got Instance Details from login server"
AFK = re.compile(r"\] : AFK mode is now (ON|OFF)|\] : AFK-Modus ist jetzt (AN|AUS)")
MARKUP = re.compile(r"\[[^|\]]*\|([^\]]*)\]|\[([^\]|]*)\]")
POINTS = re.compile(r"\] : You have received (a|\d+) (.+?) Skill Points?\.")
ATLAS_POINTS = re.compile(r"(\w+) Atlas$")
# The game's own spelling ("Achivement"); act complete, ascension n, Spirit skull n.
ACHIEVEMENT = re.compile(r"\] Achie?vement stored: FR(?:Act(\d)Complete|Ascend(\d)|GemSkull(\d))$")
# The client's version at each game start. Old builds were numbered 4.x (before 0.5); 1.0 and later no longer log
# permanent bonuses.
VERSION = re.compile(r"User agent: PoE \S+?/tags/(\d+)\.(\d+)")

# Endgame areas besides normal maps (from the area id).
LEAGUE_AREAS = {"Abyss_": "Abyss", "BreachDomain": "Breach", "ChayulaLeague": "Breach", "Delirium_": "Delirium",
                "Expedition": "Expedition", "Incursion": "Temple", "RitualLeague": "Ritual", "Sanctum_": "Sekhemas",
                "G3_10": "Trial of Chaos"}
# Mechanics inside maps that are no league of their own (strongboxes, shrines ...): none the log shows reliably.
MAP_MECHANICS = ()


# Ascendancy trials: no league, their own group.
TRIALS = ("Sekhemas", "Trial of Chaos")


def mechanic_group(name):
    """Group of a mechanic: league (Abyss, Breach ...), map (none the log shows yet) or quest."""
    if name == "Quest":
        return "quest"
    if name in TRIALS:
        return "trial"
    return "map" if name in MAP_MECHANICS else "league"


RUN_KINDS = {"map": ("Maps", "Maps"), "boss": ("Boss-Arenen", "Boss arenas"), "league": ("Liga-Inhalte", "League content"),
             "trial": ("Prüfungen", "Trials")}
# League hubs: places to prepare, trade or pick the next encounter, like a town. No run, passive time.
LEAGUE_HUBS = ("Abyss_Hub", "ChayulaLeague", "IncursionHub", "IncursionHubEndgame", "G3_10_Airlock")
# Peaceful hub maps on the atlas (the user's division): like towns and league hubs, passive time and no run.
HUB_MAPS = ("MapMothersoul", "MapVaalVault", "Map_HildaCampsite")
# Unique and special maps (the user's division): ordinary map runs, marked in gold in the tables.
UNIQUE_MAPS = ("MapUnique", "MapPrecursorTower")
# League areas that are a boss fight (pinnacles and their kin), counted with the boss arenas.
LEAGUE_BOSSES = ("Abyss_Pinnacle", "Abyss_Boss", "BreachDomain", "ChayulaLeague_TowerBoss", "Delirium_HungerBoss",
                 "RitualLeagueBoss")
PINNACLE_BOSSES = {"Breach": "Xesht", "Abyss": "Kulemak", "Temple": "Atziri", "Delirium": "Delirium-Pinnacle",
                   "Ritual": "Ritual-Pinnacle"}


# The ascendancy trials belong to their act, wherever the character comes from (user's call): the Trial of the
# Sekhemas (antechamber G2_13, rooms Sanctum_…) to act 2, the Trial of Chaos (G3_10…, antechamber G3_10_Airlock)
# to act 3. Hideouts and towns after a trial do not inherit its act.
TRIALS_BY_ACT = (("G2_13", "act2"), ("Sanctum_", "act2"), ("G3_10", "act3"))


# Conquerors of Wraeclast (1.0): the game's data puts the battle areas with "_Endgame" and the castles into the
# endgame. The campaign battles (Conquerors_ForestCamp …) count to the act the character comes from.
LEAGUE_ENDGAME = re.compile(r"Conquerors_(?:Castle_|Endgame_|\w+_Endgame)")


def trial_act(area_id):
    """The act an ascendancy trial area belongs to, or None for any other area."""
    return next((act for prefix, act in TRIALS_BY_ACT if area_id.startswith(prefix)), None)


def segment_of(area_id, current=None):
    """The part of the game an area belongs to; hideouts and hubs belong to wherever the player is.
    None while that is not known yet: a hideout right after the game started."""
    if act := trial_act(area_id):
        return act
    if match := re.match(r"G(\d)_", area_id):
        return f"act{match[1]}" if f"act{match[1]}" in SEGMENTS else current
    if re.match(r"P\d_", area_id):
        return "interlude"
    if area_id.startswith(("Map", "G_Endgame")) or LEAGUE_ENDGAME.match(area_id):
        return "endgame"
    return current


def run_kind(area_id):
    """What kind of endgame run an area is: a map, a boss arena, league content, a trial, or none (hubs)."""
    if area_id in LEAGUE_HUBS or area_id.startswith(HUB_MAPS):
        return None
    if area_id.startswith(("MapUberBoss", *LEAGUE_BOSSES)) or (area_id.startswith("ExpeditionSubArea")
                                                               and area_id.endswith("Boss")):
        return "boss"
    if area_id.startswith("Map"):
        return "map"
    if area_id.startswith(("Sanctum_", "G3_10")):
        return "trial"
    if any(area_id.startswith(prefix) for prefix in LEAGUE_AREAS):
        return "league"
    return None


def unique_map(area_id):
    """A unique or special map ("MapUnique…", the Precursor Tower): a map run, shown in gold."""
    return str(area_id).startswith(UNIQUE_MAPS)


def id_mechanic(area_id):
    """What the area id itself says: a league area's mechanic, or "Quest" for quest areas; nothing else."""
    return "Quest" if area_id.endswith("_Quest") else area_mechanic(area_id)


def area_mechanic(area_id):
    return next((name for prefix, name in LEAGUE_AREAS.items() if area_id.startswith(prefix)), None)


def is_passive(area_id):
    """Towns, hideouts and hubs: time there is spent trading, crafting, sorting."""
    lowered = area_id.lower()
    return ("town" in lowered or lowered.startswith("hideout") or area_id in LEAGUE_HUBS
            or area_id.startswith(HUB_MAPS))


def _last_segment(char):
    """The part of the game the character's newest stay was in (ascendancy trials do not count: they belong to
    their act, wherever the character comes from)."""
    if char is None:
        return None
    newest = []
    for key, stats in char.segments.items():
        stay = next((stay for stay in reversed(stats.stays) if not trial_act(stay[2])), None)
        if stay is not None:
            newest.append((stay[0], key))
    return max(newest)[1] if newest else None


def seg_is_endgame(area):
    return bool(area) and area[3] == "endgame"


def _skull_bonus(number, area):
    """The bonus of the Spirit skull an achievement names: the skull of the area the character is in, else the
    number-th skull of the campaign (poe2_bonus_items.json). "" if none is known."""
    from poe2_bonus_items import _items
    skulls = [entry for entry in _items() if entry["item"].endswith(" Skull")]
    entry = next((entry for entry in skulls if area in entry["areas"]), None)
    if entry is None and 0 < number <= len(skulls):
        entry = skulls[number - 1]
    return entry["grants"] if entry else ""


def _plain(text):
    return MARKUP.sub(lambda m: m[1] if m[1] is not None else m[2], text)


@dataclass
class AreaStats:
    area_id: str
    level: int = 0
    visits: int = 0
    active: float = 0.0
    passive: float = 0.0
    deaths: int = 0
    runs: int = 0                                     # endgame: separate runs (instances) of this area
    mechanics: dict = field(default_factory=dict)     # endgame: mechanic -> runs that had it

    def add(self, other):
        """Add another stay record of the same area (renamed, held for a new character, other log)."""
        self.visits += other.visits
        self.active += other.active
        self.passive += other.passive
        self.deaths += other.deaths
        self.runs += other.runs
        for name, count in other.mechanics.items():
            self.mechanics[name] = self.mechanics.get(name, 0) + count


@dataclass
class SegmentStats:
    active: float = 0.0
    passive: float = 0.0
    areas: dict = field(default_factory=dict)        # area name -> AreaStats
    # Stays one by one: [entered, name, area id, area level, active s, passive s, deaths]; `limit` keeps only the
    # last ones (the endgame); the campaign is finite and keeps every stay.
    stays: list = field(default_factory=list)
    limit: int | None = None

    def stay(self, ts, name, area_id, level):
        self.stays.append([ts, name, area_id, level, 0.0, 0.0, 0])
        if self.limit:
            del self.stays[:-self.limit]

    def current_stay(self, area_id):
        return self.stays[-1] if self.stays and self.stays[-1][2] == area_id else None

    def add_stays(self, stays):
        self.stays = sorted(self.stays + [list(stay) for stay in stays], key=lambda stay: stay[0])[-(self.limit or 0):]


@dataclass
class Character:
    name: str
    ascendancy: str = ""
    level: int = 1
    segments: dict = field(default_factory=dict)     # segment -> SegmentStats
    milestones: list = field(default_factory=list)   # (timestamp, kind, text)
    deaths: int = 0
    first_seen: float = 0.0
    last_seen: float = 0.0
    # [start, name, area level, active s, deaths, area id, kind, mechanics, visits, seed]; the last MAP_RUNS only
    map_runs: list = field(default_factory=list)
    # Complete endgame totals: {"kind"|"level"|"mechanic": {key: [runs, active seconds, deaths]}}; level = area level
    endgame: dict = field(default_factory=lambda: {"kind": {}, "level": {}, "mechanic": {}})
    # Play time: seconds played so far (active + passive, no AFK, no pauses), at each area entry ([ts, played])
    # and at each milestone ((ts, kind) -> played): "Akt 1 abgeschlossen nach 0:45:23 Spielzeit".
    played: float = 0.0
    clock: list = field(default_factory=list)
    played_at: dict = field(default_factory=dict)
    # Areas entered while the game did not log permanent bonuses (version 1.0 on): a bonus from there that the log
    # does not show is unknown, not missing.
    unlogged: set = field(default_factory=set)

    def segment(self, key):
        return self.segments.setdefault(key, SegmentStats(limit=STAYS if key == "endgame" else None))

    def milestone(self, ts, kind, text):
        self.milestones.append((ts, kind, text))
        self.played_at[(ts, kind)] = self.played

    def played_until(self, ts):
        """Seconds played in this log up to `ts`: from the last area entry before it, at most the time since then
        and never more than at the next entry (after a session's end the clock stands still)."""
        index = bisect_right(self.clock, [ts, float("inf")])
        if index == 0:
            return 0.0
        then, played = self.clock[index - 1]
        limit = self.clock[index][1] if index < len(self.clock) else self.played
        return min(played + (ts - then), limit)

    def run_keys(self, run):
        keys = [("kind", run[6])]
        if run[6] == "map":
            keys.append(("level", run[2]))
        return keys + [("mechanic", name) for name in run[7]]

    def count_run(self, run, keys=None, runs=1, active=0.0, deaths=0):
        for group, key in keys or self.run_keys(run):
            entry = self.endgame[group].setdefault(key, [0, 0.0, 0])
            entry[0] += runs
            entry[1] += active
            entry[2] += deaths


class Tracker:
    """Feed it Client.txt lines in order; it keeps one Character per name seen in level-up lines."""

    def __init__(self, choices=None):
        # The player's answers "who plays from this login on": {login second: name, "" = a new character}
        self.choices: dict[int, str] = choices if choices is not None else {}
        self.on_login = None                     # called (login time, entering time) when a character comes in
        self.session_login: float | None = None  # the login the current game session started with
        self.awaiting: float | None = None       # a login whose character has not come into the world yet
        self.confirmed = False                   # the player confirmed the character of this session
        self.characters: dict[str, Character] = {}
        self.current: str | None = None          # character the log currently belongs to
        self.area: tuple | None = None           # (name, area_id, level, segment)
        self.pending: tuple | None = None        # (level, area_id) from the last "Generating" line
        self.afk = False
        self.last_ts: float | None = None
        self.foreign = False                     # the area cannot be the current character's: someone else
        self.limbo = Character("?")              # time of a character whose name the log has not shown yet
        self.seed = None                         # instance seed of the last generated area
        self.outside: str | None = None          # segment of the last area that was no ascendancy trial
        self.bonuses_logged = True               # the game writes permanent bonuses into the log (before 1.0)

    # -- time ---------------------------------------------------------------------------------------------
    def _account(self, ts):
        if self.last_ts is not None and self.area and self.area[3] and not self.afk:
            spent = min(max(0.0, ts - self.last_ts), GAP)
            char = self.limbo if (self.foreign or self.current is None) else self.characters.get(self.current)
            if char is not None and spent:
                char.played += spent
                name, area_id, level, seg = self.area
                stats = char.segment(seg)
                area = stats.areas.setdefault(name, AreaStats(area_id, level))
                stay = stats.current_stay(area_id)
                if is_passive(area_id):
                    stats.passive += spent
                    area.passive += spent
                    if stay:
                        stay[5] += spent
                else:
                    stats.active += spent
                    area.active += spent
                    if stay:
                        stay[4] += spent
                    run = self._run(char, area_id)
                    if run is not None:
                        run[3] += spent
                        char.count_run(run, runs=0, active=spent)
                char.last_seen = ts
        self.last_ts = ts

    def _run(self, char, area_id):
        """The run being played if the player is in its area."""
        run = char.map_runs[-1] if char.map_runs else None
        return run if run is not None and run[5] == area_id and seg_is_endgame(self.area) else None

    def now_spent(self, now):
        """Seconds of the ongoing stay that are not booked yet (for a ticking timer)."""
        if (self.last_ts is None or not self.area or not self.area[3] or self.afk or self.foreign
                or self.current is None):
            return 0.0
        return min(max(0.0, now - self.last_ts), GAP)

    # -- lines --------------------------------------------------------------------------------------------
    def feed(self, line):
        line = line.rstrip("\r\n")
        match = LINE.match(line)
        if not match:
            return
        try:
            ts = datetime.strptime(match[1], "%Y/%m/%d %H:%M:%S").timestamp()
        except ValueError:
            return
        if OPENING in line:
            self._account(ts)
            self.area, self.pending, self.afk, self.last_ts, self.foreign = None, None, False, None, False
            self.outside = None
            self.limbo = Character("?")
            self.session_login, self.confirmed, self.awaiting = None, False, None
            self.bonuses_logged = True           # until this game start's version line says otherwise
            return
        self._account(ts)
        if version := VERSION.search(line):
            major, minor = int(version[1]), int(version[2])
            self.bonuses_logged = major in (0, 4) or (major, minor) < (1, 0)
            return
        if achievement := ACHIEVEMENT.search(line):
            self._achievement(ts, *achievement.groups())
            return
        if LOGIN.search(line):
            self._login(ts)
            return
        if ENTERED_WORLD in line:
            self._entered(ts)
            return
        if generated := GENERATED.search(line):
            # Entered as soon as it is generated, under its id; the name follows a moment later (not in old logs).
            self.seed = generated[3]
            self._enter(ts, generated[2], int(generated[1]), generated[2])
            self.pending = generated[2]
            return
        scene = SCENE.search(line) or ENTERED.search(line)
        if scene:
            name = scene[1].strip()
            if self.pending and name not in NO_AREA:      # the game names the area after a short "(null)"
                self._rename(self.pending, name)
                self.pending = None
            return
        if level := LEVEL_UP.search(line):
            self._level_up(ts, level[1], level[2], int(level[3] or level[4]))
            return
        if afk := AFK.search(line):
            self.afk = (afk[1] or afk[2]) in ("ON", "AN")
            return
        if slain := SLAIN.search(line):
            char = self.characters.get(slain[1])
            if char is not None and not self.foreign:
                self.current = slain[1]
                char.deaths += 1
                if self.area and self.area[3]:
                    name, area_id, level, seg = self.area
                    char.segment(seg).areas.setdefault(name, AreaStats(area_id, level)).deaths += 1
                    if stay := char.segment(seg).current_stay(area_id):
                        stay[6] += 1
                    run = self._run(char, area_id)
                    if run is not None:
                        run[4] += 1
                        char.count_run(run, runs=0, deaths=1)
            return
        if points := POINTS.search(line):
            self._points(ts, points[1], points[2])
            return
        if received := RECEIVED.search(line):
            char = self.characters.get(received[1])
            if char is not None:
                self.current = received[1]
                # Not the area: the log names where the item was used (often a town), not where the bonus is from.
                char.milestone(ts, "bonus", _plain(received[2]))

    def _enter(self, ts, name, level, area_id):
        char = self.characters.get(self.current)
        # Hideouts and hubs inherit the part of the game the player came from, but not a trial's act.
        previous = self.outside
        seg = segment_of(area_id, previous)
        if seg is None and not is_passive(area_id):   # a league area right after the start: where last played
            seg = _last_segment(char) or "act1"
        trial = trial_act(area_id) is not None
        if seg is not None and not trial:
            self.outside = seg
        # The log names a character only when it levels, dies or gets a bonus. Maps far above the known
        # character, or the first campaign area while it is already high, belong to someone else.
        new_start = area_id == "G1_1" and char is not None and char.level > 10
        far_map = (not self.confirmed and char is not None and area_id.startswith("Map")
                   and level > char.level + 20)
        self.foreign = new_start or far_map or (self.foreign and is_passive(area_id))
        if area_id == "G1_1" and (char is None or new_start):
            self.limbo = Character("?")      # a new character starts here: what was held before is someone else's
        self.area = (name, area_id, level, seg)
        if seg is None:
            # After the game started, a hideout or hub does not say where the character is. Time starts to count
            # with the first real area (user's choice: no guessing, and no "Akt 1" for an endgame character).
            return
        if not self.bonuses_logged:
            (self.limbo if self.foreign or char is None else char).unlogged.add(name)
        if self.foreign or char is None:          # nobody named yet: held until the first level-up names them
            self.limbo.clock.append([ts, self.limbo.played])
            self.limbo.segment(seg).areas.setdefault(name, AreaStats(area_id, level)).visits += 1
            self.limbo.segment(seg).stay(ts, name, area_id, level)
            return
        char.clock.append([ts, char.played])
        stats = char.segment(seg)
        stats.areas.setdefault(name, AreaStats(area_id, level)).visits += 1
        stats.stay(ts, name, area_id, level)
        reached = {kind for _, kind, _ in char.milestones}
        # A trial entered from later in the game says nothing about the campaign's progress: no milestones.
        later = trial and any(f"start:{key}" in reached for key in SEGMENTS[SEGMENTS.index(seg):])
        if f"start:{seg}" not in reached and not later:
            label = SEGMENT_LABELS[seg][0]
            for earlier in SEGMENTS[:SEGMENTS.index(seg)]:
                if f"start:{earlier}" in reached and f"done:{earlier}" not in reached:
                    char.milestone(ts, f"done:{earlier}", f"{SEGMENT_LABELS[earlier][0]} abgeschlossen")
            char.milestone(ts, f"start:{seg}", f"{label} erreicht ({name})")
        if area_id.startswith("Map") and "first_map" not in reached:
            char.milestone(ts, "first_map", f"Erste Map: {name} (Stufe {level})")
        kind = run_kind(area_id)
        if kind and seg == "endgame":
            # A new run unless the player went back into the same instance (portal: same area, same seed).
            last = char.map_runs[-1] if char.map_runs else None
            same = last is not None and last[5] == area_id and (
                last[9] == self.seed if self.seed and last[9] else ts - last[0] <= 3600)
            if same:
                last[8] += 1
            else:
                mechanics = [m for m in (area_mechanic(area_id),) if m]
                if area_id.endswith("_Quest"):
                    mechanics.append("Quest")
                run = [ts, name, level, 0.0, 0, area_id, kind, mechanics, 1, self.seed]
                char.map_runs.append(run)
                del char.map_runs[:-MAP_RUNS]
                char.count_run(run)
                area = stats.areas[name]
                area.runs += 1
                for mechanic in mechanics:
                    area.mechanics[mechanic] = area.mechanics.get(mechanic, 0) + 1

    def _rename(self, area_id, name):
        """Give the area entered under its id its real name, in the stats and the milestones of that entry."""
        if not self.area or self.area[0] != area_id:
            return
        if area_id in LEAGUE_HUBS:
            name = f"{name} (Hub)"     # The Well of Souls is a hub and Kulemak's arena: two rows, not one
        _, _, level, seg = self.area
        self.area = (name, area_id, level, seg)
        for char in (self.limbo, self.characters.get(self.current)):
            if char is None or seg not in char.segments:
                continue
            areas = char.segments[seg].areas
            for run in char.map_runs[-1:]:
                if run[5] == area_id:
                    run[1] = name
            if stay := char.segments[seg].current_stay(area_id):
                stay[1] = name
            if area_id in areas:
                areas.setdefault(name, AreaStats(area_id, level)).add(areas.pop(area_id))
            if area_id in char.unlogged:
                char.unlogged.discard(area_id)
                char.unlogged.add(name)
            char.milestones = [(ts, kind, text.replace(f"({area_id})", f"({name})").replace(f": {area_id} ", f": {name} "))
                               for ts, kind, text in char.milestones]

    def _points(self, ts, count, kind):
        """'You have received …' names nobody: it is the current character's."""
        char = self.characters.get(self.current)
        if char is None or self.foreign:
            return
        count = 1 if count == "a" else int(count)
        if kind.startswith("Genesis Tree") or kind in ("Atlas", "Map Boss Atlas"):
            return                               # atlas tree points: no permanent bonus of the character (user's call)
        if atlas := ATLAS_POINTS.match(kind):
            boss = PINNACLE_BOSSES.get(atlas[1], atlas[1])
            char.milestone(ts, "pinnacle", f"Besiegt: {boss} (+{count} {atlas[1]}-Atlaspunkte)")
        else:
            text = f"+{count} {kind} Skill Point{'s' if count > 1 else ''}"
            # A weapon set reward also reports the same number of plain passive points in the same second: the
            # same reward. Only the weapon set line is kept (either order in the log).
            plain = f"+{count} Passive Skill Point{'s' if count > 1 else ''}"
            twin = None
            if kind == "Weapon Set Passive":
                twin = next((m for m in reversed(char.milestones[-6:])
                             if m[1] == "bonus" and m[2] == plain and abs(m[0] - ts) <= 1), None)
                if twin is not None:
                    char.milestones.remove(twin)
                    char.played_at.pop((twin[0], twin[1]), None)
            elif kind == "Passive":
                weapon = f"+{count} Weapon Set Passive Skill Point{'s' if count > 1 else ''}"
                if any(m[1] == "bonus" and m[2] == weapon and abs(m[0] - ts) <= 1 for m in char.milestones[-6:]):
                    return
            char.milestone(ts, "bonus", text)

    def _achievement(self, ts, act, ascension, skull):
        """A Steam achievement of the current character (each is logged twice: counted once)."""
        char = self.characters.get(self.current)
        if char is None or self.foreign:
            return
        reached = {kind for _, kind, _ in char.milestones}
        if act:
            # The act is complete now, not only when the next one is entered (after side areas, league battles).
            key = f"act{act}"
            if f"start:{key}" in reached and f"done:{key}" not in reached:
                char.milestone(ts, f"done:{key}", f"{SEGMENT_LABELS[key][0]} abgeschlossen")
        elif ascension:
            number = int(ascension)
            kind = "ascend" if number == 1 else f"ascend{number}"
            if kind not in reached:
                # The first ascension's new class only shows at the next level-up; it fills in the text then.
                text = (f"Aufstieg: {char.ascendancy} (Level {char.level})" if number == 1
                        else f"{number}. Aufstieg (Level {char.level})")
                char.milestone(ts, kind, text)
        elif skull:
            text = _skull_bonus(int(skull), self.area[0] if self.area else "")
            if text and not any(kind == "bonus" and abs(when - ts) <= 1 and old == text
                                for when, kind, old in char.milestones[-4:]):
                char.milestone(ts, "bonus", text)

    def _login(self, ts):
        """A login (also on opening the character select): the character may change. The player's answer for this
        login, if any, says who it is."""
        self.session_login, self.confirmed, self.awaiting = ts, False, ts
        self._apply_choice(ts)

    def _entered(self, ts):
        """The chosen character comes into the world: now (not in the character select) the player is asked."""
        login, self.awaiting = self.awaiting, None
        if login is None:
            return
        if self.on_login is not None:
            known = int(login) in self.choices
            self.on_login(login, ts)
            if not known and int(login) in self.choices:   # answered just now (before the game logged in)
                self._apply_choice(login)

    def _apply_choice(self, login):
        choice = self.choices.get(int(login))
        if choice is None:
            return                               # no answer: the character of before, until a level-up says else
        ts = login
        self.confirmed, self.foreign = True, False
        if choice == "":                         # a new character: held until its first level-up names it
            self.current = None
            self.limbo = Character("?")
            return
        self.current = choice
        # Level 0: not known yet in this log (e.g. a character only played on another machine so far)
        self.characters.setdefault(choice, Character(choice, level=0, first_seen=ts))

    def _level_up(self, ts, name, ascendancy, level):
        char = self.characters.get(name)
        if char is None:
            char = self.characters[name] = Character(name, ascendancy, level - 1, first_seen=ts)
            # Time this session could not name yet (the new character's first areas) is this character's.
            for key, held in self.limbo.segments.items():
                stats = char.segment(key)
                stats.active += held.active
                stats.passive += held.passive
                for area_name, area in held.areas.items():
                    stats.areas.setdefault(area_name, AreaStats(area.area_id, area.level)).add(area)
                stats.add_stays(held.stays)
            char.played, char.clock = self.limbo.played, self.limbo.clock
            char.unlogged |= self.limbo.unlogged
            self.limbo = Character("?")
            self.foreign = False
            start = next((key for key in SEGMENTS if key in char.segments), (self.area[3] if self.area else None) or "act1")
            char.milestone(ts, "created", f"Charakter {name} ({ascendancy}) gestartet")
            char.milestone(ts, f"start:{start}", f"{SEGMENT_LABELS[start][0]} erreicht")
        if char.level == 0:                      # chosen by the player before this log showed its level
            char.level = level - 1
        if char.ascendancy and ascendancy != char.ascendancy:
            early = next((m for m in char.milestones if m[1] == "ascend"), None)
            if early is None:
                char.milestone(ts, "ascend", f"Aufstieg: {char.ascendancy} → {ascendancy} (Level {level})")
            elif "→" not in early[2]:            # logged by the achievement before the new class showed
                index = char.milestones.index(early)
                text = early[2].replace(f"Aufstieg: {char.ascendancy} ", f"Aufstieg: {char.ascendancy} → {ascendancy} ")
                char.milestones[index] = (early[0], early[1], text)
        char.ascendancy, self.current = ascendancy, name
        for mark in LEVEL_MARKS:
            if char.level < mark <= level:
                char.milestone(ts, f"level{mark}", f"Level {mark}")
        char.level = max(char.level, level)
        char.last_seen = ts


def read_lines(tracker, lines):
    for line in lines:
        tracker.feed(line)
    return tracker


# -- several logs (e.g. PC and Steam Deck) --------------------------------------------------------------------

def merged(trackers, only=None):
    """One Character per name over several logs: times and deaths add up, each milestone counts once (earliest).
    A milestone's play time is its own log's plus what the other logs had played by then."""
    result: dict[str, Character] = {}
    sources: dict[str, list] = {}
    for tracker in trackers:
        for name, char in tracker.characters.items():
            if only is not None and name != only:
                continue
            sources.setdefault(name, []).append(char)
            mine = result.get(name)
            if mine is None:
                mine = result[name] = Character(name, char.ascendancy, char.level, first_seen=char.first_seen,
                                                last_seen=char.last_seen)
            if char.last_seen >= mine.last_seen:
                mine.ascendancy, mine.last_seen = char.ascendancy, char.last_seen
            mine.level = max(mine.level, char.level)
            mine.first_seen = min(mine.first_seen or char.first_seen, char.first_seen or mine.first_seen)
            mine.deaths += char.deaths
            mine.played += char.played
            mine.unlogged |= char.unlogged
            for key, stats in char.segments.items():
                target = mine.segment(key)
                target.active += stats.active
                target.passive += stats.passive
                for area_name, area in stats.areas.items():
                    target.areas.setdefault(area_name, AreaStats(area.area_id, area.level)).add(area)
                target.add_stays(stats.stays)
            mine.milestones += char.milestones
            mine.map_runs = sorted(mine.map_runs + [list(run) for run in char.map_runs],
                                   key=lambda run: run[0])[-MAP_RUNS:]
            for group, values in char.endgame.items():
                for key, (runs, active, deaths) in values.items():
                    entry = mine.endgame[group].setdefault(key, [0, 0.0, 0])
                    entry[0] += runs
                    entry[1] += active
                    entry[2] += deaths
    for name, char in result.items():
        for source in sources[name]:
            for (ts, kind), played in source.played_at.items():
                char.played_at[(ts, kind)] = played + sum(other.played_until(ts) for other in sources[name]
                                                          if other is not source)
        first = {}
        for ts, kind, text in sorted(char.milestones):
            repeated = kind in ("bonus", "pinnacle")
            if repeated or kind not in first:
                first.setdefault((kind, text, ts) if repeated else kind, (ts, kind, text))
        char.milestones = sorted(first.values())
    return result


# -- the player's answers -----------------------------------------------------------------------------------

def load_choices(path):
    """{login second: character name ("" = a new character)} from the answers file; {} if there is none."""
    import json
    if path is None:
        return {}
    try:
        data = json.loads(open(path, encoding="utf-8").read())
        return {int(entry["ts"]): str(entry.get("name", "")) for entry in data.get("choices", [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save_choices(path, choices):
    import json
    import os
    if path is None:
        return
    entries = [{"ts": ts, "login": datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S"), "name": name}
               for ts, name in sorted(choices.items())]
    try:
        os.makedirs(os.path.dirname(os.fspath(path)) or ".", exist_ok=True)
        temporary = f"{os.fspath(path)}.tmp"
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump({"choices": entries}, stream, ensure_ascii=False, indent=1)
        os.replace(temporary, path)
    except OSError:
        pass


# -- live reading --------------------------------------------------------------------------------------------

class LivePlaytime:
    """Reads Client.txt in a background thread: the whole file once, then the new lines every second.

    Extra logs (copied from another machine, e.g. a Steam Deck) in userdata/playtime_logs/*.txt are read once.
    The player's answers to "who plays?" are kept in `choices_path`, each bound to the login it answers; after a
    new answer the log is read again, so all time from that login on goes to the right character.
    """

    CONFIRM_LIVE = 900      # a session counts as running if its last log line is at most this old (seconds)

    def __init__(self, log_path, extra_dir=None, choices_path=None):
        import collections
        import threading
        self.log_path = log_path            # callable returning the current Client.txt path or None
        self.extra_dir = extra_dir
        self.choices_path = choices_path
        self.choices = load_choices(choices_path)
        self.pending = None                 # (answer time, name): an answer given before the game logged in
        self.logins = collections.deque()   # logins seen while running that nobody answered yet
        self.lock = threading.Lock()
        self.tracker = Tracker(self.choices)
        self.extra = []
        self.ready = False
        self.reread = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="playtime", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _run(self):
        from pathlib import Path
        if self.extra_dir is not None:
            for path in sorted(Path(self.extra_dir).glob("*.txt")):
                tracker = Tracker()
                try:
                    with open(path, encoding="utf-8", errors="replace") as stream:
                        for line in stream:
                            tracker.feed(line)
                except OSError:
                    continue
                self.extra.append(tracker)
        path, offset, rest = None, 0, b""
        while not self.stop.is_set():
            try:
                current = self.log_path()
            except Exception:
                current = None
            if current is None:
                self.ready = True
                self.stop.wait(5)
                continue
            try:
                size = current.stat().st_size
                if current != path or size < offset or self.reread.is_set():
                    # The whole file into a fresh tracker, outside the lock: the timers keep ticking meanwhile.
                    self.reread.clear()
                    tracker = Tracker(self.choices)
                    with open(current, "rb") as stream:
                        data = stream.read(size)
                    lines = data.split(b"\n")
                    rest = lines.pop()
                    for line in lines:
                        tracker.feed(line.decode("utf-8", "replace"))
                    tracker.on_login = self._login        # logins from now on are live
                    with self.lock:
                        self.tracker = tracker
                    path, offset = current, size
                elif size > offset:
                    with open(current, "rb") as stream:
                        stream.seek(offset)
                        data = rest + stream.read(size - offset)
                    offset = size
                    lines = data.split(b"\n")
                    rest = lines.pop()
                    with self.lock:
                        for line in lines:
                            self.tracker.feed(line.decode("utf-8", "replace"))
            except OSError:
                pass
            self.ready = True
            self.stop.wait(1)

    # -- who plays ---------------------------------------------------------------------------------------------
    def _login(self, login, entered):
        """A character came into the world after a login (reader thread, inside the lock): an answer given before
        applies to this login, else the timers ask."""
        if self.pending is not None and entered >= self.pending[0] - 60:
            self.choices[int(login)] = self.pending[1]
            self.pending = None
            save_choices(self.choices_path, self.choices)
        else:
            self.logins.append(login)

    def take_login(self):
        """The time of a live login that still waits for an answer, or None."""
        try:
            return self.logins.popleft()
        except IndexError:
            return None

    def proposal(self):
        """Who most likely plays now: the character of the log, else the one seen last."""
        with self.lock:
            tracker = self.tracker
            if tracker.current:
                return tracker.current
            chars = [char for char in tracker.characters.values() if char.last_seen]
            return max(chars, key=lambda char: char.last_seen).name if chars else None

    def area(self):
        """(area name, area id, area level, part of the game) of the area played now, or None."""
        with self.lock:
            return self.tracker.area

    def level(self, name):
        """The highest level the logs show for this character (0 if unknown)."""
        with self.lock:
            return max((tracker.characters[name].level for tracker in (self.tracker, *self.extra)
                        if name in tracker.characters), default=0)

    def ascendancy(self, name):
        """The class the log last named for this character (cheap: no merging of all characters)."""
        with self.lock:
            for tracker in (self.tracker, *self.extra):
                char = tracker.characters.get(name)
                if char is not None and char.ascendancy:
                    return char.ascendancy
        return ""

    def confirmed(self):
        with self.lock:
            return self.tracker.current if self.tracker.confirmed else None

    def running_login(self, now=None):
        """The login of the game session running now, or None (game closed or not started yet)."""
        import time
        now = time.time() if now is None else now
        with self.lock:
            tracker = self.tracker
            if tracker.session_login is None or tracker.last_ts is None:
                return None
            return tracker.session_login if now - tracker.last_ts <= self.CONFIRM_LIVE else None

    def choose(self, name, now=None):
        """The player says who plays ("" = a new character). Bound to the running session's login and the log is
        read again; without a running session it waits for the next login. Returns "bound" or "pending"."""
        import time
        now = time.time() if now is None else now
        login = self.running_login(now)
        with self.lock:
            if login is None:
                self.pending = (now, name)
                return "pending"
            self.choices[int(login)] = name
            save_choices(self.choices_path, self.choices)
            while self.logins and self.logins[0] <= login:      # this login is answered
                self.logins.popleft()
        self.reread.set()
        return "bound"

    def characters(self):
        with self.lock:
            return merged([*self.extra, self.tracker])

    def current(self, now=None):
        """(character name, segment, active seconds, passive seconds) of the act being played, ticking live."""
        import time
        now = time.time() if now is None else now
        with self.lock:
            tracker = self.tracker
            area = tracker.area
            name = tracker.current
            if not area or name is None or tracker.foreign:
                return None
            seg = area[3]
            if seg is None:                     # after the game started: waiting for the first real area
                return name, None, 0.0, 0.0
            char = merged([*self.extra, tracker], only=name).get(name)   # every second: only this character
            if char is None:
                return None
            stats = char.segments.get(seg, SegmentStats())
            ongoing = tracker.now_spent(now)
            passive = is_passive(area[1])
            return (name, seg, stats.active + (0 if passive else ongoing), stats.passive + (ongoing if passive else 0))

    def current_run(self, now=None):
        """The endgame run of this game session for the timer bar, or None (not in the endgame, no run since the
        login, or in an active area that is no run): (run name, area id, active seconds, playing, passive since).
        playing: the player is in the run's area and its time ticks; it is the same number the analysis shows,
        portal visits included. Otherwise the player waits in a town, hideout or hub: the run's time stands still
        and `passive since` counts the passive time spent since leaving it."""
        import time
        now = time.time() if now is None else now
        with self.lock:
            tracker = self.tracker
            area, name = tracker.area, tracker.current
            if not area or name is None or tracker.foreign or area[3] != "endgame":
                return None
            char = tracker.characters.get(name)
            run = char.map_runs[-1] if char is not None and char.map_runs else None
            if run is None or (tracker.session_login is not None and run[0] < tracker.session_login):
                return None
            ongoing = tracker.now_spent(now)
            if tracker._run(char, area[1]) is run:
                return run[1], run[5], run[3] + ongoing, True, 0.0
            if not is_passive(area[1]):
                return None
            stays = char.segments["endgame"].stays if "endgame" in char.segments else []
            last = max((index for index, stay in enumerate(stays) if stay[2] == run[5] and stay[0] >= run[0]),
                       default=-1)
            since = sum(stay[5] for stay in stays[last + 1:] if stay[0] >= run[0]) + ongoing
            return run[1], run[5], run[3], False, since
