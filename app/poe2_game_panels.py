"""Recognize PoE2 panel and boss HUD cues and stabilize changes between samples."""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import logging
import re
import time
import unicodedata

from plattform import panel_bitmap


PANEL_NAMES = {
    "stash": ("Lagertruhe", "Stash"),
    "inventory": ("Inventar", "Inventory"),
    "gems": ("Gem-Fenster", "Gem window"),
    "interaction": ("Weitere Spielfenster", "Other game panels"),
}
CONTROLLER_PANEL = "controller"
# Markers name the open game view. They never collapse the HUD themselves; the
# build guide uses them to stay visible beside the matching game panel.
SKILL_VIEW = "skill_view"
PASSIVE_VIEW = "passive_view"
CONTROLLER_PANEL_NAME = ("Controller-Menü", "Controller menu")
BOSS_FIGHT = "boss_fight"

PANEL_STATUS = {
    "waiting": ("Warte auf PoE2 im Vordergrund.", "Waiting for PoE2 to be in the foreground."),
    "capture": ("PoE2 erkannt. Der Bildausschnitt konnte nicht gelesen werden.",
                "PoE2 found. The game image could not be captured."),
    "ocr": ("PoE2 erkannt. Die Texterkennung ist fehlgeschlagen.",
            "PoE2 found. Text recognition failed."),
    "scanning": ("PoE2 erkannt. Lese den Bildausschnitt.", "PoE2 found. Reading the game image."),
    "none": ("PoE2 erkannt. Kein Fenstertitel gefunden.", "PoE2 found. No panel heading detected."),
}

PANEL_HEADINGS = {
    "stash": {"stash", "guild stash", "lagertruhe", "truhe", "gildentruhe"},
    "inventory": {"inventory", "inventar"},
    "gems": {"skill gems", "skills", "gemcutting", "gem cutting", "skill gem cutting",
             "skill gem engraving", "support gem engraving", "spirit gem engraving",
             "engrave skill gem", "fertigkeiten", "fertigkeitengemmen",
             "fertigkeitsgemmen", "fertigkeits gemmen", "fertigkeit gemmen", "gemmenschleifen",
             "gemmen schleifen", "gemmen gravieren", "gemmengravur"},
    "interaction": {
        "ritual rewards", "ritual reward", "ritual belohnungen", "ritualbelohnungen",
        "currency exchange", "wahrungswechsel", "wahrungstausch",
        "expedition vendor", "expedition handler",
        "purchase items", "sell items", "gegenstande kaufen", "gegenstande verkaufen",
        "trade with", "handeln mit",
    },
}

OCR_TITLE_VARIANTS = {
    "inveniar": "inventar",
    "inveniory": "inventory",
    "invent0ry": "inventory",
}
COMPACT_HEADINGS = {key: {label.replace(" ", "") for label in labels}
                    for key, labels in PANEL_HEADINGS.items()}
CONTROLLER_TITLES = {
    "atlas", "charakter", "character", "cosmetics", "fertigkeiten", "fertigkeitenbaum",
    "inventar", "inventory", "kosmetik", "kosmetisches", "passivbaum", "passive",
    "passives", "passiveskilltree", "quests", "skills", "skilltree", "weltkarte", "worldmap",
}

CONTROLLER_SKILL_TITLES = {"fertigkeiten", "skills"}
CONTROLLER_PASSIVE_TITLES = {"fertigkeitenbaum", "passivbaum", "passive", "passives", "passiveskilltree", "skilltree"}
PASSIVE_HEADINGS = {"passiveskilltree", "passivefertigkeiten", "passiverfertigkeitenbaum", "passiverfertigkeitsbaum",
                    "passivbaum", "passivefertigkeitspunkte", "passiveskillpoints"}

GEM_CAPACITY = re.compile(
    r"\b(?:(?:support|equipped)\s*gems?\s*capacity|\w*gemmen\s*kapazit(?:at|aet)"
    r"|kapazit(?:at|aet)\s+(?:der\s+)?(?:ausgerustet(?:er|en)\s+)?\w*gemmen)\b"
)


def panel_words(text):
    letters = "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                      if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z]+(?:0[a-z]+)?", letters))


def compact_heading(heading):
    compact = heading.replace(" ", "")
    return OCR_TITLE_VARIANTS.get(compact, compact)


def active_panels(text):
    titles, _, extra = text.partition("\f")
    footer, _, controller = extra.partition("\f")
    controller_titles = CONTROLLER_TITLES.intersection(
        compact_heading(panel_words(line)) for line in controller.splitlines())
    if controller_titles:
        views = ({SKILL_VIEW} if controller_titles & CONTROLLER_SKILL_TITLES else set()) | (
            {PASSIVE_VIEW} if controller_titles & CONTROLLER_PASSIVE_TITLES else set())
        return frozenset({CONTROLLER_PANEL, *views})
    headings = set()
    normalized = []
    for line in re.split(r"\r?\n|[^\S\r\n]{2,}|[|│]", titles):
        heading = panel_words(line).removesuffix(" x")
        normalized.append(heading)
        headings.add(compact_heading(heading))
    matched = {key for key, labels in COMPACT_HEADINGS.items() if labels & headings}
    if PASSIVE_HEADINGS & headings:
        matched.add(PASSIVE_VIEW)
    if any(heading.startswith(("trade with ", "handeln mit ")) for heading in normalized):
        matched.add("interaction")
    # In controller layout the stash header is named after the selected tab.
    actions = panel_words(footer)
    if (re.search(r"\b(?:suche bearbeiten|edit search)\b", actions)
            and re.search(r"\b(?:suche leeren|clear search)\b", actions)):
        matched.add("stash")
    # The HUD can cover half of "Fertigkeiten". The support gem line is unique to
    # this panel and stays legible further along the header.
    if GEM_CAPACITY.search(" ".join(normalized)):
        matched.add("gems")
    # These paired terms identify a Ritual reward window even if OCR misses its header.
    if (re.search(r"\b(?:defer(?: item| reward)?|zuruckstellen)\b", actions)
            and re.search(r"\b(?:tribute|tribut)\b", actions)):
        matched.add("interaction")
    if matched & {"stash", "gems", "interaction"}:
        # The game also shows Inventory beside these panels. Treat that as part of
        # the open panel so their independent Companion settings work as expected.
        matched.discard("inventory")
    return frozenset(matched)


def boss_title_key(text):
    plain = "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                    if not unicodedata.combining(char) and char not in "'’‘ʼ")
    return " ".join(re.findall(r"[a-z0-9]+", plain))


@lru_cache(maxsize=1)
def boss_titles():
    from poe2_language import boss_text
    from server import BOSS_ARENAS, CAMPAIGN_BOSSES

    titles = set()
    for boss in CAMPAIGN_BOSSES.values():
        titles.update(boss_title_key(boss_text(boss, language)["name"]) for language in ("de", "en", "hybrid"))
    for boss in BOSS_ARENAS.values():
        for row in (boss, boss.get("de", {}), boss.get("en", {}), boss.get("hybrid", {})):
            if row.get("name"):
                titles.add(boss_title_key(row["name"]))
    return frozenset(titles)


def recognized_boss_title(text):
    for line in text.splitlines():
        label = re.sub(r"\s+(?:100|[0-9]{1,2})\s*%\s*$", "", line)
        if (title := boss_title_key(label)) and title in boss_titles():
            return title
    return ""


def _boss_pixel(pixels, offset):
    blue, green, red = pixels[offset:offset + 3]
    if red >= 95 and red >= green + 30 and red >= blue + 25 and green <= 105:
        return 2
    if max(red, green, blue) <= 82 and max(red, green, blue) - min(red, green, blue) <= 43:
        return 1
    return 0


def boss_health_bar(frame):
    """Return the geometry of a wide, centered bar with red fill and two dark rails."""
    width, height, pixels = frame
    if width < 140 or height < 30 or len(pixels) != 4 * width * height:
        return None
    step = max(1, width // 260)
    columns = tuple(range(0, width, step))
    span = len(columns)
    rail_depth = max(4, round(height * .055))

    def inner_pixel(x, y):
        return _boss_pixel(pixels, (y * width + x) * 4)

    def rail(xs, y, direction):
        return any(sum(inner_pixel(x, row) == 1 for x in xs) >= len(xs) - 1
                   for row in range(y + direction, y + direction * rail_depth, direction)
                   if 0 <= row < height)

    for y in range(2, round(height * .9), max(1, height // 145)):
        mask = bytes(inner_pixel(x, y) for x in columns)
        for body in re.finditer(rb"[\x01\x02]+", mask):
            start, end = body.span()
            length = end - start
            if not .38 * span <= length <= .88 * span or abs(start + end - span) > .125 * span:
                continue
            fill = re.search(rb"\x02+", body[0])
            if not fill or fill.start() > .115 * length or len(fill[0]) < max(3, round(span * .018)):
                continue
            x = columns[start + (fill.start() + fill.end()) // 2]
            if inner_pixel(x, y + 1) != 2 and inner_pixel(x, y - 1) != 2:
                continue
            probes = [columns[start + length * n // 8] for n in range(1, 8)]
            probes.append(x)
            if rail(probes, y, -1) and rail(probes, y, 1):
                return round(100 * start / span), round(100 * end / span), round(100 * y / height)
    return None


class GamePanelDetection:
    def __init__(self, native):
        self.native = native
        self.supported = bool(native and getattr(native, "game_panel_detection", False))
        self.controller_supported = bool(native and getattr(native, "controller_panel_detection", False))
        self.boss_supported = bool(native and getattr(native, "boss_fight_detection", False))
        self.executor = None
        self.future = None
        self.last_scan = "waiting", frozenset()
        self.reset()
        self.retry_at = 0.0
        self.boss_retry_at = 0.0

    def _observe(self, seen):
        self.hits = {key: self.hits.get(key, 0) + 1 for key in seen}
        # A partially obscured panel can get reported as either Inventory or
        # no heading. Count its misses regardless of which label replaced it.
        for key in self.open_panels:
            self.misses[key] = 0 if key in seen else self.misses.get(key, 0) + 1
        self.open_panels = frozenset(key for key in self.open_panels if self.misses[key] < 4)
        confirmed = {key for key, hits in self.hits.items() if hits >= 2}
        self.open_panels |= confirmed
        if self.open_panels - {"inventory"}:
            # A brief read of the Inventory title behind another panel is not a new window.
            self.open_panels -= {"inventory"}
        self.misses = {key: self.misses.get(key, 0) for key in self.open_panels}

    def _record_scan(self, status, detected=frozenset()):
        scan = status, detected
        if scan == self.last_scan:
            return
        self.last_scan = scan
        if status not in ("waiting", "scanning", "ocr"):
            logging.info("Spielfenster: %s", ", ".join(sorted(detected)) or PANEL_STATUS[status][0])

    def reset(self):
        self.generation = object()
        self.view = None
        self.last_game_view = None
        self.features = True, False
        self.open_panels = frozenset()
        self.misses = {}
        self.hits = {}
        self._reset_boss()

    def _reset_boss(self):
        self._boss_visible = False
        self._boss_title = ""
        self._boss_bar = None
        self._boss_title_hits = self._boss_bar_hits = self._boss_misses = 0

    def _observe_boss(self, title="", bar=None):
        self._boss_title_hits = (self._boss_title_hits + 1 if title == self._boss_title else 1) if title else 0
        stable_bar = bar and self._boss_bar and all(abs(a - b) <= 5 for a, b in zip(bar, self._boss_bar))
        self._boss_bar_hits = (self._boss_bar_hits + 1 if stable_bar else 1) if bar else 0
        self._boss_title, self._boss_bar = title, bar
        if max(self._boss_title_hits, self._boss_bar_hits) >= 3:
            self._boss_visible = True
        if self._boss_visible:
            self._boss_misses = 0 if title or bar else self._boss_misses + 1
            self._boss_visible = self._boss_misses < 4

    def _read_frame(self, panels, boss, read_title):
        panel_result = None
        if panels is not None:
            try:
                panel_result = active_panels(self.native.read_game_panel_headers(panels))
            except (OSError, ValueError) as error:
                panel_result = error
        title = ""
        title_error = None
        bar = None
        if boss is not None:
            bar = boss_health_bar(boss)
            if read_title:
                try:
                    title = recognized_boss_title(self.native.read_game_boss_header(panel_bitmap(*boss)))
                except (OSError, ValueError) as error:
                    title_error = error
        return panel_result, title, bar, boss is not None, title_error

    def _active(self):
        return self.open_panels | {BOSS_FIGHT} if self._boss_visible else self.open_panels

    def poll(self, *, keep_unobserved=frozenset(), detect_boss=False, detect_panels=True):
        panels_enabled = detect_panels and self.supported
        boss_enabled = detect_boss and self.boss_supported
        if self.features != (panels_enabled, boss_enabled):
            self.features = panels_enabled, boss_enabled
            self.generation = object()
            if not boss_enabled:
                self._reset_boss()
            if not panels_enabled:
                self.open_panels = frozenset()
                self.hits.clear()
                self.misses.clear()
                self._record_scan("waiting")
        if not (panels_enabled or boss_enabled):
            return frozenset()
        view = self.native.game_panel_view()
        if view != self.view:
            self.generation = object()
            self.view = view
            self.hits.clear()
            self.misses.clear()
            self._boss_title_hits = self._boss_bar_hits = 0
            if view is not None and view != self.last_game_view:
                self._reset_boss()
                self.last_game_view = view
        if view is None:
            # Reopening the HUD can move focus away from the game. Preserve a
            # manual override until a game frame actually shows the panel closing.
            if not (keep_unobserved & self.open_panels):
                self._observe(frozenset())
            self._record_scan("waiting")
        if self.future is not None:
            target, generation, future = self.future
            if not future.done():
                return self._active()
            self.future = None
            if target == view and generation is self.generation:
                panel_result, title, bar, boss_captured, title_error = future.result()
                if isinstance(panel_result, Exception):
                    logging.warning("Spielfenster konnten nicht gelesen werden: %s", panel_result)
                    self.retry_at = time.monotonic() + 5
                    self._record_scan("ocr")
                elif panel_result is not None:
                    self._observe(panel_result)
                    self._record_scan("none", self.open_panels)
                if title_error is not None:
                    logging.warning("Bosstitel konnte nicht gelesen werden: %s", title_error)
                    self.boss_retry_at = time.monotonic() + 5
                if boss_enabled and boss_captured and (title_error is None or bar):
                    self._observe_boss(title, bar)
        if view is not None:
            now = time.monotonic()
            scan_panels = panels_enabled and now >= self.retry_at
            panels = self.native.capture_game_panel_headers(view) if scan_panels else None
            boss = self.native.capture_game_boss_header(view) if boss_enabled else None
            if panels and self.last_scan[0] in ("waiting", "capture", "ocr"):
                self._record_scan("scanning")
            elif scan_panels and not panels:
                self._record_scan("capture")
            if panels or boss:
                if self.executor is None:
                    self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="poe2-panel")
                scan = self.executor.submit(self._read_frame, panels, boss, now >= self.boss_retry_at)
                self.future = view, self.generation, scan
        return self._active()

    def close(self):
        if self.executor is not None:
            self.native.stop_game_panel_reader()
            self.executor.shutdown(wait=False, cancel_futures=True)
