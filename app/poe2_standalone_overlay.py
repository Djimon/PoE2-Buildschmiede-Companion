"""Buildschmiede Runbook for campaign, builds, Atlas, and search."""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk
import webbrowser
from dataclasses import replace as dataclass_replace
from datetime import datetime
from itertools import chain
from threading import Thread
from typing import NamedTuple
from urllib.parse import quote
from weakref import WeakSet

import server
from poe2_affix_ui import AffixBrowser, render_affix_tip, render_affix_tool
from poe2_crafting_helper import CraftingHelperState, render_craft_helper
from poe2_build_import_interface import BuildImportStore, bundled_plans, guide_build, guide_sources, import_plans
from poe2_companion_ui import (
    CompanionPanel, build_class_photo, build_classes, build_entry_class, load_companion,
)
from poe2_shared_content import campaign_section_rows, sections_for_mode
from poe2_boss_clips import BossClipStore
from poe2_endgame_atlas_ui import ATLAS_TABS, EndgamePanel
from poe2_experience import (DEFAULT_GUIDE_MODE, EXPERIENCE_LEVELS, experience_allows,
                             focus_detail_mode, saved_experience)
from poe2_feedback import feedback_url
from poe2_focus_route import (
    FIRST_RUNE, FIRST_TWO_RUNES, GEONOR, SMITHING_TOOLS, act_one_beginner_tip, act_one_focus_area, focus_view,
    focus_zone_key, red_vale_first_two_runes_done,
)
from poe2_game_panels import (BOSS_FIGHT, CONTROLLER_PANEL, CONTROLLER_PANEL_NAME, GamePanelDetection, PANEL_NAMES,
                              PANEL_STATUS, PASSIVE_VIEW, SKILL_VIEW)
from poe2_game_settings_ui import render_game_settings, render_settings_panel
from poe2_gif import AnimatedGif, preview_size
from poe2_hud_icons import hud_icon
from poe2_market import (FALLBACK_LEAGUES, MARKET_ICONS, MARKET_SEARCH_SCOPES, MARKET_START_TYPES, MARKET_TYPES, MARKET_UNITS,
                        MarketLeague, MarketState, MarketStore,
                        PAGE_SIZE as MARKET_PAGE_SIZE, format_price, market_active_league, market_art,
                        market_category_league, market_league_matrix, market_league_options, market_rows,
                        market_unit_art, market_url)
from poe2_notes import ImageViewer, NoteContent, NoteImages, NotesStore
from poe2_overlay_controls import (
    AttributeGradientButton, AutoHideScrollbar, BackgroundMirror, BrassSlider, ClickTargets, FlowRow, GuideAreaTitle,
    GuideNotesText, GuideSearchEntry, InputRegion, RoundedSurface, ScrollArrows, SettingsSearch, SettingsSwitch, WHEEL_EVENTS,
    bind_wheel, detail_action, detail_variant, rounded_rect_points,
)
from poe2_overlay_layout import HUD_MIN_SIZE, HUD_SIZE, VERTICAL_HUD_MIN_HEIGHT, OverlayLayout
from poe2_overlay_lookup import (AFFIX_TIPS, CATEGORIES, FAQ_TOPICS, GAME_SETTINGS_GUIDE, GEM_ATTRIBUTE_BADGES,
                                 PAGE_SIZE, QUERY_LIMIT,
                                 SHORTCUT_TOPICS, catalogue_entries, construct_catalog,
                                 editorial_entries, faq_entry, find_entries, game_settings_guide, lexicon_terms_and_items,
                                 lineage_support_entries, lookup_entries,
                                 lookup_alternate_title, lookup_favorite_path, lookup_kind, lookup_tag, make, published_terms,
                                 search_entries, search_filter_selected, search_text, shortcut_entries, toggle_search_filter)
from poe2_overlay_theme_art import (BUILD_TOPIC_ACCENTS, CLASSIC, ThemeTreatment,
                                    CHRISTMAS_MOTIF, mix_color, paint_christmas_ornaments, paint_christmas_scene,
                                    paint_header, paint_rule, status_color)
from poe2_regex import ACT_ONE_BOOTS_PRESET, preset_profile, search_query
from poe2_regex_ui import RegexState, copy_regex, render_regex
from poe2_speedrun import area_segment, elapsed as timer_elapsed
from poe2_speedrun_hud import SpeedrunHUD
from poe2_lexicon import league_guides, lineage_sources, merge_published_lexicon, web_url
from poe2_lexicon_ui import (LEAGUE_VISUALS, TITLE_ROLE_COLORS, LexiconBrowser, gem_attribute_badges,
                             lexicon_entry_visual, render_lexicon)
from poe2_build_art import build_icon
from poe2_overlay_version import APP_NAME, BUILD, BUILD_LABEL, INSTALLED_BUILD
from poe2_companion_update import UpdateError, check_for_update, stage_setup, verified_setup
from poe2_r18_features import PALETTE, bundled, hud_check_id, hub_kind, item_spans
from poe2_r18_features import AREA_TERM_ALIASES, ITEM_COLORS, TERM_CATALOG, term_aliases, term_key, term_labels, term_matches
from poe2_language import LANGUAGES, CATALOG, area_label, ui_text, boss_text, display_label, guide_edit, guide_edit_roles
from poe2_r18_panel import show_checklist
from poe2_respec import render_respec
from poe2_hotkeys import (ADVANCED_HOTKEY_ACTIONS, HIDEOUT_ACTION, HUD_HOTKEYS, ITEM_CHECK_ACTION,
                         ITEM_COPY_ACTION, TIMER_HOTKEY_ACTIONS, HotkeyRegistrationError, timer_bindings)
from poe2_website_content import WebsiteContent, merge_builds
from poe2_wayfinder import WAYFINDER_QUESTIONS, WAYFINDER_TITLE, wayfinder_tool_url, wayfinder_tour_url
from poe2_term_tooltip import TermTooltips
from poe2_term_links import link_index, link_spans
from plattform import IS_LINUX, IS_WINDOWS, create_native_overlay, data_dir, register_bundled_fonts, set_app_id
from poe2_files import replace_file


BASE_DIR = Path(__file__).resolve().parent
COMPANION_FILE = BASE_DIR / "poe2_campaign_companion.json"
ATLAS_FILE = BASE_DIR / "poe2_endgame_atlas.json"
BRAND_IMAGES = BASE_DIR / "web" / "images"
BRAND_URL = "https://buildschmiede.de/"
TITLE = APP_NAME
HUD_HEIGHT_LIMIT = "campaign_height_limit"
DATA_DIR = data_dir(BASE_DIR, INSTALLED_BUILD)
ERROR_LOG = DATA_DIR / "overlay_fehler.txt"
ERROR_LOG_LIMIT = 1_000_000
GOLD = "#e1c887"
TEXT = "#f7f2e8"
MUTED = "#d1c9ba"
PANEL_EDGE = "#81704d"
BUTTON_BG = "#1e1b17"
ACTIVE_BG = "#4a3c26"
INFO = "#87ecff"
QUEST = "#e4ce98"
OPTIONAL = "#b89378"
GUIDE_BLUE = "#8eb6ff"
BUILD_IMPORT_ACCENT = "#c6a9ec"
SUCCESS = "#a0ee7d"
DANGER = "#ffbdb0"
HUD_COLLAPSED_RED = "#ff615b"
HUD_UNLOCK_REMINDER_SECONDS = 60
ATLAS_TABLET_TONE = "#c5b49b"
ATLAS_WAYSTONE_TONE = "#b6cadb"
ATLAS_LOOKUP_ACCENT = "#d8aeae"
MARKET_LOOKUP_ACCENT = "#a6d9c9"
BUILD_CLASS_ATTRIBUTES = {
    "Warrior": ("str",),
    "Ranger": ("dex",), "Huntress": ("dex",),
    "Witch": ("int",), "Sorceress": ("int",),
    "Mercenary": ("str", "dex"), "Duelist": ("str", "dex"),
    "Druid": ("str", "int"),
    "Monk": ("dex", "int"), "Shadow": ("dex", "int"),
}
HUD_TABS = {
    "quest": ("Kampagne", "Campaign", None),
    "build": ("Build-Guide", "Build guide", "campaign_tools"),
    "lookup": ("Nachschlagen", "Lookup", None),
    "endgame": ("Endgame", "Endgame", "atlas"),
}
SEARCH_BAR_SECTIONS = {**HUD_TABS, "notes": ("Notizen", "Notes", None)}
SETTINGS_TABS = {
    "general": ("Allgemein", "General"),
    "hud": ("Spielansicht", "In-game view"),
    "design": ("Design", "Appearance"),
    "campaign": ("Spiel", "Gameplay"),
    "website": ("Website & Clips", "Website & Clips"),
    "hotkeys": ("Tastenkürzel", "Shortcuts"),
}
CAMPAIGN_CONTEXT_TIPS_LABEL = ("Situative Kampagnenhinweise", "Contextual campaign tips")
ENDGAME_READER_PAGES = frozenset((*ATLAS_TABS, "home", "boss"))
# The Atlas has no tools tab any more: older Atlas links open the matching lookup tool.
ENDGAME_TOOL_ALIASES = {"crafting": "crafting-helper", "craft-helper": "crafting-helper", "craft-tools": "crafting-helper",
                        "affixes": "affixes", "affix-search": "affixes", "regex": "regex"}
LOOKUP_TOOL_TITLES = {"crafting-helper": ("Crafting-Helfer", "Crafting Helper"),
                      "affixes": ("Affixe & Modifikatoren", "Affixes & Modifiers"),
                      "regex": ("PoE 2 Regex-Tool", "PoE 2 Regex Tool")}
HUD_QUICK = {
    "lock": ("Spielansicht verschieben", "Move in-game view", None),
    "eye": ("Runbook einklappen", "Collapse Runbook", None),
}
PANEL_POLL_MS = 350
WHEEL_SETTLE_MS = 120
PANEL_VISIBILITY_MODES = {
    "visible": ("Sichtbar lassen", "Keep visible"),
    "collapse": ("Einklappen", "Collapse"),
    "hide": ("Ganz ausblenden", "Hide completely"),
}
BOSS_MARKER = "#ff8278"
GAMEPLAY_TITLE = "#e0e6ed"
ROLE_COLORS = {**PALETTE, "info": INFO, "blue": GUIDE_BLUE, "gold": GOLD,
               "optional": OPTIONAL, "gameplay": GAMEPLAY_TITLE}
LEXICON_ROLE_COLORS = {**ROLE_COLORS, **TITLE_ROLE_COLORS}
LEXICON_TERM_COLORS = {
    language: {name: LEXICON_ROLE_COLORS[role] for name, ident in term_aliases(language).items()
               if (role := TERM_CATALOG[ident]["role"]) in LEXICON_ROLE_COLORS}
    for language in LANGUAGES
}
TRANSPARENT = "#010101"
PREVIEW_BG = "#181411"


class Theme(NamedTuple):
    panel: str
    edge: str
    text: str
    accent: str
    control: str
    active: str
    field: str = ""
    selection: str = ""
    selection_text: str = "#111214"
    treatment: ThemeTreatment = CLASSIC
    menu: str = ""
    red_green_aid: bool = False
    desktop_panel: str = ""

    @property
    def field_color(self):
        return self.field or self.active

    @property
    def selection_color(self):
        return self.selection or self.accent

    @property
    def menu_color(self):
        return self.menu or self.control


DEFAULT_THEME = "Buildschmiede"
DEFAULT_FONT_STYLE = "neutral"
LEGACY_RED_GREEN_THEME = "Buildschmiede Colorblind"
FONT_STYLES = {
    "neutral": ("Neutral", "Neutral"),
    "poe2": ("PoE2", "PoE2"),
}

CARD_BACKGROUNDS = {
    "off": ("Aus (nicht empfohlen)", "Off (not recommended)"),
    "translucent": ("Halbtransparent", "Translucent"),
    "opaque": ("Deckend", "Opaque"),
}
MENU_BACKGROUNDS = {
    "opaque": CARD_BACKGROUNDS["opaque"],
    "translucent": CARD_BACKGROUNDS["translucent"],
    "off": ("Transparent", "Transparent"),
}
MENU_TRANSLUCENT_OPACITY = 0.46
CARD_TRANSLUCENT_OPACITY = 0.43

CARD_ACCENTS = {
    "headings": ("Nur Reiter", "Headings only"),
    "cards": ("Nur Kacheln", "Cards only"),
    "both": ("Reiter und Kacheln", "Headings and cards"),
    "off": ("Keine Abschnittsfarben", "No section colors"),
}
COLOR_INTENSITY = {
    "soft": ("Blass", "Soft"),
    "strong": ("Kräftig", "Vivid"),
}
SECTION_PALETTES = {
    "soft": {
        INFO: "#90b1d8", GUIDE_BLUE: "#a6bbda", SUCCESS: "#a0c9a7", QUEST: "#d4bf94",
        GOLD: "#d4bc94", OPTIONAL: "#b5a5c8", BOSS_MARKER: "#dc9891", DANGER: "#dda9a1",
    },
    "strong": {
        INFO: "#6da9ff", GUIDE_BLUE: "#a0c3ff", SUCCESS: "#56dc88", QUEST: "#f2cd69",
        GOLD: "#edc36b", OPTIONAL: "#c4a9f5", BOSS_MARKER: "#ff6e69", DANGER: "#ff907f",
    },
}
SECTION_PALETTES["soft"] = {
    role: mix_color(color, SECTION_PALETTES["strong"][role], .08)
    for role, color in SECTION_PALETTES["soft"].items()
}
LOOKUP_SEARCH_FILTERS = (
    ("league", "Liga-Mechaniken", "League mechanics", "market_endgame"),
    ("currency", "Währungen", "Currency", "market_currency"),
    ("active", "Fertigkeiten", "Skills", "filter_skill"),
    ("support", "Unterstützungen", "Support Gems", "filter_support"),
    ("lineage", "Abstammungsgemmen", "Lineage Gems", "filter_lineage"),
    ("passive", "Passive", "Passives", "filter_passive"),
    ("item", "Gegenstände", "Items", "filter_item"),
    ("endgame", "Endgame", "Endgame", "atlas_waystone"),
    ("affix", "Affixe", "Affixes", "atlas_mod_list"),
)
LOOKUP_VISUALS = {
    "overlay-menu": ("settings", None),
    "campaign": ("quest", GUIDE_BLUE),
    "boss": ("boss", BOSS_MARKER),
    "builds": ("build", BUILD_IMPORT_ACCENT),
    "build-section": ("build", BUILD_IMPORT_ACCENT),
    "market": ("market_currency", MARKET_LOOKUP_ACCENT),
    "shortcuts": ("keyboard", None),
    "faq": ("faq", QUEST),
    "tools": ("settings", "#ffad75"),
    "tips": ("learn", INFO),
    "constructs": ("endgame", OPTIONAL),
    "atlas": ("endgame", ATLAS_LOOKUP_ACCENT),
    "atlas-quests": ("atlas_quests", ATLAS_LOOKUP_ACCENT),
    "terms": ("lookup", None),
    "mechanics": ("settings", None),
    "league": ("endgame", None),
    "mods": ("modifier", OPTIONAL),
    "currency": ("market_currency", GOLD),
    "omen": ("market_ritual", None),
    "base": ("inventory", None),
    "items": ("inventory", None),
    "unique": ("inventory", "#efb287"),
    "waystone": ("atlas_progression", INFO),
    "tablet": ("atlas_tablets", INFO),
    "skill": ("gem", "#8ad9be"),
    **dict.fromkeys(("support", "lineage"), ("gem", "#abd889")),
    "socket": ("empty_socket", GUIDE_BLUE),
    **dict.fromkeys(("small", "notable", "keystone"), ("passive", GUIDE_BLUE)),
}
LOOKUP_MENU_AREAS = {
    ("tab", "quest"): "campaign", ("tab", "build"): "build-section",
    ("lookup", "builds"): "builds", ("lookup", "market"): "market",
}
HUD_ICON_ART = {
    "filter_skill": ("game/skill-ancestralcryplayer.webp", "gem"),
    "filter_support": ("art/gems/support-0cdd4e3a6b4d3a81.webp", "gem"),
    "filter_lineage": ("art/gems/support-6b5c428673fde016.webp", "gem"),
    "filter_passive": ("topics/lexicon-passive.webp", "passive"),
    "filter_item": ("topics/gear-sceptre.webp", "inventory"),
    "atlas_mod_list": ("atlas/mod-badge.png", "modifier"),
    "atlas_tablets": ("atlas/tablet-generic.webp", "atlas_tablets"),
    "atlas_waystone": ("topics/waystones.webp", "atlas_progression"),
    "market_currency": ("currency/currency-1f071f03b48ff6c2.webp", "currency"),
    "market_ritual": ("topics/ritual.webp", "ritual"),
    "market_endgame": ("topics/breach.webp", "endgame"),
    "market_support": ("currency/aab43e4dff3c6883366ee7a67868e73d3711aad3288b45f8906684e0b3142c57.webp", "gem"),
    "market_rune": ("currency/b9f1f49236aaf5f75cb5d893415aab073c1b23c1606648663eb757f4738584aa.webp", "currency"),
    "market_soul_core": ("currency/1b6f5d852094abd480e83ed6dee33420eb79a6e5ee63ea6744d520dfb67f87a8.webp", "currency"),
    "market_essence": ("currency/currency-d2afe5cf8ea2296f.webp", "currency"),
    "market_uncut": ("currency/c89e6e83a90040b96d4d9da48daa50419dfc8c54d3de4643a1f86ca6de02eb8e.webp", "gem"),
    "market_abyss": ("currency/afd9b0b86084eadaf494af28bf7d2687e818a7077e68ce26c038c1480091bb80.webp", "currency"),
    "market_idol": ("currency/1670cf212b9b03e2ae01d8f033bda842f1ae62f7c62bd441cfd28ae516cea3d8.webp", "currency"),
    "market_expedition": ("currency/40dacece06297a23e6719b7f089577bac5adadfd2edad76d8120985c71a9a712.webp", "currency"),
    "market_delirium": ("currency/currency-ca0fecf26ea18398.webp", "currency"),
    "market_catalyst": ("currency/currency-1005958fc29dfa40.webp", "currency"),
    "market_verisium": ("currency/c38030320871c705ace4808d9cb37d876ee426dcc7bad720b62403cb163aa364.webp", "currency"),
}
ATLAS_SLOT_ART = {
    "weapon": "weapon", "body": "body_armour", "helmet": "helmet",
    "gloves": "gloves", "boots": "boots", "jewellery": "amulet",
}
THEMES = {
    # Matched to buildschmiede.de: card #1a1d22, text #f0ede7, accent #dab568, border = 14 % white on the card.
    DEFAULT_THEME: Theme("#111214", "#3a3d41", "#f0ede7", "#dab568", "#1a1d22", "#3a2f1f",
                         "#25282d", "#fff3b7", "#231c11", menu="#111214"),
    "PoE2": Theme("#151515", PANEL_EDGE, TEXT, GOLD, BUTTON_BG, ACTIVE_BG),
    "Minimal": Theme(
        "#1a1c1a", "#555a54", "#f1f1eb", "#d5decf", "#222522", "#373c36", "#292d29", "#d5decf", "#202520",
        ThemeTreatment("minimal", ("Segoe UI",), ("Segoe UI Semibold", "Segoe UI"),
                       card_inset=5, card_padding=3, card_border=0, tab_padding=3, slider_thumb="dot"),
    ),
    "Cobalt": Theme(
        "#0e1928", "#395d7b", "#e7f1fb", "#90e0ff", "#14263c", "#204362", "#172d44", "#284c68", "#f4fcff",
        ThemeTreatment("precision", ("Segoe UI",), ("Bahnschrift", "Segoe UI"),
                       card_inset=9, button_relief="solid", slider_thumb="chamfer"),
    ),
    "Vaal": Theme(
        "#190f14", "#774637", "#f2e1cb", "#efbf7b", "#25141b", "#652b38", "#2f1a21", "#6e293b", "#ffe6bc",
        ThemeTreatment("temple", ("Segoe UI",), ("Cinzel", "Trajan Pro", "Constantia", "Georgia"),
                       card_inset=9, card_border=2, button_relief="ridge"),
    ),
    "Code": Theme(
        "#0c0c0c", "#3c5146", "#d9e2dc", "#86e1a1", "#111511", "#263b2b", "#121b14", "#76ca8d", "#101910",
        ThemeTreatment("terminal", ("Cascadia Mono", "Consolas", "Lucida Console"),
                       card_inset=7, card_padding=4, tab_padding=4, slider_thumb="block"),
        desktop_panel="#06080a",
    ),
    "Dark": Theme(
        "#000000", "#303236", "#e8e9ed", "#d7dbe3", "#000000", "#1b1d23", "#0b0c0f", "#272a31", "#f4f5f8",
        ThemeTreatment("oled", ("Segoe UI",), ("Segoe UI Semibold", "Segoe UI"),
                       card_inset=7, card_border=0, tab_padding=5, slider_thumb="bar"),
    ),
    "Scribe": Theme(
        "#211c16", "#5e4b37", "#f0e3cd", "#e4bb7c", "#2b231a", "#493823", "#32281e", "#59432a", "#fff0d5",
        ThemeTreatment("ledger", ("Cambria", "Georgia"), ("Palatino Linotype", "Georgia"),
                       card_inset=12, card_padding=6, button_relief="groove", slider_thumb="tally"),
    ),
    "Christmas Edition": Theme("#111b17", "#52685a", "#f6efe0", "#ecc98b", "#1a2a22", "#60343e",
                               "#22372c", "#f4d395", "#251815", ThemeTreatment(CHRISTMAS_MOTIF), "#121d18",
                               desktop_panel="#0d1511"),
}
THEME_APPEARANCE = {
    DEFAULT_THEME: ("translucent", "headings", "strong"),
    "PoE2": ("translucent", "headings", "strong"),
    "Minimal": ("off", "off", "strong"),
    "Cobalt": ("translucent", "off", "strong"),
    "Vaal": ("translucent", "headings", "strong"),
    "Code": ("translucent", "headings", "strong"),
    "Dark": ("translucent", "headings", "strong"),
    "Scribe": ("opaque", "headings", "strong"),
    "Christmas Edition": ("translucent", "headings", "soft"),
}


def theme_label(name, language):
    if name == DEFAULT_THEME:
        return name + (" (Default)" if language == "en" else " (Standard)")
    return name


class WelcomeSample(NamedTuple):
    language: str
    mode: str
    background: str
    accents: str
    theme_name: str
    intensity: str
    experience_level: str = "maps"
    fixed_size: bool = False
    focus_detail: str | None = None
    level_visible: bool = False
    timer_visible: bool = False


class SearchOrigin(NamedTuple):
    section: str
    notes: bool
    endgame_mode: bool
    scroll: float
    lookup: tuple | None
    campaign: tuple | None
    build: tuple | None
    atlas: tuple | None
    boss: tuple | None


class PageTab(NamedTuple):
    """A page in the second-monitor window that waits in the tab bar while another one is shown."""
    origin: SearchOrigin | None
    search_origin: SearchOrigin | None
    launch: tuple | None
    title: str


# The tab bar of the second-monitor window keeps every tab readable at the minimum width.
PAGE_TAB_LIMIT = 8


CAMPAIGN_ACTS = tuple(f"Act {act}" for act in range(1, 7))
LAYOUT_KINDS = {"Wegsignal", "Layoutregel", "Gebietseingang", "Hörhinweis", "Abstecher für Spirit"}
BOSS_KINDS = {"Optionaler Boss", "Boss-Check"}
MODE_LABELS = {
    "basis": ("Ausführlich", "Detailed"),
    "veteran": ("Kompakt", "Compact"),
    "focus": ("Intelligent", "Intelligent"),
}
DETAILED_DEFAULT_ZOOM = 90
PLACEHOLDER_GOALS = {"", "Route und Build vorbereiten"}


def zone_key(value):
    return str(value or "").strip().lower().replace("’", "'").removeprefix("the ")


def area_clues(state, zone):
    key = zone_key(zone)
    if not key:
        return []
    matches = []
    for clue in state.get("routeClues", ()):
        if clue.get("status") in {"skip", "blind"}:
            continue
        keys = [zone_key(name) for name in clue.get("zoneMatch") or [clue.get("zone")]]
        if clue.get("exactZone"):
            matched = key in keys
        else:
            matched = any(name and name in key for name in keys)
        if matched:
            matches.append(clue)
    return sorted(matches, key=lambda clue: not clue.get("mandatory"))


def campaign_layout_id(catalog, zone, matches):
    layouts = catalog.get("areaLayouts", {})
    return catalog.get("sharedZones", {}).get(zone_key(zone)) or next(
        (clue["id"] for clue in matches if clue["id"] in layouts), None
    )


ACT_BOSS_FOCUS_CHECKS = {
    "a2-jamanra": "boss:jamanra",
    "a3-doryani": "boss:doryani",
    "a4-tavakai": "route:a4-tavakai",
}


def campaign_focus_xp_tip(catalog, zone, matches, check_id, language):
    layout_id = campaign_layout_id(catalog, zone, matches)
    if act_one_focus_area(zone) or (layout_id or "").startswith("a1-"):
        return ""
    if boss_check := ACT_BOSS_FOCUS_CHECKS.get(layout_id):
        if check_id != boss_check:
            return ""
    layout = catalog.get("areaLayouts", {}).get(layout_id, {})
    if not layout.get("sections"):
        return ""
    return next(
        (row[language] for _, _, rows in campaign_section_rows(layout, "veteran")
         for row in rows if row.get("id") == f"xp:{layout_id}"),
        "",
    )


def campaign_index(clues):
    names = {zone_key(name): name for name in server.CLIENT_AREA_IDS.values()}
    acts = {}
    for clue in clues:
        if not clue.get("zone") or clue.get("act") not in CAMPAIGN_ACTS:
            continue
        zone_names = [clue["zone"]] if clue.get("singleArea") else (clue.get("zoneMatch") or [clue["zone"]])
        for name in zone_names:
            key = zone_key(name)
            title = clue["zone"] if zone_key(clue["zone"]) == key else name.title()
            acts.setdefault(clue["act"], {})[key] = names.get(key, title)
    for area_id, name in server.CLIENT_AREA_IDS.items():
        if area_id.startswith("G") and area_id.lower().endswith("_town"):
            act = "Act " + area_id[1]
            if act in CAMPAIGN_ACTS:
                acts.setdefault(act, {}).setdefault(zone_key(name), name)
    for ident, shared in CATALOG.get("sharedAreas", {}).items():
        if CATALOG["areaLayouts"][ident].get("template") and shared["act"] in CAMPAIGN_ACTS:
            for name in shared["zones"]:
                acts.setdefault(shared["act"], {})[zone_key(name)] = name
    return {act: acts[act] for act in CAMPAIGN_ACTS if act in acts}


def quest_clues(matches):
    return [clue for clue in matches if clue.get("kind") not in LAYOUT_KINDS | BOSS_KINDS]


def reward_key(value):
    return "".join(str(value or "").lower().split())


def next_objective(progress, matches, bosses, checked):
    goal = progress.get("nextAction") or ""
    if goal not in PLACEHOLDER_GOALS:
        return goal
    objectives = [clue for clue in quest_clues(matches) if not checked.get('route:' + clue['id'])]
    primary = next((clue for clue in objectives if clue.get("mandatory")), None)
    if primary:
        return primary["cue"]
    required_boss = next((boss for boss in bosses if boss["required"] and not checked.get("boss:" + boss["id"])), None)
    if required_boss:
        return required_boss["name"] + " besiegen"
    if objectives:
        return objectives[0]["cue"]
    pending = next((clue for clue in matches if not checked.get("route:" + clue["id"])), None)
    if pending:
        return pending["cue"]
    return ""


def format_time(seconds):
    hours, rest = divmod(max(0, int(seconds or 0)), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


GUIDE_SECTIONS = ("Layout", "Quest", "Permanenter Bonus", "Optionale Ziele",
                  "Tipps", "Settings / Gameplay", "Boss-Guide")
LIVE_TRACKER_FEEDBACK_MS = 800
MENU_LAYOUT_SETTLE_MS = 40
BUILD_LAYOUT_SETTLE_MS = 80
# A new page is arranged outside the viewport and shown once it settles, at the latest after this time.
ROUTE_STAGE_LIMIT_MS = 600
ROUTE_STAGE_POLL_MS = 20
# Replaced pages are destroyed after the new one is on screen; destroying many widgets blocks Tk.
ROUTE_RETIRE_MS = 300
# Second-monitor window: the guide reflows once the user pauses while dragging its size.
# Quiet period after the last edge-drag step before the second-monitor window shows its content again.
DESKTOP_RESIZE_SETTLE_MS = 160
TRACKER_TOPICS = {
    "Layout": ("Route", "Route", "detailed"),
    "Quest": ("Quest", "Quest", "quest"),
    "Questbelohnungen": ("Belohnungen", "Rewards", "currency"),
    "Tipps": ("Tipps", "Tips", "learn"),
    "Optionale Ziele": ("Optionale Ziele", "Optional goals", "endgame"),
    "Permanenter Bonus": ("Permanenter Bonus", "Permanent bonus", "atlas_progression"),
    "Settings / Gameplay": ("Gameplay", "Gameplay", "settings"),
    "Boss-Guide": ("Bossguide", "Boss guide", "boss"),
}
VERTICAL_ICON_WIDTH = 30
VERTICAL_ICON_ROW = 21
VERTICAL_NAV_COLUMNS = 2
VERTICAL_NAV_TILE = 32
VERTICAL_NAV_ROW = 24
VERTICAL_SHELL_PADDING = 3
OBJECTIVE_INSET = 8
HUD_LAYOUTS = {
    "standard": ("Klassische Spielansicht", "Classic in-game view"),
    "top_bar": ("Vertikale Symbolleisten", "Vertical icon bars"),
}
TOP_BAR_EDGES = {"top": ("Oben", "Top"), "bottom": ("Unten", "Bottom")}


class GuideWindow:
    favorites_visible = False

    def __init__(self, app, *, welcome_sample=None):
        self.welcome_sample = welcome_sample
        self.objective_details = False
        self.objective_check = None
        self.objective_previous_check = None
        self.objective_topics_key = None
        self.objective_topics = {}
        self.objective_fit_job = None
        self.live_tracker_context = None
        self.live_tracker_section = ""
        self.live_tracker_alternate = None
        self.live_tracker_compact_override = None
        self.focus_confirmation_context = None
        self.focus_confirmations = []
        self.focus_run_history = {}
        self.live_tracker_feedback_check = None
        self.live_tracker_feedback_job = None
        self.preview_moved = False
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.live_tracker_feedback = tk.StringVar(self.window)
        self.window.withdraw()
        self.layout = OverlayLayout(self.window, app.directory, app.native,
                                    second_monitor=welcome_sample is None and app.second_monitor_mode,
                                    top_bar_edge=app.top_bar_edge)
        self.layout.edge_follower = self._follow_bottom_edge
        self.shell_spacer = None
        self._configure_window_frame()
        self.window.protocol("WM_DELETE_WINDOW", app.close)
        if welcome_sample is None:
            for letter, action in (("B", app._open_build_import_interface), ("K", app._open_data_exchange)):
                for key in (letter, letter.lower()):
                    self.window.bind(f"<Control-Shift-Alt-KeyPress-{key}>", action)
        self.backdrop_states = {}
        self.backdrops = {}
        self.backdrop_job = None
        self.hud_bg = self._window_background()
        self.window.configure(bg=self.hud_bg)
        self.guide_section = "quest"
        self.endgame_mode = False
        self.endgame_page = "home"
        self.endgame_history = []
        self.boss_return_section = self.guide_section
        self.last_content = None
        self.lookup_home_view = None
        self.missing_layout_images = set()
        self.measuring = None
        self.route_layout_delay = 0
        self.staged_rows = None
        self.staged_scroll = 0
        self.staging_job = None
        self.staging_deadline = 0
        self.frame_stage = None
        self.frame_stage_job = None
        self.market_render_job = None
        self.retired_frames = []
        self.retire_job = None
        self.desktop_resize_job = None
        self.desktop_size = None
        self.desktop_shell_pack = None
        self.desktop_cover = None
        self.desktop_cover_job = None
        self.desktop_cover_deadline = 0
        self.resize_job = None
        self.desktop_save_job = None
        self.restoring_window = False
        self.feedback_job = None
        self.lock_reminder_visible = False
        self.wheel_job = None
        self.wheel_remainder = 0
        self.wheel_settle_job = None
        self.area_name = ""
        self.notes_open = False
        self.notes_save_job = None
        self.notes_path = app.directory / "poe2_private_notes.txt"
        self.notes_store = NotesStore(self.notes_path)
        self.saved_notes = None
        self.note_viewer = None
        self.notes_loaded = False
        self.notes_previous_body = ()
        self.notes_previous_height = None
        self.notes_previous_collapse = False
        self.notes_previous_scroll = 0.0
        self.content_hidden = False
        self.expanded_height = None
        self.lookup_choice = None
        self.lookup_category = "all"
        self.lookup_subcategory = ""
        self.lookup_faq_overview = False
        self.lookup_history = []
        self.lookup_search_context = None
        self.search_origin = None
        self.lookup_launch = None
        self.build_from_lookup = False
        self.game_settings_filter = "", ""
        self.game_settings_expanded = set()
        self.lexicon = LexiconBrowser()
        self.affix_browser = AffixBrowser()
        self.lookup_query = ""
        self.lookup_draft = tk.StringVar(self.window)
        self.lookup_preview_job = None
        self.lookup_filter_controls = None
        self.lookup_filters_open = False
        self.lookup_filter_operator = "#"
        self.lookup_entry = None
        self.lookup_campaign_result = False
        self.lookup_page = 0
        self.market_type, self.market_unit = "", "Divine Orb"
        self.market_league = ""
        self.market_query = ""
        self.market_show_all = False
        self.market_poll_job = None
        self.lookup_dialog = None
        self.keep_hud_for_item_check = False
        self.item_check_visibility_job = None
        self.favorite_buttons = WeakSet()
        self.companion = CompanionPanel(self, app.companion)
        self.click_targets = None
        self._build()
        if app.native and welcome_sample is None and not self.desktop_mode:
            self._create_click_targets()
        self.background_shape = BackgroundMirror(self) if app.mirrored_background and not self.desktop_mode else None
        self.window.bind("<Configure>", self._configured, add="+")
        self.window.bind("<Map>", self._mapped, add="+")
        self.window.bind("<Unmap>", self._schedule_targets, add="+")
        self.window.bind("<ButtonRelease-1>", self._finish_gesture, add="+")
        for event in WHEEL_EVENTS:
            self.window.bind(event, self.scroll_guide, add="+")

    zone_key = staticmethod(zone_key)

    @property
    def desktop_mode(self):
        return self.layout.second_monitor

    def _configure_window_frame(self):
        desktop = self.desktop_mode
        self.window.title(APP_NAME if desktop else f"{TITLE} – Kampagne")
        self.window.overrideredirect(not desktop)
        self.window.attributes("-topmost", not desktop)
        if desktop:
            # Windows changes opacity together with its native input styles.
            if not self.app.color_key:
                self.window.attributes("-alpha", 1)
            self.window.minsize(*(self.layout.px(dimension) for dimension in HUD_MIN_SIZE))
        else:
            self.window.minsize(1, 1)

    def _create_click_targets(self):
        targets = ClickTargets if self.app.color_key else InputRegion
        self.click_targets = targets(self, locked_controls=(self.lock_button, self.options_button, self.eye_button,
                                                             self.vertical_reader_close))

    def _window_background(self):
        if self.desktop_mode:
            return self.theme.desktop_panel or self.theme.panel
        return TRANSPARENT if self.app.color_key or self.app.mirrored_background else self.theme.panel

    def _refresh_window_background(self):
        previous = self.hud_bg
        self.hud_bg = self._window_background()
        if self.hud_bg == previous:
            return
        self.window.configure(bg=self.hud_bg)
        widgets = [self.shell]
        while widgets:
            widget = widgets.pop()
            widgets.extend(widget.winfo_children())
            options = widget.keys()
            colors = {key: self.hud_bg for key in ("background", "activebackground", "highlightbackground")
                      if key in options and widget.cget(key) == previous}
            if colors:
                widget.configure(**colors)

    @property
    def view_mode(self):
        return self.welcome_sample.mode if self.welcome_sample else self.app.mode

    @property
    def guide_mode(self):
        return "veteran" if self.view_mode == "focus" else self.view_mode

    @property
    def default_focus_compact(self):
        sample = self.welcome_sample
        level = sample.experience_level if sample else self.app.experience_level
        preferred = sample.focus_detail if sample else self.app.prefs.get("focus_detail_mode")
        return focus_detail_mode(level, preferred) == "veteran"

    @property
    def campaign_book_enabled(self):
        return self.welcome_sample is None and self.app.prefs.get("campaign_book") is True

    @property
    def campaign_book_open(self):
        return self.guide_section == "lookup" and self.lookup_category == "campaign" and self.lookup_subcategory == "book"

    @property
    def display_language(self):
        return self.welcome_sample.language if self.welcome_sample else self.app.language

    @property
    def experience_level(self):
        return self.welcome_sample.experience_level if self.welcome_sample else self.app.experience_level

    def allows(self, feature):
        if self.welcome_sample:
            return experience_allows(self.welcome_sample.experience_level, feature)
        return self.app.allows(feature)

    def section_available(self, section):
        if section == "quest":
            return True
        if section == "build":
            return self.allows("campaign_tools") or (self.welcome_sample is None
                                                    and self.companion.current_build() is not None)
        if section == "boss":
            return bool(self.companion.boss_id)
        if section == "endgame":
            return self.allows("atlas")
        return section == "lookup"

    def lookup_entry_available(self, entry):
        if not self.section_available("lookup") or not self.lookup_category_available(entry.category):
            return False
        if entry.category == "atlas" and entry.target.get("experimental"):
            return self.allows("experimental")
        if entry.category == "overlay-menu":
            route, *where = entry.target
            if route == "tab":
                return self.section_available(where[0])
            if route == "endgame":
                return self.section_available("endgame") and (
                    where[0] != "boss" or (self.app.state.get("bossEncounter") or {}).get("phase") == "endgame")
            if route == "lookup":
                return self.lookup_category_available(where[0])
            if route == "settings" and where == ["website"]:
                return self.allows("campaign_tools")
            if route == "campaign-boss":
                return bool(self._lookup_campaign_boss())
            if route == "league-lexicon":
                return self.allows("campaign_tools")
        if entry.category == "tools":
            if entry.target in {"affixes", "crafting-helper"}:
                return self.allows("crafting")
            if entry.target == "build-planner-web":
                return self.allows("campaign_tools")
            return self.allows("endgame") or entry.target in ("respec", "regex")
        if entry.category == "tips" and isinstance(entry.target, str) and entry.target in AFFIX_TIPS:
            return self.allows("crafting")
        if entry.category == "faq" and not self.allows("campaign_tools"):
            return entry.target["topic"] in {"basics", "campaign"}
        return True

    def lookup_category_available(self, category):
        if category == "wayfinder":
            return self.experience_level == "first_steps"
        if category == "build-section":
            return self.allows("campaign_tools")
        if category == "atlas":
            return self.allows("atlas")
        if category == "market":
            return self.experience_level != "first_steps"
        return True

    @property
    def showing_atlas(self):
        return self.guide_section == "endgame" and self.endgame_page in ENDGAME_READER_PAGES

    @property
    def active_guide_tab(self):
        return self.boss_return_section if self.guide_section == "boss" else self.guide_section

    @property
    def vertical_hud(self):
        return self.welcome_sample is None and not self.desktop_mode and self.app.hud_layout == "top_bar"

    @property
    def vertical_hud_at_bottom(self):
        return self.vertical_hud and self.layout.top_bar_edge == "bottom"

    @property
    def showing_objective_bar(self):
        return self.vertical_hud and self.guide_section == "quest"

    @property
    def showing_vertical_reader_close(self):
        return (self.vertical_hud and not self.content_hidden
                and (self.notes_open or self.guide_section != "quest"))

    @property
    def theme(self):
        return self.app._theme_for(self.welcome_sample.theme_name) if self.welcome_sample else self.app.theme

    def ui_font(self, points, weight="normal"):
        return self.layout.font(self.app.theme_font(theme=self.theme), points, weight)

    def title_font(self, points, weight="normal"):
        return self.layout.font(self.app.theme_font(theme=self.theme, heading=True), points, weight)

    def small_button(self, parent, label, action):
        return tk.Button(parent, text=label, command=action, font=self.ui_font(9, "bold"),
                         cursor="hand2", padx=6, pady=3, **self._button_colors())

    def favorite_button(self, parent, path, label):
        button = self.small_button(parent, "", lambda: self._toggle_favorite_button(button))
        self.favorite_buttons.add(button)
        self.update_favorite_button(button, path, label)
        return button

    def update_favorite_button(self, button, path, label):
        key = "/".join(quote(str(part), safe="") for part in path)
        button.favorite_key, button.favorite_label = key, label
        theme = self.theme
        pinned = key in self.app.favorites
        symbol = "★" if pinned else "☆"
        appearance = (symbol, theme, self.hud_bg)
        if getattr(button, "favorite_appearance", None) == appearance:
            return
        button.favorite_appearance = appearance
        button.configure(text=symbol, font=self.layout.font("Segoe UI Symbol", 12),
                         bg=self.hud_bg, fg=theme.accent if pinned else theme.text,
                         activebackground=theme.control, activeforeground=theme.accent,
                         bd=0, relief="flat", overrelief="flat", padx=self.layout.px(4), pady=0,
                         highlightthickness=1, highlightbackground=self.hud_bg, highlightcolor=theme.accent)

    def _toggle_favorite_button(self, button):
        key = button.favorite_key
        pinned = self.app.toggle_favorite(key, button.favorite_label)
        symbol = "★" if pinned else "☆"
        for other in self.favorite_buttons:
            if other.winfo_exists() and other.favorite_key == key:
                other.favorite_appearance = None
                other.configure(text=symbol, fg=self.theme.accent if pinned else self.theme.text)
        if self.display_language == "en":
            self.flash("Added to favorites" if pinned else "Removed from favorites")
        else:
            self.flash("Als Favorit gespeichert" if pinned else "Favorit entfernt")

    def _favorite_heading(self, parent, path, label, *, with_content=False):
        if not (with_content or self.favorites_visible):
            return None
        row = tk.Frame(parent, bg=self.hud_bg)
        row.pack(fill="x")
        if self.favorites_visible:
            self.favorite_button(row, path, label).pack(side="right")
        return row

    def _button_colors(self):
        theme = self.theme
        return dict(bg=theme.control, fg=theme.text, activebackground=theme.active, activeforeground=theme.accent,
                    bd=1, highlightthickness=1, highlightbackground=theme.edge, highlightcolor=theme.accent,
                    relief=theme.treatment.button_relief, overrelief="groove")

    def _theme_rule(self, parent, *, surface):
        canvas = tk.Canvas(parent, bg=surface, bd=0, highlightthickness=0, width=1, height=self.layout.px(7))
        theme = self.theme

        def draw(event):
            canvas.delete("all")
            paint_rule(canvas, theme._replace(edge=self.divider_color), event.width, event.height, self.layout.px)

        canvas.bind("<Configure>", draw)
        return canvas

    @property
    def divider_color(self):
        theme = self.theme
        return mix_color(theme.edge, theme.accent, 0.42)

    @property
    def color_intensity(self):
        return self.welcome_sample.intensity if self.welcome_sample else self.app.color_intensity

    def section_color(self, color):
        accessible = status_color(self.theme, color)
        return accessible if accessible != color else SECTION_PALETTES[self.color_intensity].get(color, color)

    def guide_section_accent(self, tone):
        if tone == "build":
            return self.theme.text
        accent = {"quest": QUEST, "info": INFO, "optional": OPTIONAL, "success": SUCCESS,
                  "gameplay_title": GAMEPLAY_TITLE, "danger": BOSS_MARKER,
                  "gold": GOLD if self.color_intensity == "soft" else self.theme.accent,
                  "gem": "#86d6ca" if self.color_intensity == "soft" else "#57e0c9"}.get(tone, GOLD)
        return self.section_color(accent)

    def guide_card(self, parent, tone="gold", *, header_action=None, prominent_action=False,
                   header_status=False, neutral=False, close_action=None, section_icon=None, collapsible=False):
        theme = self.theme
        accent = self.guide_section_accent(tone)
        build = tone == "build"
        effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
        heading_color = accent if build or effects in {"headings", "both"} else theme.text
        tinted = not (neutral or build) and effects in {"cards", "both"} and self.card_background != "off"
        strong = self.color_intensity == "strong"
        backdrop_color = mix_color(theme.control, accent, 0.43 if strong else 0.25) if tinted else theme.control
        surface = theme.control if neutral else self.card_surface
        if tinted:
            if self.card_background == "opaque":
                surface = mix_color(theme.control, accent, 0.28 if strong else 0.16)
            elif not self.app.color_key:
                surface = self._translucent(backdrop_color, CARD_TRANSLUCENT_OPACITY)
        treatment = theme.treatment
        inset = self.layout.px(treatment.card_inset)
        card = tk.Frame(parent, bg=surface, padx=0 if build or section_icon else inset)
        card.guide_card = not neutral
        card.guide_backdrop_color = backdrop_color
        gap = self.layout.px(6) if section_icon else 0
        # The first section card keeps the same distance to the search bar as the cards below it.
        top = (max(0, gap - self.layout.px(3)) if section_icon and not parent.pack_slaves()
               and self.lookup_bar.winfo_manager() else 0)
        card.pack(fill="x", pady=(top, gap))
        if tinted and strong and not section_icon:
            tk.Frame(card, bg=accent).place(x=0, y=0, relheight=1, width=self.layout.px(2), bordermode="ignore")
        header_surface = surface
        header_tinted = section_icon and effects in {"headings", "both"} and self.card_background != "off"
        if header_tinted:
            header_color = mix_color(theme.control, accent, .30 if strong else .19)
            header_surface = self._card_surface(header_color)
        heading_parent = (tk.Frame(card, bg=header_surface)
                          if section_icon or header_action or header_status or close_action else card)
        top_pad = 0 if section_icon else max(0, self.layout.px(treatment.card_padding - 4))
        if heading_parent is not card:
            heading_parent.pack(fill="x", padx=(inset, 0) if build else 0, pady=(top_pad, 0))
        if header_tinted:
            card.guide_backdrop_tiles = ((heading_parent, header_color),)
        button = self.small_button(heading_parent, "", lambda: None)
        button.configure(anchor="w", fg=heading_color, bg=header_surface, font=self.title_font(13, "bold"),
                         highlightthickness=0, bd=0, relief="flat", overrelief="flat", activebackground=header_surface,
                         activeforeground=heading_color)
        action = close = None
        caret = None
        icon_size = 0
        if section_icon:
            px = self.layout.px
            icon_size = self._icon_pixels(16)
            self._set_hud_icon(button, section_icon, icon_size, heading_color)
            button.configure(compound="left", padx=px(7), pady=px(4))
            if collapsible:
                caret = self.small_button(heading_parent, "▾", button.invoke)
                caret.configure(bg=header_surface, fg=theme.text, activebackground=header_surface,
                                activeforeground=theme.text, font=self.ui_font(10, "bold"), padx=px(7), pady=0,
                                takefocus=False, highlightthickness=0, bd=0, relief="flat", overrelief="flat")
                caret.pack(side="right", fill="y")
                button.section_caret = caret

        def bind_return(control):
            def invoke(_event):
                control.invoke()
                return "break"

            control.bind("<Return>", invoke)
            control.bind("<KP_Enter>", invoke)

        if section_icon:
            bind_return(button)
        if close_action:
            px = self.layout.px
            close_label = "Close details" if self.display_language == "en" else "Details schließen"
            close_font = self.ui_font(9, "bold")
            close = self.small_button(heading_parent, close_label, close_action)
            close.configure(bg=header_surface, fg=theme.text, activebackground=self._card_surface(theme.field_color),
                            font=close_font, bd=0, highlightthickness=0, padx=px(5), pady=px(2))
            close.pack(side="right", padx=(px(4), 0))
            bind_return(close)
            parent.hover_actions = (*getattr(parent, "hover_actions", ()), (close, close_label))
            button.section_close = close
        if header_action:
            label, callback = header_action
            action = self.small_button(heading_parent, label if isinstance(label, str) else "", callback)
            bind_return(action)
            if not isinstance(label, str):
                action.configure(textvariable=label)
            if prominent_action:
                px = self.layout.px
                action.configure(bg=mix_color(theme.control, accent, .22), fg=theme.text,
                                 activebackground=mix_color(theme.control, accent, .34),
                                 activeforeground=theme.text, font=self.ui_font(10, "bold"), bd=0,
                                 padx=px(8), pady=px(3),
                                 highlightthickness=px(1), highlightbackground=mix_color(theme.edge, accent, .43),
                                 highlightcolor=accent,
                                 relief="flat", overrelief="flat")
                action.pack(side="right", padx=(px(4), 0), pady=(0, px(3)))
            else:
                action.configure(bg=header_surface, fg=theme.accent, activebackground=header_surface, bd=0,
                                 padx=self.layout.px(4), highlightthickness=0, font=self.ui_font(9),
                                 relief="flat", overrelief="flat")
                action.pack(side="right")
        if header_status:
            button.section_status = tk.Label(heading_parent, bg=header_surface, fg=self.section_color(SUCCESS),
                                             font=self.ui_font(10, "bold"), padx=0, pady=0)
        if action or close or section_icon:
            button.pack(side="left", fill="x", expand=True)

            def fit_header(event):
                extra = action.winfo_reqwidth() if action else 0
                if caret:
                    extra += caret.winfo_reqwidth()
                if header_status and button.section_status.winfo_manager():
                    extra += button.section_status.winfo_reqwidth() + self.layout.px(7)
                if close:
                    title = self.title_font(13, "bold").measure(str(button.cget("text")))
                    fits = title + extra + close_font.measure(close_label) + self.layout.px(34) <= event.width
                    label = close_label if fits else "×"
                    if close.cget("text") != label:
                        close.configure(text=label)
                    extra += close.winfo_reqwidth()
                wrap = max(self.layout.px(32), event.width - extra - icon_size - self.layout.px(16))
                if button.winfo_pixels(button.cget("wraplength")) != wrap:
                    button.configure(wraplength=wrap)

            heading_parent.bind("<Configure>", fit_header)
        elif header_status:
            button.pack(side="left", fill="x", expand=True)

            def fit_title(event):
                padding = button.winfo_pixels(button.cget("padx"))
                wrap = max(self.layout.px(32), event.width - 2 * padding)
                if button.winfo_pixels(button.cget("wraplength")) != wrap:
                    button.configure(wraplength=wrap)

            button.bind("<Configure>", fit_title)
        else:
            button.pack(fill="x", pady=(top_pad, 0))
        if not section_icon:
            if build:
                rule = tk.Frame(card, bg=theme.edge, height=self.layout.px(1))
            elif treatment == CLASSIC:
                rule = tk.Frame(card, bg=self.divider_color, height=self.layout.px(2))
            else:
                rule = self._theme_rule(card, surface=surface)
            rule.pack(fill="x", padx=0 if build else 4, pady=(0, 4))
        body = tk.Frame(card, bg=surface)
        body.guide_card_color = surface
        if section_icon:
            body.guide_checkbox_color = mix_color(theme.text, theme.edge, .20)
            body.pack(fill="x", padx=inset, pady=self.layout.px(3))
        else:
            body.pack(fill="x")
            tk.Frame(card, bg=surface, height=self.layout.px(treatment.card_padding)).pack(side="bottom", fill="x")
        return button, body

    def _drag_target(self, widget, operation):
        widget.bind("<Button-1>", lambda event: self._begin_gesture(operation, event))
        widget.bind("<B1-Motion>", self._move_gesture)

    def _build(self):
        self.shell = tk.Frame(self.window, bg=self.hud_bg)
        self.shell.pack(fill="both", expand=True, padx=self.layout.px(6), pady=self.layout.px(5))
        # Without the tab row, the remaining widgets can request a width of one pixel.
        # Tk then skips the follow-up grid layout after a geometry request.
        self.shell.grid_columnconfigure(0, weight=1, minsize=2)
        self.shell.grid_rowconfigure(self._hud_row(6), weight=1)

        self.header = tk.Canvas(self.shell, bg=self.theme.control, bd=0, highlightthickness=0, width=1, height=39)
        self.header.grid(row=self._hud_row(0), column=0, sticky="ew")
        self.header.bind("<Configure>", self._draw_header)
        self._drag_target(self.header, "move")
        self.header_menu = tk.Canvas(self.header, bd=0, highlightthickness=0, width=1, height=1)
        self._drag_target(self.header_menu, "move")
        self.header_menu.bind("<Configure>", self._draw_vertical_ornaments)
        self.area_title = GuideAreaTitle(self.header, command=self.toggle_notes,
                                         cursor="hand2", relief="flat", bd=0, highlightthickness=0, padx=0, pady=0)
        self.area_title.bind("<ButtonPress-1>", self._press_area_title)
        self.area_title.bind("<B1-Motion>", self._move_gesture)
        self.area_title.bind("<ButtonRelease-1>", self._release_area_title)
        self.area_title.bind("<Configure>", self._fit_objective_bar)
        self.area_title.bind("<Configure>", self._draw_vertical_ornaments, add="+")
        self.notes_favorite = None
        if self.favorites_visible:
            self.notes_favorite = self.favorite_button(self.header, ("menu", "notes"), "Notizen")
        self.quick_settings = quick = tk.Frame(self.header, bg=self.theme.control)
        self.brand_label = GuideAreaTitle(quick, command=self._open_brand_website, bd=0,
                                         highlightthickness=0, padx=0, pady=0, relief="flat")
        self.brand_label.bind("<ButtonPress-1>", self._press_area_title)
        self.brand_label.bind("<B1-Motion>", self._move_gesture)
        self.brand_label.bind("<ButtonRelease-1>", self._release_brand)
        self.options_button = self.small_button(quick, "Optionen", self.app.open_settings)
        self.quick_visibility = visibility = tk.Frame(self.header, bg=self.theme.control)
        self.lock_button = self.small_button(visibility, "In-game view position", self.app.toggle_click_mode)
        self.eye_button = self.small_button(visibility, "Runbook einklappen", self.toggle_content)
        self.quick_buttons = (self.options_button, self.eye_button, self.lock_button)
        self.vertical_reader_close = self.small_button(self.header, "", self._collapse_vertical_reader)

        self.navigation = tk.Frame(self.shell, bg=self.theme.edge)
        self.navigation.grid(row=2, column=0, sticky="ew", pady=(0, self.layout.px(5)))
        self.tabs = {}
        self.nav_surfaces = {}
        for view in HUD_TABS:
            surface = RoundedSurface(self.navigation, bg=self.menu_surface, fill=self.menu_surface, border=self.theme.edge,
                                     radius=self.layout.px(4), inset=self.layout.px(2))
            button = self.small_button(surface.body, HUD_TABS[view][0], lambda view=view: self._activate_hud_tab(view))
            button.pack(fill="x")
            surface.activate(button)
            self.tabs[view] = button
            self.nav_surfaces[view] = surface
        self.navigation.bind("<Configure>", self._style_nav_icons)
        self.page_tab_bar = tk.Frame(self.shell, bg=self.hud_bg)
        self.page_tab_bar.bind("<Configure>", lambda _event: self._sync_page_tabs())
        self.page_tabs = [PageTab(None, None, None, "")]
        self.page_tab_index = 0
        self.page_tab_signature = None
        self.page_tab_hints = ()
        self.restore_route_scroll = None
        self._style_chrome()

        self.telemetry = tk.Frame(self.shell, bg=self.hud_bg)
        self.telemetry.columnconfigure(0, weight=1)
        self.speedrun_clock = tk.Button(
            self.shell, bg=self.hud_bg, activebackground=self.hud_bg,
            fg=self.theme.accent, activeforeground=self.theme.accent, anchor="e",
            font=self.ui_font(9, "bold"), padx=4, pady=2, bd=0, highlightthickness=0,
            relief="flat", cursor="hand2", command=self.app.toggle_speedrun_details,
        )
        self.boss_metric = tk.Label(self.telemetry, bg=self.hud_bg, fg=self.theme.accent, anchor="e",
                                    font=self.ui_font(9, "bold"), padx=4, pady=2)
        self.level_status = tk.Label(self.telemetry, bg=self.hud_bg, anchor="w", width=1,
                                     font=self.ui_font(9, "bold"), padx=4, pady=2)
        self.feedback = tk.Label(self.shell, bg=self.theme.control, fg=self.theme.accent, font=self.ui_font(9), padx=5, pady=2)
        self.feedback.bind("<Configure>", self._fit_lock_reminder)

        self.body = tk.Frame(self.shell, bg=self.hud_bg)
        self.body.grid(row=self._hud_row(6), column=0, sticky="nsew")
        self._fit_shell_spacer(self.layout.height)
        self.route_footer = tk.Frame(self.body, bg=self.hud_bg)
        self.campaign_book_button = self.small_button(self.route_footer, "", self._open_campaign_book)
        self.route_footer.bind("<Configure>", self._refit_route)
        self.route_footer.bind("<Configure>", self._fit_objective_bar, add="+")
        self.objective_bar = tk.Frame(self.header, bg=self.hud_bg)
        self.objective_bar.columnconfigure(0, weight=1)
        self.objective_bar.rowconfigure(1, weight=1)
        self.objective_text = tk.Label(self.objective_bar, anchor="w", justify="left", width=1,
                                       bd=0, highlightthickness=0)
        self.objective_text.grid(row=1, column=0, sticky="ew")
        self.objective_xp_tip = tk.Label(self.objective_bar, anchor="w", justify="left", width=1,
                                         bd=0, highlightthickness=0)
        self.objective_focus_detail = tk.Frame(self.objective_bar, bg=self.hud_bg)
        self.objective_focus_detail.bind("<Configure>", self._fit_objective_bar)
        self.objective_focus_detail_key = None
        self.objective_alternate_token = None
        self.objective_town_view = False
        self.objective_level = tk.Label(self.objective_bar, anchor="w", bd=0, highlightthickness=0)
        self._drag_target(self.objective_level, "move")
        self._drag_target(self.objective_bar, "move")
        self._drag_target(self.objective_text, "move")
        self._drag_target(self.objective_xp_tip, "move")
        self.objective_actions = tk.Frame(self.header, bg=self.hud_bg)
        self.objective_done = self.small_button(self.objective_actions, "", self._confirm_objective)
        self.objective_undo = self.small_button(self.objective_actions, "", self._undo_objective)
        self.objective_alternate = self.small_button(
            self.objective_actions, "", lambda: self._choose_focus_alternate(self.objective_alternate_token))
        self.objective_topic_buttons = {
            heading: self.small_button(self.objective_actions, "", lambda heading=heading: self._show_objective_topic(heading))
            for heading in TRACKER_TOPICS
        }
        self.objective_route = self.objective_topic_buttons["Layout"]
        self.objective_tips = self.objective_topic_buttons["Tipps"]
        self.objective_return = None
        self.objective_bar.bind("<Configure>", self._fit_objective_bar)
        self.objective_text.bind("<Configure>", self._fit_objective_bar)
        self.objective_actions.bind("<Configure>", self._fit_objective_bar)
        self._build_lookup_bar()
        self.route = tk.Frame(self.body, bg=self.hud_bg)
        self.route.pack(fill="x")
        self.route_links = tk.Frame(self.route_footer, bg=self.hud_bg)
        self.route_canvas = tk.Canvas(self.route, bg=self.hud_bg, bd=0, highlightthickness=0, width=1, height=1)
        self.route_scroll = ScrollArrows(self.body, self.route_canvas, self.theme.control, self.theme.accent, inset=0)
        self.route_canvas.pack(side="left", fill="both", expand=True)
        self.route_rows = tk.Frame(self.route_canvas, bg=self.hud_bg)
        self.route_window = self.route_canvas.create_window(0, 0, anchor="nw", window=self.route_rows)
        self.shown_rows = self.route_rows
        self.route_canvas.configure(yscrollcommand=self._route_scroll_extent)
        self.body.bind("<Configure>", self._refit_route)
        self.route_canvas.bind("<Configure>", self._refit_route)
        self.route_links.bind("<Configure>", self._refit_route)
        self.route_rows.bind("<Configure>", self._refit_route)
        self.atlas_controls = FlowRow(self.body, bg=self.hud_bg)
        self.atlas_back = self.small_button(self.atlas_controls, "", self._back_from_endgame)
        self.atlas_home = self.small_button(self.atlas_controls, "", self._open_endgame_home)
        self.atlas_favorite = None
        if self.favorites_visible:
            self.atlas_favorite = self.favorite_button(self.atlas_controls, ("menu", "endgame"), "Endgame")
        self.endgame_from_lookup = False
        self.endgame = EndgamePanel(
            self.body, ATLAS_FILE,
            {"bg": self.hud_bg, "edge": self.theme.edge, "text": self.theme.text, "muted": MUTED,
             "control": self.theme.control, "active": self.theme.active, "gold": self.theme.accent,
             "info": INFO, "success": SUCCESS, "danger": DANGER},
            self.app.ui_family, self.app.title_family, self.layout.font, self._schedule_targets,
            fit_height=self._fit_atlas_height,
            layout_delay=self._menu_layout_delay,
            get_language=lambda: self.app.language, on_check=self.check_atlas_item, term_tips=self.app.term_tips,
            scale_pixels=self.layout.px, on_tab_select=self.open_atlas_tab,
            allow_experimental=lambda: self.allows("experimental"),
            make_card=self.card_shell, card_fill=self._card_surface, set_card_colors=self.set_card_shell,
        )
        self._style_endgame()
        self.notes_text = GuideNotesText(self.body, wrap="word", undo=True, width=1, height=1, relief="flat", bd=0)
        self.note_images = NoteImages(self.notes_text, self.notes_store, on_open=self._open_note_image)
        self.notes_text.bind("<<Modified>>", self._notes_modified)
        self.notes_text.bind("<<Paste>>", self._paste_notes_image)
        self.notes_text.bind("<FocusOut>", self._save_notes)
        for event in WHEEL_EVENTS:
            self.notes_text.bind(event, self._notes_wheel)
        self._style_notes()

    def _style_chrome(self):
        px = self.layout.px
        self._sync_shell_anchor()
        for widget in (self.header, self.quick_settings, self.quick_visibility, self.navigation):
            widget.configure(bg=self.menu_surface)
        self.navigation.configure(pady=px(2))
        if self.navigation.winfo_manager() == "grid":
            self.navigation.grid_configure(pady=(0, px(5)))
        for button in (*self.quick_buttons, *self.tabs.values()):
            button.configure(**self._button_colors())
            button.configure(width=1, padx=0, pady=0, bd=0, highlightthickness=0, anchor="center",
                             relief="flat", overrelief="flat")
        self._layout_controls()
        self._style_tabs()

    def _hud_row(self, row):
        return 6 - row if self.vertical_hud_at_bottom else row

    def _place_hud_rows(self):
        for widget, row in ((self.header, 0), (self.telemetry, 4), (self.feedback, 5), (self.body, 6)):
            if widget.winfo_manager() == "grid":
                widget.grid_configure(row=self._hud_row(row))
        for row in (0, 6):
            self.shell.grid_rowconfigure(row, weight=int(not self.content_hidden and row == self._hud_row(6)))
        self._sync_shell_anchor()

    def _sync_shell_anchor(self):
        """Rest the shell on the lower window edge while the vertical HUD sits at the bottom.

        The shell then keeps a fixed height reaching above the window, and the free space sits above the
        body. Growing or shrinking the HUD moves the window edge above the header instead of every row.
        """
        px = self.layout.px
        padx, pady = px(6), px(VERTICAL_SHELL_PADDING if self.vertical_hud else 5)
        shell = self.shell
        if self.vertical_hud_at_bottom:
            if shell.winfo_manager() == "pack":
                shell.pack_forget()
            height = max(self.window.winfo_screenheight(), self.layout.top_bar_available_height(), self.layout.height)
            shell.place(x=padx, y=-pady, relx=0, rely=1, anchor="sw", relwidth=1, width=-2 * padx, height=height)
            shell.grid_anchor("s")
            self._fit_shell_spacer(self.layout.height)
            return
        if shell.winfo_manager() == "place":
            shell.place_forget()
        shell.pack_configure(fill="both", expand=True, padx=padx, pady=pady)
        shell.grid_anchor("nw")
        self._fit_shell_spacer(self.layout.height)

    def _fit_shell_spacer(self, height):
        """Fill the anchored shell above the body, so that the body ends at the window's top edge."""
        body = getattr(self, "body", None)
        if body is None or body.winfo_manager() != "grid":
            return
        spacer = 0
        if self.shell.winfo_manager() == "place":
            info = self.shell.place_info()
            spacer = max(0, int(float(info["height"])) - height - 2 * int(float(info["y"])))
        if spacer != self.shell_spacer:
            self.shell_spacer = spacer
            body.grid_configure(pady=(spacer, 0))

    def _follow_bottom_edge(self, height):
        """Move the bottom-anchored shell along with the window edge, ahead of Tk's next layout pass."""
        shell = getattr(self, "shell", None)
        if shell is None or shell.winfo_manager() != "place":
            return
        info = shell.place_info()
        offset = int(float(info["y"]))
        if int(float(info["height"])) < height + 2 * offset:
            shell.place_configure(height=height)  # The HUD moved to a taller monitor.
        self._fit_shell_spacer(height)
        move = getattr(self.app.native, "move_child", None)
        if move is not None and shell.winfo_ismapped() and shell.winfo_height() > 1:
            move(shell, shell.winfo_x(), height + offset - shell.winfo_height())

    def _bottom_chrome_height(self):
        height = self.layout.px(VERTICAL_SHELL_PADDING if self.vertical_hud else 5)
        if self.vertical_hud_at_bottom:
            for widget in (self.header, self.lookup_bar, self.telemetry, self.feedback):
                if widget.winfo_manager() == "grid":
                    padding = widget.grid_info()["pady"]
                    pixels = widget.winfo_pixels
                    height += widget.winfo_reqheight()
                    height += sum(map(pixels, padding)) if isinstance(padding, tuple) else 2 * pixels(padding)
        return height

    def _nav_buttons(self):
        hidden = () if self.experience_level == "first_steps" else self.app.prefs.get("hidden_hud_tabs", ())
        return [(name, button) for name, button in self.tabs.items()
                if self.section_available(name) and (self.welcome_sample or name not in hidden)]

    def _visible_quick_buttons(self):
        if self.desktop_mode:
            return (self.options_button,)
        hidden = () if self.welcome_sample else self.app.prefs.get("hidden_hud_quick", ())
        if not self.welcome_sample and not self.app.prefs.get("hud_quick_visible", True):
            return (self.options_button,)
        return (self.options_button,) + tuple(button for name, button in (
            ("eye", self.eye_button), ("lock", self.lock_button),
        ) if name not in hidden)

    def hud_hover_actions(self):
        if self.welcome_sample is not None or self.app.click_through or self.layout.gesture:
            return ()
        english = self.display_language == "en"
        build_close = self.companion.build_close_button
        extra_actions = ()
        if build_close is not None and build_close.winfo_exists():
            extra_actions = ((build_close, build_close.cget("text")),)
        visibility = (("Runbook ausklappen", "Expand Runbook") if self.content_hidden else
                      ("Runbook einklappen", "Collapse Runbook"))
        return (
            (self.brand_label, ("Buildschmiede-Website öffnen", "Open Buildschmiede website")[english]),
            (self.options_button, ("Runbook-Optionen öffnen", "Open Runbook settings")[english]),
            (self.eye_button, visibility[english]),
            (self.lock_button, ("Spielansicht sperren", "Lock in-game view")[english]),
            (self.vertical_reader_close, ("Ansicht einklappen", "Collapse view")[english]),
            (self.speedrun_clock, ("Timer-Details ein- oder ausblenden", "Toggle timer details")[english]),
            *((button, button.cget("text")) for button in
              (self.lookup_search, self.lookup_hide, self.lookup_home, self.lookup_back)),
            (self.campaign_book_button,
             "Browse all campaign areas" if english else "Alle Kampagnengebiete ansehen"),
            *extra_actions,
            *getattr(self.route_rows, "hover_actions", ()),
            *self.page_tab_hints,
            *((button, HUD_TABS[name][english]) for name, button in self.tabs.items()),
        )

    def _layout_controls(self):
        buttons = self._nav_buttons()
        self.navigation.place_forget()
        if self.content_hidden or not buttons:
            self.navigation.grid_remove()
            return
        vertical = self.vertical_hud
        names = {name for name, _ in buttons}
        for name, surface in self.nav_surfaces.items():
            if name not in names:
                surface.grid_remove()
        for column in range(len(self.nav_surfaces)):
            self.navigation.columnconfigure(column, weight=0, uniform="", minsize=0)
            self.navigation.rowconfigure(column, minsize=0, weight=0, uniform="")
        if vertical:
            self.navigation.grid_remove()
            tile = self.layout.px(VERTICAL_NAV_TILE)
            columns = min(VERTICAL_NAV_COLUMNS, len(buttons))
            self.navigation.configure(bg=self.menu_surface, pady=0)
            self.navigation.place(in_=self.header, relx=1, x=0, y=0, anchor="ne", width=tile * columns)
            for column in range(columns):
                self.navigation.columnconfigure(column, weight=1, uniform="hud_tools", minsize=tile)
            for index, (name, _) in enumerate(buttons):
                row, column = divmod(index, columns)
                self.navigation.rowconfigure(row, minsize=self.layout.px(VERTICAL_NAV_ROW), weight=1,
                                             uniform="vertical_navigation")
                self.nav_surfaces[name].grid(row=row, column=column, sticky="nsew", padx=0)
            return
        self.navigation.configure(bg=self.menu_surface, pady=self.layout.px(2))
        self.navigation.grid()
        for column, (name, _) in enumerate(buttons):
            self.navigation.columnconfigure(column, weight=1, uniform="hud_tools")
            gap = self.layout.px(3) if column < len(buttons) - 1 else 0
            self.nav_surfaces[name].grid(row=0, column=column, sticky="nsew", padx=(0, gap))

    def refresh_experience(self):
        if not self.section_available("endgame"):
            self.endgame_mode = False
            self.endgame_history.clear()
        if not self.section_available(self.guide_section):
            self.guide_section = "quest"
        if not self.section_available("lookup") or not self.lookup_category_available(self.lookup_category):
            if self.lookup_dialog:
                self.lookup_dialog.destroy()
            self.reset_lookup()
        elif self.lookup_entry and not self.lookup_entry_available(self.lookup_entry):
            self.lookup_entry, self.lookup_page = None, 0
        self._layout_controls()
        self._style_tabs()
        self._draw_header()
        self.refresh_guide()

    def _icon_pixels(self, size):
        return self.layout.content_px(size * self.layout.scale / 100)

    def _set_hud_icon(self, button, name, size, color, *, artwork=""):
        key = artwork or name, size, color
        if getattr(button, "hud_icon_key", None) != key:
            if name == "brand":
                image = self.app.brand_mark(size)
            else:
                ref, fallback = HUD_ICON_ART.get(name, ("", name))
                image = build_icon(button, artwork or ref, size) or hud_icon(button, fallback, size, color)
            button.configure(image=image)
            button.hud_icon_key = key
            button.hud_icon = image

    def _style_nav_icons(self, event=None):
        theme = self.theme
        px = self.layout.px
        size = self._icon_pixels(26 if self.desktop_mode else 23)
        buttons = self._nav_buttons()
        width = self.navigation.winfo_width()
        english = self.display_language == "en"
        vertical = self.vertical_hud
        labels = {name: HUD_TABS[name][english] for name, _ in buttons
                  if (self.app.hud_icon_labels or (name == "quest" and not self.allows("campaign_tools")))}
        if vertical:
            labels = {}
            size = px(VERTICAL_NAV_ROW - 4)
        font = self.ui_font(8, "bold")
        if width > 1 and buttons and not vertical:
            tile_width = (width - (len(buttons) - 1) * px(3)) // len(buttons)
            size = max(1, min(size, tile_width - px(6)))
            for points in (7, 6):
                if all(font.measure(label) <= tile_width - px(4) for label in labels.values()):
                    break
                font = self.ui_font(points, "bold")
        tab_padding = theme.treatment.tab_padding + (3 if self.desktop_mode else 0)
        height = px(VERTICAL_NAV_ROW) if vertical else max(px(25), size) + 2 * px(tab_padding)
        if labels:
            height += font.metrics("linespace") + px(2)
        self.navigation.rowconfigure(0, minsize=height)
        current = self.active_guide_tab
        for name, button in buttons:
            endgame_tab = name == "endgame" and self.endgame_mode
            campaign_tab = name == "quest" and not self.endgame_mode
            active = name == current
            color = theme.accent if active else theme.text
            background = theme.active if active and self.menu_background == "opaque" else self.menu_surface
            hover = theme.active
            border = theme.accent if active else mix_color(theme.edge, self.menu_surface, .24)
            hover_color = theme.accent
            if endgame_tab:
                background = mix_color(theme.control, "#744346", .58 if active else .38)
                hover, border = mix_color(theme.control, "#744346", .78), "#ab7474"
                color = hover_color = status_color(theme, DANGER)
            elif campaign_tab:
                color = hover_color = self.section_color(GUIDE_BLUE)
                border = mix_color(theme.edge, color, .46 if active else .29)
                hover = mix_color(theme.control, color, .27)
                if self.menu_background == "opaque":
                    background = mix_color(theme.control, color, .17 if active else .10)
            surface = self.nav_surfaces[name]
            surface.set_inset(px(1 if vertical else 2))
            surface.set_colors(bg=self.menu_surface, fill=background, border=self.menu_surface if vertical else border)
            button.configure(bg=background, fg=color, activebackground=hover,
                             activeforeground=hover_color,
                             highlightthickness=0, highlightbackground=border,
                             highlightcolor=theme.text, takefocus=True)
            self._set_hud_icon(button, name, size, color)
            button.configure(text=labels.get(name, ""), compound="top", width=1,
                             height=max(1, height - 2 * surface.inset), padx=0, font=font)
            if self.welcome_sample:
                button.configure(state="disabled", disabledforeground=color, cursor="arrow")

    def _style_quick_icons(self, available):
        theme, px = self.theme, self.layout.px
        english = self.display_language == "en"
        locked = self.welcome_sample is not None or self.app.click_through
        visible = self._visible_quick_buttons()
        vertical = self.vertical_hud
        content_px = self.layout.content_px
        logo_width = content_px(VERTICAL_ICON_WIDTH if vertical else 24)
        size = px(VERTICAL_ICON_ROW - 4) if vertical else min(self._icon_pixels(18), content_px(23))
        space = max(1, available - logo_width)
        tile_width = px(VERTICAL_ICON_WIDTH) if vertical else max(1, min(size + px(8), space // len(visible)))
        size = max(1, min(size, tile_width - px(4)))
        eye_label = ("Einblenden", "Show") if self.content_hidden else ("Ausblenden", "Hide")
        controls = (
            (self.options_button, "settings", "Settings" if english else "Optionen", "#ffffff"),
            (self.eye_button, "eye_off" if self.content_hidden else "eye", eye_label[english],
             status_color(theme, HUD_COLLAPSED_RED) if self.content_hidden else theme.text),
            (self.lock_button, "locked" if locked else "unlocked", "Lock" if english else "Schloss",
             GOLD if locked else status_color(theme, HUD_COLLAPSED_RED)),
        )
        font = self.ui_font(8, "bold")
        show_labels = self.app.hud_icon_labels and not vertical
        if show_labels:
            for points in (8, 7, 6):
                font = self.ui_font(points, "bold")
                if sum(max(tile_width, font.measure(label) + px(6))
                       for button, _, label, _ in controls if button in visible) <= space:
                    break
            else:
                show_labels = False
        height = px(VERTICAL_ICON_ROW) if vertical else max(content_px(25), size + px(6))
        if show_labels:
            height += font.metrics("linespace") + px(1)
        for rail in (self.quick_settings, self.quick_visibility):
            for index in range(2):
                rail.rowconfigure(index, minsize=0, weight=0, uniform="")
                rail.columnconfigure(index, minsize=0)
        self._set_hud_icon(self.brand_label, "brand", size if vertical else content_px(18), GOLD)
        clickable = self._brand_clickable
        # Tk stipples the logo in the disabled state. The command gates interaction.
        self.brand_label.configure(bg=self.menu_surface, activebackground=self.menu_surface,
                                   takefocus=clickable,
                                   cursor="hand2" if clickable else "arrow")
        self.brand_label.grid(row=0, column=0, sticky="nsew")
        self.quick_settings.columnconfigure(0, minsize=logo_width)
        self.quick_settings.rowconfigure(0, minsize=height)
        left_width, right_width = logo_width, 0
        right_index = 0
        for column, (button, icon, label, color) in enumerate(controls):
            if button not in visible:
                button.grid_remove()
                continue
            button_width = max(tile_width, font.measure(label) + px(6)) if show_labels else tile_width
            if column == 0:
                self.quick_settings.columnconfigure(1, minsize=button_width)
                button.grid(row=0, column=1, sticky="nsew")
                left_width += button_width
            else:
                self.quick_visibility.columnconfigure(right_index, minsize=button_width)
                self.quick_visibility.rowconfigure(0, minsize=height, weight=int(vertical))
                button.grid(row=0, column=right_index, sticky="nsew")
                right_width += button_width
                right_index += 1
            self._set_hud_icon(button, icon, size, color)
            if button is self.eye_button and not show_labels:
                actions = (("Runbook ausklappen", "Expand Runbook") if self.content_hidden else
                           ("Runbook einklappen", "Collapse Runbook"))
                label = actions[english]
            button.configure(text=label, compound="top" if show_labels else "none", fg=color,
                             disabledforeground=color, activeforeground=color, bg=self.menu_surface, font=font,
                             state="disabled" if self.welcome_sample else "normal")
        if vertical:
            self.quick_settings.rowconfigure(0, weight=1)
        return left_width, right_width, height

    def _style_tabs(self):
        self._style_nav_icons()

    def apply_theme(self):
        theme = self.theme
        self._refresh_window_background()
        if self.desktop_mode and self.window.winfo_viewable():
            self._style_desktop_frame()
        self._style_chrome()
        self._style_notes()
        self.speedrun_clock.configure(fg=theme.accent, activeforeground=theme.accent, disabledforeground=theme.accent,
                                      font=self.ui_font(9, "bold"))
        self.boss_metric.configure(fg=theme.accent, font=self.ui_font(9, "bold"))
        self.level_status.configure(font=self.ui_font(9, "bold"))
        self.feedback.configure(bg=theme.control, fg=theme.accent, font=self.ui_font(9))
        self.route_scroll.colors(theme.control, theme.accent)
        self._style_endgame()
        self._draw_header()
        self.refresh_guide()

    def _style_endgame(self):
        effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
        colors = {"progression": ATLAS_WAYSTONE_TONE, "quests": QUEST, "crafting": "#eaaf79", "affixes": OPTIONAL,
                  "tablets": ATLAS_TABLET_TONE, "device": self.theme.accent, "advanced": OPTIONAL, "boss": DANGER}
        self.endgame.palette["bg"] = self.hud_bg
        self.endgame.apply_theme(self.theme, surface=self.card_surface,
                                 body_family=self.app.theme_font(theme=self.theme), heading_family=self.app.theme_font(theme=self.theme, heading=True),
                                 control_family=self.app.theme_font(theme=self.theme),
                                 info=self.section_color(INFO), success=self.section_color(SUCCESS),
                                 danger=self.section_color(DANGER),
                                 tab_colors={tab: self.section_color(color) for tab, color in colors.items()},
                                 accents=effects in {"headings", "both"},
                                 term_colors={role: self.section_color(color) for role, color in
                                              {**ROLE_COLORS, "success": SUCCESS}.items()},
                                 tint_sections=effects in {"cards", "both"} and self.card_background != "off",
                                 roomy=self.desktop_mode)

    def check_atlas_item(self, task, checked):
        if self.app.check_item(task, checked):
            self.update(self.app.state)

    @property
    def card_background(self):
        return self.welcome_sample.background if self.welcome_sample else self.app.card_background

    def _translucent(self, color, opacity):
        """Half-transparent surface without colour key: a key colour for the Linux mirror, else a mix."""
        if self.app.mirrored_background:
            return self.app.translucent_key(color, opacity)
        return mix_color(self.hud_bg, color, opacity)

    @property
    def menu_background(self):
        return "opaque" if self.desktop_mode else self.app.menu_background

    @property
    def menu_surface(self):
        if self.menu_background == "opaque":
            return self.theme.menu_color
        if self.menu_background == "translucent" and not self.app.color_key:
            return self._translucent(self.theme.menu_color, MENU_TRANSLUCENT_OPACITY)
        return self.hud_bg

    @property
    def card_surface(self):
        return self._card_surface(self.theme.control)

    def _card_surface(self, color):
        if self.card_background == "opaque":
            return color
        if self.card_background == "translucent" and self.desktop_mode:
            return mix_color(self.hud_bg, color, CARD_TRANSLUCENT_OPACITY)
        if self.card_background == "translucent" and not self.app.color_key:
            # Without a colour key the Tk surface is opaque: the preview mixes the colour,
            # the Linux mirror turns a key colour into real partial transparency.
            return self._translucent(color, CARD_TRANSLUCENT_OPACITY)
        return self.hud_bg

    def card_shell(self, parent, *, bg=None, fill=None, border=None, radius=5, inset=3, border_inset=1):
        """Keep the logical color separate from the key used by the native HUD."""
        bg = parent.cget("bg") if bg is None else bg
        fill = self.theme.control if fill is None else fill
        border = self.theme.edge if border is None else border
        surface = RoundedSurface(parent, bg=bg, fill=self._card_surface(fill),
                                 border=self._card_border(border), radius=radius,
                                 inset=inset, border_inset=border_inset)
        surface.card_backdrop_color = fill
        return surface

    def set_card_shell(self, surface, *, bg=None, fill=None, border=None):
        if fill is not None:
            surface.card_backdrop_color = fill
        surface.set_colors(bg=bg, fill=self._card_surface(fill) if fill is not None else None,
                           border=self._card_border(border) if border is not None else None)

    def _card_border(self, color):
        return "" if self.card_background == "off" else color

    def enter(self):
        if self.app.welcome is not None and not self.welcome_sample:
            return
        if not self.app.color_key:
            if self.desktop_mode:
                self.window.attributes("-alpha", 1)
            elif self.background_shape and not self.background_shape.stopped:
                # Linux mirror: the ARGB mirror draws the guide, while the Tk window takes input.
                self.window.attributes("-alpha", 1/255)
            else:
                self.window.attributes("-alpha", self.app.overlay_alpha()/255)
        self.restoring_window = True
        try:
            if self.vertical_hud and not self.layout.has_geometry:
                # Let the first vertical layout settle at a real width before mapping it.
                self.window.geometry(f"{self.layout.width}x{self.layout.height}")
            self.window.deiconify()
            self.window.update_idletasks()
            dpi = self.layout.dpi
            self.layout.restore()
        finally:
            self.restoring_window = False
        if self.layout.dpi != dpi:
            self._style_chrome()
            self._draw_header()
        self._apply_entry_click_mode()
        self._schedule_targets()
        self.update(self.app.state)

    def switch_window_mode(self, enabled):
        was_shown = self.window.state() != "withdrawn"
        if enabled and self.objective_details:
            self.objective_details = False
            self.live_tracker_compact_override = None
        if self.desktop_mode:
            self._flush_desktop_geometry()
        if self.content_hidden:
            self.toggle_content(automatic=True)
        self._clear_wheel_target()
        if self.click_targets:
            self.click_targets.hide()
            if self.app.color_key:
                # Tk rebuilds the native owner when changing window decorations.
                # The old owned hit window cannot be mapped again after that.
                self.click_targets.window.destroy()
                self.click_targets = None
        if self.background_shape:
            self.background_shape.close()
            self.background_shape = None
        self._hide_backdrops()
        self.window.withdraw()
        self.layout.set_second_monitor(enabled)
        self._configure_window_frame()
        self._place_hud_rows()
        if not enabled and self.app.native and self.click_targets is None:
            self._create_click_targets()
        if not enabled and self.app.mirrored_background:
            self.background_shape = BackgroundMirror(self)
        self.apply_theme()
        if was_shown:
            self.enter()

    def _apply_entry_click_mode(self):
        try:
            self.set_click_mode(self.app.click_through)
        except (OSError, tk.TclError):
            if not self.app.click_through:
                raise
            logging.exception("Spielmodus konnte nicht aktiviert werden.")
            self.app.click_through = False
            self.set_click_mode(False)
            self.flash("Bearbeiten · F9 zum Spielen")

    def leave(self):
        self._save_notes()
        self._flush_desktop_geometry()
        self._clear_wheel_target()
        self.layout.finish()
        if self.click_targets:
            self.click_targets.hide()
        if self.background_shape:
            self.background_shape.hide()
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        self.window.withdraw()
        self._hide_backdrops()

    def _hide_backdrops(self):
        for background, _ in self.backdrops.values():
            background.withdraw()
        self.backdrop_states.clear()

    def close(self):
        self._clear_live_tracker_feedback()
        self._save_notes()
        self._flush_desktop_geometry()
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        self._clear_wheel_target()
        self._finish_gesture()
        if self.click_targets:
            self.click_targets.hide()
        if self.background_shape:
            self.background_shape.close()
        for job in (self.resize_job, self.feedback_job, self.measuring, self.wheel_job, self.wheel_settle_job,
                    self.backdrop_job, self.lookup_preview_job,
                    self.objective_fit_job, self.market_poll_job, self.item_check_visibility_job,
                    self.staging_job, self.frame_stage_job, self.retire_job, self.market_render_job,
                    self.desktop_resize_job, self.desktop_cover_job):
            if job:
                self.window.after_cancel(job)
        for background, _ in self.backdrops.values():
            background.destroy()
        self.window.destroy()

    def _style_desktop_frame(self):
        if self.app.native:
            border = mix_color(self.hud_bg, "#676d75", .53)
            self.app.native.style_dialog(self.window, palette=(border, self.hud_bg, self.theme.text))

    def set_click_mode(self, enabled):
        if self.desktop_mode:
            desktop_mode = getattr(self.app.native, "set_desktop_mode", None)
            if desktop_mode:
                desktop_mode(self.window)
                self._style_desktop_frame()
            self.header.configure(cursor="arrow")
            self._draw_header()
            return
        if self.app.native:
            self.app.native.set_click_mode(self.window, enabled, alpha=self.app.overlay_alpha())
        if not enabled or self.app.locked_mouse_passthrough:
            self._clear_wheel_target()
        self.header.configure(cursor="arrow" if enabled else "fleur")
        try:
            self._sync_click_mode()
        except (OSError, tk.TclError):
            self.click_targets.hide()
            self.app.native.set_click_mode(self.window, False)
            self.header.configure(cursor="fleur")
            raise
        if self.app.locked_mouse_passthrough and self.notes_open:
            self.close_notes(clear_title_focus=True)
        self._draw_header()
        self._schedule_targets()
        if self.app.settings_visible():
            self.app.settings.lift()

    def _sync_click_mode(self):
        if self.click_targets and self.window.winfo_viewable():
            # Even with an opaque toolbar, guide controls may have a colour-key
            # background. Keep their hit areas available while moving the HUD.
            if not self.desktop_mode and (self.app.color_key or self.app.click_through or self.menu_background != "opaque"):
                self.click_targets.show()
            else:
                self.click_targets.hide()

    def _mapped(self, event):
        # On Windows Tk can replace the native wrapper when first mapping a
        # toplevel. Styles applied by enter() to the old handle do not survive.
        if (event.widget is self.window and (self.app.color_key or self.desktop_mode) and not self.welcome_sample
                and self.app.current is self and self.app.visible and self.app.welcome is None):
            self._apply_entry_click_mode()
        self._schedule_targets()

    def flash(self, message):
        if self.content_hidden:
            return
        if self.feedback_job:
            self.window.after_cancel(self.feedback_job)
        self.lock_reminder_visible = False
        self.feedback.configure(text=message, width=0, wraplength=0)
        self.feedback.grid(row=self._hud_row(5), column=0, sticky="w", pady=(0, 3))
        if self.layout.top_bar:
            self._fit_objective_bar()
        self.feedback_job = self.window.after(1800, self._clear_feedback)

    def _clear_feedback(self):
        self.feedback.grid_remove()
        self.feedback_job = None
        if self.layout.top_bar:
            self._fit_objective_bar()

    def _fit_lock_reminder(self, event):
        if self.lock_reminder_visible:
            width = max(1, event.width - 2 * self.feedback.winfo_pixels(self.feedback.cget("padx")))
            if self.feedback.winfo_pixels(self.feedback.cget("wraplength")) != width:
                self.feedback.configure(wraplength=width)

    def sync_lock_reminder(self):
        if self.feedback_job:
            return
        unlocked_at = self.app.hud_unlocked_at
        due = (unlocked_at is not None and time.monotonic() - unlocked_at >= HUD_UNLOCK_REMINDER_SECONDS
               and self.app.hud_visible and not self.desktop_mode and not self.content_hidden)
        if due:
            message = ("Please lock the in-game view again. Some Runbook features may be limited while it is unlocked."
                       if self.display_language == "en" else
                       "Bitte sperre die Spielansicht wieder. Sonst können Runbook-Funktionen eingeschränkt sein.")
            if self.lock_reminder_visible and self.feedback.winfo_manager() and self.feedback.cget("text") == message:
                return
            self.lock_reminder_visible = True
            self.feedback.configure(text=message, width=1, anchor="w", justify="left")
            self.feedback.grid(row=self._hud_row(5), column=0, sticky="ew", pady=(0, 3))
        elif self.lock_reminder_visible:
            self.lock_reminder_visible = False
            self.feedback.grid_remove()
        else:
            return
        if self.layout.top_bar:
            self._fit_objective_bar()

    def _configured(self, event):
        self._schedule_targets()
        if event.widget is self.window and self.desktop_mode and self.app.native:
            size = event.width, event.height
            if size != self.desktop_size:
                first = self.desktop_size is None
                self.desktop_size = size
                if not first:
                    # Tk relayouts and repaints every card on each drag step (about half a second on a
                    # filled page). The content stays out of the window until the edge comes to rest.
                    held = getattr(self.app.native, "mouse_button_held", None)
                    if self.desktop_resize_job is not None:
                        self.window.after_cancel(self.desktop_resize_job)
                    elif self.shell.winfo_manager() == "pack" and held is not None and held():
                        self.desktop_shell_pack = self.shell.pack_info()
                        self.shell.pack_forget()
                    self.desktop_resize_job = self.window.after(DESKTOP_RESIZE_SETTLE_MS, self._desktop_resize_settled)
                    return
        if event.widget is self.window and not self.resize_job:
            self.resize_job = self.window.after_idle(self._update_dpi)
            if self.desktop_mode or self.lookup_bar.winfo_manager():
                self._refit_route()

    def _desktop_resize_settled(self):
        self.desktop_resize_job = None
        if self.app.closed or not self.window.winfo_exists():
            return
        packing, self.desktop_shell_pack = self.desktop_shell_pack, None
        if packing is not None and not self.shell.winfo_manager():
            packing.pop("in", None)
            self._cover_desktop_content()
            self.shell.pack(**packing)
        if self.resize_job is None:
            self.resize_job = self.window.after_idle(self._update_dpi)
        self._refit_route()

    def _cover_desktop_content(self):
        """Keep the returning content out of sight until Tk has wrapped it at the new size."""
        if self.desktop_cover is None:
            self.desktop_cover = tk.Frame(self.window, bd=0, highlightthickness=0)
        self.desktop_cover.configure(bg=self.hud_bg)
        self.desktop_cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.desktop_cover.lift()
        self.desktop_cover_deadline = time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000
        if self.desktop_cover_job is not None:
            self.window.after_cancel(self.desktop_cover_job)
        self.desktop_cover_job = self.window.after(MENU_LAYOUT_SETTLE_MS, self._uncover_desktop_content)

    def _uncover_desktop_content(self):
        self.desktop_cover_job = None
        if self.app.closed or not self.window.winfo_exists():
            return
        arranging = (self.desktop_resize_job is not None or self.resize_job is not None or self.measuring is not None
                     or self.staged_rows is not None or self._layout_pending(self.shell)
                     or self._layout_pending(self.route_rows))
        if arranging and time.monotonic() < self.desktop_cover_deadline:
            self.desktop_cover_job = self.window.after(ROUTE_STAGE_POLL_MS, self._uncover_desktop_content)
            return
        self.desktop_cover.place_forget()

    def _queue_desktop_geometry(self):
        if self.restoring_window or not self.layout.capture_desktop_geometry():
            return
        if self.desktop_save_job is not None:
            self.window.after_cancel(self.desktop_save_job)
        self.desktop_save_job = self.window.after(250, self._save_desktop_geometry)

    def _save_desktop_geometry(self):
        self.desktop_save_job = None
        self.layout.save()

    def _flush_desktop_geometry(self):
        changed = self.layout.capture_desktop_geometry()
        if self.desktop_save_job is not None:
            self.window.after_cancel(self.desktop_save_job)
            changed = True
        if changed:
            self._save_desktop_geometry()

    def sync_backdrop(self):
        try:
            self._draw_backdrop()
        finally:
            self.backdrop_job = None

    def _draw_backdrop(self):
        native = self.app.native
        if self.desktop_mode or not self.app.color_key or not self.window.winfo_viewable():
            if self.backdrop_states:
                self._hide_backdrops()
            return

        origin_x, origin_y = self.window.winfo_rootx(), self.window.winfo_rooty()
        menu_rectangles = []
        card_rectangles = []
        settling = ((self.endgame.layout_pending or self.endgame.covering) if self.showing_atlas else
                    self.route_layout_delay and self.route.winfo_manager())
        keep_cards = settling and self.card_background == "translucent" and not (self.notes_open or self.content_hidden)

        def clipped(widget, clip):
            if not widget.winfo_viewable():
                return None
            left, top, right, bottom = clip
            x1, y1, x2, y2 = ClickTargets._size(widget)
            box = max(left, x1), max(top, y1), min(right, x2), min(bottom, y2)
            return box if box[0] < box[2] and box[1] < box[3] else None

        def shade(widget, clip, rectangles, color, *, rounded=False):
            box = clipped(widget, clip)
            if box is None:
                return
            x1, y1, x2, y2 = box
            round_edge = rounded and isinstance(widget, RoundedSurface) and box == ClickTargets._size(widget)
            if round_edge:
                edge = widget.border_inset
                x1, y1, x2, y2 = x1 + edge, y1 + edge, x2 - edge - 1, y2 - edge - 1
            region = (x1-origin_x, y1-origin_y, x2-origin_x, y2-origin_y, color)
            rectangles.append((*region, widget.radius) if round_edge else region)

        def shade_card_tree(widget, clip):
            visible = clipped(widget, clip)
            if visible is None:
                return
            color = getattr(widget, "card_backdrop_color", None)
            if color is not None:
                shade(widget, visible, card_rectangles, color, rounded=True)
            for child in widget.winfo_children():
                shade_card_tree(child, visible)

        if self.menu_background == "translucent":
            clip = ClickTargets._size(self.window)
            menu = self.header_menu if self.vertical_hud else self.header
            shade(menu, clip, menu_rectangles, self.theme.menu_color)
            shade(self.navigation, clip, menu_rectangles, self.theme.menu_color)
        if self.card_background == "translucent" and not self.content_hidden and not keep_cards:
            if self.showing_objective_bar:
                clip = ClickTargets._size(self.window)
                shade(self.objective_bar, clip, card_rectangles, self.theme.control)
                for button in self.objective_actions.winfo_children():
                    if button.winfo_viewable():
                        shade(button, clip, card_rectangles, button.guide_backdrop_color)
            viewport = self._scroll_widget()
            if viewport.winfo_viewable():
                clip = ClickTargets._size(viewport)
                if self.notes_open:
                    shade(viewport, clip, card_rectangles, self.theme.control)
                elif self.showing_atlas:
                    # Like the Linux mirror, the reader itself stays see-through. Detail blocks come first,
                    # so the cards and buttons inside them keep their own colour.
                    left, top = viewport.winfo_rootx(), viewport.winfo_rooty()
                    for x1, y1, x2, y2, color in self.endgame.backdrop_surfaces():
                        box = (max(clip[0], left + x1), max(clip[1], top + y1),
                               min(clip[2], left + x2), min(clip[3], top + y2))
                        if box[0] < box[2] and box[1] < box[3]:
                            card_rectangles.append((box[0] - origin_x, box[1] - origin_y,
                                                    box[2] - origin_x, box[3] - origin_y, color))
                    shade_card_tree(self.endgame, ClickTargets._size(self.endgame))
                else:
                    for card in self.route_rows.winfo_children():
                        if getattr(card, "guide_card", False):
                            shade(card, clip, card_rectangles, card.guide_backdrop_color)
                        for tile, color in getattr(card, "guide_backdrop_tiles", ()):
                            shade(tile, clip, card_rectangles, color)
                    shade_card_tree(self.route_rows, clip)

        target = native.hwnd(self.window)
        rect = native.positioned_at(target)
        if not rect:
            return
        self._paint_backdrop("menu", target, rect, menu_rectangles, MENU_TRANSLUCENT_OPACITY)
        if not keep_cards:
            self._paint_backdrop("cards", target, rect, card_rectangles, CARD_TRANSLUCENT_OPACITY)

    def _paint_backdrop(self, layer, target, rect, rectangles, opacity):
        backdrop = self.backdrops.get(layer)
        previous = self.backdrop_states.get(layer)
        if not rectangles:
            if backdrop is not None and backdrop[0].state() != "withdrawn":
                backdrop[0].withdraw()
            self.backdrop_states.pop(layer, None)
            return

        native = self.app.native
        alpha = max(1, round(self.app.overlay_alpha() * opacity))
        state = (rect, alpha, rectangles)
        if previous == state and backdrop[0].winfo_viewable():
            return
        if backdrop is None:
            bg = tk.Toplevel(self.app.root, bg=TRANSPARENT)
            bg.withdraw()
            bg.overrideredirect(True)
            bg.attributes("-topmost", True)
            bg.attributes("-alpha", 0.0)
            bg.bind("<Map>", lambda event: self._schedule_targets()
                    if event.widget is bg and not self.app.closed else None, add="+")
            canvas = tk.Canvas(bg, bg=TRANSPARENT, bd=0, highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            self.backdrops[layer] = backdrop = (bg, canvas)
        bg, canvas = backdrop
        if previous is None or previous[2] != rectangles:
            canvas.delete("all")
            for x1, y1, x2, y2, color, *curve in rectangles:
                if curve:
                    points = rounded_rect_points(x1, y1, x2, y2, curve[0])
                    canvas.create_polygon(*points, fill=color, outline="", smooth=True, splinesteps=16)
                else:
                    canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="")
        mapped = bg.winfo_viewable()
        if not mapped:
            self.backdrop_states.pop(layer, None)
            bg.geometry(f"{rect[2]}x{rect[3]}+{rect[0]}+{rect[1]}")
            bg.deiconify()
            # The Map event retries once Tk has created the native wrapper.
            # A nested idle drain here can get stuck while the HUD is laying out.
            if not bg.winfo_viewable():
                return
        if not mapped or previous is None:
            native.set_click_mode(bg, True, no_activate=True, alpha=alpha)
        elif previous[1] != alpha:
            native.set_opacity(bg, alpha)
        if not mapped or previous is None or previous[0] != rect:
            native.stack_below(bg, target, rect)
        self.backdrop_states[layer] = state

    def _schedule_targets(self, event=None):
        if self.app.native and self.wheel_job is None:
            self.wheel_job = self.window.after_idle(self._sync_wheel_target)
        if self.desktop_mode:
            return
        translucent = self.card_background == "translucent" or self.menu_background == "translucent"
        if self.app.color_key and (translucent or self.backdrop_states) and self.backdrop_job is None:
            self.backdrop_job = self.window.after_idle(self.sync_backdrop)
        # While the wheel turns, the click areas follow once it rests.
        if self.click_targets and self.wheel_settle_job is None:
            self.click_targets.schedule()
        if self.background_shape:
            self.background_shape.schedule()

    def _wheel_settled(self):
        self.wheel_settle_job = None
        self._schedule_targets()

    def _scroll_widget(self):
        if self.notes_open:
            return self.notes_text
        return self.endgame.text if self.showing_atlas else self.route_canvas

    def track_lookup_dialog(self, dialog, *, keep_hud_for_item_check=False):
        self.lookup_dialog = dialog
        self.keep_hud_for_item_check = keep_hud_for_item_check

        def restore_panel_visibility():
            self.item_check_visibility_job = None
            self.app._sync_automatic_collapse()

        def closed(event):
            if event.widget is dialog and self.lookup_dialog is dialog:
                self.lookup_dialog = None
                self.keep_hud_for_item_check = False
                self._schedule_targets()
                if keep_hud_for_item_check and not self.app.closed and self.item_check_visibility_job is None:
                    self.item_check_visibility_job = self.window.after_idle(restore_panel_visibility)

        def moved(event):
            if event.widget is dialog:
                self._schedule_targets()

        dialog.bind("<Destroy>", closed, add="+")
        dialog.bind("<Configure>", moved, add="+")
        self._schedule_targets()
        if keep_hud_for_item_check:
            self.app._sync_automatic_collapse()

    def _clear_wheel_target(self):
        self.wheel_remainder = 0
        if self.app.native:
            self.app.native.set_wheel_target(self, None)

    def _sync_wheel_target(self):
        self.wheel_job = None
        widget = self._scroll_widget()
        dialog = self.lookup_dialog or self.app.welcome or self.app.settings
        if (self.app.current is self and self.app.hud_visible
                and (self.desktop_mode or (self.app.click_through and not self.app.locked_mouse_passthrough))
                and widget.winfo_ismapped() and widget.yview() != (0.0, 1.0) and
                not self.window.tk.call("grab", "current", str(self.window))):
            x, y = widget.winfo_rootx(), widget.winfo_rooty()
            exclude = ClickTargets._size(dialog) if dialog and dialog.winfo_ismapped() else None
            rect = (x, y, x + widget.winfo_width(), y + widget.winfo_height())
            if self.desktop_mode:
                self.app.native.set_wheel_target(self, rect, exclude, hover_window=self.window)
            else:
                self.app.native.set_wheel_target(self, rect, exclude)
        else:
            self._clear_wheel_target()

    def _update_dpi(self):
        self.resize_job = None
        if self.desktop_mode:
            self._queue_desktop_geometry()
        if self.window.winfo_ismapped() and self.layout.sync_dpi():
            if self.desktop_mode:
                self.window.minsize(*(self.layout.px(dimension) for dimension in HUD_MIN_SIZE))
            self._style_chrome()
            self._draw_header()
            self.refresh_guide()
            if self.layout.top_bar:
                layout = self.layout
                layout.place(layout.x, layout.y, layout.width, layout.height)
                if self.app.settings_open():
                    self.app.settings.sync_hud_dimensions()
        elif self.desktop_mode and self.window.winfo_ismapped() and not self.notes_open:
            self._update_metrics(self.app.state, self.app.state.get("levelCheck", {}))

    def _header_inset(self):
        decorated = self.theme.treatment.motif in {"precision", "temple", "terminal", "ledger"}
        return self.layout.px(18 if decorated else 7)

    def _header_min_points(self):
        # Keep a readable floor even when a large HUD zoom meets a narrow monitor.
        return min(10, int(1000 / (self.layout.scale * self.layout.content_scale)))

    def _header_text(self):
        language = self.display_language
        fallback = display_label(CATEGORIES["campaign"], language)
        title = self.area_name or fallback
        return "> " + title if self.theme.treatment.motif == "terminal" else title

    def _draw_header(self, event=None):
        size = self.layout.px
        font = self.title_font(13, "bold")
        title = self._header_text()
        theme = self.theme
        left = theme.treatment.motif in ("terminal", "ledger")
        width = self.header.winfo_width()
        if width <= 1:
            return
        inset = self._header_inset()
        if self.vertical_hud:
            controls_width, right_width, _ = self._style_quick_icons(width)
            show_objective = not self.content_hidden and self.showing_objective_bar
            gap = size(5)
            start = controls_width + gap
            nav_width = int(self.navigation.place_info()["width"]) if self.navigation.winfo_manager() == "place" else 0
            menu_span = end = width - nav_width
            if self.showing_vertical_reader_close:
                close_font = self.ui_font(9, "bold")
                english = self.display_language == "en"
                label = "Collapse view" if english else "Ansicht einklappen"
                available = max(1, (end - start) // 2)
                if close_font.measure(label) + size(12) > available:
                    label = "Collapse" if english else "Einklappen"
                close_width = min(available, close_font.measure(label) + size(12))
                self.vertical_reader_close.configure(text=label, font=close_font, padx=size(3), pady=0,
                                                     **self._button_colors())
                close_x = end - close_width - gap
                self.vertical_reader_close.place(x=close_x, rely=.5, anchor="w", width=close_width,
                                                 height=max(size(VERTICAL_ICON_ROW), close_font.metrics("linespace") + size(4)))
                end = close_x - gap
            else:
                self.vertical_reader_close.place_forget()
            points = 12 if width >= size(600) else min(10, round(1100 / self.layout.scale))
            font = self.title_font(points, "bold")
            title_limit = min(font.measure("MMMMMMMM"), (end - start) // 4) if show_objective else end - start
            clock = self.speedrun_clock
            show_clock = (not self.content_hidden and self.app.timer_visible and self.allows("timers")
                          and bool(clock.cget("text")))
            title_width = max(1, min(font.measure(title) + gap, title_limit + gap))
            if show_clock:
                # Reserve the same width for the running and paused markers and changing digits.
                clock_font = self.ui_font(min(9, round(900 / self.layout.scale)), "bold")
                clock.configure(bg=self.menu_surface, activebackground=self.menu_surface, font=clock_font,
                                anchor="w" if show_objective else "center", padx=size(2), pady=0)
                clock_width = max(clock_font.measure("▶ 88:88:88") + size(5), clock.winfo_reqwidth())
                title_width = max(1, min(end - start, max(title_width, clock_width)))
            menu_end = start + title_width if show_objective else menu_span
            self.header.configure(bg=self.hud_bg)
            self.header.delete("all")
            self.header_menu.configure(bg=self.menu_surface)
            self.header_menu.place(x=0, y=0, width=menu_end, relheight=0)
            self.quick_settings.place(x=0, y=0, rely=0, anchor="nw", width=controls_width, relheight=0)
            if right_width:
                self.quick_visibility.place(relx=0, x=0, rely=0, anchor="nw", width=right_width,
                                            relheight=0)
            else:
                self.quick_visibility.place_forget()
            self.area_title.configure(text=title, font=font, fg=theme.accent, bg=self.menu_surface,
                                      wraplength=max(1, title_width - gap), justify="left", anchor="w",
                                      activeforeground=theme.text, activebackground=self.menu_surface)
            title_x = start if show_objective else start + max(0, end - start - title_width) // 2
            self.area_title.place(x=title_x, rely=0, anchor="w", width=title_width, height="")
            if show_clock:
                if clock.winfo_manager() == "grid":
                    clock.grid_forget()
                clock.place(in_=self.header, x=title_x, anchor="nw", width=title_width)
            else:
                clock.place_forget()
            if show_objective:
                objective_start = menu_end
                objective_width = max(1, end - objective_start)
                # At the bottom edge the actions sit above the bar. Keep the offset from _size_objective_header,
                # otherwise every state refresh moves the bar up for a frame.
                bar_y = self.objective_actions.winfo_reqheight() if self.vertical_hud_at_bottom else 0
                self.objective_bar.place(x=objective_start, y=bar_y, rely=0, anchor="nw", width=objective_width)
                self.objective_actions.place(x=objective_start, anchor="nw", width=objective_width)
            self._draw_vertical_ornaments()
            self._fit_objective_bar()
            return
        self.vertical_reader_close.place_forget()
        if self.speedrun_clock.winfo_manager() == "place":
            self.speedrun_clock.place_forget()
        self.header_menu.place_forget()
        self.header.configure(bg=self.menu_surface)
        has_favorite = self.notes_open and self.notes_favorite is not None
        star_width = size(25) if has_favorite else 0
        favorite_space = star_width + size(3) if has_favorite else 0
        controls_width, right_width, controls_height = self._style_quick_icons(
            width - 2 * inset - favorite_space - size(45))
        height = max(size(34), font.metrics("linespace") + size(10), controls_height + size(4))
        self.quick_settings.place(x=inset, y=0, rely=.5, anchor="w", width=controls_width, height=controls_height,
                                  relheight=0)
        start = inset + controls_width + size(4)
        right = inset + right_width + favorite_space + size(4)
        if right_width:
            self.quick_visibility.place(relx=1, x=-inset, y=0, rely=.5, anchor="e", width=right_width,
                                        height=controls_height, relheight=0)
        else:
            self.quick_visibility.place_forget()
        if has_favorite:
            self.update_favorite_button(self.notes_favorite, ("menu", "notes"),
                                        "Notes" if self.display_language == "en" else "Notizen")
            self.notes_favorite.configure(bg=self.menu_surface, highlightbackground=self.menu_surface)
            self.notes_favorite.place(relx=1, x=-(inset + right_width + size(2)), rely=.5, anchor="e",
                                      width=star_width, height=height-size(4))
        elif self.notes_favorite is not None:
            self.notes_favorite.place_forget()
        title_x = start if left else width / 2
        usable = width - start - right
        centered_space = width - 2 * max(start, right)
        if not left:
            if font.measure(title) + size(8) <= centered_space:
                usable = centered_space
            else:
                title_x = (start + width - right) / 2
        if int(self.header.cget("height")) != height:
            self.header.configure(height=height)
        for points in range(12, self._header_min_points() - 1, -1):
            if font.measure(title) + size(8) <= usable:
                break
            font = self.title_font(points, "bold")
        text_width = usable - size(8)
        if font.measure(title) > text_width:
            ending = "…"
            while title and font.measure(title.rstrip() + ending) > text_width:
                title = title[:-1]
            title = title.rstrip() + ending if font.measure(ending) <= text_width else ""
        self.header.delete("all")
        if theme.treatment != CLASSIC:
            paint_header(self.header, theme._replace(control=self.menu_surface), width, height, size)
        foreground = theme.selection_color if self.notes_open else theme.accent
        self.area_title.configure(text=title, font=font, fg=foreground, bg=self.menu_surface, anchor="center",
                                  wraplength=0,
                                  activeforeground=theme.text, activebackground=self.menu_surface,
                                  disabledforeground=foreground, state="disabled" if self.welcome_sample else "normal")
        # Clear the absolute offset from the vertical HUD before centering.
        title_width = max(1, min(usable, font.measure(title) + size(8)))
        self.area_title.place(x=title_x, y=0, rely=0.5, width=title_width,
                              height=font.metrics("linespace") + size(4), anchor="w" if left else "center")
        if theme.treatment.motif == CHRISTMAS_MOTIF:
            title_left = title_x if left else title_x - title_width / 2
            paint_christmas_ornaments(self.header, theme, (start, 0, title_left, height), size)
            paint_christmas_ornaments(self.header, theme, (title_left + title_width, 0, width - right, height), size)

    def _draw_vertical_ornaments(self, event=None):
        canvas, theme, px = self.header_menu, self.theme, self.layout.px
        canvas.delete("christmas_ornament")
        if not (self.vertical_hud and theme.treatment.motif == CHRISTMAS_MOTIF):
            return
        left, top = self.area_title.winfo_x(), self.area_title.winfo_y() + self.area_title.winfo_height()
        # Leave the strip under the wrapped area name clear when the clock uses it.
        if self.speedrun_clock.winfo_manager() == "place":
            left += self.area_title.winfo_width() + px(3)
        paint_christmas_ornaments(canvas, theme, (left, top, canvas.winfo_width() - px(3),
                                                  canvas.winfo_height()), px, limit=5)

    def _style_notes(self):
        px, theme = self.layout.px, self.theme
        self.notes_text.configure(bg=self.card_surface, fg=theme.text, insertbackground=theme.text,
                                  selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                                  font=self.ui_font(11), padx=px(9), pady=px(7), spacing1=px(2),
                                  highlightthickness=1, highlightbackground=theme.edge, highlightcolor=theme.accent)

    def _press_area_title(self, event):
        if not self.welcome_sample:
            self._begin_gesture("move", event)
        return "break"

    @property
    def _brand_clickable(self):
        return self.welcome_sample is None and not self.app.click_through

    def _open_brand_website(self):
        if self._brand_clickable:
            webbrowser.open(BRAND_URL)

    def _release_brand(self, event):
        gesture = self.layout.gesture
        if gesture:
            _, (start_x, start_y), _ = gesture
            x, y = self.layout.pointer(event)
            self._finish_gesture()
            if max(abs(x - start_x), abs(y - start_y)) > self.layout.px(4):
                return "break"
        if 0 <= event.x < self.brand_label.winfo_width() and 0 <= event.y < self.brand_label.winfo_height():
            self._open_brand_website()
        return "break"

    def _release_area_title(self, event):
        gesture = self.layout.gesture
        if gesture:
            origin = gesture[2][:2]
            self._finish_gesture()
            if (self.layout.x, self.layout.y) != origin:
                return "break"
        title = self.area_title
        if (title.cget("state") != "disabled" and
                0 <= event.x < title.winfo_width() and 0 <= event.y < title.winfo_height()):
            self.toggle_notes(from_pointer=True)
        return "break"

    def _read_saved_notes(self):
        if self.saved_notes is not None:
            return self.saved_notes
        try:
            self.saved_notes = self.notes_store.load()
        except (OSError, ValueError):
            logging.exception("Eigene Notizen konnten nicht gelesen werden.")
            self.flash("Could not read local notes." if self.display_language == "en"
                       else "Eigene Notizen konnten nicht gelesen werden.")
            self.saved_notes = NoteContent()
        return self.saved_notes

    def _paste_notes_image(self, _event):
        if not self.notes_open or not self.app.native:
            return None
        try:
            payloads = self.app.native.clipboard_images(self.window)
            if not payloads:
                return None  # Tk handles text paste normally.
            if self.note_images.insert(payloads):
                return "break"
        except (OSError, ValueError, tk.TclError):
            pass
        self.flash("Could not paste the image." if self.display_language == "en"
                   else "Bild konnte nicht eingefügt werden.")
        return "break"

    def _open_note_image(self, digest):
        """Show a pasted note image larger in its own window, with zoom."""
        english = self.display_language == "en"
        if self.note_viewer is not None:
            self.note_viewer.close()
        layout, theme = self.layout, self.theme
        try:
            data = self.notes_store.read_image(digest)
            self.note_viewer = ImageViewer(
                self.window, data, bounds=layout._work_area(layout.x, layout.y, layout.width, layout.height),
                colors={"bg": theme.panel, "muted": MUTED}, font=self.ui_font(9),
                labels={"title": "Note image" if english else "Notizbild", "fit": "Fit" if english else "Einpassen",
                        "hint": ("Wheel: zoom · Drag: move · Click: 100 % / fit" if english
                                 else "Mausrad: Zoom · Ziehen: verschieben · Klick: 100 % / Einpassen")},
                make_button=self.small_button, on_close=self._note_viewer_closed)
        except (OSError, tk.TclError):
            self.note_viewer = None
            self.flash("Could not open the image." if english else "Bild konnte nicht geöffnet werden.")

    def _note_viewer_closed(self, viewer):
        if self.note_viewer is viewer:
            self.note_viewer = None

    def _notes_modified(self, _event):
        if not self.notes_text.edit_modified():
            return
        self.notes_text.edit_modified(False)
        self.note_images.record_edit()
        if self.notes_save_job is not None:
            self.window.after_cancel(self.notes_save_job)
        self.notes_save_job = self.window.after(450, self._save_notes)

    def _notes_wheel(self, event):
        self.scroll_guide(event)
        return "break"

    def _save_notes(self, _event=None):
        if self.notes_save_job is not None:
            self.window.after_cancel(self.notes_save_job)
            self.notes_save_job = None
        if not self.notes_loaded:
            return
        value = self.note_images.read()
        if value == self.saved_notes:
            return
        try:
            self.notes_store.save(value)
        except OSError:
            logging.exception("Eigene Notizen konnten nicht gespeichert werden.")
            self.flash("Could not save local notes." if self.display_language == "en"
                       else "Eigene Notizen konnten nicht gespeichert werden.")
            return
        self.saved_notes = value

    def toggle_notes(self, *, from_pointer=False, search_result=False):
        if self.welcome_sample is not None:
            return
        if self.notes_open:
            self.close_notes(clear_title_focus=from_pointer)
            return
        if self.app.locked_mouse_passthrough:
            return
        if not search_result:
            self.search_origin = None
            self.lookup_launch = None
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        self.notes_previous_collapse = self.content_hidden
        if self.content_hidden:
            self.toggle_content(automatic=True)
        if not self.notes_loaded:
            self.note_images.load(self._read_saved_notes())
            self.notes_loaded = True
        self.notes_previous_scroll = self._scroll_widget().yview()[0]
        self.notes_open = True
        self._sync_objective_bar()
        self._lookup_controls()
        self.notes_previous_height = self.layout.height
        self.route_scroll.pack_forget()
        self.notes_previous_body = tuple((child, child.pack_info()) for child in self.body.pack_slaves())
        for child, _ in self.notes_previous_body:
            child.pack_forget()
        self.telemetry.grid_remove()
        self.notes_text.pack(fill="both", expand=True)
        self._draw_header()
        self.window.update_idletasks()
        chrome = self.body.winfo_rooty() - self.window.winfo_rooty()
        if self.layout.top_bar:
            self._fit_objective_bar()
        else:
            self.fit_height(max(self.layout.height, chrome + self.layout.px(170)))
        self.notes_text.focus_force()
        self._schedule_targets()

    def close_notes(self, *, restore_collapse=True, clear_title_focus=False):
        self._save_notes()
        focused = self.window.focus_get()
        if focused is self.notes_text or (clear_title_focus and focused is self.area_title):
            self.window.focus_set()
        self.notes_open = False
        self.notes_text.pack_forget()
        for child, info in self.notes_previous_body:
            child.pack(**info)
        self.notes_previous_body = ()
        if restore_collapse and self.content_hidden != self.notes_previous_collapse:
            self.toggle_content(automatic=True)
        if not self.desktop_mode and not self.content_hidden and self.notes_previous_height is not None:
            layout = self.layout
            layout.place(layout.x, layout.y, layout.width, self.notes_previous_height)
        self.notes_previous_height = None
        self._draw_header()
        self.update(self.app.state)
        self._scroll_widget().yview_moveto(self.notes_previous_scroll)
        self._refit_route()
        self._schedule_targets()

    @staticmethod
    def _ink(canvas, x, y, value, font, fg, *, anchor="nw", width=0, outline=False):
        shadow = ((-1, 0), (1, 0), (0, -1), (0, 1)) if outline else ((0, 1),)
        for dx, dy in shadow:
            canvas.create_text(x + dx, y + dy, text=value, font=font, fill="#100e0b", anchor=anchor,
                               width=width, tags="ink")
        canvas.create_text(x, y, text=value, font=font, fill=fg, anchor=anchor, width=width, tags="ink")

    def pack_message(self, parent, value, *, tone="text", points=11, padding=3, marker=False, highlight=None,
                     font=None, body_color=None, term_colors=None, manual_colors=None, check_state=None,
                     lead="", lead_tone="info", term_refs=None, glossary_colors=False, faq_link=None,
                     plain=False):
        palette = {"text": self.theme.text, "gold": self.theme.accent, "muted": MUTED, "info": INFO, "quest": QUEST, "optional": OPTIONAL,
                   "danger": DANGER, "success": SUCCESS, "gameplay": self.theme.text,
                   "gameplay_title": GAMEPLAY_TITLE, "build": self.theme.accent}
        color = palette[tone]
        canvas = tk.Canvas(parent, bg=getattr(parent, "guide_card_color", self.hud_bg), bd=0, highlightthickness=0, width=1, height=1)
        if font is None:
            font = self.ui_font(points, "bold" if tone in {"gold", "danger", "info", "quest", "success", "build"}
                                else "normal")
            if tone in {"gold", "quest"}:
                font = self.title_font(points, "bold")
        prefix = lead + " · " if lead else ""
        lead_font = self.ui_font(points, "bold") if lead else font
        value = prefix + str(value)
        build_spans = []
        is_build = (self.guide_section == "build" or (self.guide_section == "lookup"
                    and getattr(self.lookup_entry, "category", None) == "builds"))
        outline_text = is_build and self.card_background != "opaque"
        if is_build:
            value, build_spans = self.app.term_tips.build_markup(value, getattr(self, "build_gem_ids", ()),
                                                                 getattr(self, "build_reference_context", ()))
        canvas.term_refs = {term_key(phrase): ident for phrase, ident in (term_refs or {}).items()}
        colors = {} if glossary_colors else ITEM_COLORS.copy()
        colors.update({term_key(term): shade for term, shade in (term_colors or {}).items()})
        colors.update({term_key(phrase): shade for phrase, shade in (manual_colors or {}).items()})
        accents = list(term_matches(value, colors))
        if glossary_colors:
            hover_terms = []
            for start, end, record in self.app.term_tips.term_entries(value, canvas.term_refs):
                hover_terms.append((start, end))
                guide = league_guides().get(record["id"], {})
                visual = LEAGUE_VISUALS.get(guide.get("slug"))
                accent = visual[0] if visual else LEXICON_ROLE_COLORS.get(record.get("role"))
                if accent and all(end <= left or start >= right for left, right, _ in accents):
                    accents.append((start, end, accent))
            aliases = LEXICON_TERM_COLORS[self.app.language]
            accents.extend((start, end, color) for start, end, color in term_matches(value, aliases)
                           if all(end <= left or start >= right for left, right, _ in accents))
        else:
            hover_terms = [] if is_build else self.app.term_tips.spans(value, canvas.term_refs)
        if lead:
            accents.insert(0, (0, len(prefix), palette[lead_tone]))
        links = self.link_spans(value)
        if build_spans:
            # Authored gem labels can also be ordinary words in the campaign glossary.
            links = [(a, b, dest) for a, b, dest in links
                     if all(b <= start or a >= end for start, end, _, _ in build_spans)]
            links.extend((a, b, target) for a, b, target, _ in build_spans)
            link_inks = {PALETTE["gem"]: BUILD_TOPIC_ACCENTS["gem"], PALETTE["support"]: BUILD_TOPIC_ACCENTS["gem"],
                         PALETTE["mod"]: BUILD_TOPIC_ACCENTS["passive"], PALETTE["normal"]: self.theme.text}
            accents = [(a, b, link_inks.get(shade, shade)) for a, b, _, shade in build_spans if shade] + accents
            accents.extend((a, b, self.theme.accent) for a, b, _, shade in build_spans if not shade)
        if not self.allows("campaign_tools"):
            links = [(a, b, target) for a, b, target in links if target[0] in ("item", "boss")]
        if faq_link:
            label, ident = faq_link
            faq_spans = list(term_matches(value, {term_key(label): ("faq", ident)}))
            links = faq_spans + links
            accents = [(a, b, self.theme.accent) for a, b, _ in faq_spans] + accents
        if plain:
            # Headings keep one ink, without glossary underlines or term colors.
            accents, hover_terms, links = [], [], []
        highlights = highlight if isinstance(highlight, (list, tuple)) else [highlight]
        highlights = [word for word in highlights if word and word in value]
        for word in highlights:
            start = value.index(word)
            end = start + len(word)
            if not any(start < stop and end > begin for begin, stop, _ in accents):
                accents.append((start, end, color))

        default_ink = body_color or (self.theme.text if highlights else color)
        words = []
        if accents or hover_terms or links:
            for word in re.finditer(r"\S+", value):
                start, end = word.span()
                shades = [(max(a, start), min(b, end), shade) for a, b, shade in accents if a < end and b > start]
                cuts = {start, end}
                if is_build:
                    for a, b, _ in shades:
                        cuts.update((a, b))
                edges = sorted(cuts)
                parts = [(a, b, next((shade for left, right, shade in shades if left < b and right > a), default_ink))
                         for a, b in zip(edges, edges[1:])]
                destinations = [(a, b, destination) for a, b, destination in links if a < end and b > start]
                hover = next(((a, b) for a, b in hover_terms if a < end and b > start), None)
                words.append((start, end, parts, destinations, hover))

        drawn_width = 0

        def draw(event):
            nonlocal drawn_width
            width = event.width
            if width <= 1 or width == drawn_width:
                return
            drawn_width = width
            size = self.layout.px
            line_x = size(30 if check_state is not None and marker else
                          26 if check_state is not None else 20 if marker else 4)
            line_y = size(padding)
            canvas.delete("ink")
            if check_state is not None:
                theme = self.theme
                x, side = size(5), size(14)
                y = line_y + max(0, (font.metrics("linespace") - side) // 2)
                neutral = getattr(parent, "guide_checkbox_color", None)
                outline = neutral or mix_color(theme.edge, theme.accent, 0.58)
                canvas.create_rectangle(x, y, x + side, y + side, width=max(1, size(1)),
                                        outline=outline, fill="" if neutral else theme.control,
                                        tags=("ink", "check_box"))
                if check_state:
                    canvas.create_line(x + size(3), y + size(7), x + size(6), y + size(10),
                                       x + size(11), y + size(4), width=max(1, size(1)),
                                       fill=outline if neutral else theme.accent, capstyle="round", joinstyle="round",
                                       tags=("ink", "check_mark"))
            if marker:
                x = size(25 if check_state is not None else 8)
                y = line_y + font.metrics("linespace") / 2
                theme = self.theme
                bullet = GOLD if theme.treatment == CLASSIC else theme.accent
                marker_color = {"text": bullet, "gameplay": GAMEPLAY_TITLE}.get(tone, color)
                canvas.create_polygon(x-size(4), y, x, y-size(2), x+size(4), y, x, y+size(2),
                                      fill=self.section_color(marker_color), tags="ink")
            right = width - size(4)
            if accents or hover_terms or links:
                x, y = line_x, line_y
                boxes = []  # screen areas of highlighted terms for the glossary tooltips
                link_boxes = []
                for word_start, word_end, parts, destinations, hover in words:
                    span = value[word_start:word_end]
                    ink_font = lead_font if word_start < len(prefix) else font
                    advance = ink_font.measure(span)
                    if x > line_x and x + advance > right:
                        x = line_x
                        y += font.metrics("linespace")
                    for a, b, accent in parts:
                        left = x if a == word_start else x + ink_font.measure(value[word_start:a])
                        self._ink(canvas, left, y, value[a:b], ink_font, self.section_color(accent), outline=outline_text)
                    for start, end, target in destinations:
                        left = x + ink_font.measure(value[word_start:max(word_start, start)])
                        right_edge = x + ink_font.measure(value[word_start:min(word_end, end)])
                        bottom = y + font.metrics("linespace")
                        # extend over the space to the next word of the same name
                        if end > word_end:
                            right_edge += font.measure(" ")
                        link_boxes.append((left, y, right_edge, bottom, target))
                        if self.app.tooltips_enabled:
                            canvas.create_line(left, bottom - 1, right_edge, bottom - 1,
                                               fill=self.section_color(self.theme.accent),
                                               dash=(1, max(2, size(3))), tags=("ink", "link_underline"))
                        hover = None  # the link replaces the glossary tooltip on the same words
                    if hover:
                        start, end = hover
                        left = x + ink_font.measure(value[word_start:max(word_start, start)])
                        right_edge = x + ink_font.measure(value[word_start:min(word_end, end)])
                        bottom = y + font.metrics("linespace")
                        boxes.append((left, y, right_edge, bottom, value[start:end]))
                        if self.app.tooltips_enabled:
                            canvas.create_line(left, bottom - 1, right_edge, bottom - 1,
                                               fill=self.section_color(self.theme.accent),
                                               dash=(1, max(2, size(3))), tags=("ink", "term_underline"))
                    x += advance + font.measure(" ")
                canvas.term_boxes = boxes
                changed = (build_spans or faq_link) and getattr(canvas, "link_boxes", ()) != link_boxes
                canvas.link_boxes = link_boxes
                if changed:
                    self._schedule_targets()
                if boxes or link_boxes:
                    self.app.term_tips.register(canvas)
            else:
                self._ink(canvas, line_x, line_y, value, font, self.section_color(body_color or color),
                          width=max(20, right - line_x), outline=outline_text)
            bounds = canvas.bbox("ink")
            if bounds:
                height = max(1, bounds[3] + size(padding))
                if height != canvas.winfo_pixels(canvas.cget("height")):
                    canvas.configure(height=height)

        canvas.bind("<Configure>", draw)
        if links:
            canvas.inline_links = bool(build_spans or faq_link)
            canvas.bind("<ButtonRelease-1>", lambda event: self.open_link_at(canvas, event))
            canvas.bind("<Motion>", lambda event: canvas.configure(
                cursor="hand2" if self.link_at(canvas, event) or getattr(canvas, "invoke", None) else ""))
        canvas.pack(fill="x")
        return canvas

    # Boss and area names in guide texts link to their page -----------------------------------

    def _link_data(self):
        clues = self.app.state.get("routeClues", ())
        bosses = self.companion.data.get("bosses", ()) if self.companion else ()
        campaign = campaign_index(clues)
        areas = {area: act for act, places in campaign.items() for area in places}
        # The state poll creates a new list even if only the live character data has changed.
        # Keep area and boss order because it resolves conflicting aliases.
        key = tuple(areas.items()), tuple((boss["id"], boss["name"]) for boss in bosses)
        if getattr(self, "_link_cache", (None,))[0] != key:
            self._link_cache = (key, link_index(bosses, areas), areas)
        return self._link_cache[1], self._link_cache[2]

    def link_spans(self, value):
        try:
            index, _ = self._link_data()
        except (AttributeError, KeyError, TypeError):
            return []
        return link_spans(value, index, getattr(self, "link_skip", ()))

    @staticmethod
    def link_at(canvas, event):
        for left, top, right, bottom, target in getattr(canvas, "link_boxes", ()):
            if left <= event.x < right and top <= event.y < bottom:
                return target
        return None

    def link_title(self, target):
        kind, ident = target
        language = self.app.language
        if kind == "boss":
            boss = next((boss for boss in self.companion.data.get("bosses", ()) if boss["id"] == ident), None)
            return boss_text(boss, language)["name"] if boss else ident
        names = CATALOG.get("areas", {}).get(ident, {})
        return names.get(language) or (names.get("en") if language == "hybrid" else None) or ident.title()

    def open_link_at(self, canvas, event):
        target = self.link_at(canvas, event)
        if target is None or self.welcome_sample:
            return False
        return self.open_link(target)

    def open_link(self, target):
        kind, ident = target
        if kind == "faq":
            entry = faq_entry(self.app.language, ident)
            if entry is None or not self.lookup_entry_available(entry):
                return False
            self.search_origin = self._capture_search_origin()
            self.reset_lookup()
            self.lookup_category, self.lookup_entry = "faq", entry
            self.route_canvas.yview_moveto(0)
            if self.guide_section == "lookup":
                self.refresh_guide()
            else:
                self.select_guide_section("lookup", preserve_lookup=True)
            return True
        if kind == "item":
            key, phase, slot = ident
            self.app.show_build_guide(key, phase, gear_slot=slot)
            return True
        if kind == "boss":
            boss = next((boss for boss in self.companion.data.get("bosses", ()) if boss["id"] == ident), None)
            if boss:
                self._show_boss(boss)
            return bool(boss)
        if not self.allows("campaign_tools"):
            return False
        if kind in ("gem", "term", "node"):
            entry = self.app.term_tips.build_lexicon_entry(target)
            if entry:
                from_atlas = self.showing_atlas
                if from_atlas:
                    self.search_origin = self._capture_search_origin()
                    self.reset_lookup()
                self.guide_section = "lookup"
                self._style_tabs()
                self._set_lookup("lexicon", query="", entry=entry)
                if from_atlas:
                    self.lookup_history.clear()
            return True
        act = self._link_data()[1].get(ident)
        if act:
            self._show_lookup_area((act, ident))
        return True

    def campaign_area_for_layout(self, ident):
        state = self.app.state
        index = campaign_index(state.get("routeClues", ()))
        for areas in index.values():
            for key, name in areas.items():
                if campaign_layout_id(CATALOG, name, area_clues(state, name)) == ident:
                    return key
        return None

    def pack_task(self, parent, value, task, *, on_checked=None, **options):
        interactive = self.app.checklist_enabled
        if not task or not (interactive or self.campaign_book_open):
            return self.pack_message(parent, value, **options)
        done = self.app.checklist["checked"].get(task, False)
        options.pop("marker", None)
        row = self.pack_message(parent, value, check_state=done, **options)
        if not interactive:
            return row
        row.configure(cursor="hand2", takefocus=True)

        def toggle():
            if self.app.check_item(task, not done):
                if on_checked:
                    on_checked(not done)
                self.update(self.app.state)

        row.invoke = toggle
        row.bind("<ButtonPress-1>", lambda event: row.focus_set())
        row.bind("<ButtonRelease-1>", lambda event: self.open_link_at(row, event) or (toggle()
                 if 0 <= event.x < row.winfo_width() and 0 <= event.y < row.winfo_height() else None))
        row.bind("<space>", lambda event: toggle())
        row.bind("<Return>", lambda event: toggle())
        return row

    def _begin_gesture(self, operation, event):
        if self.welcome_sample or not self.app.click_through:
            self.layout.begin(operation, event)

    def _move_gesture(self, event):
        if self.welcome_sample or not self.app.click_through:
            self.layout.move(event)

    def _finish_gesture(self, _event=None):
        if self.welcome_sample:
            if self.layout.gesture:
                origin = self.layout.gesture[2][:2]
                self.preview_moved |= (self.layout.x, self.layout.y) != origin
            self.layout.finish(persist=False)
        else:
            moved = self.layout.gesture is not None
            self.layout.finish()
            if moved and self.app.settings_open():
                self.app.settings.sync_hud_dimensions()

    def zoom(self, step):
        self.layout.zoom(step)
        self._style_chrome()
        self._draw_header()
        if self.content_hidden:
            self.window.update_idletasks()
            padding = 2 * self.layout.px(VERTICAL_SHELL_PADDING) if self.vertical_hud else self.layout.px(10)
            self.layout.collapsed_height = self.shell.winfo_reqheight() + padding
            self.layout.place(self.layout.x, self.layout.y, self.layout.width, self.layout.collapsed_height)
        if self.app.settings_open():
            self.app.settings.sync_zoom(self)
        self.refresh_guide()

    def _menu_layout_delay(self):
        return MENU_LAYOUT_SETTLE_MS if self.app.native else 0

    def _refit_route(self, event=None):
        if self.app.closed:
            return
        if self.staged_rows is not None:
            # The next page is still arranging itself outside the viewport.
            self._queue_route_stage()
            return
        if self.measuring is not None or self.desktop_resize_job is not None:
            # While the desktop window edge is dragged, the settled resize refits once.
            return
        if self.route_layout_delay:
            # Embedded cards can send several geometry events while a page is mounting.
            self.measuring = self.window.after(self.route_layout_delay, self._queue_route_fit)
        else:
            self._queue_route_fit()

    def _queue_route_fit(self):
        self.measuring = self.window.after_idle(self._flow_route)

    def _stage_route_rows(self, scroll):
        """Arrange a new page at the viewport width but out of sight; the old page stays until it settles.

        Tk wraps labels and flowing tiles over several geometry rounds. Showing the page only
        afterwards avoids half-built frames, repeated HUD resizes and controls that are mapped
        before Windows has painted them.
        """
        rows = self.route_rows
        width = self._route_width()
        self.staged_rows, self.staged_scroll = rows, scroll
        self.staging_deadline = time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000
        rows.place(x=-width - self.layout.px(40), y=0, width=width)
        self._queue_route_stage()

    def _queue_route_stage(self):
        # Every geometry event of the staged page restarts the quiet period, up to the limit.
        if self.staging_job is not None:
            self.window.after_cancel(self.staging_job)
        remaining = round(1000 * (self.staging_deadline - time.monotonic()))
        quiet = self.route_layout_delay or MENU_LAYOUT_SETTLE_MS
        self.staging_job = self.window.after(max(0, min(quiet, remaining)), self._finish_route_stage)

    def _cancel_route_stage(self):
        if self.staging_job is not None:
            self.window.after_cancel(self.staging_job)
            self.staging_job = None
        self.staged_rows = None
        self._retire_route_frame(self._cancel_frame_stage())

    def _finish_route_stage(self):
        self.staging_job = None
        rows = self.staged_rows
        if rows is None or self.app.closed:
            return
        waiting = time.monotonic() < self.staging_deadline
        width = self.route_canvas.winfo_width()
        if waiting and width > 1 and rows.winfo_width() != width:
            # The HUD changed its width meanwhile: wrap the page again before showing it.
            rows.place_configure(x=-width - self.layout.px(40), width=width)
            self._queue_route_stage()
            return
        if waiting and self._layout_pending(rows):
            self.staging_job = self.window.after(ROUTE_STAGE_POLL_MS, self._finish_route_stage)
            return
        self.staged_rows = None
        self._show_route_rows(self.staged_scroll, settled=True)
        self._schedule_targets()

    def _show_route_rows(self, scroll, *, settled=False):
        rows, previous = self.route_rows, self.shown_rows
        if rows.winfo_manager() == "place":
            rows.place_forget()
        if rows is not previous:
            self.route_canvas.itemconfigure(self.route_window, window=rows)
            self.shown_rows = rows
            self._retire_route_frame(previous)
        self.wheel_remainder = 0
        if settled:
            # The page already has its final height: resize the HUD once, together with the swap.
            if self.measuring is not None:
                self.window.after_cancel(self.measuring)
            self._flow_route()
            self.route_canvas.yview_moveto(scroll)
        else:
            self.route_canvas.yview_moveto(scroll)
            self._refit_route()

    def _route_width(self):
        """Viewport width for a staged page; a route view that was never shown borrows the shell width.

        _finish_route_stage wraps the page again once the viewport has its real width.
        """
        width = self.route_canvas.winfo_width()
        if width > 1:
            return width
        return self.shell.winfo_width() - 2 * self.layout.px(6) if self.shell.winfo_width() > 1 else 1

    def _route_showing(self):
        """Whether the route view is on screen or about to be mapped by the pending idle round.

        Opening the vertical reader packs the route view in the same call that renders the page.
        """
        if self.route_canvas.winfo_ismapped():
            return True
        if not self.window.winfo_viewable():
            return False
        widget = self.route_canvas
        while widget is not self.window:
            if not widget.winfo_manager():
                return False
            widget = widget.master
        return True

    @staticmethod
    def _layout_pending(widget):
        """Whether Tk has yet to map or size part of a page.

        Tk maps and arranges nested widgets over several idle rounds, so a page can keep its
        final outer size while rows inside are still unplaced.
        """
        stack = [widget]
        while stack:
            for child in stack.pop().winfo_children():
                manager = child.winfo_manager()
                if not manager or manager == "canvas":
                    continue  # Hidden on purpose, or shown by a canvas only within its view.
                if not child.winfo_ismapped() or child.winfo_height() <= 1 < child.winfo_reqheight():
                    return True
                stack.append(child)
        return False

    def _stage_frame(self, frame, done):
        """Arrange a replacement for part of the visible page out of sight, then call done()."""
        self._retire_route_frame(self._cancel_frame_stage())
        width = frame.master.winfo_width()
        frame.place(x=-width - self.layout.px(40), y=0, width=width)
        self.frame_stage = frame, done, time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000
        self.frame_stage_job = self.window.after(ROUTE_STAGE_POLL_MS, self._finish_frame_stage)

    def _finish_frame_stage(self):
        self.frame_stage_job = None
        if self.frame_stage is None or self.app.closed:
            return
        frame, done, deadline = self.frame_stage
        if not frame.winfo_exists():
            self.frame_stage = None
            return
        if time.monotonic() < deadline and self._layout_pending(frame):
            self.frame_stage_job = self.window.after(ROUTE_STAGE_POLL_MS, self._finish_frame_stage)
            return
        self.frame_stage = None
        done()
        self._schedule_targets()

    def _cancel_frame_stage(self):
        if self.frame_stage_job is not None:
            self.window.after_cancel(self.frame_stage_job)
            self.frame_stage_job = None
        stage, self.frame_stage = self.frame_stage, None
        return stage[0] if stage else None

    def _retained_home(self):
        return self.lookup_home_view[1] if self.lookup_home_view is not None else None

    def _retire_route_frame(self, frame):
        """Hide a replaced page or result list now and destroy it after the new content is on screen."""
        if (frame is None or frame is self.shown_rows or frame is self.staged_rows or frame is self.route_rows
                or frame is self._retained_home() or any(frame is retired for retired in self.retired_frames)
                or not frame.winfo_exists()):
            return
        if not self._menu_layout_delay():
            frame.destroy()  # Without the native HUD there is no settle phase to wait for.
            return
        manager = frame.winfo_manager()
        if manager == "pack":
            frame.pack_forget()
        elif manager == "place":
            frame.place_forget()
        elif manager == "grid":
            frame.grid_forget()
        self.retired_frames.append(frame)
        if self.retire_job is None:
            self.retire_job = self.window.after(ROUTE_RETIRE_MS, self._destroy_retired_frames)

    def _destroy_retired_frames(self):
        self.retire_job = None
        if self.staged_rows is not None or self.frame_stage is not None or self.measuring is not None:
            self.retire_job = self.window.after(ROUTE_RETIRE_MS, self._destroy_retired_frames)
            return
        frames, self.retired_frames = self.retired_frames, []
        kept = (self.shown_rows, self.route_rows, self._retained_home())
        for frame in frames:
            if not any(frame is widget for widget in kept) and frame.winfo_exists():
                frame.destroy()

    def _route_scroll_extent(self, first, last):
        if self.route.winfo_ismapped():
            self.route_scroll.extent(first, last, manage=False)
        self._schedule_targets()

    def height_limit(self):
        layout = self.layout
        return layout.height_limit((layout.x, layout.y, layout.x+layout.width, layout.y+layout.height))

    def _fit_atlas_height(self, content_height):
        if self.vertical_hud_at_bottom:
            above = self.layout.px(VERTICAL_SHELL_PADDING)
            if self.atlas_controls.winfo_manager():
                above += self.atlas_controls.winfo_reqheight()
        else:
            above = self.endgame.winfo_rooty() - self.window.winfo_rooty()
        self.fit_height(content_height + above + self._bottom_chrome_height())

    def fit_height(self, wanted):
        layout = self.layout
        if self.desktop_mode or self.content_hidden or (self.welcome_sample and self.welcome_sample.fixed_size):
            return
        if not self.window.winfo_ismapped() or layout.gesture:
            return
        _, top, _, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        if layout.top_bar:
            if not self.notes_open and (self.objective_details or not self.showing_objective_bar):
                minimum = layout.top_bar_height + self._objective_detail_space()
                height = min(layout.top_bar_available_height(), max(minimum, min(self.height_limit(), int(wanted))))
                if layout.height != height:
                    layout.place(layout.x, layout.y, layout.width, height)
            return
        maximum = min(self.height_limit(), bottom - top)
        minimum = min(maximum, layout.px(HUD_MIN_SIZE[1] * layout.scale / 100))
        preferred = self.app.prefs.get(HUD_HEIGHT_LIMIT, maximum)
        limit = min(maximum, max(minimum, preferred)) if type(preferred) is int else maximum
        height = max(minimum, min(limit, int(wanted), bottom - layout.y))
        if layout.height != height:
            layout.place(layout.x, layout.y, layout.width, height)

    def _flow_route(self):
        self.measuring = None
        if self.staged_rows is not None:
            return  # Showing the staged page fits the HUD to it.
        if self.content_hidden or not self.route.winfo_ismapped():
            self.route_layout_delay = 0
            return
        width = self.route_canvas.winfo_width()
        if width <= 1 or self.body.winfo_height() <= 1:
            return
        book = self.campaign_book_button
        book_width = book.winfo_reqwidth() if book.winfo_manager() else 0
        wrap = max(1, width - book_width - self.layout.px(16))
        for button in self.route_links.winfo_children():
            if "wraplength" not in button.keys():
                continue
            if button.winfo_pixels(button.cget("wraplength")) != wrap:
                button.configure(wraplength=wrap)
        if float(self.route_canvas.itemcget(self.route_window, "width")) != width:
            self.route_canvas.itemconfigure(self.route_window, width=width)
            if self.route_layout_delay:
                self._queue_route_fit()
                return
        if self.vertical_hud_at_bottom:
            chrome = self.layout.px(VERTICAL_SHELL_PADDING) + self._bottom_chrome_height()
        else:
            chrome = self.route.winfo_rooty() - self.window.winfo_rooty() + self.layout.px(5)
        content_height = self.route_rows.winfo_reqheight()
        if self.guide_section == "lookup" and content_height <= 1 and self.route_rows.winfo_children():
            # A newly mounted page has not requested its final height yet.
            return
        footer = self.route_footer.winfo_reqheight() if self.route_footer.winfo_manager() else 0
        self.route_layout_delay = 0
        self.fit_height(chrome + footer + content_height)
        height = self.window.winfo_height() if self.desktop_mode else self.layout.height
        space = height - chrome - footer
        if content_height > space:
            if not self.route_scroll.winfo_manager():
                self.route_scroll.pack(anchor="e", after=self.route)
            space -= self.route_scroll.winfo_reqheight()
        else:
            self.route_scroll.pack_forget()
        view_height = min(max(1, space), content_height)
        if self.route_canvas.winfo_pixels(self.route_canvas.cget("height")) != view_height:
            self.route_canvas.configure(height=view_height)
        region = f"0 0 {width} {content_height}"
        if self.route_canvas.cget("scrollregion") != region:
            self.route_canvas.configure(scrollregion=region)
        self._schedule_targets()

    def scroll_guide(self, event):
        if self.app.locked_mouse_passthrough:
            return
        delta = {4: 120, 5: -120}.get(getattr(event, "num", None), getattr(event, "delta", 0))
        self.scroll_by(delta)
        if self.desktop_mode:
            return "break"

    def scroll_by(self, delta):
        if self.content_hidden:
            return
        widget = self._scroll_widget()
        if not delta or widget.yview() == (0.0, 1.0):
            return
        total = self.wheel_remainder + delta
        if widget is self.endgame.text:
            # Even steps of a tenth of the view, like the campaign route. Three display lines jumped
            # by whole cards, from 100 to 340 px per notch.
            step = max(self.layout.px(40), widget.winfo_height() // 10)
            pixels = int(total * step / 120)
            self.wheel_remainder = total - pixels * 120 / step
            if pixels:
                # Collecting the click areas walks every widget. While the wheel turns, they follow afterwards.
                if self.wheel_settle_job is not None:
                    self.window.after_cancel(self.wheel_settle_job)
                self.wheel_settle_job = self.window.after(WHEEL_SETTLE_MS, self._wheel_settled)
                self.endgame.scroll_pixels(-pixels)
            self._schedule_targets()
            return
        steps, remainder = divmod(abs(total), 120)
        sign = 1 if total >= 0 else -1
        self.wheel_remainder = sign * remainder
        if steps:
            widget.yview_scroll(-sign * steps * (3 if widget is self.notes_text else 1), "units")
        self._schedule_targets()

    def _activate_hud_tab(self, section, *, search_result=False):
        if not search_result:
            self.search_origin = None
            self.lookup_launch = None
            if section == "lookup":
                self._remember_lookup_launch()
        if section == "quest":
            self._return_to_campaign()
        elif section == "endgame":
            self._open_endgame_home()
        else:
            self.select_guide_section(section)

    def select_guide_section(self, section, *, preserve_lookup=False):
        if section != "lookup":
            self.lookup_launch = None
        if self.notes_open and self.section_available(section):
            self.close_notes(restore_collapse=False)
        if self.section_available(section) and section != self.guide_section:
            previous = self.guide_section
            if previous == "build" and section == "lookup" and self.build_from_lookup:
                preserve_lookup = True
                self.lookup_draft.set(self.lookup_query)
            self.build_from_lookup = section == "build" and previous == "lookup" and preserve_lookup
            if section == "endgame":
                self.endgame_mode = True
                self.endgame_from_lookup = preserve_lookup
            routes = {section, previous}
            if "lookup" in routes and "boss" not in routes and not preserve_lookup:
                self.reset_lookup()
            self.guide_section = section
            self._layout_controls()
            self._style_tabs()
            self.refresh_guide()

    def _main_home(self):
        if self.endgame_mode:
            self._open_endgame_home()
        else:
            self.select_guide_section("quest")

    def _return_to_campaign(self):
        self.endgame_mode = False
        self.endgame_history.clear()
        if self.objective_details and self.guide_section != "quest":
            self.objective_details = False
        self.select_guide_section("quest")

    def _collapse_vertical_reader(self):
        if self.showing_vertical_reader_close:
            self.search_origin = self.lookup_launch = None
            self.endgame_mode = False
            self.objective_details = False
            self.select_guide_section("quest", preserve_lookup=True)

    def _open_endgame_home(self):
        self.endgame_history.clear()
        self.endgame_from_lookup = False
        self._open_endgame_page("home", remember=False)

    def _back_from_endgame(self):
        if self.endgame_page == "quests" and self.endgame.back_from_quests():
            return
        if self.endgame_history:
            self._open_endgame_page(self.endgame_history.pop(), remember=False)
        elif self.endgame_from_lookup:
            self.endgame_from_lookup = False
            self.select_guide_section("lookup", preserve_lookup=True)
        else:
            self._open_endgame_home()

    def _open_lookup_tool(self, target, *, keep_filters=False):
        entry = make("tools", LOOKUP_TOOL_TITLES[target][self.display_language == "en"], target)
        if not self.lookup_entry_available(entry):
            return
        if target == "regex":
            self.app.regex_state.query, self.app.regex_state.page = "", 0
        elif target == "affixes" and not keep_filters:
            self.affix_browser = AffixBrowser()
        self.select_guide_section("lookup", preserve_lookup=True)
        self._set_lookup("tools", query="", entry=entry)

    def open_atlas_tab(self, tab, anchor=None, *, page_title=None, from_lookup=False):
        self._open_endgame_page(tab, anchor=anchor, page_title=page_title, from_lookup=from_lookup)

    def _open_endgame_page(self, page, *, remember=True, anchor=None, page_title=None, from_lookup=False):
        if not self.section_available("endgame"):
            return
        if tool := ENDGAME_TOOL_ALIASES.get(page):
            self._open_lookup_tool(tool, keep_filters=page == "affix-search")
            return
        if page not in ENDGAME_READER_PAGES:
            return
        within_endgame = self.guide_section == "endgame"
        if not within_endgame:
            self.endgame_history.clear()
            if not from_lookup and page != "home":
                self.endgame_history.append("home")
        elif remember and self.endgame_page != page:
            self.endgame_history.append(self.endgame_page)
        self.endgame_page = page
        if page in ENDGAME_READER_PAGES:
            tab = "progression" if page == "home" else page
            if self.endgame.tab != tab:
                self.endgame.page = 0
            if tab == "quests" and anchor:
                self.endgame.select_quest_target(anchor)
            elif tab == "progression" and anchor:
                self.endgame.select_progression_target(anchor)
            self.endgame.tab = tab
            self.endgame.details = False
            self.endgame.focus_title = page_title
        if within_endgame:
            if self.notes_open:
                self.close_notes(restore_collapse=False)
            self.refresh_guide()
        else:
            self.select_guide_section("endgame", preserve_lookup=from_lookup)

    def refresh_guide(self):
        self.last_content = None
        if self.showing_atlas:
            self.endgame.invalidate()
        self.update(self.app.state)

    def route_term_colors(self, bosses):
        colors = {term_key(boss_text(boss, self.app.language)["name"]): GOLD for boss in bosses}
        colors.update({name: ROLE_COLORS[TERM_CATALOG[ident]["role"]]
                       for name, ident in term_aliases(self.app.language).items()})
        return colors

    def _layout_image(self, parent, filename):
        try:
            original = tk.PhotoImage(master=parent, file=str(BRAND_IMAGES / filename))
        except tk.TclError as error:
            if filename not in self.missing_layout_images:
                logging.warning("Kampagnenbild %s konnte nicht geladen werden: %s", filename, error)
                self.missing_layout_images.add(filename)
            return
        self.missing_layout_images.discard(filename)
        label = tk.Label(parent, image=original, anchor="w",
                         bg=getattr(parent, "guide_card_color", self.hud_bg), bd=0, padx=0, pady=0)
        label.image = original

        def fit(event):
            scale = max(1, min(8, event.width * 8 // original.width()))
            if scale != getattr(label, "scale", 8):
                label.scale = scale
                label.image = original if scale == 8 else original.zoom(scale).subsample(8)
                label.configure(image=label.image)

        label.bind("<Configure>", fit)
        label.pack(fill="x", padx=4, pady=(2, 5))

    def editor_colors(self, row):
        return {phrase: ROLE_COLORS[role]
                for phrase, role in guide_edit_roles(row, self.app.language).items() if role in ROLE_COLORS}

    def editor_markup(self, row):
        return {"manual_colors": self.editor_colors(row),
                "term_refs": row.get("termRefs", {}).get(self.app.language, {})}

    @staticmethod
    def _town_tip_id(zone, matches=()):
        towns = CATALOG.get("townTips", {})
        ident = next((clue["id"] for clue in matches if clue["id"] in towns), None)
        if ident is not None:
            return ident
        key = zone_key(zone)
        default = key if hub_kind(zone) in {"town", "clearfell", "ziggurat"} else None
        return next((ident for ident, town in towns.items() if key in town["zones"]), default)

    def _town_tips_closed(self, town_id):
        return town_id in self.app.prefs.get("collapsed_town_tips", ())

    def _remember_town_tips(self, town_id, closed):
        collapsed = set(self.app.prefs.get("collapsed_town_tips", ()))
        if closed:
            collapsed.add(town_id)
        else:
            collapsed.discard(town_id)
        self.app.save_preferences(collapsed_town_tips=sorted(collapsed))

    def _campaign_context_tips_visible(self):
        return (not self.welcome_sample and self.app.campaign_context_tips_enabled
                and "Tipps" not in self.app.prefs.get("hidden_sections", ()))

    def _campaign_context(self, zone, view):
        if not view or not self._campaign_context_tips_visible():
            return "", False
        ident = act_one_beginner_tip(zone, view, self.focus_confirmations, checked=self.app.checklist["checked"])
        return ident, view.smithing_hand_in_available

    def _pack_campaign_context(self, parent, ident, smithing):
        language = self.display_language
        if ident:
            row = CATALOG["beginnerFocusTips"][ident]
            self.pack_message(parent, row[language], tone="muted", points=10, **self.editor_markup(row))
        if smithing:
            label = "Tools handed to Renly" if language == "en" else "Schmiedewerkzeuge bei Renly abgegeben"
            action = self.small_button(parent, label, lambda: self._confirm_live_tracker_step(SMITHING_TOOLS))
            action.pack(anchor="w", pady=(self.layout.px(3), 0))

    def _copy_campaign_boots_regex(self):
        language = self.display_language
        query = search_query(preset_profile(ACT_ONE_BOOTS_PRESET), "de" if language == "de" else "en")
        copy_regex(self, query, language, feedback="Copied." if language == "en" else "Kopiert.")

    def _campaign_boots_copy_row(self, parent):
        px = self.layout.px
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.copy_button = self.small_button(row, "", self._copy_campaign_boots_regex)
        row.copy_button.pack(side="left", padx=(0, px(6)))
        row.paste_hint = tk.Label(row, anchor="w", justify="left", width=1, padx=0, pady=0,
                                  bd=0, highlightthickness=0)
        row.paste_hint.pack(side="left", fill="x", expand=True)
        row.paste_hint.bind("<Configure>", lambda event: row.paste_hint.configure(wraplength=event.width))
        return row

    def _style_campaign_boots_copy_row(self, row):
        english = self.display_language == "en"
        surface = row.master.cget("bg")
        row.configure(bg=surface)
        row.copy_button.configure(text="Copy regex" if english else "Regex kopieren",
                                  font=self.ui_font(9, "bold"), **self._button_colors())
        hint = "Paste into Renly's shop search." if english else "Bei Renly ins Suchfeld einfügen."
        row.paste_hint.configure(text=hint, bg=surface, fg=self.section_color(MUTED), font=self.ui_font(10))

    def _route_rows(self, matches, bosses, goal, zone, *, tracker_sections=None, tracker_heading="", mode=None,
                    tracker_copy=None, tracker_action=None, tracker_view=None, town_view=None):
        mode = mode or self.guide_mode
        short = mode == "veteran"
        parent = self.route_rows
        language = self.app.language
        self.link_skip = {("area", zone_key(zone))}  # the page itself needs no link
        if town_view:
            self._render_now_card(town_view, matches, zone)
        goal_clue = next((clue for clue in matches if clue.get("cue") == goal), None) if goal else None
        translations = CATALOG.get("routes", {})
        matches = [{**clue, **translations.get(clue["id"], {}).get(language, {})} for clue in matches]
        colors = self.route_term_colors(bosses)
        diagrams = CATALOG.get("areaLayouts", {})
        diagram_id = campaign_layout_id(CATALOG, zone, matches)
        diagram = diagrams.get(diagram_id, {})
        self.structured_guide = bool(diagram_id)
        self.integrated_tasks = set(diagram.get("removedChecks", {}).get(mode, ()))
        zone_id = matches[0]["id"] if matches else zone_key(zone)
        town_id = self._town_tip_id(zone, matches)
        town = CATALOG.get("townTips", {}).get(town_id)
        checked = self.app.checklist["checked"]
        groups = []
        hidden = self.app.prefs.get("hidden_sections", [])
        removed_tips = "Tipps" in diagram.get("removedHeadings", {}).get(mode, ())
        focus_details = tracker_sections is not None and self.view_mode == "focus"
        book = self.campaign_book_open
        checklist_enabled = book or self.app.checklist_enabled and (
            not focus_details or self.app.prefs.get("focus_detail_checklist") is True)
        visible = tracker_sections is None
        current_heading = ""
        context = (self.guide_section, zone_id, self.app.checklist.get("character"), self.app.checklist.get("runId"))
        if getattr(self, "review_context", None) != context:
            self.review_context = context
            self.review_sections = set()
            self.folded_sections = set()
            if diagram.get("sharedSections"):
                self.folded_sections.update(s["heading"] for s,meta in sections_for_mode(diagram,mode) if meta.get("collapsed"))
            self.town_tip_index = -1
            self.review_completed = False
        hide_completed = checklist_enabled and not book and self.app.prefs.get("checklist_hide_completed", False)
        fold_completed = checklist_enabled and not book and self.app.prefs.get("checklist_fold_completed", True)
        show_completion = checklist_enabled and tracker_sections is None and (book or self.view_mode != "focus")
        list_cards = tracker_sections is None or self.view_mode != "focus"

        def toggle_section(ident, closed):
            if ident == "Tipps" and town_id is not None:
                self._remember_town_tips(town_id, not closed)
            elif closed:
                self.folded_sections.discard(ident)
                self.review_sections.add(ident)
            else:
                self.review_sections.discard(ident)
                self.folded_sections.add(ident)
            self.update(self.app.state, force=True)

        def route_message(value, *, heading=False, task=None, boss_ref=None, section_label=None, **options):
            nonlocal visible, current_heading
            step_id = task or ""
            if task:
                self.integrated_tasks.add(task)
            if task == FIRST_TWO_RUNES and not checked.get(task) and red_vale_first_two_runes_done(checked):
                task = FIRST_RUNE
                self.integrated_tasks.add(task)
            if heading:
                current_heading = value
                category = "Quest" if value == "Questbelohnungen" else value
                if tracker_sections is None:
                    visible = category == "Checkliste" or category not in hidden
                    if town_view and category == "Layout":
                        visible = False
                else:
                    tracker_sections[value] = options.get("tone", "gold")
                    visible = value == tracker_heading
                if not visible:
                    return
                ident = value
                close = (self._toggle_objective_details if self.showing_objective_bar
                         and self.objective_details and self.objective_return is None else None)
                icon = TRACKER_TOPICS[value][2] if value in TRACKER_TOPICS else "checkbox"
                button, body = self.guide_card(parent, options.get("tone", "gold"), header_action=tracker_action,
                                               prominent_action=tracker_action is not None,
                                               header_status=show_completion, close_action=close,
                                               section_icon=icon if list_cards else None,
                                               collapsible=tracker_sections is None)
                if close:
                    self.objective_return = button.section_close
                groups.append((ident, section_label or ui_text(value, language), button, body, []))
                return
            if tracker_copy is not None and current_heading and value.strip():
                copy = value if language == "hybrid" else ui_text(value, language)
                tracker_copy.setdefault(current_heading, []).append(("text", copy))
            if not visible:
                return
            container = groups[-1][3] if groups else parent
            if task and checklist_enabled and groups:
                groups[-1][4].append(task)
            if value.startswith("Optional") and options.get("marker"):
                options["tone"] = "optional"
            font = self.title_font(13, "bold") if heading else self.ui_font(11)
            if language != "hybrid":
                value = ui_text(value, language)
                if not heading:
                    options.setdefault("term_colors", colors)
                    options.setdefault("body_color", self.theme.text)
            marker = ""
            boss_step = CATALOG.get("bossSteps", {}).get(step_id, {})
            boss_id = boss_ref or (step_id.removeprefix("boss:") if step_id.startswith("boss:") else boss_step.get("id"))
            if boss_id and boss_step.get("mode", mode) == mode:
                marker, shade = "⚔ BOSS", BOSS_MARKER
            elif step_id.endswith("-waypoint") or re.match(
                    r"^(?:(?:aktiviere den|activate(?: the)?) )?(?:wegpunkt|waypoint|waystone)\b", value, re.I):
                marker, shade = "◆", INFO
            if marker:
                value = marker + " · " + value if marker != "◆" else marker + "  " + value
                options.pop("marker", None)
                if self.app.card_accents in {"headings", "both"}:
                    options["manual_colors"] = {**(options.get("manual_colors") or {}), marker: shade}
            section_id, section_tasks = (groups[-1][0], groups[-1][4]) if groups else (None, [])

            def checked_row(done):
                if done and all(key == task or checked.get(key) for key in section_tasks):
                    self.review_sections.discard(section_id)

            self.pack_task(container, value, task if checklist_enabled else None,
                           on_checked=checked_row, font=font, **options)

        def route_image(image):
            if tracker_copy is not None and current_heading:
                tracker_copy.setdefault(current_heading, []).append(("image", image))
            if visible:
                self._layout_image(groups[-1][3] if groups else parent, image)

        def finish_sections():
            if tracker_sections is not None:
                for _, title, button, _, _ in groups:
                    button.configure(text=title, state="disabled", takefocus=False, cursor="arrow",
                                     disabledforeground=button.cget("fg"))
                return
            has_completed = False
            for ident, title, button, body, tasks in groups:
                complete = bool(tasks) and all(checked.get(key) for key in tasks)
                if ident == "Tipps" and town_id is not None:
                    closed = self._town_tips_closed(town_id)
                else:
                    has_completed |= complete
                    if not complete:
                        self.review_sections.discard(ident)
                    auto_closed = fold_completed and complete and not self.review_completed and ident not in self.review_sections
                    closed = ident in self.folded_sections or auto_closed
                    if hide_completed and complete and not self.review_completed:
                        body.master.pack_forget()
                        continue
                button.configure(text=title, command=lambda i=ident, c=closed: toggle_section(i, c))
                button.section_caret.configure(text="▸" if closed else "▾")
                if complete and show_completion:
                    button.section_status.configure(text="✓ Done" if language == "en" else "✓ Erledigt")
                    button.section_status.pack(side="right", before=button,
                                               padx=(self.layout.px(4), self.layout.px(3)))
                if closed:
                    body.pack_forget()
            if hide_completed and (has_completed or self.review_completed):
                labels = ("Erledigte ausblenden", "Hide completed") if self.review_completed else (
                    "Erledigte anzeigen", "Show completed")
                def toggle_review():
                    self.review_completed = not self.review_completed
                    self.update(self.app.state, force=True)
                self.small_button(parent, labels[language == "en"], toggle_review).pack(anchor="w", pady=(4, 0))

        def route_field(clue, field, *, prefix="", task=None, **options):
            original = clue.get(field) or ""
            edit = guide_edit("routeEdits", clue["id"], field)
            route_message(prefix + edit.get(language, original), task=task or hud_check_id("route-field", clue["id"], field),
                          **self.editor_markup(edit), **options)

        def render_town_tips():
            if not town or removed_tips:
                return
            route_message("Tipps", tone="gameplay_title", heading=True)
            pool = CATALOG["townTipPool"]
            if tracker_copy is not None:
                for tip_id in (*town["defaults"], *town["more"]):
                    route_message(pool[tip_id][mode][language])
                return
            if not visible:
                return
            def town_tip(tip_id):
                tip = pool[tip_id]
                line = tip[mode]
                faq = tip.get("faqLink")
                faq_link = (faq["labels"][language], faq["id"]) if faq else None
                route_message(line[language], task=hud_check_id("town-tip", tip_id), tone="gameplay_title", marker=True,
                              body_color=self.theme.text, term_colors=colors, faq_link=faq_link, **self.editor_markup(line))
                if tip_id == "a1-movement-boots" and self._campaign_context_tips_visible():
                    row = self._campaign_boots_copy_row(groups[-1][3])
                    self._style_campaign_boots_copy_row(row)
                    row.pack(fill="x", padx=self.layout.px(4), pady=(self.layout.px(2), self.layout.px(4)))
            for tip_id in town["defaults"]:
                town_tip(tip_id)
            if focus_details or town_view:
                tip_id, smithing = self._campaign_context(zone, town_view or tracker_view)
                self._pack_campaign_context(groups[-1][3], tip_id, smithing)
            extras = town["more"]
            if not extras:
                return
            if checklist_enabled:
                groups[-1][4].extend(hud_check_id("town-tip", tip_id) for tip_id in extras)
            index = self.town_tip_index
            if index >= 0:
                parent = groups[-1][3]
                tk.Frame(parent, bg=self.theme.edge, height=1).pack(fill="x", padx=4, pady=(6, 2))
                route_message(ui_text("Zusatz-Tipp", language), tone="info", points=10)
                town_tip(extras[index])
            label = "Weitere Tipps" if index < 0 else "Nächster Tipp" if index < len(extras) - 1 else "Zusatz-Tipp schließen"
            def next_tip():
                self.town_tip_index = index + 1 if index < len(extras) - 1 else -1
                self.update(self.app.state, force=True)
            self.small_button(groups[-1][3], ui_text(label, language), next_tip).pack(anchor="w", padx=4, pady=4)

        self.render_town_tips = render_town_tips
        self.finish_sections = finish_sections
        self.section_row = route_message
        if not matches and hub_kind(zone) == "town" and not town:
            if tracker_sections is None and not town_view:
                self.pack_task(parent, ui_text("Prüfe im Questlog, mit wem du im Lager sprechen sollst und in welches Gebiet es weitergeht.", language),
                               hud_check_id("town-questlog", zone_key(zone)))
            return
        colors.update({name: ROLE_COLORS[TERM_CATALOG[ident]["role"]]
                       for name, ident in AREA_TERM_ALIASES.get(diagram_id, {}).items()})
        if "sections" in diagram:
            for section, meta, lines in campaign_section_rows(diagram, mode):
                image = (meta.get("image") or {}).get("asset","").split("/")[-1] if meta else (section.get("image") if not short else None)
                if lines or image or (diagram.get("template") and meta):
                    route_message(section["heading"], tone=meta.get("tone",section["tone"]), heading=True,
                                  section_label=meta.get("title",{}).get(language))
                    untracked = 0
                    for line in lines:
                        task = line.get("checkId")
                        paragraph = line.get("kind") == "paragraph"
                        if not task and not paragraph:
                            task = hud_check_id("area", diagram_id, section["heading"], untracked)
                            untracked += 1
                        route_message(line[language], task=task, boss_ref=line.get("bossId"), tone=meta.get("tone",section["tone"]), marker=not paragraph,
                                      body_color=self.theme.text, term_colors=colors,
                                      **self.editor_markup(line))
                    if image:
                        route_image(image)
            if tracker_sections is None and diagram_id in {"a2-well", "a2-abyssal-depths"}:
                label = display_label(("Abgrund im Lexikon", "Abyss im Lexikon", "Abyss in the glossary"), language)
                target = "website.abyss"
                if self.lookup_category_available("lexicon") and target in self.app.website_lexicon():
                    action = lambda: self.open_link(("term", target))
                else:
                    url = web_url(language, "begriff-abyss", thema="league")
                    action = lambda: webbrowser.open(url)
                self.small_button(parent, label, action).pack(anchor="w", pady=4)
            if tracker_sections is None and bosses:
                self._boss_guide_title()
                for boss in bosses:
                    self._boss_link(boss)
            return
        if diagram and diagram.get("landmarks"):
            def landmark_line(line, **options):
                route_message(line[language], body_color=self.theme.text, term_colors=colors,
                              **self.editor_markup(line), **options)

            if short:
                route_message("Layout", tone="info", heading=True)
                landmark_line(diagram["compact"], task="route:" + diagram_id, tone="info", marker=True)
                for index, stop in enumerate(diagram["landmarks"]):
                    landmark_line(stop["compact"], task=stop.get("checkId") or hud_check_id("landmark", diagram_id, index),
                                  tone="info", marker=True)
            else:
                route_message("Layout", tone="info", heading=True)
                landmark_line(diagram["text"], task="route:" + diagram_id, tone="info", marker=True)
                for index, stop in enumerate(diagram["landmarks"]):
                    landmark_line(stop["body"], task=stop.get("checkId") or hud_check_id("landmark", diagram_id, index),
                                  tone="info", marker=True)
                route_image(diagram["image"])
            route_message("Optionale Ziele", tone="optional", heading=True)
            for index, stop in enumerate(diagram["optionalStops"]):
                landmark_line(stop["compact" if short else "body"],
                              task=stop.get("checkId") or hud_check_id("landmark-optional", diagram_id, index),
                              tone="optional", marker=True)
            if tracker_sections is None:
                for boss in bosses:
                    self._boss_link(boss)
            return
        if short:
            compact_groups = {}
            if diagram:
                compact_groups["Layout"] = [(diagram["compact"][language], hud_check_id("layout", diagram_id), "info", colors, {})]
            terms = colors
            for clue in matches:
                kind = clue.get("kind", "")
                tone = "quest"
                if kind in LAYOUT_KINDS or kind == "Fortschritt":
                    tone = "info"
                elif "permanent" in kind.lower():
                    tone = "success"
                elif kind in BOSS_KINDS:
                    tone = "gold"
                steps = clue.get("compactSteps")
                entry = "compact" if steps is None else "compactSteps"
                colors = terms
                if steps is None:
                    steps = [" → ".join(dict.fromkeys(filter(None, (clue.get("cue"), clue.get("target")))))]
                    cue = clue.get("cue")
                    if cue:
                        colors = {**terms, cue: {"info": INFO, "quest": GUIDE_BLUE, "success": SUCCESS, "gold": GOLD}[tone]}
                step_tasks = {
                    "a1-riverbank": (None, None, "route:a1-riverbank", "boss:miller"),
                    "a1-clearfell-exit": ("run:clearfell-waypoint", "run:clearfell-campsite", None),
                    "a1-clearfell-beira": ("run:beira-reward",),
                }.get(clue["id"], ())
                for index, step in enumerate(steps):
                    if step:
                        task = step_tasks[index] if index < len(step_tasks) else None
                        heading = "Layout" if tone == "info" else "Quest"
                        if step.startswith("WASD"):
                            heading = "Settings / Gameplay"
                        elif task == "run:clearfell-campsite" or kind == "Optionaler Loot":
                            heading = "Optionale Ziele"
                        elif tone == "success":
                            heading = "Permanenter Bonus"
                        elif task == "route:a1-riverbank":
                            heading = "Questbelohnungen"
                        path = (entry,) if entry == "compact" else (entry, index)
                        edit = guide_edit("routeEdits", clue["id"], *path)
                        compact_groups.setdefault(heading, []).append(
                            (edit.get(language, step), task or hud_check_id("route-field", clue["id"], *path),
                             tone, colors, self.editor_markup(edit)))
            if not matches and goal:
                compact_groups.setdefault("Quest", []).append((goal, hud_check_id("goal", zone_id, goal), "quest", colors, {}))
            heading_tones = {"Layout": "info", "Optionale Ziele": "optional", "Permanenter Bonus": "success",
                             "Settings / Gameplay": "gameplay_title"}
            for heading, rows in compact_groups.items():
                route_message(heading, heading=True, tone=heading_tones.get(heading, "quest"))
                for step, task, tone, terms, markup in rows:
                    route_message(step, task=task, tone=tone, marker=True, body_color=self.theme.text,
                                  term_colors=terms, **markup)
            if tracker_sections is None:
                for boss in bosses:
                    self._boss_link(boss)
            return

        exit_clue = next((clue for clue in matches if clue["id"] == "a1-clearfell-exit"), None)
        if exit_clue:
            route_message("Layout", tone="info", heading=True)
            route_field(exit_clue, "instruction", task="run:clearfell-waypoint",
                          tone="info", marker=True, highlight=("The Mud Burrow", "The Grelwood"))

            for clue in matches:
                if clue.get("id") == "a1-clearfell-beira":
                    route_message("Permanenter Bonus", tone="success", heading=True)
                    route_field(clue, "instruction", task="run:beira-reward", tone="gold", marker=True, highlight="Beira of the Rotten Pack")
            route_message("Optionale Ziele", tone="optional", heading=True)
            route_field(exit_clue, "campsiteTip", task="run:clearfell-campsite", tone="optional", marker=True, body_color=self.theme.text, term_colors=colors)
            if tracker_sections is None:
                self._route_boss_links(bosses, set(), route_message)
            return

        gameplay = [clue for clue in matches if clue.get("gameplayTip")]
        if gameplay:
            route_message("Settings / Gameplay", tone="gameplay_title", heading=True)
            for clue in gameplay:
                route_field(clue, "gameplayTip", tone="gameplay", marker=True)
        quests = quest_clues(matches)
        layouts = [clue for clue in matches if clue.get("kind") in LAYOUT_KINDS]
        if not layouts and quests and quests[0].get("kind") == "Fortschritt":
            layouts = quests[:1]
        if layouts or diagram:
            route_message("Layout", tone="info", heading=True)
        if diagram and (visible or tracker_copy is not None):
            route_message(diagram["text"][language], tone="info", marker=True,
                          task=hud_check_id("layout", diagram_id),
                          highlight=("Red Vale", "Roten Tal", "äußeren Ecken", "outer corner"))
            route_image(diagram["image"])
        for clue in layouts:
            field = "instruction" if clue.get("instruction") else "cue"
            route_field(clue, field, tone="info", marker=True, highlight=clue.get("highlight"))
            if clue.get("status") == "test":
                route_message("Je nach Kartenlayout", tone="muted")
        riverbank = any(clue.get("id") == "a1-riverbank" for clue in matches)
        if riverbank:
            route_message("Questbelohnungen", tone="quest", heading=True)
            route_message("Waffe und erster Gem", task="route:a1-riverbank", tone="quest", marker=True, body_color=self.theme.text, term_colors=colors)
            quests = [clue for clue in quests if clue.get("id") != "a1-riverbank"]
        elif goal or quests:
            route_message("Quest", tone="quest", heading=True)
        if goal and not riverbank:
            edit = guide_edit("routeEdits", goal_clue["id"], "cue") if goal_clue else {}
            task = (hud_check_id("route-field", goal_clue["id"], "cue") if goal_clue else
                    hud_check_id("goal", zone_id, goal))
            localized_goal = translations.get(goal_clue["id"], {}).get(language, {}).get("cue", goal) if goal_clue else goal
            route_message(edit.get(language, localized_goal), task=task, tone="quest", marker=True,
                          **self.editor_markup(edit))
        rewards = set()
        for clue in quests:
            permanent = "permanent" in clue.get("kind", "").lower()
            tone = "success" if permanent else "text"
            cue = clue.get("cue", "")
            instruction = clue.get("instruction") or cue
            if cue and cue != goal:
                route_field(clue, "cue", tone="success" if permanent else "quest")
            if clue not in layouts and instruction != goal:
                route_field(clue, "instruction" if clue.get("instruction") else "cue",
                            tone=tone, marker=True, highlight=clue.get("highlight"))
            target = clue.get("target") or ""
            reward = permanent or any(item_spans(target)) or clue.get("kind") == "Optionaler Loot"
            if target and (reward or clue not in layouts):
                prefix = ""
                if reward:
                    rewards.add(reward_key(target))
                    prefix = "Spätere Belohnung · " if clue.get("kind") == "Permanenter Bonus vorbereitet" else "Belohnung · "
                route_field(clue, "target", prefix=prefix, tone="success" if permanent else "muted")
        if tracker_sections is None:
            if not (goal or quests or bosses or layouts):
                self.pack_message(parent, "Starte PoE2 und betrete ein Gebiet.", tone="muted")
            self._route_boss_links(bosses, rewards, route_message)

    def _route_boss_links(self, bosses, rewards, route_message):
        manor_footer_shown = False
        for boss in bosses:
            if boss.get("id") in {"candlemass", "geonor"} and manor_footer_shown:
                pass
            elif boss.get("id") in {"miller", "beira", "rust-king", "ervig", "lachlann", "asinia", "draven", "crowbell", "executioner", "candlemass", "geonor", "king-mists"}:
                self._boss_guide_title()
                manor_footer_shown = boss.get("id") in {"candlemass", "geonor"}
            elif boss.get("reward") and reward_key(boss["reward"]) not in rewards:
                language = self.app.language
                label = {"drop": "Beute", "quest": "Questbelohnung", "nearby": "In der Nähe",
                         "progress": "Fortschritt"}.get(boss.get("rewardKind"), "Belohnung")
                localized = boss_text(boss, language)
                edit = guide_edit("bossEdits", boss["id"], "rewardText")
                route_message(ui_text(label, language) + " · " + edit.get(language, localized.get("rewardText") or localized["reward"]), tone="muted",
                              task=hud_check_id("boss-reward", boss["id"]),
                              **self.editor_markup(edit))
            self._boss_link(boss)

    def _boss_guide_title(self):
        font = self.ui_font(11)
        title = ui_text("↓ Detaillierter Boss-Guide", self.app.language)
        # The footer already separates the links from the route; the title lines up with the campaign book.
        tk.Label(self.route_links, text=title, font=font, bg=self.hud_bg, fg=self.theme.text,
                 justify="left").pack(anchor="w", pady=(self.layout.px(4), 0))

    def _boss_link(self, boss):
        label = boss_text(boss, self.app.language)["name"]
        button = self.small_button(self.route_links, "⚔ BOSS · " + label, lambda: self._show_boss(boss))
        if self.app.card_accents in {"headings", "both"}:
            button.configure(fg=self.section_color(BOSS_MARKER))
        button.pack(anchor="w", pady=(3, 0))

    def _show_area_boss(self, bosses, check_id):
        ident = (check_id or "").removeprefix("boss:")
        boss = next((boss for boss in bosses if boss["id"] == ident), bosses[0])
        self._show_boss(boss)

    def _show_boss(self, boss, *, automatic=False):
        self.app.auto_campaign_boss = boss["id"] if automatic else ""
        if self.guide_section != "boss":
            self.boss_return_section = self.guide_section
            if self.boss_return_section == "lookup":
                self.lookup_draft.set("")
        self.companion.boss_id = boss["id"]
        if self.guide_section == "boss":
            self.refresh_guide()
        else:
            self.select_guide_section("boss")

    def _close_boss(self):
        section = self.boss_return_section
        if not self.section_available(section):
            section = "quest"
        elif section == "lookup":
            self.lookup_draft.set(self.lookup_query)
        self.select_guide_section(section)

    def show_boss_area(self, boss):
        if not self.section_available("lookup") or boss["act"] not in CAMPAIGN_ACTS:
            return
        self._show_lookup_area((boss["act"], zone_key(boss["zone"])))

    def _show_lookup_area(self, choice):
        if self.guide_section != "lookup":
            self.guide_section = "lookup"
            self.reset_lookup()
        self._remember_lookup()
        self.lookup_category = "campaign"
        self.lookup_choice = choice
        self.lookup_campaign_result = True
        self.lookup_entry = None
        self.lookup_query = ""
        self.lookup_draft.set("")
        self.refresh_guide()

    def _open_campaign_book(self):
        if not self.campaign_book_enabled or self.guide_section != "quest":
            return
        self.search_origin = self._capture_search_origin()
        self.reset_lookup()
        self.lookup_category, self.lookup_subcategory = "campaign", "book"
        self.route_canvas.yview_moveto(0)
        self.select_guide_section("lookup", preserve_lookup=True)

    def _sync_route_footer(self):
        footer = self.route_footer
        footer.configure(bg=self.hud_bg)
        visible = not (self.content_hidden or self.notes_open or self.showing_atlas)
        show_book = visible and self.campaign_book_enabled and self.guide_section == "quest"
        show_links = visible and self.route.winfo_manager() and bool(self.route_links.winfo_children())
        px = self.layout.px
        button = self.campaign_book_button
        if show_book:
            self._set_hud_icon(button, "book", self._icon_pixels(14), self.theme.accent)
            button.configure(text="Campaign book" if self.display_language == "en" else "Kampagnenbuch",
                             font=self.ui_font(9, "bold"), compound="left", padx=px(5), pady=px(2),
                             bg=self.theme.control, fg=self.theme.text, activebackground=self.theme.active,
                             activeforeground=self.theme.accent, bd=0, highlightthickness=0, relief="flat")
            placement = {"before": self.route_links} if self.route_links.winfo_manager() else {}
            button.pack(side="right", anchor="n", pady=(px(4), 0), **placement)
        else:
            button.pack_forget()
        if show_links:
            self.route_links.pack(side="left", fill="x", expand=True)
        else:
            self.route_links.pack_forget()
        if not (show_links or show_book):
            footer.pack_forget()
        else:
            # The second-monitor window is taller than its content: the footer follows the route there.
            side = "top" if self.desktop_mode else "bottom"
            if footer.winfo_manager():
                slaves = self.body.pack_slaves()
                if footer.pack_info()["side"] != side or (
                        self.desktop_mode and self.route in slaves and slaves.index(footer) < slaves.index(self.route)):
                    footer.pack_forget()
            if not footer.winfo_manager():
                if self.desktop_mode:
                    anchor = next((widget for widget in (self.route_scroll, self.route)
                                   if widget.winfo_manager() == "pack"), None)
                    footer.pack(side="top", fill="x", **({"after": anchor} if anchor else {}))
                else:
                    siblings = self.body.pack_slaves()
                    footer.pack(side="bottom", fill="x", **({"before": siblings[0]} if siblings else {}))
                self._refit_route()

    def _campaign_book_height(self):
        if not self.campaign_book_button.winfo_manager() or self.content_hidden:
            return 0
        return self.campaign_book_button.winfo_reqheight() + self.layout.px(4)

    def _render_campaign_book(self, parent, index, language):
        self.pack_message(parent, "Campaign book" if language == "en" else "Kampagnenbuch", tone="gold")
        if not index:
            self.pack_message(parent, "No campaign areas available." if language == "en" else "Keine Kampagnengebiete verfügbar.")
            return
        acts = tuple(index)
        live_zone = zone_key(self.app.state.get("progress", {}).get("currentAct"))
        active = self.lookup_choice[0] if self.lookup_choice else next(
            (act for act, areas in index.items() if live_zone in areas), acts[0])
        if active not in index:
            active = acts[0]

        def choose_act(position):
            self.lookup_choice = acts[position], ""
            self.route_canvas.yview_moveto(0)
            self.refresh_guide()

        labels = acts if language == "en" else tuple(act.replace("Act ", "Akt ") for act in acts)
        self.companion._controls(parent, labels, acts.index(active), choose_act)
        for area, name in index[active].items():
            title = CATALOG.get("areas", {}).get(area, {}).get(language, name)
            self.lookup_row(parent, title, lambda area=area: self._show_lookup_area((active, area)),
                            "quest", self.section_color(QUEST))

    def update(self, state, *, force=False):
        if self.window.winfo_ismapped():
            if self.desktop_mode and self.app.color_key:
                # Restore desktop input on the regular HUD update if the native frame changes.
                self.app.native.set_desktop_mode(self.window)
            self.layout.enforce_width()
        self._sync_objective_bar()
        if self.vertical_hud:
            clock = self.speedrun_clock
            label = "" if self.content_hidden else self._speedrun_clock_text(state)
            if label != clock.cget("text"):
                clock.configure(text=label)
            if bool(label) != (clock.winfo_manager() == "place"):
                self._draw_header()
        progress = state.get("progress", {})
        zone = str(progress.get("currentAct", "") or "")
        title = CATALOG.get("areas", {}).get(zone.casefold().removeprefix("the "), {}).get(self.display_language, zone)
        if self.welcome_sample:
            title = f"{APP_NAME} · Preview" if self.display_language == "en" else f"{APP_NAME} · Vorschau"
        section = "welcome" if self.welcome_sample else self.guide_section
        checks = self.app.checklist
        confirmation_context = (focus_zone_key(zone), checks["character"].casefold(), checks["runId"])
        if confirmation_context != self.focus_confirmation_context:
            self.focus_confirmations.clear()
            self.live_tracker_alternate = None
            self.focus_confirmation_context = confirmation_context
        self.focus_confirmations[:] = [ident for ident in self.focus_confirmations if checks["checked"].get(ident)]
        if history := self.focus_run_history.get(confirmation_context[1:]):
            for ident in tuple(history):
                if not checks["checked"].get(ident):
                    del history[ident]
        town_in_list = (self.view_mode != "focus" and
                        hub_kind(confirmation_context[0].removesuffix(" (past)")) in {"clearfell", "town"})
        live_tracker = (self.app.live_tracker_for_area(zone, any_mode=self.showing_objective_bar or town_in_list,
                                                       alternate=self.live_tracker_alternate)
                        if section == "quest" else None)
        town_view = live_tracker if town_in_list else None
        act_one = live_tracker is not None and self.view_mode == "focus" and act_one_focus_area(zone)
        finished_camp = bool(confirmation_context[0] == "clearfell encampment" and checks["checked"].get(GEONOR))
        tracker_context = ((zone_key(zone), checks["character"], checks["runId"], finished_camp,
                            self.experience_level, self.view_mode)
                           if live_tracker else None)
        if tracker_context != self.live_tracker_context:
            self._clear_live_tracker_feedback()
            self.live_tracker_context = tracker_context
            town_id = self._town_tip_id(zone) if tracker_context else None
            hidden = set(self.app.prefs.get("hidden_sections", ()))
            # Without Layout and Quests the area tips are the only content Intelligent opens by itself.
            route_hidden = {"Layout", "Quest"} <= hidden
            show_tips = (not finished_camp and (act_one or town_id is not None or route_hidden)
                         and not self._town_tips_closed(town_id) and "Tipps" not in hidden)
            self.live_tracker_section = "Tipps" if show_tips else ""
            self.live_tracker_compact_override = None
        if self.showing_objective_bar and act_one:
            detail = self.live_tracker_section or False
            if self.objective_details != detail:
                self.objective_details = detail
                self._sync_objective_bar()
        boss_focus_context = ((self.companion.boss_id, *confirmation_context)
                              if self.view_mode == "focus" and section == "boss" else None)
        self.companion.sync_boss_focus(boss_focus_context)
        if self.live_tracker_feedback_check is not None:
            if checks["checked"].get(self.live_tracker_feedback_check):
                label = "✓ Previous task done" if self.display_language == "en" else "✓ Letzte Aufgabe erledigt"
                if self.live_tracker_feedback.get() != label:
                    self.live_tracker_feedback.set(label)
            else:
                self._clear_live_tracker_feedback()
        if title != self.area_name:
            self.area_name = title
            self._draw_header()
        self._lookup_controls()
        self._sync_page_tabs()
        if self.notes_open:
            self._schedule_targets()
            return
        if self.showing_objective_bar:
            self._render_objective_bar(state, zone, live_tracker, town_view=bool(town_view))
            if not self.objective_details:
                return
        level_check = state.get("levelCheck", {})
        if self.welcome_sample:
            sample_check = server.campaign_level_check("Mausoleum of the Praetor", 10, 10)
            self._update_metrics({}, sample_check)
        elif not self.showing_objective_bar:
            self._update_metrics(state, level_check)
        self._style_tabs()
        boss_from_lookup = section == "boss" and self.boss_return_section == "lookup"
        lookup_route = section == "lookup" and self.lookup_campaign_result
        book = self.campaign_book_open
        if section == "lookup":
            index = campaign_index(state.get("routeClues", ()))
        if lookup_route:
            act, area = self.lookup_choice or ("", "")
            if area not in index.get(act, {}):
                fallback_act = next(iter(index))
                act, area = next(((act, zone_key(zone)) for act, areas in index.items() if zone_key(zone) in areas),
                                 (fallback_act, next(iter(index[fallback_act]))))
                self.lookup_choice = act, area
            zone = index[act][area]
        if self.showing_atlas:
            if not self.endgame.winfo_manager():
                self.route_scroll.pack_forget()
                self.route.pack_forget()
                self.route_footer.pack_forget()
                self.endgame.pack(fill="both", expand=True)
                self.endgame.lead_gap = 0
                self.wheel_remainder = 0
            # Below the search bar the Atlas tabs keep the block gap that separates everything under them.
            lead = (max(0, self.endgame.block_gap - self.layout.px(3))
                    if self.lookup_bar.winfo_manager() and self.endgame.embedded_navigation else 0)
            if getattr(self.endgame, "lead_gap", None) != lead:
                self.endgame.lead_gap = lead
                self.endgame.pack_configure(pady=(lead, 0))
            if not self.lookup_bar.winfo_manager() or self.atlas_favorite is not None:
                if not self.atlas_controls.winfo_manager():
                    self.atlas_controls.pack(fill="x", padx=self.layout.px(6), before=self.endgame)
                self.atlas_back.configure(text="← Back" if self.app.language == "en" else "← Zurück",
                                          **self._button_colors())
                self._style_home_button(self.atlas_home)
                self.atlas_controls.reflow()
            else:
                self.atlas_controls.pack_forget()
            encounter = state.get("bossEncounter") or {}
            self.endgame.set_encounter(encounter if encounter.get("phase") == "endgame" else None)
            checks = self.app.checklist if self.app.checklist_enabled else None
            # The Atlas opens short in every profile; each block explains in detail on request.
            self.endgame.display(self.guide_mode, checks, default_compact=True)
            if self.atlas_favorite is not None:
                tab = self.endgame.tab
                path, label = ("menu", "endgame"), "Endgame"
                if tab in ATLAS_TABS and tab != "progression":
                    path, label = ("atlas", "menu", tab), display_label(ATLAS_TABS[tab][0], self.display_language)
                self.update_favorite_button(self.atlas_favorite, path, label)
            self._schedule_targets()
            return
        if self.endgame.winfo_manager():
            self.atlas_controls.pack_forget()
            self.endgame.pack_forget()
            self.route.pack(fill="x")
            self.wheel_remainder = 0

        uses_route = section not in {"lookup", "endgame"} or lookup_route
        matches = area_clues(state, zone) if uses_route else ()
        bosses = self.companion.bosses_here(zone) if uses_route else ()
        tracked = checks["checked"] if self.app.checklist_enabled and section != "lookup" else {}
        goal = next_objective({} if section == "lookup" else progress, matches, bosses, tracked) if uses_route else None
        level = level_check.get("characterLevel") or max(1, int(progress.get("level", 1) or 1))
        respec_level = min(100, max(1, level))
        showing_respec = section == "lookup" and self.lookup_entry and self.lookup_entry.target == "respec"
        build = self.companion.current_build() if section == "build" else None
        build_campaign_section = ""
        if build and any(stage.get("guide_section") for stage in build["stages"]):
            location = server.get_location_status()
            if (location.get("enabled") and location.get("status") in {"detected", "last_log_entry"}
                    and not location["atlasLocation"]["kind"]):
                build_campaign_section = area_segment(location.get("area_id") or "") or ""
        stage = self.companion.stage_for_level(build, level, build_campaign_section) if build else None
        build_phase_mode = self.companion.automatic_stage(build, level, build_campaign_section)[1] if build else None
        market = None
        if section == "lookup" and self.lookup_category == "market" and self.market_type:
            online = self.app.website_enabled
            load_online = online and not self.content_hidden and self.window.winfo_ismapped()
            market = self._market_view(online=load_online)
        article_uses_mode = self.lookup_category == "lexicon" and self.lookup_entry is not None
        reader_mode = self.guide_mode if section != "lookup" or lookup_route or article_uses_mode else None
        if section in {"quest", "boss"} or self.objective_details == "Boss-Guide":
            reader_mode = self.view_mode
        if book and lookup_route:
            reader_mode = "basis"
        key = (section, zone if uses_route else "", reader_mode, self.app.language, self.app.font_style, goal, matches,
               live_tracker, self._focus_undo_id(live_tracker) if live_tracker else None,
               self.live_tracker_section, self.live_tracker_compact_override, self.objective_details,
               (build["id"], stage["id"], build_phase_mode) if build else None,
               self.companion.boss_id if section == "boss" else None,
               self.endgame_page if section == "endgame" else None,
               checks if (book and lookup_route or
                          self.app.checklist_enabled and (section in {"quest", "boss", "build"} or lookup_route))
               else None,
               (self.lookup_choice, self.lookup_category, self.lookup_query, self.lookup_entry, self.lookup_page,
                self.lookup_campaign_result, self.lookup_subcategory, self.lookup_faq_overview)
               if section == "lookup" else None, self.welcome_sample, index if book and not lookup_route else None,
               respec_level if showing_respec and "level" not in self.app.respec_values else None,
               id(self.app.website_lexicon()), self.app.tooltips_enabled,
               (market[1:], online, self.market_type, self.market_league, self.market_unit, self.market_query,
                self.market_show_all)
               if market is not None else None)
        if (not force and market is not None and key != self.last_content and self._market_switch_only(key)
                and callable(getattr(self.route_rows, "retarget_market", None))):
            # League and price currency only restyle their tiles and replace the price list.
            self.route_rows.retarget_market(market)
            self.last_content = key
            self.route_layout_delay = self._menu_layout_delay()
            self._refit_route()
        elif force or key != self.last_content:
            if self.route_layout_delay and self.measuring is not None:
                self.window.after_cancel(self.measuring)
                self.measuring = None
            # A newer page replaces one that is still being arranged.
            self._cancel_route_stage()
            self.route_layout_delay = self._menu_layout_delay()
            if section == "build" and self.route_layout_delay:
                self.route_layout_delay = BUILD_LAYOUT_SETTLE_MS
            scroll = self.route_canvas.yview()[0] if self.last_content and key[:3] == self.last_content[:3] else 0
            if self.restore_route_scroll is not None:
                scroll = self.restore_route_scroll
            old_rows, old_links = self.route_rows, self.route_links
            home = (section == "lookup" and not lookup_route and self.lookup_category == "all"
                    and not self.lookup_query and self.lookup_entry is None)
            cached_home = self.lookup_home_view
            home_style = None
            if home:
                home_style = (self.app.language, self.app.font_style, self.theme, self.hud_bg, self.color_intensity,
                              self.card_background, self.layout.dpi, self.layout.scale, bool(self.app.color_key),
                              self.allows("campaign_tools"), self.app.second_monitor_mode,
                              self.desktop_mode and self.allows("endgame"))
            reuse_home = home and cached_home is not None and cached_home[0] == home_style
            if reuse_home:
                self.route_rows = cached_home[1]
            else:
                self.route_rows = tk.Frame(self.route_canvas, bg=self.hud_bg)
                self.route_rows.bind("<Configure>", self._refit_route)
            self.route_links = tk.Frame(self.route_footer, bg=self.hud_bg)
            self.route_links.bind("<Configure>", self._refit_route)
            self.objective_return = None
            # Individual tools can replace Back for their own subpages while rendering.
            self.lookup_back.configure(command=self._search_back)
            if section == "welcome":
                self._render_welcome_sample()
            elif section in {"boss", "build"}:
                if section == "boss":
                    english = self.app.language == "en"
                    if not boss_from_lookup:
                        label = "← Back" if english else "← Zurück"
                        self.small_button(self.route_rows, label, self._close_boss).pack(anchor="w", pady=(0, 4))
                        path, name = self._boss_favorite()
                        self._favorite_heading(self.route_rows, path, name)
                self.companion.render(self.route_rows, section, self.guide_mode, level, campaign_section=build_campaign_section)
                if section == "boss" and self.boss_return_section == "quest":
                    for boss in self.companion.bosses_here(zone):
                        if boss["id"] != self.companion.boss_id:
                            self._boss_link(boss)
            elif section == "lookup" and not lookup_route:
                if not reuse_home:
                    self._render_lookup(state, index, respec_level, market)
            elif isinstance(self.objective_details, str) and section == "quest":
                self._render_tracker_sections(matches, bosses, goal, zone, heading=self.objective_details, view=live_tracker)
            elif live_tracker and self.view_mode == "focus" and not self.showing_objective_bar:
                self._render_live_tracker(live_tracker, matches, bosses, goal, zone)
            else:
                if section == "quest":
                    self._favorite_heading(self.route_rows, ("menu", "quest"), HUD_TABS["quest"][self.app.language == "en"])
                if lookup_route:
                    self.pack_message(self.route_rows, title if zone_key(zone) == zone_key(progress.get("currentAct", "")) else
                                      CATALOG.get("areas", {}).get(area, {}).get(self.display_language, zone),
                                      tone="gold")
                self._route_rows(matches, bosses, goal, zone, mode=reader_mode if book else None,
                                 town_view=None if self.showing_objective_bar else town_view)
                self.render_town_tips()
                if (book or section == "quest" and self.app.checklist_enabled) and not self.structured_guide:
                    show_checklist(self, state, zone, matches, bosses, checks, integrated=self.integrated_tasks)
                self.finish_sections()
                if zone:
                    client_id = next((ident for ident, name in server.CLIENT_AREA_IDS.items()
                                      if zone_key(name) == zone_key(zone)), None)
                    if client_id:
                        note = guide_edit("areaNotes", client_id, self.guide_mode)
                        text = note.get(self.app.language)
                        if text:
                            self.pack_task(self.route_rows, text, hud_check_id("area-note", client_id), marker=True,
                                           **self.editor_markup(note))
                if "Boss-Guide" in self.app.prefs.get("hidden_sections", []):
                    for child in self.route_links.winfo_children():
                        child.destroy()
            if (self.showing_objective_bar and self.objective_details and
                    (self.objective_return is None or not self.objective_return.master.master.winfo_manager())):
                children = self.route_rows.pack_slaves()
                header, body = self.guide_card(self.route_rows, "gameplay_title",
                                               close_action=self._toggle_objective_details)
                header.configure(text="Route", state="disabled", takefocus=False, cursor="arrow",
                                 disabledforeground=header.cget("fg"))
                self.objective_return = header.section_close
                if children:
                    body.master.pack_configure(before=children[0])
            if home and not reuse_home:
                self.lookup_home_view = (home_style, self.route_rows)
            old_links.destroy()
            self._sync_route_footer()
            # The page on screen stays until its replacement is shown; other replaced pages go now.
            if old_rows is not self.route_rows:
                self._retire_route_frame(old_rows)
            if home and not reuse_home and cached_home is not None:
                self._retire_route_frame(cached_home[1])
            self.last_content = key
            if (self.route_layout_delay and not reuse_home and self.route_rows is not self.shown_rows
                    and self._route_showing() and self._route_width() > 1):
                self._stage_route_rows(scroll)
            else:
                self._show_route_rows(scroll)
        elif market is not None and self.route_rows.update_market_results(market[0]):
            self.route_layout_delay = self._menu_layout_delay()
            self._refit_route()
        self._schedule_targets()

    def _sync_objective_bar(self):
        show = self.showing_objective_bar
        layout = self.layout
        switching_mode = self.vertical_hud != layout.top_bar
        switching_edge = layout.top_bar_edge != self.app.top_bar_edge
        redraw = switching_mode or (self.vertical_hud and switching_edge) or (
            self.vertical_hud and bool(self.objective_bar.winfo_manager()) != (show and not self.content_hidden))
        redraw |= bool(self.vertical_reader_close.winfo_manager()) != self.showing_vertical_reader_close
        if switching_edge:
            layout.set_top_bar_edge(self.app.top_bar_edge)
        if layout.has_geometry and switching_mode:
            layout.set_top_bar(self.vertical_hud, layout.px(VERTICAL_HUD_MIN_HEIGHT))
            self._sync_shell_anchor()
            if not self.vertical_hud and self.content_hidden:
                self.expanded_height = layout.expanded_height
            self._layout_controls()
        if switching_mode or switching_edge:
            self._place_hud_rows()
        if show:
            for widget in (self.atlas_controls, self.endgame):
                widget.pack_forget()
            if not self.notes_open and self.objective_details:
                if not self.route.winfo_manager():
                    self.route.pack(fill="x")
            elif self.route.winfo_manager():
                for widget in (self.route, self.route_scroll):
                    widget.pack_forget()
                self.last_content = None
            if self.telemetry.winfo_manager():
                self.telemetry.grid_remove()
        elif not self.route.winfo_manager() and not self.endgame.winfo_manager() and not self.notes_open:
            self.objective_bar.place_forget()
            self.route.pack(fill="x")
            self.last_content = None
        if not show:
            self.objective_bar.place_forget()
            self.objective_actions.place_forget()
        self._sync_route_footer()
        if redraw and self.header.winfo_ismapped():
            self._draw_header()

    def _toggle_objective_details(self):
        if self._act_one_focus_topic() and self.live_tracker_section:
            self._toggle_tracker_section(self.live_tracker_section)
            return
        self.objective_details = False
        self.live_tracker_compact_override = None
        self.refresh_guide()

    def _show_objective_topic(self, heading):
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        if heading == "Boss-Guide":
            zone = self.app.state.get("progress", {}).get("currentAct", "")
            if bosses := self.companion.bosses_here(zone):
                self._show_area_boss(bosses, self.objective_check)
            return
        if self._act_one_focus_topic() and heading in self.objective_topics:
            self._toggle_tracker_section(heading)
            return
        detail = heading if heading in self.objective_topics else True
        self.objective_details = False if self.objective_details == detail else detail
        self.live_tracker_compact_override = None
        self.refresh_guide()

    def _confirm_objective(self):
        if not self.objective_check:
            return
        if self.view_mode == "focus" or self.objective_town_view:
            self._confirm_live_tracker_step(self.objective_check)
        elif self.app.check_item(self.objective_check, True, live_tracker=True):
            self.refresh_guide()

    def _undo_objective(self):
        if self.objective_previous_check:
            self._restore_live_tracker_step(self.objective_previous_check)

    def _act_one_focus_topic(self):
        return (self.view_mode == "focus" and self.live_tracker_context
                and act_one_focus_area(self.live_tracker_context[0]))

    def _choose_focus_alternate(self, token):
        if token:
            self.live_tracker_alternate = token
            self.refresh_guide()

    def _objective_step(self, state, zone, view):
        if view:
            return view.current, view.check_id
        language = self.display_language
        checks = self.app.checklist["checked"]
        matches = area_clues(state, zone)
        diagram_id = campaign_layout_id(CATALOG, zone, matches)
        diagram = CATALOG.get("areaLayouts", {}).get(diagram_id, {})
        if diagram.get("sections"):
            for section, _, lines in campaign_section_rows(diagram, "veteran"):
                if section["heading"] in {"Layout", "Quest", "Questbelohnungen", "Permanenter Bonus"}:
                    for line in lines:
                        task = line.get("checkId")
                        if line.get(language) and task and not checks.get(task):
                            return line[language], task
        else:
            bosses = self.companion.bosses_here(zone)
            text = next_objective(state.get("progress", {}), matches, bosses, checks)
            clue = next((item for item in matches if item.get("cue") == text), None)
            if clue:
                localized = CATALOG.get("routes", {}).get(clue["id"], {}).get(language, {}).get("cue", text)
                return guide_edit("routeEdits", clue["id"], "cue").get(language, localized), None
            if text:
                return ui_text(text, language), None
        if not zone:
            return ui_text("Starte PoE2 und betrete ein Gebiet.", language), None
        return ("Open the area guide." if language == "en" else "Öffne die Route für den Gebietsführer."), None

    def _render_objective_bar(self, state, zone, view, *, town_view=False):
        text, self.objective_check = self._objective_step(state, zone, view)
        self.objective_town_view = town_view
        self.objective_previous_check = self._focus_undo_id(view) if self.view_mode == "focus" or town_view else None
        english = self.display_language == "en"
        px = self.layout.px
        surface = self.card_surface
        self.objective_bar.configure(bg=surface, padx=px(OBJECTIVE_INSET), pady=px(2))
        self.objective_text.configure(text=text, bg=surface, fg=self.theme.text)
        self._update_objective_level(state, surface)
        matches = area_clues(state, zone)
        xp_tip = campaign_focus_xp_tip(CATALOG, zone, matches, view.check_id, self.display_language) if view else ""
        if xp_tip:
            self.objective_xp_tip.configure(text=xp_tip, bg=surface, fg=self.section_color(MUTED),
                                             font=self.ui_font(10))
            self.objective_xp_tip.grid(row=2, column=0, sticky="ew")
        else:
            self.objective_xp_tip.grid_remove()
        detail = self.objective_focus_detail
        self.objective_alternate_token = view.alternate if view and self.view_mode == "focus" else None
        if view and act_one_focus_area(zone) and (view.following or view.note):
            key = (view.following, view.note, view.note_kind, self.display_language, surface, self.app.font_style, self.theme,
                   self.layout.dpi, self.layout.scale, self.color_intensity, self.app.tooltips_enabled)
            if key != self.objective_focus_detail_key:
                for child in detail.winfo_children():
                    child.destroy()
                detail.configure(bg=surface)
                detail.guide_card_color = surface
                self._pack_focus_detail(detail, view)
                self.objective_focus_detail_key = key
            detail.grid(row=3, column=0, columnspan=2, sticky="ew")
        else:
            detail.grid_remove()
        bosses = self.companion.bosses_here(zone)
        goal = next_objective(state.get("progress", {}), matches, bosses, self.app.checklist["checked"])
        key = (zone, matches, bosses, bool(goal), self.display_language, self.guide_mode)
        if key != self.objective_topics_key:
            self.objective_topics = self._render_tracker_sections(matches, bosses, goal, zone, heading="")
            if bosses:
                self.objective_topics["Boss-Guide"] = "danger"
            self.objective_topics_key = key
        if isinstance(self.objective_details, str) and self.objective_details not in self.objective_topics:
            if self._act_one_focus_topic():
                self.live_tracker_section = ""
            self.objective_details = False
            self._sync_objective_bar()
        self._style_objective_actions(english)
        self._draw_header()
        self._fit_objective_bar()
        self._schedule_targets()

    def _style_objective_actions(self, english):
        px, theme = self.layout.px, self.theme
        actions = []
        if self.objective_check:
            actions.append((self.objective_done, "Done" if english else "Erledigt", "checkbox", theme.text))
        if self.objective_previous_check:
            actions.append((self.objective_undo, "Undo step" if english else "Schritt zurück", "refresh", theme.text))
        if self.objective_alternate_token:
            actions.append((self.objective_alternate, "Other task" if english else "Andere Aufgabe", "refresh", theme.text))
        topics = {"Layout": "info", **self.objective_topics}
        for heading, tone in topics.items():
            if heading in self.objective_topic_buttons:
                de, en, icon = TRACKER_TOPICS[heading]
                actions.append((self.objective_topic_buttons[heading], en if english else de, icon,
                                self.guide_section_accent(tone)))
        width = self.objective_actions.winfo_width()
        points = 10 if width >= px(420) else min(10, round(1100 / self.layout.scale))
        font = self.ui_font(points, "bold")
        icon_size = min(self._icon_pixels(15), px(18))
        padding = px(3)
        tile_widths = [font.measure(label) + icon_size + 2 * padding + px(5) for _, label, _, _ in actions]
        for columns in range(len(actions), 0, -1):
            column_widths = [max(tile_widths[column::columns]) for column in range(columns)]
            if sum(column_widths) <= width:
                break
        active = {button for button, *_ in actions}
        for button in self.objective_actions.winfo_children():
            if button not in active:
                button.grid_remove()
        for column in range(len(self.objective_actions.winfo_children())):
            self.objective_actions.columnconfigure(column, weight=int(column < columns),
                                                   minsize=column_widths[column] if column < columns else 0)
        for index, (button, label, icon, ink) in enumerate(actions):
            selected = (button is self.objective_route and self.objective_details is True
                        or button is self.objective_topic_buttons.get(self.objective_details))
            tint = mix_color(theme.control, ink, .24 if selected else .12)
            button.guide_backdrop_color = tint
            button.configure(text=label, font=font, compound="left", anchor="w",
                             padx=padding, pady=px(1), fg=ink, activeforeground=ink,
                             bg=self._card_surface(tint), activebackground=self._card_surface(mix_color(tint, ink, .15)),
                             bd=0, highlightthickness=1, highlightbackground=ink if selected else mix_color(theme.control, ink, .32),
                             highlightcolor=ink, relief="flat", overrelief="flat")
            self._set_hud_icon(button, icon, icon_size, ink)
            row, column = divmod(index, columns)
            button.grid(row=row, column=column, sticky="nsew")

    def _fit_objective_bar(self, event=None):
        if self.objective_fit_job is None and self.layout.top_bar and not self.app.closed:
            self.objective_fit_job = self.window.after_idle(self._apply_objective_fit)

    def _apply_objective_fit(self):
        self.objective_fit_job = None
        if not self.layout.top_bar or not self.header.winfo_viewable():
            return
        if self.header.winfo_width() != self.shell.winfo_width():
            self.header.grid_configure(sticky="ew")
        px = self.layout.px
        if self.content_hidden or not self.showing_objective_bar:
            row_height = self._objective_header_rail_height() + px(2)
            self._size_objective_header(row_height)
            return
        self._style_objective_actions(self.display_language == "en")
        self._update_objective_level(self.app.state, self.card_surface)
        points = 12 if self.objective_bar.winfo_width() >= px(420) else min(11, round(1180 / self.layout.scale))
        font = self.ui_font(points, "bold")
        if self.objective_text.cget("font") != str(font):
            self.objective_text.configure(font=font)
        wrap = max(1, self.objective_bar.winfo_width() - 2 * px(OBJECTIVE_INSET))
        if self.objective_text.winfo_pixels(self.objective_text.cget("wraplength")) != wrap:
            self.objective_text.configure(wraplength=wrap)
            self.objective_xp_tip.configure(wraplength=wrap)
        self._size_objective_header(self.objective_bar.winfo_reqheight())

    def _size_objective_header(self, row_height):
        px = self.layout.px
        actions_height = self.objective_actions.winfo_reqheight() if self.showing_objective_bar and not self.content_hidden else 0
        layout = self.layout
        padding = 2 * px(VERTICAL_SHELL_PADDING)
        search_height = self.lookup_bar.winfo_reqheight() + px(3) if self.lookup_bar.winfo_manager() else 0
        book_height = self._campaign_book_height()
        lower_metrics = (self.telemetry.winfo_reqheight()
                         if self.vertical_hud_at_bottom and self.telemetry.winfo_manager() else 0)
        changed_minimum = False
        if not self.content_hidden:
            rail_height = self._objective_header_rail_height()
            if self.navigation.winfo_manager() == "place":
                rail_height = max(rail_height, self.navigation.winfo_reqheight())
            natural_height = max(rail_height, row_height + actions_height) + padding + search_height + book_height
            changed_minimum = natural_height != layout.top_bar_content_height
            layout.top_bar_content_height = natural_height
            row_height = max(row_height, layout.top_bar_height - actions_height - padding - search_height - book_height)
        header_height = row_height + actions_height
        self.header_menu.place_configure(height=header_height)
        has_visibility = self.quick_visibility.winfo_manager() == "place"
        top_height = header_height // 2 if has_visibility else header_height
        self.quick_settings.place_configure(height=top_height)
        if has_visibility:
            self.quick_visibility.place_configure(y=top_height, height=header_height - top_height)
        if self.speedrun_clock.winfo_manager() == "place":
            clock_height = self.speedrun_clock.winfo_reqheight()
            clock_gap = px(2)
            title_height = self.area_title.winfo_reqheight()
            title_center = (header_height - clock_height - clock_gap) // 2
            self.area_title.place_configure(y=title_center)
            self.speedrun_clock.place_configure(y=title_center + (title_height + 1) // 2 + clock_gap)
        else:
            self.area_title.place_configure(y=header_height // 2)
        if not self.content_hidden and self.showing_objective_bar:
            self.objective_bar.place_configure(y=actions_height if self.vertical_hud_at_bottom else 0, height=row_height)
            self.objective_actions.place_configure(y=0 if self.vertical_hud_at_bottom else row_height)
        if self.navigation.winfo_manager() == "place":
            self.navigation.place_configure(y=0, height=header_height)
        if int(self.header.cget("height")) != header_height:
            self.header.configure(height=header_height)
        height = header_height + padding + search_height + lower_metrics + book_height
        if self.feedback.winfo_manager():
            height += self.feedback.winfo_reqheight() + 3
        if self.notes_open and not self.content_hidden:
            height += px(170)
        elif not self.content_hidden and (self.objective_details or not self.showing_objective_bar):
            height = max(layout.height, min(layout.top_bar_available_height(), height + self._objective_detail_space()))
            self._refit_route()
        if self.content_hidden:
            self.layout.collapsed_height = height
        if height != self.layout.height:
            self.layout.place(self.layout.x, self.layout.y, self.layout.width, height)
        if changed_minimum and self.app.settings_open() and hasattr(self.app.settings, "sync_hud_dimensions"):
            self.app.settings.sync_hud_dimensions()

    def _objective_detail_space(self):
        return self.route_scroll.winfo_reqheight() + self.layout.px(34)

    def _objective_header_rail_height(self):
        visibility_height = self.quick_visibility.winfo_reqheight() if self.quick_visibility.winfo_manager() else 0
        settings_height = self.quick_settings.winfo_reqheight()
        rail_height = 2 * max(settings_height, visibility_height) if visibility_height else settings_height
        title_height = self.area_title.winfo_reqheight()
        if self.speedrun_clock.winfo_manager() == "place":
            title_height += self.speedrun_clock.winfo_reqheight() + self.layout.px(2)
        return max(rail_height, title_height)

    def _toggle_tracker_section(self, heading):
        closed = self.live_tracker_section == heading
        if heading == "Tipps" and self.live_tracker_context:
            town_id = self._town_tip_id(self.live_tracker_context[0])
            if town_id is not None:
                self._remember_town_tips(town_id, closed)
        self.live_tracker_section = "" if closed else heading
        self.live_tracker_compact_override = None
        self.refresh_guide()

    def _tracker_detail_action(self, compact):
        return detail_action(compact, self.display_language, lambda: self._toggle_tracker_detail(compact))

    def _toggle_tracker_detail(self, compact):
        self.live_tracker_compact_override = not compact
        self.update(self.app.state)

    def _render_tracker_sections(self, matches, bosses, goal, zone, *, heading=None, view=None):
        heading = self.live_tracker_section if heading is None else heading
        compact_text, detailed_text = {}, {}
        compact_sections, detailed_sections = {}, {}
        for mode, sections, copy in (("veteran", compact_sections, compact_text),
                                     ("basis", detailed_sections, detailed_text)):
            self._route_rows(matches, bosses, goal, zone, tracker_sections=sections, mode=mode, tracker_copy=copy)
            self.render_town_tips()
        sections = compact_sections | {key: tone for key, tone in detailed_sections.items()
                                       if key not in compact_sections}
        if heading in sections:
            default_compact = self.default_focus_compact if self.view_mode == "focus" else self.guide_mode == "veteran"
            if self.live_tracker_compact_override is not None:
                default_compact = self.live_tracker_compact_override
            compact, can_switch = detail_variant(compact_text.get(heading), detailed_text.get(heading),
                                                 default_compact=default_compact, overrides={}, key=heading)
            action = self._tracker_detail_action(compact) if can_switch else None
            self._route_rows(matches, bosses, goal, zone, tracker_sections={}, tracker_heading=heading,
                             mode="veteran" if compact else "basis", tracker_action=action, tracker_view=view)
            self.render_town_tips()
            self.finish_sections()
        return sections

    def _clear_live_tracker_feedback(self):
        if self.live_tracker_feedback_job is not None:
            self.window.after_cancel(self.live_tracker_feedback_job)
            self.live_tracker_feedback_job = None
        if self.live_tracker_feedback_check is not None:
            self.live_tracker_feedback_check = None
            self.live_tracker_feedback.set("")

    def _confirm_live_tracker_step(self, check_id):
        if not self.app.check_item(check_id, True, live_tracker=True):
            return

        def expire():
            self.live_tracker_feedback_job = None
            self._clear_live_tracker_feedback()

        self._clear_live_tracker_feedback()
        self.focus_confirmations.append(check_id)
        if self.focus_confirmation_context and act_one_focus_area(self.focus_confirmation_context[0]):
            history = self.focus_run_history.setdefault(self.focus_confirmation_context[1:], {})
            history.pop(check_id, None)
            history[check_id] = self.app.state.get("progress", {}).get("currentAct", "")
        self.live_tracker_feedback_check = check_id
        self.refresh_guide()
        if self.live_tracker_feedback_check is not None:
            self.live_tracker_feedback_job = self.window.after(LIVE_TRACKER_FEEDBACK_MS, expire)

    def _restore_live_tracker_step(self, check_id):
        context = self.focus_confirmation_context
        previous_area = self.focus_run_history.get(context[1:], {}).get(check_id) if context else None
        different_area = previous_area and focus_zone_key(previous_area) != context[0]
        if self.app.check_item(check_id, False, live_tracker=True):
            if context and context[0] == "hunting grounds" and not different_area:
                self.live_tracker_alternate = check_id
            self._clear_live_tracker_feedback()
            self.refresh_guide()
            if different_area:
                area = area_label(previous_area, self.display_language)
                self.flash(f"Task reopened · {area}" if self.display_language == "en"
                           else f"Aufgabe wieder offen · {area}")

    def _focus_undo_id(self, view):
        if self.focus_confirmations:
            return self.focus_confirmations[-1]
        context = self.focus_confirmation_context
        if view and context and act_one_focus_area(context[0]):
            if history := self.focus_run_history.get(context[1:]):
                return next(reversed(history))
        return view.previous_check_id if view else None

    def guide_topic_grid(self, parent, *, responsive=False, inset=4):
        px = self.layout.px
        topics = tk.Frame(parent, bg=self.hud_bg, width=1)
        topics.guide_backdrop_tiles = []
        topics.pack(fill="x", padx=px(inset) if inset else 0, pady=(0, px(4)))
        topics.columnconfigure((0, 1), weight=1, uniform="guide_topics")
        if responsive:
            columns = 2
            minimum = self.layout.content_px(190 * self.layout.scale / 100)

            def fit(event):
                nonlocal columns
                tiles = topics.winfo_children()
                count = max(2, min(4, len(tiles), event.width // max(1, minimum)))
                if columns == count:
                    return
                for column in range(max(columns, count)):
                    active = column < count
                    topics.columnconfigure(column, weight=int(active), uniform="guide_topics" if active else "")
                for index, tile in enumerate(tiles):
                    row, column = divmod(index, count)
                    tile.grid_configure(row=row, column=column,
                                        padx=(px(4) if column else 0, px(4) if column < count - 1 else 0))
                for row in range((len(tiles) + 1) // 2):
                    active = row * count < len(tiles)
                    topics.rowconfigure(row, weight=int(active), uniform="guide_topics" if active else "")
                columns = count

            topics.bind("<Configure>", fit)
        return topics

    def build_guide_font(self, points, weight="normal", *, heading=False):
        return (self.title_font if heading else self.ui_font)(points, weight)

    def build_guide_button(self, parent, label, command, *, selected=False, outlined=False):
        theme = self.theme
        surface = theme.field_color if selected else theme.control
        fill = self._card_surface(surface)
        border = theme.accent if selected else theme.edge
        shell = None
        if outlined:
            px = self.layout.px
            if selected:
                surface = mix_color(theme.active, theme.accent, .20)
            shell = self.card_shell(parent, fill=surface, border=border, radius=px(4), inset=px(2), border_inset=0)
            fill = shell.fill
        button = self.small_button(shell.body if shell else parent, label, command)
        hover = self._card_surface(mix_color(surface, theme.text, .07) if outlined else theme.field_color)
        button.configure(bg=fill, activebackground=hover,
                         fg=theme.text, activeforeground=theme.text, disabledforeground=theme.accent,
                         highlightbackground=border, highlightthickness=0 if outlined else 1,
                         highlightcolor=theme.accent, bd=0, relief="flat", overrelief="flat")
        if shell:
            button.pack(fill="both", expand=True)
            button.guide_surface = shell
            shell.activate(button)
        else:
            if not hasattr(parent, "guide_backdrop_tiles"):
                parent.guide_backdrop_tiles = []
            parent.guide_backdrop_tiles.append((button, surface))
        return button

    def build_phase_arrow(self, parent, label, icon, available, command):
        theme, px = self.theme, self.layout.px
        shell = self.card_shell(parent, fill=theme.control, border=theme.edge,
                               radius=px(4), inset=px(2), border_inset=0)
        style_name = "BuildPhaseArrow.TButton"
        style = ttk.Style(shell)
        style.layout(style_name, [("Button.label", {"sticky": "nswe"})])
        style.configure(style_name, background=shell.fill, padding=0)
        style.map(style_name, background=[("disabled", shell.fill), ("pressed", shell.fill), ("active", shell.fill)])
        button = ttk.Button(shell.body, text=label, command=command, style=style_name, width=0,
                            takefocus=available, state="normal" if available else "disabled")
        ink = theme.text if available else mix_color(theme.text, theme.control, .55)
        self._set_hud_icon(button, icon, self._icon_pixels(16), ink)
        image = button.hud_icon
        button.configure(compound="image", image=(image, "disabled", image))
        button.pack(fill="both", expand=True)
        button.guide_surface = shell
        shell.activate(button, focus_color=theme.accent)
        cursor = "hand2" if available else "arrow"
        shell.configure(cursor=cursor)
        button.configure(cursor=cursor)
        return button

    def guide_topic_button(self, parent, label, icon, tone, command, *, index, selected=False, short_label="", artwork=""):
        px = self.layout.px
        color = self.guide_section_accent(tone)
        if tone == "build":
            button = self.build_guide_button(parent, label, command, selected=selected, outlined=True)
            if self.app.card_accents in {"cards", "both"}:
                color = BUILD_TOPIC_ACCENTS.get(icon, self.theme.accent)
        else:
            control = self.theme.control
            tint = mix_color(control, color, .27 if selected else .12)
            button = self.small_button(parent, label, command)
            button.configure(fg=color, activeforeground=color, bg=self._card_surface(tint),
                             activebackground=self._card_surface(mix_color(control, color, .22)),
                             highlightbackground=color if selected else mix_color(control, color, .32),
                             disabledforeground=color, relief="flat", overrelief="flat")
            parent.guide_backdrop_tiles.append((button, tint))
        build = tone == "build"
        padding = self.layout.content_px(7)
        font = self.build_guide_font(11, "bold") if build else self.ui_font(10, "bold")
        if build:
            # A shorter caption must not change the grid width that selected it.
            button.configure(width=1)
        button.configure(font=font, compound="left", anchor="w",
                         padx=padding, pady=px(7 if self.desktop_mode else 5),
                         state="disabled" if self.welcome_sample else "normal")
        size = (26 if artwork else 21) if build else (20 if artwork else 16)
        self._set_hud_icon(button, icon, self._icon_pixels(size), color, artwork=artwork)
        if short_label:
            chrome = self._lookup_label_chrome(button, padding)
            minimum = font.measure(label) + chrome
            compact = self.build_guide_font(9, "bold") if build else font

            def fit(event):
                caption = label if event.width >= minimum else short_label
                fitted_font = font if font.measure(caption) + chrome <= event.width else compact
                if button.cget("text") != caption or str(button.cget("font")) != str(fitted_font):
                    button.configure(text=caption, font=fitted_font)

            button.bind("<Configure>", fit, add="+")
        row, column = divmod(index, 2)
        gap = px(4)
        parent.rowconfigure(row, weight=1, uniform="guide_topics")
        cell = button.guide_surface if build else button
        cell.grid(row=row, column=column, sticky="nsew",
                  padx=(gap, 0) if column else (0, gap), pady=(0, gap))
        return button

    def guide_now_card(self, parent, heading, *, tone="gold", progress=""):
        px = self.layout.px
        theme = self.theme
        card_surface = self.card_surface
        build = tone == "build"
        if build:
            outline = self.card_shell(parent, fill=theme.control, border=theme.edge,
                                      radius=px(5), inset=px(10), border_inset=0)
            card = outline.body
            card_surface = outline.fill
        else:
            card = outline = tk.Frame(parent, bg=card_surface, padx=px(7), pady=px(5))
            outline.guide_card = True
            outline.guide_backdrop_color = theme.control
        card.guide_now_tone = tone
        card.guide_card_color = card_surface
        outline.pack(fill="x", pady=(0, px(9 if build else 6)))
        header = tk.Frame(card, bg=card_surface)
        header.guide_card_color = card_surface
        header.pack(fill="x")
        if progress:
            font = self.build_guide_font if build else self.ui_font
            title = tk.Label(header, text=heading, bg=card_surface, fg=theme.accent,
                             font=font(11 if build else 10, "bold"), padx=px(4), pady=px(2))
            count = tk.Label(header, text=progress, bg=card_surface, fg=mix_color(theme.text, theme.control, .19),
                             font=font(10 if build else 9), padx=px(4), pady=px(2), justify="left")
            rule = tk.Frame(header, bg=theme.edge, width=px(1), height=px(15 if build else 12))
            title.grid(row=0, column=0, sticky="w")
            count.grid(row=0, column=2, sticky="w")
            header.columnconfigure(2, weight=1)
            minimum = title.winfo_reqwidth() + count.winfo_reqwidth() + px(7)

            def fit_progress(event):
                if event.width >= minimum:
                    rule.grid(row=0, column=1, padx=px(3))
                    count.grid_configure(row=0, column=2, columnspan=1)
                    count.configure(wraplength=0)
                else:
                    rule.grid_remove()
                    count.grid_configure(row=1, column=0, columnspan=3)
                    count.configure(wraplength=max(1, event.width - px(8)))

            header.bind("<Configure>", fit_progress)
        else:
            self.pack_message(header, heading, tone=tone, points=10,
                              font=self.build_guide_font(11, "bold") if build else None)
        return card, header

    def guide_now_actions(self, card, english, complete=None):
        px = self.layout.px
        theme = self.theme
        actions = tk.Frame(card, bg=card.guide_card_color)
        actions.pack(fill="x", pady=(px(6), px(2)))
        if complete:
            build = card.guide_now_tone == "build"
            color = theme.field_color if build else mix_color(theme.control, "#ffffff", .08)
            fill = self._card_surface(color)
            if build:
                outline = self.card_shell(actions, bg=card.guide_card_color, fill=color, border=theme.edge,
                                          radius=px(4), inset=px(2))
                fill = outline.fill
                outline.pack(fill="x")
            parent = outline.body if build else actions
            done = self.small_button(parent, "Done" if english else "Erledigt", complete)
            font = self.ui_font(11, "bold")
            done.configure(font=font, compound="left", anchor="w",
                           padx=px(9), pady=px(6 if build else 5), fg=theme.text, activeforeground=theme.text, bg=fill,
                           activebackground=self._card_surface(mix_color(color, "#ffffff", .1)),
                           highlightbackground=theme.edge, highlightthickness=0 if build else 1,
                           disabledforeground=theme.text,
                           state="disabled" if self.welcome_sample else "normal", relief="flat", overrelief="flat")
            self._set_hud_icon(done, "checkbox", self._icon_pixels(22 if build else 18), theme.text)
            done.pack(fill="x")
            if build:
                outline.activate(done)
            else:
                card.guide_backdrop_tiles = [(done, color)]
        return actions

    def _pack_focus_detail(self, parent, view):
        english = self.display_language == "en"
        if view.note:
            leads = {"bonus": ("Bonus", "success"), "optional": ("Optional", "optional")}
            lead, tone = leads.get(view.note_kind, ("", "muted"))
            self.pack_message(parent, view.note, tone="muted", points=10, lead=lead, lead_tone=tone)
        if view.following:
            self.pack_message(parent, view.following, tone="muted", points=10,
                              lead="Next" if english else "Danach", lead_tone="muted")

    def _render_now_card(self, view, matches, zone):
        english = self.display_language == "en"
        parent = self.route_rows
        px = self.layout.px
        card, header = self.guide_now_card(parent, "Now" if english else "Jetzt")
        feedback = tk.Label(header, textvariable=self.live_tracker_feedback, bg=card.guide_card_color,
                            fg=self.section_color(SUCCESS), font=self.ui_font(10, "bold"), padx=0, pady=0)
        feedback.place(relx=1, rely=.5, x=-px(3), anchor="e")
        self.pack_message(card, view.current, font=self.ui_font(13, "bold"), points=13)
        self._pack_focus_detail(card, view)
        if not self.welcome_sample:
            xp_tip = campaign_focus_xp_tip(CATALOG, zone, matches, view.check_id, self.display_language)
            if xp_tip:
                self.pack_message(card, xp_tip, tone="muted", points=10)

        previous_check = self._focus_undo_id(view)
        if view.check_id or previous_check or view.alternate:
            complete = (lambda: self._confirm_live_tracker_step(view.check_id)) if view.check_id else None
            actions = self.guide_now_actions(card, english, complete)
            if previous_check:
                undo = self.small_button(actions, "Back to previous task" if english else "Zurück zur letzten Aufgabe",
                                         lambda: self._restore_live_tracker_step(previous_check))
                undo.configure(padx=px(7), pady=px(5), bg=card.guide_card_color, activebackground=card.guide_card_color)
                undo.pack(anchor="w", pady=(px(4) if view.check_id else 0, 0))
            if view.alternate:
                alternative = self.small_button(actions, "Other task" if english else "Andere Aufgabe",
                                                lambda: self._choose_focus_alternate(view.alternate))
                alternative.pack(anchor="w", pady=(px(3), 0))

    def _render_live_tracker(self, view, matches, bosses, goal, zone):
        hidden = set() if self.welcome_sample else set(self.app.prefs.get("hidden_sections", ()))
        # The current objective comes from Layout and Quests; without both it would only spoil the area.
        # Hidden sections stay available as topics, they just never open by themselves.
        if not {"Layout", "Quest"} <= hidden:
            self._render_now_card(view, matches, zone)
        english = self.display_language == "en"
        topics = self.guide_topic_grid(self.route_rows, inset=0)
        if self.welcome_sample:
            sections = {"Layout": "info", "Quest": "quest", "Optionale Ziele": "optional", "Boss-Guide": "danger"}
        else:
            sections = self._render_tracker_sections(matches, bosses, goal, zone, view=view)
            if bosses:
                sections["Boss-Guide"] = "danger"
        if self.live_tracker_section not in sections:
            self.live_tracker_section = ""
            self.live_tracker_compact_override = None

        for index, (heading, tone) in enumerate(sections.items()):
            de, en, icon = TRACKER_TOPICS.get(heading, (heading, ui_text(heading, "en"), "detailed"))
            if heading == "Permanenter Bonus":
                de = en = "Bonus"
            action = (lambda: self._show_area_boss(bosses, view.check_id)) if heading == "Boss-Guide" else (
                lambda h=heading: self._toggle_tracker_section(h))
            self.guide_topic_button(topics, en if english else de, icon, tone, action, index=index,
                                    selected=heading == self.live_tracker_section)

    def _render_welcome_sample(self):
        language = self.display_language
        if self.view_mode == "focus":
            zone = "Mausoleum of the Praetor"
            self._render_live_tracker(focus_view(zone, {}, language), (), (), None, zone)
            return
        mode = self.guide_mode
        accents = self.welcome_sample.accents
        en, hybrid = language == "en", language == "hybrid"
        compact = mode == "veteran"
        waypoint = "Waypoint" if en or hybrid else "Wegpunkt"
        gem = "Uncut Skill Gem" if en or hybrid else "Ungeschnittene Fertigkeitengemme"
        examples = (
            ("Layout", "info", "◆", waypoint,
             "follow the area edge" if en else "Gebietsrand folgen",
             "Activate it, then follow the edge toward the exit." if en else
             "Aktiviere ihn und folge dann dem Gebietsrand zum Ausgang."),
            ("Permanenter Bonus", "success", "⚔ BOSS", "Beira",
             "+10 % Cold Resistance" if en or hybrid else "+10 % Kältewiderstand",
             "Defeat Beira and use her quest item." if en else
             "Besiege Beira und benutze ihren Questgegenstand."),
            ("Questbelohnungen", "quest", "", "Renly", gem,
             "Talk to Renly to claim your quest reward." if en else
             "Sprich mit Renly, um die Questbelohnung abzuholen."),
            ("Optionale Ziele", "optional", "", "Mysteriöser Lagerplatz" if not (en or hybrid) else "Mysterious Campsite",
             gem, "Open the chest at the campsite when you pass it." if en else
             "Öffne die Truhe am Lagerplatz, wenn du vorbeikommst."),
        )
        for heading, tone, symbol, target, reward, hint in examples:
            button, body = self.guide_card(self.route_rows, tone, section_icon=TRACKER_TOPICS[heading][2],
                                           collapsible=True)
            button.configure(text=ui_text(heading, language), state="disabled",
                             disabledforeground=button.cget("fg"), cursor="arrow")
            button.section_caret.configure(state="disabled", disabledforeground=self.theme.text, cursor="arrow")
            lead = f"{symbol}  {target}" if symbol else target
            text = f"{lead} → {reward}" if compact else f"{lead} · {reward}. {hint}"
            colors = self.route_term_colors([])
            if accents in {"headings", "both"} and symbol:
                colors[symbol] = BOSS_MARKER if tone == "success" else INFO
            colors[target] = {"info": INFO, "success": GOLD, "quest": GUIDE_BLUE, "optional": INFO}[tone]
            if tone == "success":
                colors[reward] = SUCCESS
            self.pack_message(body, text, tone=tone, body_color=self.theme.text,
                              term_colors=colors, check_state=tone == "info")

    def _build_lookup_bar(self):
        bar = self.lookup_bar = tk.Frame(self.shell, bg=self.hud_bg)
        bar.columnconfigure(2, weight=1)
        bar.bind("<Configure>", self._refit_route, add="+")
        self.shell.bind("<Configure>", self._fit_lookup_bar_width, add="+")
        self.lookup_bar_style = None
        self.lookup_favorite = None
        if self.favorites_visible:
            self.lookup_favorite = self.favorite_button(bar, ("menu", "lookup"), "Nachschlagen")
            self.lookup_favorite.grid(row=0, column=4, sticky="e")
        # Classic Tk stipples disabled image buttons, obscuring the muted arrow.
        self.lookup_back = ttk.Button(bar, command=self._search_back, style="LookupBack.TButton", width=0)
        self.lookup_back.grid(row=0, column=0, sticky="ns", padx=(0, self.layout.px(2)))
        self.lookup_home = self.small_button(bar, "", self._search_home)
        self.lookup_home.grid(row=0, column=1, sticky="ns", padx=(0, self.layout.px(2)))
        self.lookup_input = GuideSearchEntry(bar, textvariable=self.lookup_draft, width=1)
        self.lookup_input.grid(row=0, column=2, sticky="nsew")
        self.lookup_placeholder = tk.Label(self.lookup_input, anchor="w", cursor="xterm", bd=0, padx=0)
        self.lookup_placeholder.bind("<Button-1>", lambda _: self.lookup_input.focus_force())
        self.lookup_input.bind("<FocusIn>", self._sync_lookup_placeholder)
        self.lookup_input.bind("<FocusOut>", self._sync_lookup_placeholder)
        self.lookup_input.bind("<Return>", self._submit_lookup)
        self.lookup_input.bind("<KP_Enter>", self._submit_lookup)
        self.lookup_input.bind("<Escape>", self._clear_lookup)
        self.lookup_search = self.small_button(bar, "", self._submit_lookup)
        self.lookup_search.grid(row=0, column=3, sticky="ns", padx=(self.layout.px(2), 0))
        self.lookup_hide = self.small_button(bar, "", self._hide_lookup_bar)
        self.lookup_hide.grid(row=0, column=4, sticky="ns", padx=(self.layout.px(2), 0))
        self.lookup_draft.trace_add("write", self._sync_lookup_placeholder)
        self.lookup_draft.trace_add("write", self._queue_lookup_preview)

    @property
    def search_bar_section(self):
        return "notes" if self.notes_open else self.active_guide_tab

    def _hide_lookup_bar(self):
        self.app.set_search_bar_visible(self.search_bar_section, False)

    def _sync_lookup_placeholder(self, *_):
        if self.lookup_draft.get() or self.lookup_input.focus_get() is self.lookup_input:
            self.lookup_placeholder.place_forget()
        else:
            self.lookup_placeholder.place(x=self.layout.px(6), rely=.5, anchor="w")

    def _fit_lookup_bar_width(self, event=None):
        if self.lookup_bar.winfo_manager() != "grid":
            return
        inset = 0
        if self.desktop_mode:
            px = self.layout.px
            width = event.width if event is not None else self.shell.winfo_width()
            inset = max(px(8), (width - px(340)) // 5)
        if self.lookup_bar.grid_info()["padx"] != inset:
            self.lookup_bar.grid_configure(padx=inset)

    def _lookup_controls(self):
        bar = self.lookup_bar
        section = self.search_bar_section
        if self.welcome_sample or self.content_hidden or not self.app.search_bar_visible(section):
            bar.grid_remove()
            return
        lookup = section == "lookup"
        show_back = self._search_back_action() is not None
        show_filters = (self.desktop_mode and self.guide_section == "lookup" and lookup
                        and self.lookup_category == "all" and self.lookup_entry is None)
        px, theme = self.layout.px, self.theme
        english = self.app.language == "en"
        home_labels = ("Startseite", "Home")
        if self.search_origin is not None:
            target = "notes" if self.search_origin.notes else self.search_origin.section
            labels = SEARCH_BAR_SECTIONS.get(target, ("Boss-Guide", "Boss guide"))
            home_labels = f"{labels[0]} wieder öffnen", f"Return to {labels[1]}"
        can_hide = self.experience_level != "first_steps"
        style = (section, show_back, show_filters, can_hide, self.desktop_mode, self.lookup_query, home_labels,
                 english, self.app.font_style, theme, self.hud_bg, self.layout.dpi, self.layout.scale, self.layout.content_scale)
        if self.lookup_favorite is not None:
            if lookup:
                self.lookup_favorite.grid()
                self.update_favorite_button(self.lookup_favorite, *self._lookup_favorite())
            else:
                self.lookup_favorite.grid_remove()
        if style == self.lookup_bar_style and bar.winfo_manager():
            return
        self.lookup_bar_style = style
        bar.grid(row=3, column=0, sticky="ew", pady=(0, px(3)))
        self._fit_lookup_bar_width()
        bar.configure(bg=self.hud_bg)
        if lookup or not can_hide:
            self.lookup_hide.grid_remove()
        else:
            self.lookup_hide.grid()
        self.lookup_back.configure(command=self._search_back, state="normal" if show_back else "disabled",
                                   cursor="hand2" if show_back else "arrow", takefocus=show_back)
        self._style_search_entry(self.lookup_input)
        self.lookup_input.configure(font=self.ui_font(10))
        self.lookup_input.grid_configure(ipady=px(7 if self.desktop_mode else 3))
        self.lookup_placeholder.configure(text="Search Runbook" if english else "Runbook durchsuchen",
                                          bg=theme.field_color, fg=mix_color(theme.text, theme.field_color, .27),
                                          font=self.ui_font(10 if self.desktop_mode else 9))
        self._sync_lookup_placeholder()
        size = self._icon_pixels(17 if self.desktop_mode else 15)
        back_style = self.lookup_back.cget("style")
        control_style = ttk.Style(self.lookup_back)
        skin = theme.control
        muted = mix_color(theme.text, skin, .58)
        hover = mix_color(skin, theme.text, .10)
        control_style.configure(back_style, background=skin, bordercolor=theme.edge, lightcolor=skin, darkcolor=skin,
                                focuscolor=theme.text, relief="flat", padding=(px(6), px(2)))
        control_style.map(back_style, background=[("disabled", skin), ("pressed", hover), ("active", hover)],
                          lightcolor=[("disabled", skin)], darkcolor=[("disabled", skin)],
                          bordercolor=[("disabled", theme.edge)], relief=[("pressed", "flat")])
        self._set_hud_icon(self.lookup_back, "back", size, theme.text if show_back else muted)
        back_icon = self.lookup_back.hud_icon
        self.lookup_back.configure(text="← Back" if english else "← Zurück", compound="image",
                                   image=(back_icon, "disabled", back_icon))
        for button, icon, de, en in ((self.lookup_home, "home", *home_labels),
                                     (self.lookup_search, "lookup", "Suchen", "Search"),
                                     (self.lookup_hide, "eye_off", "Suchleiste hier ausblenden", "Hide search on this page")):
            ink = theme.accent if icon == "lookup" else theme.text
            self._set_hud_icon(button, icon, size, ink)
            button.configure(text=en if english else de, compound="none", **self._button_colors(),
                             width=size + 2 * px(5), height=size + 2 * px(2), padx=0, pady=0)
        if show_filters:
            self._show_lookup_search_filters()
        elif self.lookup_filter_controls is not None:
            self.lookup_filter_controls.grid_remove()

    def _show_lookup_search_filters(self):
        english = self.app.language == "en"
        px, theme = self.layout.px, self.theme
        if self.lookup_filter_controls is None:
            self.lookup_filter_controls = tk.Frame(self.lookup_bar)
            self.lookup_filter_toolbar = tk.Frame(self.lookup_filter_controls)
            self.lookup_filter_toolbar.pack(fill="x")
            self.lookup_filter_toolbar.columnconfigure(1, weight=1)
            self.lookup_filter_toggle = self.small_button(
                self.lookup_filter_toolbar, "", self._toggle_lookup_search_filters)
            self.lookup_filter_toggle.grid(row=0, column=0, sticky="nw")
            self.lookup_filter_mode_row = FlowRow(self.lookup_filter_toolbar, bg=self.hud_bg)
            self.lookup_filter_choices = FlowRow(self.lookup_filter_controls, bg=self.hud_bg)
            self.lookup_filter_modes = {
                operator: self.small_button(self.lookup_filter_mode_row, "",
                                            lambda operator=operator: self._set_lookup_filter_operator(operator))
                for operator in ("#", "!")
            }
            self.lookup_filter_buttons = {
                scope: self.small_button(self.lookup_filter_choices, "", lambda scope=scope: self._apply_lookup_filter(scope))
                for scope, *_ in LOOKUP_SEARCH_FILTERS
            }
        controls = self.lookup_filter_controls
        controls.configure(bg=self.hud_bg)
        controls.grid(row=1, column=0, columnspan=7, sticky="ew", pady=(px(3), 0))
        self.lookup_filter_toolbar.configure(bg=self.hud_bg)
        arrow = "▾" if self.lookup_filters_open else "▸"
        font = self.ui_font(9, "bold")
        self.lookup_filter_toggle.configure(
            text=f"{arrow} {'Filters' if english else 'Filter'}",
            font=font, **{
                **self._button_colors(),
                "fg": theme.accent,
                "bg": mix_color(theme.control, theme.accent, .16 if self.lookup_filters_open else .08),
            })
        modes, choices = self.lookup_filter_mode_row, self.lookup_filter_choices
        if not self.lookup_filters_open:
            modes.grid_remove()
            choices.pack_forget()
            return
        modes.configure(bg=self.hud_bg)
        modes.grid(row=0, column=1, sticky="ew", padx=(px(8), 0))
        choices.configure(bg=self.hud_bg)
        choices.pack(fill="x", pady=(px(5), 0))

        def style(button, label, accent, active):
            colors = self._button_colors()
            colors.update(activeforeground=theme.text, highlightcolor=theme.text,
                          relief="flat", overrelief="flat", bd=0)
            if accent:
                colors.update(
                    fg=accent, bg=mix_color(theme.control, accent, .27 if active else .10),
                    activebackground=mix_color(theme.control, accent, .34), activeforeground=accent,
                    highlightbackground=accent if active else mix_color(theme.edge, accent, .44),
                )
            button.configure(text=label, font=font, **colors)

        operators = {"#": self.section_color(SUCCESS), "!": self.section_color(DANGER)}
        for operator, label in (("#", "+ Include" if english else "+ Einschließen"),
                                ("!", "− Exclude" if english else "− Ausschließen")):
            style(self.lookup_filter_modes[operator], label, operators[operator], operator == self.lookup_filter_operator)
        for scope, de, en, icon in LOOKUP_SEARCH_FILTERS:
            button = self.lookup_filter_buttons[scope]
            selected = search_filter_selected(self.lookup_query, scope)
            prefix = "+ " if selected == "#" else "− " if selected == "!" else ""
            style(button, prefix + (en if english else de), operators.get(selected), bool(selected))
            self._set_hud_icon(button, icon, self._icon_pixels(15), theme.text)
            button.configure(compound="left")
        modes.reflow()
        choices.reflow()

    def _toggle_lookup_search_filters(self):
        self.lookup_filters_open = not self.lookup_filters_open
        self._show_lookup_search_filters()
        self._refit_route()

    def _set_lookup_filter_operator(self, operator):
        self.lookup_filter_operator = operator
        self._show_lookup_search_filters()

    def _apply_lookup_filter(self, scope):
        query = self.lookup_draft.get()
        updated = toggle_search_filter(query, scope, self.lookup_filter_operator)
        if updated != query:
            self._set_lookup(query=updated)

    def _style_search_entry(self, entry):
        theme = self.theme
        entry.configure(bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                        selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                        font=self.ui_font(11), bd=1, relief="flat", highlightthickness=1,
                        highlightbackground=theme.edge, highlightcolor=theme.accent)

    def _boss_favorite(self):
        ident = self.companion.boss_id
        boss = next((row for row in self.companion.data.get("bosses", ()) if row["id"] == ident), None)
        return ("boss", ident), boss_text(boss, self.display_language)["name"] if boss else ident

    def _lookup_favorite(self):
        language = self.display_language
        category = self.lookup_category
        if self.guide_section == "boss":
            return self._boss_favorite()
        if self.lookup_entry:
            return lookup_favorite_path(self.lookup_entry), self.lookup_entry.title
        if self.lookup_campaign_result and self.lookup_choice:
            act, area = self.lookup_choice
            name = CATALOG.get("areas", {}).get(area, {}).get(language, area)
            return ("campaign", act, area), name
        if category == "faq" and self.lookup_subcategory in FAQ_TOPICS:
            topic = self.lookup_subcategory
            return ("lookup", "faq", topic), display_label(FAQ_TOPICS[topic][0], language)
        if category != "all" and category in CATEGORIES:
            return ("lookup", category), display_label(CATEGORIES[category], language)
        return ("menu", "lookup"), HUD_TABS["lookup"][language == "en"]

    def inline_search(self, parent, title, initial, on_submit, *, home=None, back=None, compact=False):
        english = self.app.language == "en"
        row = tk.Frame(parent, bg=parent.cget("background"))
        row.pack(fill="x", pady=(self.layout.px(3), self.layout.px(4)))
        column = int(home is not None)
        row.columnconfigure(column, weight=1)
        if not compact:
            tk.Label(row, text=title, bg=row.cget("background"), fg=self.theme.accent,
                     anchor="w", font=self.ui_font(9, "bold")).grid(
                row=0, column=0, columnspan=column + 3, sticky="ew")
        if home is not None:
            navigation = tk.Frame(row, bg=row.cget("background"))
            navigation.grid(row=1, column=0, sticky="ns", padx=(0, self.layout.px(3)))
            button = self.small_button(navigation, "", home)
            self._style_home_button(button)
            button.pack(side="left", fill="y")
            if back is not None:
                self.small_button(navigation, "← Back" if english else "← Zurück", back).pack(
                    side="left", fill="y", padx=(self.layout.px(3), 0))
        field_surface = None
        if compact:
            theme, px = self.theme, self.layout.px
            field_surface = self.card_shell(row, fill=theme.field_color, radius=px(4), inset=px(2))
        field = GuideSearchEntry(field_surface.body if field_surface else row, width=1)
        self._style_search_entry(field)
        if compact:
            field.configure(bg=field_surface.fill, font=self.ui_font(10), highlightthickness=0, bd=0)
        field.insert(0, initial)
        if field_surface:
            field.pack(fill="x", padx=px(5), ipady=px(4))
            field_surface.grid(row=1, column=column, sticky="nsew")
            field.bind("<FocusIn>", lambda _: field_surface.set_colors(border=theme.accent), add="+")
            field.bind("<FocusOut>", lambda _: self.set_card_shell(field_surface, border=theme.edge), add="+")
        else:
            field.grid(row=1, column=column, sticky="nsew", ipady=self.layout.px(2))
        if compact:
            background = field.cget("bg")
            hint_color = mix_color(self.theme.field_color, self.theme.text, .72)
            placeholder = tk.Label(field, text=title, anchor="w", cursor="xterm", bd=0, padx=0,
                                   bg=background, fg=hint_color, font=field.cget("font"))

            def sync_placeholder(event=None):
                if field.get() or field.focus_get() is field:
                    placeholder.place_forget()
                else:
                    placeholder.place(x=self.layout.px(5), rely=.5, anchor="w")

            placeholder.bind("<Button-1>", lambda _: field.focus_force())
            field.bind("<FocusIn>", sync_placeholder, add="+")
            field.bind("<FocusOut>", sync_placeholder, add="+")
            sync_placeholder()

        def submit(event=None):
            on_submit(field.get().strip())
            return "break"

        def clear(event=None):
            field.delete(0, "end")
            on_submit("")
            return "break"

        field.bind("<Return>", submit)
        field.bind("<KP_Enter>", submit)
        field.bind("<Escape>", clear)
        search_label = "Search" if english else "Suchen"
        if compact:
            search = self._market_choice(row, search_label, submit)
            self._style_market_icon_button(search, "lookup")
            search.market_surface.grid(row=1, column=column + 1, sticky="ns", padx=(self.layout.px(4), 0))
        else:
            self.small_button(row, "Clear" if english else "Leeren", clear).grid(
                row=1, column=column + 2, sticky="ns", padx=(self.layout.px(3), 0))
            self.small_button(row, search_label, submit).grid(
                row=1, column=column + 1, sticky="ns", padx=(self.layout.px(3), 0))
        return field

    def _lookup_nav(self, parent, *, back=None, home=None):
        english = self.app.language == "en"
        row = tk.Frame(parent, bg=self.hud_bg)
        row.pack(fill="x", pady=(0, self.layout.px(4)))
        button = self.small_button(row, "", home or self._lookup_home)
        self._style_home_button(button)
        button.pack(side="left")
        self.small_button(row, "← Back" if english else "← Zurück", back or self._lookup_back).pack(
            side="left", padx=(self.layout.px(3), 0))

    def _style_home_button(self, button):
        px = self.layout.px
        size = self._icon_pixels(18)
        self._set_hud_icon(button, "home", size, self.theme.text)
        button.configure(text="Home" if self.app.language == "en" else "Startseite", compound="none", takefocus=True,
                         **self._button_colors(), width=size + 2 * px(6), height=size + 2 * px(3), padx=0, pady=0)

    def _submit_lookup(self, event=None):
        self._set_lookup_query(self.lookup_draft.get())
        return "break"

    def _queue_lookup_preview(self, *_):
        if self.lookup_preview_job is not None:
            self.window.after_cancel(self.lookup_preview_job)
            self.lookup_preview_job = None
        if (self.guide_section == "lookup" and self.lookup_category == "all"
                and self.lookup_entry is None and self.lookup_dialog is None and not self.notes_open):
            query = self.lookup_draft.get()[:QUERY_LIMIT].strip()
            preview = query if len(query) >= 2 else ""
            if preview != self.lookup_query:
                self.lookup_preview_job = self.window.after(220, self._preview_lookup_query)

    def _preview_lookup_query(self):
        self.lookup_preview_job = None
        if (self.guide_section == "lookup" and self.lookup_category == "all"
                and self.lookup_entry is None and self.lookup_dialog is None and not self.notes_open):
            query = self.lookup_draft.get()[:QUERY_LIMIT].strip()
            if len(query) >= 2:
                self._remember_search_origin()
            self._set_lookup(query=query if len(query) >= 2 else "", preserve_draft=True)

    def _clear_lookup(self, event=None):
        self.lookup_draft.set("")
        if self.guide_section == "lookup" and self.lookup_query and not self.notes_open:
            self._set_lookup_query("")
        return "break"

    def reset_lookup(self):
        self.lookup_search_context = None
        self.build_from_lookup = False
        self.lookup_category, self.lookup_query, self.lookup_choice = "all", "", None
        self.lookup_entry, self.lookup_campaign_result, self.lookup_page = None, False, 0
        self.lookup_subcategory = ""
        self.lookup_faq_overview = False
        self.market_type = self.market_query = ""
        self.market_show_all = False
        self.lookup_history.clear()
        self.game_settings_filter = "", ""
        self.game_settings_expanded.clear()
        self.lexicon = LexiconBrowser(detail_overrides=self.lexicon.detail_overrides)
        self.lookup_draft.set("")

    def _lookup_home(self):
        self.search_origin = None
        self.lookup_launch = None
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        self.reset_lookup()
        self.route_canvas.yview_moveto(0)
        if self.guide_section == "lookup":
            self.refresh_guide()
        else:
            self.select_guide_section("lookup")

    def _lookup_state(self):
        return (self.lookup_category, self.lookup_query, self.lookup_entry, self.lookup_page,
                self.lookup_subcategory, self.lookup_choice, self.lookup_campaign_result,
                self.market_type, self.market_query, self.market_show_all, self.lookup_search_context,
                self.lookup_faq_overview)

    def _remember_lookup(self):
        self.lookup_launch = None
        state = self._lookup_state()
        if not self.lookup_history or self.lookup_history[-1] != state:
            self.lookup_history.append(state)

    def _lookup_back(self):
        if not self.lookup_history:
            self._search_home()
            return
        self._restore_lookup_state(self.lookup_history.pop())
        self.refresh_guide()

    def _restore_lookup_state(self, state):
        (self.lookup_category, self.lookup_query, self.lookup_entry, self.lookup_page,
         self.lookup_subcategory, self.lookup_choice, self.lookup_campaign_result,
         self.market_type, self.market_query, self.market_show_all, self.lookup_search_context,
         self.lookup_faq_overview) = state
        if self.lookup_entry and self.lookup_entry.target == GAME_SETTINGS_GUIDE:
            self.lookup_entry = game_settings_guide(self.display_language)
        self.lookup_draft.set(self.lookup_query)
        self.route_canvas.yview_moveto(0)

    def _capture_search_origin(self):
        section = self.guide_section
        tab = self.active_guide_tab
        lookup = campaign = build = atlas = boss = None
        if tab == "lookup":
            lookup = (self._lookup_state(), tuple(self.lookup_history), self.lexicon,
                      self.affix_browser, self.game_settings_filter, self.game_settings_expanded.copy())
        if section == "quest":
            campaign = (self.live_tracker_context, self.live_tracker_section,
                        self.live_tracker_compact_override, self.objective_details)
        if tab == "build":
            panel = self.companion
            build = self.app.build_id, panel.stage_id, panel.build_topic, panel.build_phases_expanded
        if tab == "endgame":
            reader = self.endgame
            fields = ("tab", "page", "details", "focus_title", "stage_index", "progression_topic",
                      "progression_quest_open", "device_goal", "device_mods", "device_city", "quest_index",
                      "quest_chooser", "quest_step", "quest_from_menu", "quest_jump", "quest_category_state", "slot_index",
                      "build_index", "layer_index", "craft_view", "tablet_view", "tablet_index", "tablet_query",
                      "preset_index", "regex_index", "lower_tiers", "farming_open")
            atlas = self.endgame_page, tuple(self.endgame_history), {k: getattr(reader, k) for k in fields}
        if section == "boss":
            boss = self.companion.boss_id, self.boss_return_section
        return SearchOrigin(section, self.notes_open, self.endgame_mode,
                            self._scroll_widget().yview()[0], lookup, campaign, build, atlas, boss)

    def _remember_lookup_launch(self):
        if self.search_origin is None and (self.guide_section != "lookup" or self.notes_open):
            self.lookup_launch = self._capture_search_origin(), self._current_search_context()

    def _remember_search_origin(self):
        if self.search_origin is None:
            if (self.lookup_launch and self.guide_section == "lookup" and self.lookup_category == "all"
                    and not self.lookup_query and self.lookup_entry is None and not self.notes_open):
                self.search_origin, self.lookup_search_context = self.lookup_launch
            else:
                self.search_origin = self._capture_search_origin()
        self.lookup_launch = None

    def _lookup_has_subpage(self):
        return bool(self.lookup_query or self.lookup_category != "all" or self.lookup_entry is not None)

    def _tab_home_action(self):
        if self.notes_open:
            return self.close_notes
        if self.guide_section == "boss":
            return {"lookup": self._lookup_home, "endgame": self._open_endgame_home}.get(
                self.boss_return_section, self._close_boss)
        if self.guide_section == "lookup" and self._lookup_has_subpage():
            return self._lookup_home
        if self.guide_section == "build" and (self.companion.build_topic or self.companion.build_phases_expanded):
            return self.companion._open_build_page
        if self.guide_section == "endgame" and self.endgame_page != "home":
            return self._open_endgame_home
        if self.guide_section == "quest":
            if self.showing_objective_bar:
                return self._toggle_objective_details if self.objective_details else None
            default_tips = (self.live_tracker_section == "Tipps" and self.live_tracker_context
                            and (self._act_one_focus_topic() or self._town_tip_id(self.live_tracker_context[0]) is not None))
            if self.view_mode == "focus" and self.live_tracker_section and not default_tips:
                return lambda: self._toggle_tracker_section(self.live_tracker_section)
        return None

    def _search_back_action(self):
        if self.notes_open:
            return self.close_notes
        if self.guide_section == "boss":
            return self._close_boss
        if self.guide_section == "lookup" and (
                self.lookup_history or self._lookup_has_subpage() or self.search_origin is not None):
            return self._lookup_back
        if self.guide_section == "build" and self.build_from_lookup:
            return lambda: self.select_guide_section("lookup")
        if self.guide_section == "endgame" and (
                self.endgame_page != "home" or self.endgame_history or self.endgame_from_lookup):
            return self._back_from_endgame
        return self._tab_home_action()

    def _search_back(self):
        if action := self._search_back_action():
            action()

    def _search_home(self):
        origin = self.search_origin
        self.search_origin = None
        self.lookup_launch = None
        if origin is None or not self.section_available(origin.section):
            if action := self._tab_home_action():
                action()
            return
        self._apply_search_origin(origin)

    def _apply_search_origin(self, origin):
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        self.reset_lookup()
        self.endgame_mode = origin.endgame_mode and self.section_available("endgame")
        self.endgame_from_lookup = False
        if origin.lookup is not None:
            state, history, lexicon, affixes, settings_filter, expanded = origin.lookup
            if self.lookup_category_available(state[0]) and (state[2] is None or self.lookup_entry_available(state[2])):
                self.lookup_history[:] = history
                self.lexicon, self.affix_browser = lexicon, affixes
                self.game_settings_filter, self.game_settings_expanded = settings_filter, expanded
                self._restore_lookup_state(state)
        if origin.campaign is not None:
            context, heading, compact, detail = origin.campaign
            checks = self.app.checklist
            zone = self.app.state.get("progress", {}).get("currentAct", "")
            if context and context[:3] == (zone_key(zone), checks["character"], checks["runId"]):
                self.live_tracker_context = context
                self.live_tracker_section = heading
                self.live_tracker_compact_override = compact
                self.objective_details = detail
        if origin.build is not None:
            key, stage, topic, expanded = origin.build
            if key != self.app.build_id and (not key or any(b["id"] == key for b in self.companion.available_builds())):
                self.app.select_build(key)
            self.companion.build_id = key
            self.companion.stage_id, self.companion.build_topic = stage, topic
            self.companion.build_phases_expanded = expanded
        if origin.atlas is not None:
            self.endgame_page, history, fields = origin.atlas
            self.endgame_history[:] = history
            for key, value in fields.items():
                setattr(self.endgame, key, value)
            self.endgame.invalidate()
        if origin.boss is not None:
            self.companion.boss_id, self.boss_return_section = origin.boss
        self.guide_section = origin.section
        self._layout_controls()
        self._style_tabs()
        # A staged page is shown later; it takes over the stored position instead of the top.
        self.restore_route_scroll = origin.scroll
        try:
            self.refresh_guide()
        finally:
            self.restore_route_scroll = None
        if origin.notes:
            self.toggle_notes()
        self._scroll_widget().yview_moveto(origin.scroll)

    # Browser-style page tabs in the second-monitor window ---------------------------------

    def _page_tab_title(self):
        language = self.display_language
        english = language == "en"
        if self.notes_open:
            return SEARCH_BAR_SECTIONS["notes"][english]
        section = self.guide_section
        if section == "lookup":
            if self.lookup_entry is not None:
                return self.lookup_entry.title
            if self.lookup_category == "market" and self.market_type in MARKET_TYPES:
                return display_label(MARKET_TYPES[self.market_type], language)
            if self.lookup_query:
                return f"“{self.lookup_query}”" if english else f"„{self.lookup_query}“"
            if self.lookup_category in CATEGORIES:
                return display_label(CATEGORIES[self.lookup_category], language)
        elif section == "boss":
            boss = next((boss for boss in self.companion.data.get("bosses", ())
                         if boss["id"] == self.companion.boss_id), None)
            if boss:
                return boss_text(boss, self.app.language)["name"]
        elif section == "endgame":
            if self.endgame.focus_title:
                return self.endgame.focus_title
            if self.endgame_page in ATLAS_TABS:
                return display_label(ATLAS_TABS[self.endgame_page][0], language)
        elif section == "build":
            build = self.companion.current_build()
            if build:
                return build["name"]
        elif section == "quest":
            return self.area_name or display_label(CATEGORIES["campaign"], language)
        return SEARCH_BAR_SECTIONS.get(section, ("", ""))[english]

    def _sync_page_tabs(self):
        bar = self.page_tab_bar
        if not (self.desktop_mode and not self.content_hidden and self.welcome_sample is None):
            if bar.winfo_manager():
                bar.grid_remove()
            return
        tabs = self.page_tabs
        tabs[self.page_tab_index] = tabs[self.page_tab_index]._replace(title=self._page_tab_title())
        if not bar.winfo_manager():
            bar.grid(row=1, column=0, sticky="ew", pady=(0, self.layout.px(4)))
        width = bar.winfo_width()
        signature = (tuple(tab.title for tab in tabs), self.page_tab_index, width, self.theme, self.hud_bg,
                     self.menu_surface, self.layout.dpi, self.layout.scale, self.app.font_style, self.display_language)
        if signature != self.page_tab_signature:
            self.page_tab_signature = signature
            self._draw_page_tabs(width)

    def _draw_page_tabs(self, width):
        bar = self.page_tab_bar
        for child in bar.winfo_children():
            child.destroy()
        bar.configure(bg=self.hud_bg)
        px, theme = self.layout.px, self.theme
        english = self.display_language == "en"
        font, close_font = self.ui_font(9, "bold"), self.ui_font(10)
        tabs = self.page_tabs
        closable = len(tabs) > 1
        gap = px(3)
        height = font.metrics("linespace") + px(8)
        add_width = height + gap
        close_width = close_font.measure("×") + px(10) if closable else 0
        slot = min(px(210), max(px(56), (max(1, width) - add_width) // len(tabs) - gap))
        hints = []

        def fit(text):
            limit = max(1, slot - close_width - px(12))
            if font.measure(text) <= limit:
                return text
            while text and font.measure(text + "…") > limit:
                text = text[:-1]
            return text.rstrip() + "…"

        for index, tab in enumerate(tabs):
            active = index == self.page_tab_index
            fill = theme.active if active else self.menu_surface
            color = theme.accent if active else theme.text
            cell = tk.Frame(bar, bg=fill, width=slot, height=height, cursor="hand2")
            cell.pack_propagate(False)
            cell.pack(side="left", padx=(0, gap))
            title = tab.title or HUD_TABS["lookup"][english]
            label = tk.Label(cell, text=fit(title), font=font, bg=fill, fg=color, anchor="w", padx=px(6), cursor="hand2")
            if closable:
                close = tk.Label(cell, text="×", font=close_font, bg=fill, fg=MUTED, padx=px(5), cursor="hand2")
                close.pack(side="right", fill="y")
                close.bind("<Button-1>", lambda _event, index=index: self._close_page_tab(index))
                close.bind("<Enter>", lambda _event, close=close: close.configure(fg=theme.accent))
                close.bind("<Leave>", lambda _event, close=close: close.configure(fg=MUTED))
                hints.append((close, "Close tab" if english else "Tab schließen"))
            label.pack(side="left", fill="both", expand=True)
            for widget in (cell, label):
                widget.bind("<Button-1>", lambda _event, index=index: self._switch_page_tab(index))
                widget.bind("<Button-2>", lambda _event, index=index: self._close_page_tab(index))
            if label.cget("text") != title:
                hints.append((label, title))
        holder = tk.Frame(bar, bg=self.menu_surface, width=height, height=height)
        holder.pack_propagate(False)
        holder.pack(side="left")
        add = tk.Label(holder, text="+", font=self.ui_font(11, "bold"), bg=self.menu_surface,
                       fg=theme.accent if len(tabs) < PAGE_TAB_LIMIT else MUTED, cursor="hand2")
        add.pack(fill="both", expand=True)
        for widget in (holder, add):
            widget.bind("<Button-1>", lambda _event: self._new_page_tab())
        hints.append((add, "New tab" if english else "Neuer Tab"))
        self.page_tab_hints = tuple(hints)

    def _bind_new_page_tab(self, widget, action):
        """Middle click or Ctrl+click opens the target in a new tab, as in a browser."""
        def open_new(_event):
            self._open_in_new_page_tab(action)
            return "break"

        widget.bind("<Button-2>", open_new)
        widget.bind("<Control-Button-1>", open_new)

    def _open_in_new_page_tab(self, action):
        if self.app.locked_mouse_passthrough:
            return
        if not self.desktop_mode or len(self.page_tabs) >= PAGE_TAB_LIMIT:
            action()
            return
        self._store_page_tab()
        # The new tab starts from the current page; its browsers must not change the stored ones.
        self.lexicon = dataclass_replace(self.lexicon)
        if self.affix_browser is not None:
            self.affix_browser = dataclass_replace(self.affix_browser)
        self.page_tabs.append(PageTab(None, None, None, ""))
        self.page_tab_index = len(self.page_tabs) - 1
        action()
        self._sync_page_tabs()

    def _store_page_tab(self):
        self.page_tabs[self.page_tab_index] = PageTab(self._capture_search_origin(), self.search_origin,
                                                      self.lookup_launch, self._page_tab_title())

    def _show_page_tab(self, index):
        self.page_tab_index = index
        tab = self.page_tabs[index]
        if tab.origin is None or not self.section_available(tab.origin.section):
            self._lookup_home()
        else:
            self._apply_search_origin(tab.origin)
            self.search_origin, self.lookup_launch = tab.search_origin, tab.launch
            self._lookup_controls()
        self._sync_page_tabs()

    def _switch_page_tab(self, index):
        if self.app.locked_mouse_passthrough or index == self.page_tab_index or not 0 <= index < len(self.page_tabs):
            return
        self._store_page_tab()
        self._show_page_tab(index)

    def _new_page_tab(self):
        if self.app.locked_mouse_passthrough or len(self.page_tabs) >= PAGE_TAB_LIMIT:
            return
        self._store_page_tab()
        self.page_tabs.append(PageTab(None, None, None, ""))
        self._show_page_tab(len(self.page_tabs) - 1)
        self.lookup_input.focus_set()

    def _close_page_tab(self, index):
        tabs = self.page_tabs
        if self.app.locked_mouse_passthrough or len(tabs) < 2 or not 0 <= index < len(tabs):
            return
        del tabs[index]
        if index == self.page_tab_index:
            self._show_page_tab(min(index, len(tabs) - 1))
        else:
            if index < self.page_tab_index:
                self.page_tab_index -= 1
            self._sync_page_tabs()

    def _set_lookup(self, category=None, *, subcategory=None, query=None, entry=None, page=0,
                    preserve_draft=False, market_query=None):
        if not self.section_available("lookup"):
            return
        if category is not None and not self.lookup_category_available(category):
            return
        if entry is not None and not self.lookup_entry_available(entry):
            return
        new_category = category is not None and category != self.lookup_category
        new_subcategory = subcategory is not None and subcategory != self.lookup_subcategory
        navigating = new_category or new_subcategory
        switching_faq_topic = (self.lookup_faq_overview and self.lookup_category == category == "faq"
                               and subcategory in FAQ_TOPICS and entry is None)
        opening_entry = entry is not None and entry != self.lookup_entry
        if (navigating and not switching_faq_topic) or opening_entry:
            self._remember_lookup()
        if navigating:
            self.lookup_category = category or self.lookup_category
            self.lookup_subcategory = subcategory or ""
            self.lookup_faq_overview = switching_faq_topic or (
                self.lookup_category == "faq" and not self.lookup_subcategory and entry is None)
            self.market_type = self.lookup_subcategory if self.lookup_category == "market" else ""
            self.market_query = ""
            self.market_show_all = False
        if navigating or entry is not None:
            self.lookup_query = ""
            self.lookup_draft.set("")
        if query is not None:
            self.lookup_query = query[:QUERY_LIMIT].strip()
            if not preserve_draft:
                self.lookup_draft.set(self.lookup_query)
        if market_query is not None:
            self.market_query = market_query
        self.lookup_entry = entry
        self.lexicon.variant_page = 0
        self.lookup_campaign_result = False
        self.lookup_page = page
        self.route_canvas.yview_moveto(0)
        self.refresh_guide()

    def _current_search_context(self):
        if self.notes_open:
            return ("notes", "", "")
        if self.guide_section == "quest":
            return ("campaign", zone_key(self.app.state.get("progress", {}).get("currentAct")), "")
        if self.guide_section == "boss":
            return ("boss", self.companion.boss_id, "")
        if self.guide_section == "build":
            current = getattr(self, "build_reference_context", ())
            return ("builds", *current) if len(current) == 2 else ("builds", self.app.build_id, "")
        if self.guide_section == "endgame":
            return ("atlas", self.endgame_page, "")
        if self.lookup_category == "all":
            return self.lookup_search_context
        if self.lookup_category == "lexicon":
            return ("lexicon", self.lexicon.group, "")
        if self.lookup_category == "campaign" and self.lookup_choice:
            return ("campaign", self.lookup_choice[1], "")
        return (self.lookup_category, self.lookup_subcategory, "")

    def _set_lookup_query(self, query):
        query = query[:QUERY_LIMIT].strip()
        if not query and (self.guide_section != "lookup" or self.notes_open):
            return
        if query:
            self._remember_search_origin()
        context = self._current_search_context()
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        self.reset_lookup()
        if self.guide_section != "lookup":
            self.guide_section = "lookup"
            self._layout_controls()
        self.lookup_search_context = context if query else None
        self._set_lookup(query=query)

    def _lookup_campaign_boss(self):
        zone = str(self.app.state.get("progress", {}).get("currentAct") or "")
        bosses = self.companion.bosses_here(zone)
        return next((boss for boss in bosses if boss["id"] == self.companion.boss_id), None) or (
            bosses[0] if len(bosses) == 1 else None)

    def _lookup_menu_entries(self, language):
        english = language == "en"

        def menu(target, labels, *aliases, parent=(), content=(), scopes=(), league=""):
            label = display_label(labels, language)
            if parent:
                label = f"{display_label(parent, language)} · {label}"
                aliases += tuple(f"{group} {name}" for group, name in zip(parent, labels))
            else:
                aliases += tuple(labels)
            return make("overlay-menu", label, target, aliases=aliases, content=content, scopes=scopes, league=league)

        settings = ("Optionen", "Optionen", "Settings")
        yield menu(("settings",), settings, "Einstellungen", "Preferences")
        for page, (de, en) in SETTINGS_TABS.items():
            aliases = {"hud": ("Spielansicht & Bedienung", "HUD & Bedienung", "HUD & Controls"), "design": ("Appearance", "Design"),
                       "hotkeys": ("Hotkeys", "Keybinds")}.get(page, ())
            yield menu(("settings", page), (de, de, en), *aliases,
                       f"Einstellungen {de}", f"Preferences {en}", parent=settings)

        for tab in ("quest", "build", "lookup"):
            de, en, _ = HUD_TABS[tab]
            target = ("home",) if tab == "lookup" else ("tab", tab)
            aliases = ("Runbook-Suche", "Runbook search", "Overlay-Suche", "Companion-Suche", "Companion search", "Nachschlagen Startseite") if tab == "lookup" else ()
            yield menu(target, (de, de, en), *aliases)
        yield menu(("notes",), ("Notizen", "Notizen", "Notes"), "Eigene Notizen", "My notes",
                   content=(self._read_saved_notes().text,))
        yield menu(("campaign-boss",), ("Boss-Guide zum Gebiet", "Boss-Guide zum Gebiet", "Area boss guide"),
                   "Boss-Guide", "Boss Guide", "Boss-Guides", "Boss Guides")
        yield menu(("endgame", "boss"), ("Endgame-Boss-Guide", "Endgame-Boss-Guide", "Endgame boss guide"),
                   "Atlas boss guide")

        builds, market = CATEGORIES["builds"], CATEGORIES["market"]
        choose_build = ("Build auswählen", "Build auswählen", "Choose build")
        label = choose_build if self.experience_level == "first_steps" else builds
        yield menu(("lookup", "builds"), label, "Builds durchsuchen", "Browse builds", *choose_build)
        yield menu(("lookup", "builds", "all"), ("Alle Builds", "Alle Builds", "All builds"))
        german_classes = dict(build_classes("de"))
        for key, name in build_classes("en"):
            yield menu(("lookup", "builds", key), (german_classes[key], name, name), parent=builds)
        yield menu(("import-build",), ("Build importieren", "Build importieren", "Import build"), "Build-Import", "Build import")

        yield menu(("lookup", "market"), market, "Alle Kategorien", "All categories", "Market", "Markt")
        market_aliases = {"Fragments": ("Fragmente", "Fragments"), "Delirium": ("Delirium",),
                          "Breach": ("Breach", "Riss"), "SoulCores": ("Seelenkern", "Soul Core")}
        for kind, labels in MARKET_TYPES.items():
            yield menu(("lookup", "market", kind), labels, *market_aliases.get(kind, ()),
                       parent=market, scopes=MARKET_SEARCH_SCOPES[kind], league=market_category_league(kind))

        faq_topics = self._available_faq_topics(language)
        for category, topics in (("faq", FAQ_TOPICS), ("shortcuts", SHORTCUT_TOPICS)):
            labels = CATEGORIES[category]
            yield menu(("lookup", category), labels)
            for key, (names, _, _) in topics.items():
                if category != "faq" or key in faq_topics:
                    yield menu(("lookup", category, key), names, parent=labels)
        yield menu(("lookup", "constructs"), CATEGORIES["constructs"], "Konstrukt-Karten")
        yield menu(("league-lexicon",), ("Liga-Mechaniken", "Liga-Mechaniken", "League mechanics"), "Lexikon Liga", "Lexicon league")

        for page, (labels, _) in ATLAS_TABS.items():
            aliases = ("Kartengerät", "Tafelplätze", "Tablet slots") if page == "device" else ()
            yield menu(("endgame", page), labels, *aliases, parent=("Atlas", "Atlas", "Atlas"))

    def open_gif_viewer(self, clip, title):
        if self.lookup_dialog:
            self.lookup_dialog.lift()
            self.lookup_dialog.focus_force()
            return
        layout = self.layout
        left, top, right, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        width, height = clip.screen.width(), clip.screen.height()
        limit = max(1, min(right - left - layout.px(40),
                           (bottom - top - layout.px(80)) * width // height))
        view_width, view_height = preview_size(width, height, limit, max_zoom=2)
        theme = self.theme
        dialog = tk.Toplevel(clip)
        dialog.withdraw()
        dialog.title(title)
        dialog.transient(self.window)
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        dialog.configure(bg=theme.panel, padx=layout.px(8), pady=layout.px(8))
        content = tk.Frame(dialog, bg=theme.panel, width=view_width, height=view_height)
        content.pack()
        content.pack_propagate(False)
        AnimatedGif(content, clip.path, background=theme.panel, max_zoom=2).pack(fill="both", expand=True)

        self.track_lookup_dialog(dialog)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.update_idletasks()
        x = left + (right - left - dialog.winfo_reqwidth()) // 2
        y = top + (bottom - top - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"{x:+d}{y:+d}")
        dialog.deiconify()
        if self.app.native:
            dialog.update_idletasks()
            self.app.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.focus_force()
        self._schedule_targets()

    def _open_input_dialog(self, title, initial, on_submit, confirm, *, validate=None, width=31):
        if self.lookup_dialog:
            self.lookup_dialog.lift()
            self.lookup_dialog.focus_force()
            return
        english = self.app.language == "en"
        theme = self.theme
        dialog = tk.Toplevel(self.window)
        dialog.withdraw()
        dialog.title(title)
        dialog.transient(self.window)
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        dialog.configure(bg=theme.panel, padx=12, pady=10)
        tk.Label(dialog, text=title, bg=theme.panel, fg=theme.accent,
                 font=self.ui_font(11, "bold"), anchor="w").pack(fill="x")
        value = tk.StringVar(dialog, initial)
        entry = tk.Entry(dialog, textvariable=value, width=width, font=self.ui_font(11),
                         bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                         selectbackground=theme.selection_color, selectforeground=theme.selection_text)
        entry.pack(fill="x", pady=8)

        def submit(event=None):
            entered = value.get().strip()
            if validate and not validate(entered):
                dialog.bell()
                entry.focus_set()
                entry.selection_range(0, "end")
                return
            dialog.destroy()
            on_submit(entered)

        controls = tk.Frame(dialog, bg=theme.panel)
        controls.pack(fill="x")
        self.small_button(controls, confirm, submit).pack(side="left")
        self.small_button(controls, "Cancel" if english else "Abbrechen", dialog.destroy).pack(side="right")
        self.track_lookup_dialog(dialog)
        dialog.bind("<Return>", submit)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.update_idletasks()
        x = self.window.winfo_rootx() + (self.window.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.window.winfo_rooty() + self.layout.px(48)
        if self.vertical_hud_at_bottom:
            layout = self.layout
            left, top, right, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
            x = max(left, min(x, right - dialog.winfo_reqwidth()))
            y = max(top, min(self.header.winfo_rooty() - layout.px(8), bottom) - dialog.winfo_reqheight())
        dialog.geometry(f"{x:+d}{y:+d}")
        dialog.deiconify()
        if self.app.native:
            dialog.update_idletasks()
            self.app.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        entry.focus_force()
        entry.selection_range(0, "end")
        self._schedule_targets()

    def _lookup_areas(self, state, index):
        language = self.app.language
        areas = CATALOG.get("areas", {})
        aliases = term_aliases(language)
        client_ids = {zone_key(name): ident for ident, name in server.CLIENT_AREA_IDS.items()}

        def guide_lines(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, list):
                for row in value:
                    yield from guide_lines(row)
            elif isinstance(value, dict):
                for key, row in value.items():
                    if key not in {"termRefs", "accents"}:
                        yield from guide_lines(row)

        fields = ("cue", "instruction", "note", "target", "veteranText", "compactSteps", "gameplayTip",
                  "layoutSteps", "areaRewards", "campsiteTip", "mudBurrowTip")
        for act, places in index.items():
            for area, canonical in places.items():
                names = areas.get(area, {})
                term = TERM_CATALOG.get(aliases.get(term_key(canonical)), {})
                labels = term_labels(term, language)
                title = names.get(language, labels[0] if labels else canonical)
                content = []
                clues = area_clues(state, canonical)
                diagram = CATALOG.get("areaLayouts", {}).get(campaign_layout_id(CATALOG, canonical, clues), {})
                for section in diagram.get("sections", ()):
                    content.append(section["heading"])
                guide_rows = (line for section in diagram.get("sections", ()) for line in section["lines"])
                for line in chain(guide_rows, diagram.get("steps", ())):
                    content.extend(line[lang] for lang in LANGUAGES if line.get(lang))
                content.extend(guide_lines(CATALOG.get("areaNotes", {}).get(client_ids.get(area), {})))
                for clue in clues:
                    content.extend(guide_lines([clue.get(field) for field in fields]))
                    ident = clue["id"]
                    for source in ("routes", "routeEdits"):
                        content.extend(guide_lines(CATALOG.get(source, {}).get(ident, {})))
                translated_act = act.replace("Act ", "Akt ")
                yield act, area, title, (canonical, act, translated_act, *names.values(),
                                         *term.get("aliases", ()), *term.get("routeAliases", ())), content

    def _runbook_search_entries(self, state, index, hotkeys):
        language = self.app.language
        website = self.app.website_lexicon()
        builds = tuple(self.companion.available_builds())
        bosses = tuple(self.companion.data.get("bosses", ()))
        # State polling replaces the route list even when only player progress changes.
        # Reuse normalized pages until their inputs, language, or hotkeys actually change.
        key = (language, self.guide_mode, state.get("routeClues"), hotkeys, builds, bosses, website)
        cached = getattr(self, "_runbook_search_index", None)
        if cached is None or cached[0] != key:
            pages = lookup_entries(language, self._lookup_areas(state, index),
                                   {"builds": builds, "bosses": bosses}, hotkeys, self.guide_mode,
                                   website=website, search_catalogue=True)
            self._runbook_search_index = key, tuple(pages)
        yield from self._runbook_search_index[1]
        yield from self._lookup_menu_entries(language)
        if self.allows("campaign_tools"):
            yield from self.companion.searchable_build_sections(language)
        if self.lookup_category_available("market"):
            yield from self.app.market.search_entries(language, self.market_league)

    def _render_lookup(self, state, index, respec_level, market):
        language = self.app.language
        english = language == "en"
        parent = self.route_rows
        if self.campaign_book_open:
            self._render_campaign_book(parent, index, language)
            return
        if self.lookup_category == "wayfinder":
            self._render_wayfinder_detail(parent, self.lookup_subcategory, language)
            return
        if market is not None:
            self._render_market(parent, market, language)
            return
        if self.lookup_category == "market":
            self._lookup_grid(parent, self._market_tiles(language), shortcuts="market-categories")
            if not self.desktop_mode and self.allows("experimental"):
                px = self.layout.px
                tile = self._market_item_check_tile(language)
                surface, _ = self._lookup_shortcut_card(parent, tile, padding=(px(6), px(4)), icon_size=22, points=10)
                surface.pack(fill="x", pady=(px(5), 0))
            return
        if self.lookup_category == "lexicon":
            if self.lookup_entry or self.lexicon.group == "league" or self.lexicon.base:
                render_lexicon(self, parent)
            return
        if self.lookup_entry:
            entry = self.lookup_entry
            if entry.target == GAME_SETTINGS_GUIDE:
                render_game_settings(self, parent, entry)
                return
            if entry.target == "respec":
                render_respec(self, parent, respec_level)
                return
            if entry.target == "regex":
                render_regex(self, parent)
                return
            if entry.target == "affixes":
                render_affix_tool(self, parent)
                return
            if entry.target == "crafting-helper":
                render_craft_helper(self, parent)
                return
            self.pack_message(parent, entry.title, tone="gold")
            if entry.category == "tips" and entry.target in AFFIX_TIPS:
                render_affix_tip(self, parent, entry.target)
            elif entry.category == "builds":
                self.pack_message(parent, entry.target["author"], tone="muted", points=10)
                self.small_button(parent, "Open build" if english else "Build öffnen",
                                  lambda: self.app.show_build_guide(entry.target["id"])).pack(anchor="w", pady=4)
            else:
                for line in entry.details[:1] if entry.category == "faq" else entry.details:
                    if line:
                        self.pack_message(parent, line)
                if entry.category == "faq":
                    self._faq_action(parent, entry.target)
                url = entry.url or (entry.target.get("url") if isinstance(entry.target, dict) else None)
                if url:
                    self.small_button(parent, "Read on buildschmiede.de" if english else "Auf buildschmiede.de lesen",
                                      lambda: webbrowser.open(url)).pack(anchor="w", pady=(4, 0))
                if entry.category == "faq":
                    patch = entry.target["patch"]
                    self.pack_message(parent, ("Game version" if english else "Spielstand") + " · " + patch,
                                      tone="muted", points=9)
            return
        if not self.lookup_query and self.lookup_category == "all":
            self._render_lookup_home(parent, language)
            return
        if self.lookup_category == "constructs":
            overview = construct_catalog()
            if overview and not self.lookup_query:
                self.pack_message(parent, overview["hinweis_" + language])
        if self.lookup_category == "builds":
            selection = self.lookup_subcategory
            if selection:
                title = dict(build_classes(language)).get(selection, "All builds" if english else "Alle Builds")
                self.pack_message(parent, title, tone="gold")
                self.companion.render_build_browser(parent, class_name=None if selection == "all" else selection)
            else:
                self._lookup_grid(parent, self._build_tiles(language), roomy=True, build_actions=True)
            return
        if self.lookup_category == "shortcuts" and not self.lookup_subcategory:
            self._lookup_grid(parent, self._shortcut_tiles(language), roomy=True)
            return
        if self.lookup_category == "faq" and (self.lookup_faq_overview or not self.lookup_subcategory):
            topic = FAQ_TOPICS.get(self.lookup_subcategory)
            selected = display_label(topic[0], language) if topic else None
            self._lookup_grid(parent, self._faq_tiles(language), shortcuts="faq", selected_label=selected)
            if not self.lookup_subcategory:
                return

        global_search = self.lookup_category == "all"
        hotkeys = [(self.app.keys.get(action) or ("Off" if english else "Aus"), ui_text(label, language),
                    (label, ui_text(label, "en"))) for action, (label, _) in HUD_HOTKEYS.items()
                   if self.app._allows_hotkey(action)]
        if global_search:
            entries = self._runbook_search_entries(state, index, hotkeys)
        elif self.lookup_category == "faq":
            entries = editorial_entries(language)
        elif self.lookup_category == "shortcuts":
            entries = shortcut_entries(language, hotkeys)
        else:
            entries = lookup_entries(language, (), {}, hotkeys, self.guide_mode, website={})
        available = (entry for entry in entries if self.lookup_entry_available(entry))
        matches = (search_entries(available, self.lookup_query, browse_scopes=True, limit=None, complete=True,
                                  context=self.lookup_search_context or ("all", "", "")) if global_search else
                   find_entries(available, "", self.lookup_category))
        if self.lookup_category == "faq":
            topic = self.lookup_subcategory
            if not self.lookup_faq_overview:
                self.pack_message(parent, display_label(FAQ_TOPICS[topic][0], language), tone="gold")
            matches = [entry for entry in matches if entry.target["topic"] == topic]
            if topic == "basics":
                if self.lookup_page == 0:
                    self._render_faq_basics_links(parent, language)
                if not matches:
                    return
        elif self.lookup_category == "shortcuts":
            self.pack_message(parent, display_label(SHORTCUT_TOPICS[self.lookup_subcategory][0], language), tone="gold")
            matches = [entry for entry in matches if entry.target == self.lookup_subcategory]
        if not matches:
            self.pack_message(parent, "No matches. Try a more specific name." if english else
                              "Keine Treffer. Gib einen genaueren Namen ein.")
            return
        start = self.lookup_page * PAGE_SIZE
        end = min(start + PAGE_SIZE, len(matches))
        for entry in matches[start:end]:
            tag = lookup_tag(entry, language) if global_search else ""
            alternate = (entry.details[0] if entry.category == "build-section" else
                         lookup_alternate_title(entry, language) if global_search else "")
            self._lookup_result_row(parent, entry, tag, alternate=alternate)
        if len(matches) <= PAGE_SIZE:
            return
        pages = FlowRow(parent, bg=self.hud_bg)
        pages.pack(fill="x", pady=4)
        if start:
            self.small_button(pages, "Previous" if english else "Zurück", lambda: self._set_lookup(page=self.lookup_page - 1))
        if end < len(matches):
            self.small_button(pages, "Next" if english else "Weiter", lambda: self._set_lookup(page=self.lookup_page + 1))

    def _wayfinder_card(self, parent, item, title, action, *, description=""):
        theme, px = self.theme, self.layout.px
        surface = self.card_shell(parent, border=theme.edge, radius=px(9), inset=px(2))
        fill = surface.fill
        picture = tk.Label(surface.body, bg=fill, bd=0, padx=0, pady=0)
        self._set_hud_icon(picture, item.icon, self._icon_pixels(38 if description else 34),
                           theme.accent, artwork=item.art)
        picture.pack(side="left", padx=(px(7), px(8)), pady=px(6))
        arrow = tk.Label(surface.body, text="↗" if description else "›", bg=fill, fg=theme.accent,
                         font=self.ui_font(10, "bold"), bd=0, padx=0, pady=0)
        arrow.pack(side="right", padx=(px(3), px(7)))
        labels = tk.Frame(surface.body, bg=fill, width=1)
        labels.pack(side="left", fill="x", expand=True, pady=px(5))
        button = self.small_button(labels, title, action)
        focus_edge = mix_color(theme.edge, theme.text, .25)
        button.configure(anchor="w", justify="left", width=1, bd=0, padx=0, pady=0, highlightthickness=0,
                         font=self.ui_font(11, "bold"), bg=fill, fg=theme.accent if description else theme.text,
                         activebackground=fill, activeforeground=theme.accent, highlightcolor=focus_edge)
        button.pack(fill="x")
        hit_widgets = [surface.body, picture, arrow, labels]
        text_widgets = [button]
        if description:
            subtitle = tk.Label(labels, text=description, width=1, anchor="w", justify="left", bg=fill, fg=theme.text,
                                font=self.ui_font(10), bd=0, padx=0, pady=0)
            subtitle.pack(fill="x", pady=(px(2), 0))
            hit_widgets.append(subtitle)
            text_widgets.append(subtitle)
        for widget in hit_widgets:
            widget.configure(cursor="hand2")
            widget.bind("<ButtonRelease-1>", lambda _, button=button: button.invoke())

        def fit_labels(event):
            wrap = max(1, event.width)
            for widget in text_widgets:
                if widget.winfo_pixels(widget.cget("wraplength")) != wrap:
                    widget.configure(wraplength=wrap)

        labels.bind("<Configure>", fit_labels)
        surface.activate(button, focus_color=focus_edge)
        return surface

    def _wayfinder_heading(self, parent, language):
        px = self.layout.px
        self.pack_message(parent, display_label(WAYFINDER_TITLE, language), tone="gold", points=14, padding=6)
        tk.Frame(parent, bg=self.theme.edge, height=px(1)).pack(fill="x", pady=(0, px(8)))

    def _render_wayfinder_home(self, parent, language):
        px = self.layout.px
        self._wayfinder_heading(parent, language)
        grid = tk.Frame(parent, bg=self.hud_bg, width=1)
        grid.pack(fill="x", pady=(0, px(6)))
        grid.columnconfigure((0, 1), weight=1, uniform="wayfinder")
        for index, (ident, question) in enumerate(WAYFINDER_QUESTIONS.items()):
            row, column = divmod(index, 2)
            surface = self._wayfinder_card(
                grid, question, display_label(question.label, language),
                lambda ident=ident: self._set_lookup("wayfinder", subcategory=ident))
            surface.grid(row=row, column=column, sticky="nsew", padx=(0, px(7)) if column == 0 else 0,
                         pady=(0, px(6)))

    def _render_wayfinder_detail(self, parent, ident, language):
        px = self.layout.px
        english = language == "en"
        question = WAYFINDER_QUESTIONS.get(ident)
        if question is None:
            self._render_lookup_home(parent, language)
            return
        self._wayfinder_heading(parent, language)
        self.small_button(parent, "‹ All questions" if english else "‹ Alle Fragen",
                          self._lookup_back).pack(anchor="w", pady=(0, px(10)))
        heading = tk.Frame(parent, bg=self.hud_bg)
        heading.pack(fill="x")
        icon = tk.Label(heading, bg=self.hud_bg, bd=0, padx=0, pady=0)
        self._set_hud_icon(icon, question.icon, self._icon_pixels(44), self.theme.accent, artwork=question.art)
        icon.pack(side="left", padx=(px(4), px(8)))
        self.pack_message(heading, display_label(question.title, language),
                          font=self.title_font(15, "bold"), padding=4)
        self.pack_message(parent, display_label(question.intro, language), padding=7)

        for tool in question.tools:
            url = wayfinder_tool_url(tool, language)
            self._wayfinder_card(parent, tool, display_label(tool.title, language),
                                 lambda url=url: webbrowser.open(url),
                                 description=display_label(tool.description, language)).pack(fill="x", pady=(0, px(6)))
        self.small_button(parent, "Guided tour on the website ↗" if english else "Geführte Tour im Web ↗",
                          lambda: webbrowser.open(wayfinder_tour_url(ident, language))).pack(
                              anchor="w", pady=(px(7), px(2)))

    def _render_lookup_home(self, parent, language):
        px = self.layout.px
        if self.lookup_category_available("wayfinder"):
            self._render_wayfinder_home(parent, language)
        sections = (
            ("faq", self._faq_tiles),
            ("builds", self._build_tiles),
            ("market", lambda language: self._market_tiles(language, start=not self.desktop_mode)),
        )
        for category, tiles in sections:
            if not self.lookup_category_available(category):
                continue
            label = display_label(CATEGORIES[category], language)
            header = tk.Frame(parent, bg=self.hud_bg)
            header.pack(fill="x", pady=(px(5 if category == "faq" else 9), px(4)))
            heading = self.small_button(header, label, lambda category=category: self._set_lookup(category))
            heading.configure(anchor="w", bg=self.hud_bg, fg=self.theme.accent,
                              bd=0, padx=0, pady=px(2), highlightbackground=self.hud_bg,
                              font=self.title_font(12, "bold"))
            heading.pack(side="left")
            tk.Frame(header, bg=self.theme.edge, height=px(1)).pack(side="left", fill="x", expand=True,
                                                                  padx=(px(7), 0))
            if category == "builds" and self.experience_level == "first_steps":
                english = language == "en"
                choices = (
                    ("Choose build" if english else "Build auswählen", "build", GUIDE_BLUE,
                     lambda: self._set_lookup("builds")),
                    ("Import build" if english else "Build importieren", "import", BUILD_IMPORT_ACCENT, self.app.import_build),
                )
                self._lookup_grid(parent, choices, shortcuts="beginner")
            else:
                self._lookup_grid(parent, tiles(language), shortcuts=category, build_actions=category == "builds")

    def _render_faq_basics_links(self, parent, language):
        guide = game_settings_guide(language)
        _, icon, accent = FAQ_TOPICS["basics"]
        color = self.section_color(accent)
        settings = "Which game settings should I use?" if language == "en" else (
            "Welche Spieleinstellungen sollte ich verwenden?")
        runbook_shortcuts = ("Which Runbook shortcuts should I know?" if language == "en"
                             else "Welche Tastenkürzel sollte ich im Runbook kennen?")
        game_shortcuts = ("Which in-game shortcuts should I know?" if language == "en"
                          else "Welche Tastenkürzel sollte ich im Spiel kennen?")
        self.lookup_row(parent, settings, lambda: self._pick_lookup(guide), icon, color)
        self.lookup_row(parent, runbook_shortcuts, lambda: self._set_lookup("shortcuts", subcategory="hud"), icon, color)
        self.lookup_row(parent, game_shortcuts, lambda: self._set_lookup("shortcuts", subcategory="game"), icon, color)

    def _build_lookup_actions(self, parent, all_builds):
        english = self.app.language == "en"
        px = self.layout.px
        actions = [all_builds]
        short = ["Builds"]
        if self.experience_level != "first_steps":
            actions.append(("Web planner" if english else "Web-Planer", "external", None,
                            self.companion.open_planner_website))
            short.append("Planner" if english else "Planer")
        actions.append(("Import build" if english else "Build importieren", "import", None, self.app.import_build))
        short.append("Import")
        gap = px(5)
        controls = tk.Frame(parent, bg=self.hud_bg, width=1)
        controls.pack(fill="x", pady=(0, px(6)))
        cells = []
        for column, tile in enumerate(actions):
            surface, button = self._lookup_shortcut_card(controls, tile, padding=(px(5), px(3)), icon_size=14, points=9)
            # Request a bounded width so the label cannot expand the action grid.
            button.configure(width=1)
            controls.columnconfigure(2 * column, weight=1, uniform="lookup-actions")
            if column:
                controls.columnconfigure(2 * column - 1, minsize=gap)
            surface.grid(row=0, column=2 * column, sticky="nsew")
            cells.append(button)

        labels = tuple(tile[0] for tile in actions)
        parent.hover_actions = tuple(zip(cells, labels))
        variants = []
        for captions in (labels, tuple(short)):
            for points, glyph, inset in ((9, 14, 5), (8, 13, 4), (7, 12, 3)):
                font = self.ui_font(points, "bold")
                icon_size, padding = self._icon_pixels(glyph), px(inset)
                needed = max(map(font.measure, captions)) + icon_size + 2 * padding + px(6)
                variants.append((needed, font, icon_size, padding, captions))

        def fit(_event):
            width = controls.winfo_width()
            if width <= 1:
                return
            available = (width - gap * (len(cells) - 1)) // len(cells) - 2 * px(2)
            _, font, icon_size, padding, captions = next(
                (variant for variant in variants if variant[0] <= available), variants[-1])
            for button, tile, caption in zip(cells, actions, captions):
                if (button.cget("text"), str(button.cget("font")), button.winfo_pixels(button.cget("padx"))) != (
                        caption, str(font), padding):
                    button.configure(text=caption, font=font, padx=padding)
                self._set_hud_icon(button, tile[1], icon_size, self.theme.text)

        controls.bind("<Configure>", fit, add="+")
        controls.bind("<Map>", fit, add="+")

    def _build_tiles(self, language):
        tiles = [("All builds" if language == "en" else "Alle Builds", "detailed", GUIDE_BLUE,
                  lambda: self._set_lookup("builds", subcategory="all"))]
        tiles.extend((name, "build", None,
                      lambda key=key: self._set_lookup("builds", subcategory=key), key)
                     for key, name in build_classes(language))
        return tiles

    def _shortcut_tiles(self, language):
        return (
            (display_label(names, language), icon, tone, lambda topic=topic: self._set_lookup("shortcuts", subcategory=topic))
            for topic, (names, icon, tone) in SHORTCUT_TOPICS.items()
        )

    def _open_market_item_check(self, item_text=None):
        from poe2_item_actions_ui import open_trade_dialog

        open_trade_dialog(self.window, self.theme, self.display_language, self.layout.px, self.app,
                          item_text=item_text)

    def _market_item_check_tile(self, language):
        return ("Check item" if language == "en" else "Item prüfen", "lookup", None, self._open_market_item_check)

    def _market_tiles(self, language, *, start=False):
        for market in MARKET_START_TYPES if start else MARKET_TYPES:
            label = display_label(MARKET_TYPES[market], language)
            if start and market == "Fragments":
                label = "Endgame"
            elif start and market == "LineageSupportGems" and language == "de":
                label = "Abstammung"
            yield (label, MARKET_ICONS[market], None,
                   lambda market=market: self._set_lookup("market", subcategory=market),
                   None, f"topics/market/{market}")
        if start:
            yield ("All categories" if language == "en" else "Alle Kategorien", "detailed", None,
                   lambda: self._set_lookup("market"))
        elif self.desktop_mode and self.allows("endgame"):
            yield self._market_item_check_tile(language)

    def _available_faq_topics(self, language):
        return {"basics"} | {entry.target["topic"] for entry in editorial_entries(language)
                             if entry.category == "faq" and self.lookup_entry_available(entry)}

    def _faq_tiles(self, language):
        topics = self._available_faq_topics(language)
        return (
            (display_label(names, language), icon, tone, lambda topic=topic: self._set_lookup("faq", subcategory=topic))
            for topic, (names, icon, tone) in FAQ_TOPICS.items() if topic in topics
        )

    def _market_view(self, *, online, refresh=False):
        leagues = self.app.market.get_leagues(online=online, refresh=refresh)
        league_options = market_league_options(leagues)
        if self.market_league not in {league.id for league in league_options}:
            self.market_league = league_options[0].id
        active = market_active_league(leagues)
        league_id = self.market_league or (active.id if active else "")
        current = not self.market_league and (not leagues or league_id == leagues[0].id)
        state = self.app.market.get(self.market_type, online=online, league=league_id, current=current,
                                    refresh=refresh, unit=self.market_unit)
        if current and not leagues and state.snapshot and state.snapshot.league_id:
            observed = MarketLeague(state.snapshot.league_id, state.snapshot.league_id)
            if market_active_league((observed,)) is None:
                status = "loading" if self.app.market.leagues_pending or state.status == "loading" else "unavailable"
                state = MarketState(None, status)
            elif observed.id != FALLBACK_LEAGUES[0].id:
                league_options = market_league_options((observed,))
        if ((state.status == "loading" or self.app.market.leagues_pending) and self.market_poll_job is None
                and self.window.winfo_ismapped() and not self.content_hidden):
            self.market_poll_job = self.window.after(80, self._poll_market)
        return state, league_options, "" if current else league_id

    def _market_switch_only(self, key):
        """Whether the market page on screen differs from the next one only in league or price currency."""
        previous = self.last_content
        if previous is None or len(previous) != len(key) or key[:-1] != previous[:-1]:
            return False
        before, after = previous[-1], key[-1]
        if before is None or after is None:
            return False
        # (league options and source league, online, category, league, unit, query, show all)
        return before[0][0] == after[0][0] and before[1:3] == after[1:3] and before[5:] == after[5:]

    def _poll_market(self):
        self.market_poll_job = None
        if (self.guide_section == "lookup" and self.lookup_category == "market" and self.market_type
                and self.window.winfo_ismapped() and not self.content_hidden):
            self.update(self.app.state)

    def _style_market_icon_button(self, button, icon):
        px = self.layout.px
        size = self._icon_pixels(17)
        self._set_hud_icon(button, icon, size, self.theme.accent)
        button.configure(compound="none", width=size + 2 * px(3), height=size + 2 * px(3), padx=0, pady=0)

    def _market_panel(self, parent):
        px, theme = self.layout.px, self.theme
        return self.card_shell(parent, fill=mix_color(theme.control, theme.panel, .22), radius=px(5), inset=px(5))

    def _market_choice_colors(self, selected):
        theme = self.theme
        if selected:
            return theme.active, theme.accent, theme.accent
        return theme.control, mix_color(theme.edge, theme.text, .10), theme.text

    def _market_choice(self, parent, label, action, selected=False):
        theme, px = self.theme, self.layout.px
        fill, border, text = self._market_choice_colors(selected)
        surface = self.card_shell(parent, fill=fill, border=border, radius=px(4), inset=px(2))
        button = self.small_button(surface.body, label, action)
        button.configure(bg=surface.fill, fg=text, activebackground=surface.fill,
                         activeforeground=theme.accent, highlightthickness=0, padx=px(4), pady=px(3),
                         bd=0, relief="flat", overrelief="flat")
        button.pack(side="right", fill="both", expand=True)
        surface.activate(button)
        button.market_surface = surface
        return button

    def _select_market_choice(self, button, selected):
        fill, border, text = self._market_choice_colors(selected)
        surface = button.market_surface
        self.set_card_shell(surface, fill=fill, border=border)
        if button.cget("bg") != surface.fill or button.cget("fg") != text:
            button.configure(bg=surface.fill, fg=text, activebackground=surface.fill)

    def _market_league_controls(self, parent, leagues, language, on_select):
        theme, px = self.theme, self.layout.px
        panel = self._market_panel(parent)
        panel.pack(fill="x", pady=(0, px(5)))
        group = tk.Frame(panel.body, bg=panel.fill)
        columns = market_league_matrix(leagues)
        heading = "League" if language == "en" else "Liga"
        label = tk.Label(panel.body, text=heading, bg=panel.fill, fg=theme.text, font=self.ui_font(9, "bold"), anchor="w")
        label.grid(row=0, column=0, sticky="nw", padx=(px(3), px(7)), pady=px(4))
        group.grid(row=0, column=1, sticky="ew")
        panel.body.columnconfigure(1, weight=1)
        fonts = (self.ui_font(9), self.ui_font(8))
        cell_width = 0
        tiles = {}
        for column, (name, softcore, hardcore) in enumerate(columns):
            group.columnconfigure(column, weight=1, uniform="market-leagues")
            widths = tuple(font.measure(name) for font in fonts)

            def fit_label(event, widths=widths):
                available = max(1, event.width - px(8))
                fitting = next((font for font, width in zip(fonts, widths) if width <= available), None)
                font = fitting or fonts[-1]
                wrap = 0 if fitting else available
                current = event.widget.winfo_pixels(event.widget.cget("wraplength"))
                if current != wrap or str(event.widget.cget("font")) != str(font):
                    event.widget.configure(wraplength=wrap, font=font)

            for row, (mode, option, tint) in enumerate((("SC", softcore, "#56779d"), ("HC", hardcore, "#a16a45"))):
                if option is None:
                    continue
                button = self._market_choice(group, name, lambda ident=option.id: on_select(ident),
                                             option.id == self.market_league)
                tiles[option.id] = button
                button.configure(width=1, font=fonts[0], anchor="w", justify="left")
                button.bind("<Configure>", fit_label)
                tile = button.market_surface
                badge_color = mix_color(theme.control, tint, .42)
                badge = tk.Label(tile.body, text=mode, bg=self._card_surface(badge_color), fg=theme.text,
                                 font=self.ui_font(7, "bold"), padx=px(3), pady=px(1), cursor="hand2")
                badge.card_backdrop_color = badge_color
                badge.pack(side="left", padx=(px(3), 0))
                badge.bind("<ButtonRelease-1>", lambda _, button=button: button.invoke())
                tile.grid(row=row, column=column, sticky="nsew", padx=px(2), pady=px(2))
                cell_width = max(cell_width, widths[0] + badge.winfo_reqwidth() + px(3) + 2 * (px(2) + px(4) + tile.inset))

        inline_width = len(columns) * cell_width + label.winfo_reqwidth() + px(10)
        stacked = False

        def place_label(width):
            nonlocal stacked
            narrow = width < inline_width
            if stacked != narrow:
                stacked = narrow
                panel.body.columnconfigure(1, weight=int(not narrow))
                panel.body.columnconfigure(0, weight=int(narrow))
                group.grid_configure(row=int(narrow), column=int(not narrow))

        panel.body.bind("<Configure>", lambda event: place_label(event.width))
        place_label(self.route_canvas.winfo_width() - 2 * panel.inset)
        return tiles

    def _render_market(self, parent, market, language):
        state, leagues, source_league = market
        english = language == "en"
        px, theme = self.layout.px, self.theme

        def select_league(league):
            self.market_league = league
            self.lookup_page = 0
            self.update(self.app.state)

        def select_unit(unit):
            self.market_unit = unit
            self.update(self.app.state)

        def sync_prices():
            self._market_view(online=self.app.website_enabled, refresh=True)
            self.update(self.app.state)

        choices = tk.Frame(parent, bg=self.hud_bg)
        choices.pack(fill="x", pady=(px(2), px(4)))
        heading = tk.Frame(choices, bg=self.hud_bg)
        heading.pack(fill="x", pady=(0, px(6)))
        heading.columnconfigure(0, weight=1)
        category_art = f"topics/market/{self.market_type}"
        title = tk.Label(heading, text=display_label(MARKET_TYPES[self.market_type], language),
                         bg=self.hud_bg, fg=theme.accent, compound="left", padx=px(2),
                         font=self.ui_font(13, "bold"), anchor="w")
        self._set_hud_icon(title, MARKET_ICONS[self.market_type], self._icon_pixels(20), theme.accent,
                           artwork=category_art)
        title.grid(row=0, column=0, sticky="w")
        stamp_font = self.ui_font(8)
        price_stand = tk.Label(heading, bg=self.hud_bg, fg=mix_color(theme.text, self.hud_bg, .18),
                               font=stamp_font, bd=0, padx=px(2), pady=px(1))
        stamps = ()

        def place_price_stand(width):
            if not stamps:
                price_stand.grid_remove()
                return
            available = width - title.winfo_reqwidth() - px(10)
            inline = next((stamp for stamp, length in stamps if length <= available), None)
            if inline:
                price_stand.configure(text=inline, anchor="e", justify="right", wraplength=0)
                price_stand.grid(row=0, column=1, columnspan=1, sticky="e", padx=(px(6), 0))
            else:
                price_stand.configure(text=stamps[0][0], anchor="w", justify="left", wraplength=max(1, width - px(4)))
                price_stand.grid(row=1, column=0, columnspan=2, sticky="ew", padx=0)

        heading.bind("<Configure>", lambda event: place_price_stand(event.width))
        league_controls = self._market_league_controls(choices, leagues, language, select_league)
        unit_panel = self._market_panel(choices)
        unit_panel.pack(fill="x")
        tk.Label(unit_panel.body, text="Price in" if english else "Preis in", bg=unit_panel.fill, fg=theme.text,
                 font=self.ui_font(9, "bold"), anchor="w").pack(side="left", padx=(px(3), px(7)))
        units = tk.Frame(unit_panel.body, bg=unit_panel.fill, width=1)
        units.pack(side="left", fill="x", expand=True)
        names = {
            "Divine Orb": ("Göttlich", "Divine"),
            "Exalted Orb": ("Erhaben", "Exalted"),
            "Chaos Orb": ("Chaos", "Chaos"),
            "Orb of Annulment": ("Annullierung", "Annulment"),
        }
        unit_controls = []
        unit_tiles = {}
        unit_font = self.ui_font(9)
        unit_icon_size = self._icon_pixels(18)
        gap = px(4)
        for column, unit in enumerate(MARKET_UNITS):
            button = self._market_choice(units, names[unit][language != "de"],
                                         lambda unit=unit: select_unit(unit), unit == self.market_unit)
            self._set_hud_icon(button, "market_currency", unit_icon_size, theme.accent,
                               artwork=market_unit_art(unit))
            button.configure(compound="none", font=unit_font)
            tile = button.market_surface
            units.columnconfigure(column, weight=1, uniform="market-units")
            tile.grid(row=0, column=column, sticky="nsew", padx=(0, gap if column < len(MARKET_UNITS) - 1 else 0))
            unit_controls.append(button)
            unit_tiles[unit] = button

        full = max(unit_font.measure(button.cget("text")) for button in unit_controls) + unit_icon_size + px(17)

        def fit_unit_labels(event):
            count = len(unit_controls)
            available = (event.width - (count - 1) * gap) // count
            compound = "left" if available >= full else "none"
            for button in unit_controls:
                if str(button.cget("compound")) != compound:
                    button.configure(compound=compound)

        units.bind("<Configure>", fit_unit_labels)
        unit_actions = tuple((button, str(button.cget("text"))) for button in unit_controls)
        unit_image = build_icon(choices, market_unit_art(self.market_unit), self._icon_pixels(13))

        def filter_prices(query):
            self.market_query = query[:QUERY_LIMIT]
            self._set_lookup(page=0)

        filter_bar = tk.Frame(parent, bg=self.hud_bg)
        filter_bar.pack(fill="x")
        if self.app.website_enabled:
            sync_label = "Sync now" if english else "Jetzt synchronisieren"
        else:
            sync_label = "Reload cache" if english else "Cache neu laden"
        sync_button = self._market_choice(filter_bar, sync_label, sync_prices)
        self._style_market_icon_button(sync_button, "refresh")
        sync_button.market_surface.pack(side="right", padx=(px(6), 0))
        search_panel = tk.Frame(filter_bar, bg=self.hud_bg)
        search_panel.pack(side="left", fill="x", expand=True)
        self.inline_search(search_panel, "Search items" if english else "Item suchen", self.market_query,
                           filter_prices, compact=True)

        results, displayed, pending = None, None, None
        date_format = "%Y-%m-%d · %H:%M" if english else "%d.%m.%Y · %H:%M"

        def update_results(next_state, *, force=False):
            nonlocal results, displayed, stamps, pending
            loading = next_state.status == "loading"
            button_state = "disabled" if loading else "normal"
            if sync_button["state"] != button_state:
                sync_button.configure(state=button_state)
            snapshot = next_state.snapshot
            if loading and snapshot is not None and snapshot.rate(self.market_unit) is not None:
                cached = displayed is not None and displayed.status == "cached" and displayed.snapshot == snapshot
                next_state = MarketState(snapshot, "cached" if cached else "ready")
            if not force and next_state == (pending[1] if pending else displayed):
                return False
            if pending is not None:
                # A newer price list replaces the one still being arranged.
                staged = self.frame_stage[0] if self.frame_stage else None
                self._retire_route_frame(self._cancel_frame_stage() if staged is pending[0] else pending[0])
                pending = None
                if not force and next_state == displayed:
                    return False
            stamps = ()
            if snapshot is not None:
                updated_at = datetime.fromtimestamp(snapshot.timestamp).strftime(date_format)
                stamp = f"{'Price data' if english else 'Preisstand'} {updated_at}"
                frequencies = ("Hourly price data", "Hourly") if english else ("Stündliche Preisdaten", "Stündlich")
                if not self.app.website_enabled:
                    frequencies = ("",)
                cache = "Cache" if next_state.status == "cached" or not self.app.website_enabled else ""
                stamp_texts = [" · ".join(filter(None, (stamp, frequency, cache)))
                               for frequency in frequencies]
                stamps = tuple((value, stamp_font.measure(value)) for value in stamp_texts)
            heading_width = heading.winfo_width()
            place_price_stand(heading_width if heading_width > 1 else self.route_canvas.winfo_width())
            updated = tk.Frame(parent, bg=self.hud_bg)
            self._render_market_results(updated, next_state, language, unit_image, source_league)

            def show():
                nonlocal results, displayed, pending
                pending = None
                if updated.winfo_manager() == "place":
                    updated.place_forget()
                parent.hover_actions = (*unit_actions, *getattr(updated, "hover_actions", ()))
                updated.pack(fill="x")
                if results is not None:
                    self._retire_route_frame(results)
                results, displayed = updated, next_state

            if (results is not None and self._menu_layout_delay() and parent is self.shown_rows
                    and parent.winfo_ismapped()):
                # Keep the current prices in view until the new list is arranged.
                pending = updated, next_state
                self._stage_frame(updated, show)
            else:
                show()
            return True

        def retarget(next_market):
            nonlocal unit_image, source_league
            next_state, _, source_league = next_market
            for unit, button in unit_tiles.items():
                self._select_market_choice(button, unit == self.market_unit)
            for ident, button in league_controls.items():
                self._select_market_choice(button, ident == self.market_league)
            unit_image = build_icon(choices, market_unit_art(self.market_unit), self._icon_pixels(13))
            if self.market_render_job is not None:
                self.window.after_cancel(self.market_render_job)
                self.market_render_job = None

            def render():
                self.market_render_job = None
                if parent is self.route_rows:
                    # Prices are converted into the selected currency even for an unchanged snapshot.
                    update_results(next_state, force=True)

            if self._menu_layout_delay():
                # Tk paints the selected tile in the same idle round, before the new price list keeps it busy.
                self.market_render_job = self.window.after_idle(render)
            else:
                render()

        parent.update_market_results = update_results
        parent.retarget_market = retarget
        update_results(state)

    def _render_market_reference_rates(self, parent, rates, language):
        px, theme = self.layout.px, self.theme
        line = FlowRow(parent, bg=self.hud_bg, gap=px(4))
        ink = mix_color(theme.text, self.hud_bg, .18)
        title = "Reference rate" if language == "en" else "Richtkurs"
        size = self._icon_pixels(15)
        prefixes = (f"{title} · ", "≈ ", "· ", "· ")
        for prefix, (unit, value) in zip(prefixes, ((self.market_unit, 1), *rates)):
            cell = tk.Label(line, text=prefix + format_price(value, language, unit), font=self.ui_font(9),
                            bg=self.hud_bg, fg=ink, compound="right", padx=px(2), pady=px(1), anchor="w")
            cell.image = build_icon(cell, market_unit_art(unit), size)
            if cell.image:
                cell.configure(image=cell.image)
            else:
                name = MARKET_UNITS[unit] if language == "de" else unit
                cell.configure(text=cell["text"] + " " + name)
        return line

    def _market_sparkline(self, parent, points, language):
        px = self.layout.px
        width, height, margin = px(40), px(14), px(2)
        chart = tk.Canvas(parent, width=width, height=height, bd=0, highlightthickness=0, bg=parent.cget("bg"))
        chart.pack(side="right", padx=(px(5), 0))
        if len(points) < 2:
            return chart, ""
        start, first = points[0]
        end, last = points[-1]
        low = min(value for _, value in points)
        high = max(value for _, value in points)
        coords = []
        for timestamp, value in points:
            x = margin + (timestamp - start) / (end - start) * (width - 2 * margin)
            y = height / 2 if low == high else margin + (high - value) / (high - low) * (height - 2 * margin)
            coords.extend((x, y))
        color = SUCCESS if last > first else DANGER if last < first else MUTED
        chart.create_line(*coords, fill=self.section_color(color), width=max(1, px(1)), tags="price_trend")
        english = language == "en"
        dates = "%b %d %H:%M" if english else "%d.%m. %H:%M"
        label = "Price history" if english else "Preisverlauf"
        period = " – ".join(datetime.fromtimestamp(timestamp).strftime(dates) for timestamp in (start, end))
        change = f" · {(last / first - 1) * 100:+.1f} %" if first > 0 else ""
        if not english:
            change = change.replace(".", ",")
        return chart, f"{label} · {period}{change}"

    def _render_market_results(self, parent, state, language, unit_image, source_league):
        english = language == "en"
        px, theme = self.layout.px, self.theme
        snapshot = state.snapshot

        def wrap_label(event, inset=0):
            width = max(1, event.width - 2 * inset)
            if event.widget.winfo_pixels(event.widget["wraplength"]) != width:
                event.widget.configure(wraplength=width)

        if snapshot is None and state.status == "loading":
            panel = self._market_panel(parent)
            panel.pack(fill="x", pady=(px(4), 0))
            label = ("Loading market prices…" if english else "Marktpreise werden geladen…") if self.app.website_enabled else (
                "Loading cached prices…" if english else "Preis-Cache wird geladen…")
            message = tk.Label(panel.body, text=label, bg=panel.fill, fg=theme.text, font=self.ui_font(10),
                               anchor="w", justify="left", width=1, padx=px(3), pady=px(5))
            message.pack(fill="x")
            message.bind("<Configure>", lambda event: wrap_label(event, px(3)))
            return

        def toggle_all_prices():
            self.market_show_all = not self.market_show_all
            self._set_lookup(page=0)

        rates = snapshot.reference_rates(self.market_unit) if snapshot is not None else ()
        if rates or not self.market_query:
            metadata = tk.Frame(parent, bg=self.hud_bg)
            metadata.pack(fill="x", pady=(0, px(4)))
            metadata.columnconfigure(0, weight=1)
            line = self._render_market_reference_rates(metadata, rates, language) if rates else None
            if line is not None:
                line.grid(row=0, column=0, sticky="ew")
            if not self.market_query:
                label = ("Popular items" if english else "Wichtige Items") if self.market_show_all else (
                    "All items" if english else "Alle Items zeigen")
                button = self._market_choice(metadata, label, toggle_all_prices)
                button.configure(font=self.ui_font(8, "bold"))
                tile = button.market_surface
                tile.grid(row=0, column=1, sticky="e", padx=(px(4), 0))
                if line is not None:
                    cells = line.winfo_children()
                    line_width = sum(cell.winfo_reqwidth() for cell in cells) + (len(cells) - 1) * line.gap

                    def place_toggle(event):
                        stacked = event.width < line_width + tile.winfo_reqwidth() + px(4)
                        line.grid_configure(columnspan=2 if stacked else 1)
                        tile.grid_configure(row=int(stacked), padx=0 if stacked else (px(4), 0),
                                            pady=(px(2), 0) if stacked else 0)

                    metadata.bind("<Configure>", place_toggle)
        if snapshot is not None and snapshot.rate(self.market_unit) is None:
            if state.status == "loading":
                text = "Loading exchange rate." if english else "Umrechnungskurs wird geladen."
            else:
                text = "Exchange rate unavailable." if english else "Umrechnungskurs nicht verfügbar."
            self.pack_message(parent, text, points=9, padding=2)
        if not self.app.website_enabled and snapshot is None:
            status = "Website content is disabled in Settings." if english else "Website-Inhalte sind in den Optionen deaktiviert."
        elif state.status == "unavailable":
            status = ("Market prices for this league are currently unavailable." if english else
                      "Marktpreise für diese Liga sind derzeit nicht verfügbar.")
        elif snapshot is not None and not snapshot.rows:
            status = "No exchange prices for this league." if english else "Für diese Liga liegen keine Marktpreise vor."
        else:
            status = ""
        if status:
            self.pack_message(parent, status, points=9, padding=2)
        rows = market_rows(self.market_type, snapshot, self.market_query, show_all=self.market_show_all)
        if not rows:
            message = ("No matching items." if english else "Keine passenden Items.") if self.market_query else (
                "No items in this category." if english else "Keine Items in dieser Kategorie.")
            self.pack_message(parent, message, points=10)
        pages = max(1, (len(rows) + MARKET_PAGE_SIZE - 1) // MARKET_PAGE_SIZE)
        page = min(self.lookup_page, pages - 1)
        start = page * MARKET_PAGE_SIZE
        page_rows = rows[start:start + MARKET_PAGE_SIZE]
        histories = [item.trend(self.market_unit) for item in page_rows]
        show_trends = any(len(points) >= 2 for points in histories)
        trend_actions = []
        quotes = self._market_panel(parent) if page_rows else None
        lexicon_links = self.lookup_category_available("lexicon")
        if quotes is not None:
            quotes.pack(fill="x")
        for index, (item, points) in enumerate(zip(page_rows, histories)):
            if index:
                tk.Frame(quotes.body, bg=self._card_border(theme.edge) or quotes.fill, height=px(1)).pack(fill="x")
            row = tk.Frame(quotes.body, bg=quotes.fill)
            row.pack(fill="x", pady=px(1))
            label = item.label(language)
            if self.favorites_visible:
                self.favorite_button(row, ("market", self.market_type, item.id), label).pack(side="left")
            quote = snapshot.quote(item, self.market_unit) if snapshot else None
            price = format_price(quote, language, self.market_unit)
            # The price closes the row on the right; its trend stands to the left of it.
            tk.Label(row, text=price, font=self.ui_font(10), bg=quotes.fill, fg=theme.text,
                     image=unit_image if quote is not None else "", compound="right", padx=px(2),
                     anchor="e").pack(side="right", padx=(px(4), px(1)))
            if show_trends:
                chart, trend_hint = self._market_sparkline(row, points, language)
                if trend_hint:
                    trend_actions.append((chart, trend_hint))
            artwork = tk.Label(row, bg=quotes.fill, bd=0)
            icon_size = self._icon_pixels(24)
            artwork.image = build_icon(artwork, market_art(item), icon_size)
            if artwork.image:
                artwork.configure(image=artwork.image)
            else:
                self._set_hud_icon(artwork, MARKET_ICONS[self.market_type], icon_size, theme.accent,
                                   artwork=f"topics/market/{self.market_type}")
            artwork.pack(side="left", padx=(px(2), px(4)))
            if lexicon_links:
                self._market_name_link(row, label, item, quotes.fill)
            else:
                name = tk.Label(row, text=label, font=self.ui_font(10), bg=quotes.fill, fg=theme.text,
                                anchor="w", justify="left", width=1)
                name.pack(side="left", fill="x", expand=True)
                name.bind("<Configure>", wrap_label)
        parent.hover_actions = tuple(trend_actions)
        footer = FlowRow(parent, bg=self.hud_bg, gap=px(4))
        footer.pack(fill="x", pady=(px(4), 0))
        if page:
            self.small_button(footer, "‹", lambda: self._set_lookup(page=page - 1))
        if pages > 1:
            tk.Label(footer, text=f"{page + 1} / {pages}", bg=self.hud_bg, fg=theme.text, font=self.ui_font(9))
        if page + 1 < pages:
            self.small_button(footer, "›", lambda: self._set_lookup(page=page + 1))
        source = "On Buildschmiede ↗" if english else "Auf Buildschmiede ↗"
        self.small_button(footer, source, lambda: webbrowser.open(
            market_url(language, self.market_type, source_league)))

    def _market_name_link(self, row, label, item, fill):
        """Item name with a small arrow right after the text that opens the item's lexicon entry."""
        px = self.layout.px
        cell = tk.Frame(row, bg=fill, width=1)
        cell.pack(side="left", fill="x", expand=True)
        name = tk.Label(cell, text=label, font=self.ui_font(10), bg=fill, fg=self.theme.text,
                        anchor="w", justify="left", wraplength=px(160), cursor="hand2")
        arrow = tk.Label(cell, text="↗", font=self.ui_font(9, "bold"), bg=fill, fg=self.theme.accent,
                         padx=px(2), cursor="hand2")
        name.pack(side="left")
        arrow.pack(side="left", anchor="n")

        def fit(event):
            width = max(1, event.width - arrow.winfo_reqwidth())
            if name.winfo_pixels(name["wraplength"]) != width:
                name.configure(wraplength=width)

        def enter(_event):
            name.configure(fg=self.theme.accent)

        def leave(_event):
            name.configure(fg=self.theme.text)

        cell.bind("<Configure>", fit)
        for widget in (name, arrow):
            widget.bind("<Button-1>", lambda _event: self._open_market_lexicon(item))
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)
            if self.desktop_mode:
                self._bind_new_page_tab(widget, lambda: self._open_market_lexicon(item))

    def _market_lexicon_entry(self, item):
        language = self.app.language
        key = search_text(item.name)
        _, items = lexicon_terms_and_items(language, self.app.website_lexicon())
        entry = next((entry for entry in items if search_text(entry.target["row"]["name"]) == key), None)
        if entry is None:
            entry = next((entry for entry in catalogue_entries(language, "nodes")
                          if entry.target["facet"] == "support" and search_text(entry.target["row"]["name"]) == key), None)
        return entry

    def _open_market_lexicon(self, item):
        if self.app.locked_mouse_passthrough:
            return
        entry = self._market_lexicon_entry(item)
        if entry is not None:
            self._set_lookup("lexicon", entry=entry)

    def _lookup_tiles(self, parent, tiles, *, columns=3):
        px = self.layout.px
        gap = px(6)
        controls = FlowRow(parent, bg=self.hud_bg, gap=gap, distribute=True, max_columns=columns)
        controls.pack(fill="x", pady=(0, gap))
        for tile in tiles:
            self._lookup_tile(controls, tile, padding=(px(7), px(7)), wrap=px(145), icon_size=22, stacked=True)

    def _lookup_grid(self, parent, tiles, *, roomy=False, build_actions=False, shortcuts="", selected_label=None):
        px = self.layout.px
        if build_actions:
            tiles = iter(tiles)
            self._build_lookup_actions(parent, next(tiles))
            shortcuts = "builds"
        tiles = tuple(tiles)
        if not tiles:
            return
        grouped, faq_shortcuts = bool(shortcuts), shortcuts == "faq"
        market_shortcuts = shortcuts in {"market", "market-categories"}
        market_categories = shortcuts == "market-categories"
        gap = px(5 if grouped else 4)
        grid = tk.Frame(parent, bg=self.hud_bg, width=1)
        grid.pack(fill="x", pady=(0, px(3) if grouped or roomy else 0))
        wide = self.guide_section == "lookup" and self.desktop_mode
        wrap = 0 if grouped else px(220 if roomy or wide else 106)
        cells = []
        minimum_width = 0 if market_shortcuts else self.layout.content_px(144 * self.layout.scale / 100)
        extra_padding = 2 if self.desktop_mode else 0
        faq_wrap = self.layout.content_px(128 * self.layout.scale / 100)
        category_padding = px(5 + extra_padding)
        row_minimum = (2 * self.ui_font(10, "bold").metrics("linespace") +
                       2 * (category_padding + px(2)) + gap) if market_categories else 0

        for index, tile in enumerate(tiles):
            has_portrait = len(tile) > 4 and bool(tile[4])
            if grouped:
                vertical_padding = px((2 if has_portrait or faq_shortcuts else 3) + extra_padding)
                padding, points = (px(6), category_padding if market_categories else vertical_padding), 10
                selected = tile[0] == selected_label
                emphasis = selected
                cell, button = self._lookup_shortcut_card(
                    grid, tile, padding=padding, icon_size=30 if market_categories else 22,
                    points=points, portrait_size=25,
                    emphasis=emphasis, icon_tone=self.theme.accent if faq_shortcuts or emphasis else self.theme.text,
                )
                limit = faq_wrap if faq_shortcuts else None
                if shortcuts == "beginner":
                    focus_edge = mix_color(self.theme.edge, self.theme.text, .25)
                    cell.focus_color = focus_edge
                    button.configure(highlightcolor=focus_edge)
                if selected:
                    button.configure(fg=self.theme.accent)
                if limit is not None:
                    button.configure(wraplength=limit)
            else:
                if roomy:
                    padding, icon_size, points = (px(7), px(5 + extra_padding)), 20, 10
                else:
                    # The narrow scroll and checklist drawings occupy less of their square.
                    icon_size = 19 if tile[1] in {"quest", "checklist"} else 17
                    padding, points = (px(4), px(3 + extra_padding)), 9
                cell = button = self._lookup_tile(grid, tile, padding=padding, wrap=wrap, icon_size=icon_size,
                                                  portrait_size=24 if roomy else 22, points=points)
                limit = None if wide else wrap
            self._fit_lookup_label(button, padding[0], limit, class_points=points if has_portrait else None)
            cells.append(cell)
            if wide or market_shortcuts:
                text_width = self.ui_font(points, "bold").measure(tile[0])
                if limit:
                    text_width = min(text_width, limit)
                if wide and has_portrait:
                    text_width = self.ui_font(points - 1, "bold").measure(tile[0])
                chrome = self._lookup_label_chrome(button, padding[0]) + (px(4) if grouped else 0)
                minimum_width = max(minimum_width, text_width + chrome)

        columns = 0
        rows = 0

        def reflow(count):
            nonlocal columns, rows
            if count == columns:
                return
            for column in range(max(count, columns)):
                enabled = column < count
                grid.columnconfigure(column, weight=int(enabled), uniform="lookup" if enabled else "")
            columns = count
            row_count = (len(cells) + columns - 1) // columns
            for position, widget in enumerate(cells):
                row, column = divmod(position, columns)
                vertical_gap = ((0, gap if faq_shortcuts or row + 1 < row_count else 0) if grouped else
                                (gap if row else 0, 0) if roomy else (0, gap))
                widget.grid(row=row, column=column, sticky="nsew",
                            padx=(0, gap) if column + 1 < columns else 0, pady=vertical_gap)
            if faq_shortcuts or market_categories or not (grouped or roomy):
                for row in range(max(rows, row_count)):
                    enabled = row < row_count
                    grid.rowconfigure(row, weight=int(enabled), uniform="lookup" if enabled else "",
                                      minsize=row_minimum if enabled else 0)
                rows = row_count

        if (wide or market_shortcuts) and len(cells) > 2:
            max_columns = 3 if grouped and not build_actions else 4

            def fit(event):
                count = min(max_columns, len(cells), (event.width + gap) // (minimum_width + 2 * gap))
                reflow(max(2, count))

            grid.bind("<Configure>", fit)
        reflow(2)

    def _lookup_shortcut_card(self, parent, tile, *, padding, icon_size, points, portrait_size=25,
                              emphasis=False, icon_tone=None):
        theme, px = self.theme, self.layout.px
        surface = self.card_shell(parent, border=theme.accent if emphasis else theme.edge, radius=px(6), inset=px(2))
        button = self._lookup_tile(surface.body, tile, padding=padding, wrap=0, icon_size=icon_size,
                                   portrait_size=portrait_size, points=points, grouped=True, icon_tone=icon_tone)
        button.pack(fill="both", expand=True)
        surface.activate(button)
        return surface, button

    def _lookup_label_chrome(self, button, padding):
        return button.hud_icon.width() + 2 * padding + self.layout.px(6) + getattr(button, "lookup_badge_width", 0)

    def _fit_lookup_label(self, button, padding, limit, *, class_points=None):
        space = self._lookup_label_chrome(button, padding)
        label = str(button.cget("text"))
        class_fonts = ([self.ui_font(points, "bold") for points in range(class_points, 6, -1)]
                       if class_points else [])

        def fit(_event):
            # Cached lookup pages have no viewport until they are mounted again.
            if not button.winfo_viewable():
                return
            available = button.winfo_width() - space
            width = max(1, min(limit, available) if limit is not None else available)
            if isinstance(button, AttributeGradientButton):
                button.set_wraplength(width)
            elif button.winfo_pixels(button.cget("wraplength")) != width:
                button.configure(wraplength=width)
            if class_fonts:
                font = str(next((font for font in class_fonts if font.measure(label) <= width), class_fonts[-1]))
                if isinstance(button, AttributeGradientButton):
                    if button.style.lookup(button.style_name, "font") != font:
                        button.style.configure(button.style_name, font=font)
                elif button.cget("font") != font:
                    button.configure(font=font)

        button.bind("<Configure>", fit, add="+")
        button.bind("<Map>", fit, add="+")

    def _lookup_tile(self, parent, tile, *, padding, wrap, icon_size, portrait_size=22, points=9, stacked=False,
                     grouped=False, icon_tone=None):
        label, icon, tone, action, *art = tile
        key = art[0] if art else None
        artwork = art[1] if len(art) > 1 else ""
        font = self.ui_font(points, "bold")
        if isinstance(tone, tuple) and not grouped and self.card_background == "opaque":
            colors = tuple(self.section_color(color) for color in tone)
            tone = colors[0]
            ink = mix_color(mix_color(*colors, .5), self.theme.text, .2)
            button = AttributeGradientButton(parent, label, action, key=key, colors=colors,
                                             surface=self.theme.control, ink=ink, font=font,
                                             padding=padding, wraplength=wrap)
        else:
            button = self.small_button(parent, label, action)
            if grouped:
                tone = self.theme.text
                surface = parent.cget("bg")
                active = self._card_surface(mix_color(self.theme.control, self.theme.text, .08))
                button.configure(bd=0, relief="flat", overrelief="flat", highlightbackground=surface)
            elif tone is None:
                control = self.theme.control
                gray = round(sum(int(control[i:i+2], 16) for i in (1, 3, 5)) / 3)
                tint = mix_color("#" + f"{gray:02x}" * 3, "#888888", .24)
                surface = self._card_surface(tint)
                button.card_backdrop_color = tint
                tone = self.theme.text
                active = self._card_surface(mix_color(tint, "#888888", .18))
                button.configure(bd=0, relief="flat", overrelief="flat", highlightbackground=surface)
            else:
                if isinstance(tone, tuple):
                    tone = mix_color(*tone, .5)
                tone = self.section_color(tone)
                tint = mix_color(self.theme.control, tone, .16)
                button.card_backdrop_color = tint
                surface = self._card_surface(tint)
                active = self._card_surface(mix_color(self.theme.control, tone, .28))
                button.configure(highlightbackground=self._card_border(tone) or surface)
            alignment = "center" if stacked else "left"
            button.configure(compound="top" if stacked else "left", anchor="center" if stacked else "w",
                             justify=alignment, font=font, wraplength=wrap, padx=padding[0], pady=padding[1],
                             bg=surface, fg=tone, activebackground=active, activeforeground=self.theme.text)
        portrait_pixels = self._icon_pixels(portrait_size)
        photo = build_class_photo(button, key, portrait_pixels) if key else None
        if photo is not None:
            button.configure(image=photo)
            button.hud_icon = photo
        else:
            icon_pixels = portrait_pixels if key else self._icon_pixels(icon_size)
            self._set_hud_icon(button, icon, icon_pixels, self.theme.text if key else icon_tone or tone, artwork=artwork)
        if grouped and key in BUILD_CLASS_ATTRIBUTES:
            self._lookup_class_badges(button, BUILD_CLASS_ATTRIBUTES[key])
        return button

    def _lookup_class_badges(self, button, attributes):
        px = self.layout.px
        surface = self.theme.control
        badges = tk.Frame(button, bg=button.cget("bg"), cursor="hand2")
        inset, gap = px(4), px(2)
        button.lookup_badge_width = inset
        badges.bind("<ButtonRelease-1>", lambda _event: button.invoke())
        for attribute in attributes:
            title, raw_color = GEM_ATTRIBUTE_BADGES[attribute]
            color = self.section_color(raw_color)
            fill = mix_color(surface, color, .05)
            badge = tk.Label(badges, text=title.upper(), fg=color, bg=fill, bd=0,
                             padx=gap, pady=px(1), font=self.ui_font(7, "bold"), cursor="hand2",
                             highlightthickness=px(1), highlightbackground=mix_color(surface, color, .74))
            badge.pack(side="left", padx=(gap, 0))
            badge.bind("<ButtonRelease-1>", lambda _event: button.invoke())
            button.lookup_badge_width += badge.winfo_reqwidth() + gap
        badges.place(relx=1, rely=.5, x=-inset, anchor="e")

    def _open_league_lexicon(self):
        self.lexicon.group, self.lexicon.facet = "league", ""
        self.lexicon.query, self.lexicon.base = "", None
        self._set_lookup("lexicon", query="")

    def _faq_action(self, parent, faq):
        language = self.app.language
        english = language == "en"
        target = faq["target"]
        dependency = target["dependency"]
        anchor = target["anchor"]
        if dependency == "constructs" and self.lookup_category_available("constructs"):
            self.small_button(parent, display_label(CATEGORIES["constructs"], language),
                              lambda: self._set_lookup("constructs", query="")).pack(anchor="w", pady=4)
        elif dependency == "atlas" and self.lookup_category_available("atlas"):
            self.small_button(parent, "Atlas quests" if english else "Atlas-Quests",
                              lambda: self.open_atlas_tab("quests", anchor, from_lookup=True)).pack(anchor="w", pady=4)
        elif target["path"].startswith("/lexikon/") and self.lookup_category_available("lexicon"):
            if dependency == "mechanics" and anchor == "lexikon-filter":
                self.small_button(parent, "League mechanics" if english else "Liga-Mechaniken",
                                  self._open_league_lexicon).pack(anchor="w", pady=4)
                return
            slug = anchor.removeprefix("begriff-")
            terms = self.app.website_lexicon()
            term = next((t for t in terms.values() if t.get("slug") == slug), None)
            if term:
                local = next(published_terms(language, {term["id"]: term}), None)
                if local:
                    self.small_button(parent, local.title,
                                      lambda: self._pick_lookup(local)).pack(anchor="w", pady=4)
        elif faq.get("build") and self.lookup_category_available("builds"):
            build = next((b for b in self.companion.data.get("builds", ()) if b["id"] == faq["build"]), None)
            if build:
                local = make("builds", build["name"], target=build)
                self.small_button(parent, build["name"],
                                  lambda: self._set_lookup("builds", query="", entry=local)).pack(anchor="w", pady=4)
        elif faq["id"] == "loot-craft-sell" and self.allows("crafting"):
            title = "Crafting Helper" if english else "Crafting-Helfer"
            self.small_button(parent, title,
                              lambda: self._pick_lookup(make("tools", title, "crafting-helper"))).pack(anchor="w", pady=4)

    def lookup_badge_color(self, entry, accent=None):
        if league := LEAGUE_VISUALS.get(entry.league):
            return self.section_color(league[0])
        kind = lookup_kind(entry)
        if kind == "omen":
            accent = None
        accent = accent or LOOKUP_VISUALS.get(kind, ("lookup", None))[1]
        if accent:
            return self.section_color(accent)
        muted = mix_color(self.theme.control, self.theme.text, .76)
        shade = round(sum(int(muted[i:i + 2], 16) for i in (1, 3, 5)) / 3)
        return "#" + f"{shade:02x}" * 3

    def style_lookup_badge(self, widget, color, *, tint=.13):
        backdrop = self.theme.control
        effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
        if effects in {"cards", "both"}:
            backdrop = mix_color(backdrop, color, tint)
        widget.card_backdrop_color = backdrop
        surface = self._card_surface(backdrop)
        widget.configure(fg=color, bg=surface, highlightthickness=0)
        if isinstance(widget, tk.Button):
            widget.configure(activeforeground=color, activebackground=surface)

    def _lookup_result_row(self, parent, entry, tag, *, alternate=""):
        px = self.layout.px
        kind = lookup_kind(entry)
        area = kind
        if entry.category == "overlay-menu":
            area = "atlas" if entry.target[:1] == ("endgame",) else LOOKUP_MENU_AREAS.get(entry.target[:2], kind)
        elif entry.category == "atlas" and kind == "overlay-menu":
            area = "atlas"
        icon, accent = LOOKUP_VISUALS.get(area, ("lookup", None))
        ref, fallback_art = entry.artwork, ""
        if entry.category == "lexicon":
            art_accent, ref = lexicon_entry_visual(entry)
            if art_accent:
                accent = art_accent
        elif kind == "faq" and (topic := FAQ_TOPICS.get(entry.target["topic"])):
            _, icon, accent = topic
        elif kind == "market" or (entry.category == "overlay-menu" and entry.target[:2] == ("lookup", "market")):
            market = entry.target[0] if kind == "market" else (entry.target[2:] or ("Currency",))[0]
            icon, fallback_art = MARKET_ICONS[market], f"topics/market/{market}"
        elif (kind == "atlas" and entry.target["tab"] == "crafting" and entry.favorite_ref
              and (slot := ATLAS_SLOT_ART.get(entry.favorite_ref[-1]))):
            ref = f"assets/ui/icon_{slot}.png"
        color = self.lookup_badge_color(entry, accent)
        size = self._icon_pixels(18)
        if kind == "builds":
            image = build_class_photo(parent, build_entry_class(entry.target), size=size)
        else:
            image = build_icon(parent, ref, size) or build_icon(parent, fallback_art, size)
        badge = " · ".join(filter(None, (tag, entry.details[0]))) if entry.category == "shortcuts" else tag
        row, _ = self.lookup_row(parent, entry.title, lambda: self._pick_lookup(entry), icon, color,
                                 badge=badge, image=image, subtitle=alternate)
        right_column = 2
        if attributes := gem_attribute_badges(self, row, entry):
            for label in attributes.winfo_children():
                self.style_lookup_badge(label, label.cget("fg"), tint=.16)
            attributes.grid(row=0, column=right_column, sticky="e", padx=(px(2), 0))
            right_column += 1
        if self.favorites_visible:
            self.favorite_button(row, lookup_favorite_path(entry), entry.title).grid(row=0, column=right_column, sticky="e")

    def lookup_row(self, parent, title, action, icon, color, *, badge="", image=None, subtitle=""):
        px = self.layout.px
        theme = self.theme
        size = self._icon_pixels(18)
        row = tk.Frame(parent, bg=self.hud_bg)
        row.pack(fill="x", pady=(0, px(2)))
        row.columnconfigure(0, weight=1)
        button = self.small_button(row, title, action)
        button.configure(anchor="w", justify="left", compound="left", bg=self.hud_bg, bd=0,
                         relief="flat", overrelief="flat", highlightbackground=self.hud_bg,
                         padx=self.layout.content_px(5), pady=self.layout.content_px(7),
                         wraplength=max(1, self.layout.width - size - px(125)))
        if image:
            button.configure(image=image)
            button.hud_icon = image
        else:
            self._set_hud_icon(button, icon, size, color)
        button.grid(row=0, column=0, sticky="nsew")
        button.bind("<Configure>", lambda event: button.configure(wraplength=max(1, event.width - size - px(12))))
        badge_label = None
        if badge:
            badge_font = self.ui_font(8, "bold")
            wrap_width = max(self.layout.content_px(100), min(badge_font.measure(badge), self.layout.content_px(150)))
            badge_label = self.small_button(row, badge, action)
            self.style_lookup_badge(badge_label, color)
            badge_label.configure(takefocus=False,
                                  padx=self.layout.content_px(5), pady=px(3 if self.desktop_mode else 2),
                                  wraplength=wrap_width, font=badge_font,
                                  relief="flat", overrelief="flat", bd=0)
            if badge_font.measure(badge) > wrap_width:
                # Tk can request less space than the wrap limit after a word break.
                # Reserve the text width and padding for multiline values.
                row.columnconfigure(1, minsize=wrap_width + 2 * self.layout.content_px(5) + px(6))
            badge_label.grid(row=0, column=1, sticky="ew", padx=(px(4), px(2)))
        if subtitle:
            alternate = self.small_button(row, subtitle, action)
            alternate.configure(anchor="w", justify="left", bg=self.hud_bg, bd=0, takefocus=False,
                                relief="flat", overrelief="flat", highlightbackground=self.hud_bg,
                                padx=size + self.layout.content_px(5), pady=0, font=self.ui_font(8),
                                fg=mix_color(theme.text, self.hud_bg, .24))
            alternate.grid(row=1, column=0, sticky="ew")
            alternate.bind("<Configure>", lambda event: alternate.configure(
                wraplength=max(1, event.width - 2 * size - px(12))))
        tk.Frame(row, bg=theme.edge, height=1).grid(row=2 if subtitle else 1, column=0, columnspan=4, sticky="ew")
        if self.desktop_mode:
            for widget in (button, badge_label, alternate if subtitle else None):
                if widget is not None:
                    self._bind_new_page_tab(widget, action)
        return row, badge_label

    def _pick_lookup(self, entry):
        if not self.lookup_entry_available(entry):
            return
        if lookup_kind(entry) == "overlay-menu" and (self.app.locked_mouse_passthrough or self.lookup_dialog
                                                     or self.app.welcome is not None or self.app.settings_visible()):
            return
        if entry.category == "overlay-menu":
            self._open_lookup_menu(entry.target)
        elif entry.category == "campaign":
            self._show_lookup_area(entry.target)
        elif entry.category == "boss":
            self._show_boss(entry.target)
        elif entry.category == "build-section":
            build, stage, topic = entry.target
            self.app.show_build_guide(build, stage, topic=topic)
        elif entry.category == "market":
            category, name = entry.target
            self._set_lookup("market", subcategory=category, market_query=name)
        elif entry.category == "atlas":
            if entry.target["tab"] == "home":
                self._open_endgame_home()
            else:
                self.open_atlas_tab(entry.target["tab"], entry.target.get("anchor"),
                                    page_title=entry.target.get("page_title"), from_lookup=True)
        elif entry.target == "build-planner-web":
            self.companion.open_planner_website()
        elif entry.category == "tools":
            if entry.target == "regex":
                self.app.regex_state.query, self.app.regex_state.page = "", 0
            elif entry.target == "affixes":
                self.affix_browser = AffixBrowser()
            self._set_lookup("tools", query="", entry=entry)
        elif entry.category == "lexicon":
            self._set_lookup("lexicon", entry=entry)
        else:
            self._set_lookup(entry.category, entry=entry)

    def _open_lookup_menu(self, target):
        match target:
            case ("tab", tab):
                self._activate_hud_tab(tab, search_result=True)
            case ("settings", *page):
                self.app.open_settings(page=page[0] if page else None)
            case ("home",):
                self._lookup_home()
            case ("notes",):
                self.toggle_notes(search_result=True)
            case ("campaign-boss",):
                self._show_boss(self._lookup_campaign_boss())
            case ("endgame", page):
                self.open_atlas_tab(page, from_lookup=True)
            case ("lookup", category, *subcategory):
                self._set_lookup(category, subcategory=subcategory[0] if subcategory else None)
            case ("league-lexicon",):
                self._open_league_lexicon()
            case ("import-build",):
                self.app.import_build()

    def _speedrun_clock_text(self, state):
        visible = self.welcome_sample.timer_visible if self.welcome_sample else self.app.timer_visible
        if not self.allows("timers") or not visible:
            return ""
        clock = server.timer_snapshot(state)
        marker = "▶" if clock["status"] == "live" else "Ⅱ"
        return f"{marker} {format_time(timer_elapsed(clock, time.time()))}"

    def _update_metrics(self, state, level_check):
        if self.content_hidden:
            return
        clock_text = "" if self.vertical_hud else self._speedrun_clock_text(state)
        boss_text = ""
        if not self.welcome_sample and self.allows("timers") and self.app.boss_seconds is not None:
            seconds = time.monotonic() - self.app.boss_started if self.app.boss_started else self.app.boss_seconds
            boss_text = f"Boss {format_time(seconds)}"
        if clock_text:
            self.speedrun_clock.configure(bg=self.hud_bg, activebackground=self.hud_bg, font=self.ui_font(9, "bold"),
                                          anchor="e", padx=4, pady=2)
        for column, (widget, text) in enumerate(((self.speedrun_clock, clock_text), (self.boss_metric, boss_text)), 1):
            if text:
                widget.configure(text=text)
                if not widget.winfo_manager():
                    widget.grid(in_=self.telemetry, row=0, column=column, sticky="e")
            elif widget.winfo_manager() == "grid":
                widget.grid_remove()

        badge = self.view_mode == "focus" or self.desktop_mode
        compare = self._can_compare_level(level_check)
        show_level = (self.active_guide_tab not in {"build", "lookup"}
                      and (badge or self.allows("campaign_tools")) and self._show_level(level_check, compare))
        if show_level:
            font = self.ui_font(10 if self.desktop_mode else 9, "bold")
            reserved = sum(widget.winfo_reqwidth() for widget, text in
                           ((self.speedrun_clock, clock_text), (self.boss_metric, boss_text)) if text)
            width = (self.window.winfo_width() if self.desktop_mode else self.layout.width) - reserved - self.layout.px(12)
            if badge:
                self._style_level_badge(self.level_status, level_check, compare, width, self.hud_bg, font)
                self.level_status.grid(row=0, column=0, sticky="w", pady=(0, self.layout.px(3)))
            else:
                text, color = self._level_text(level_check, compare, max(1, width - 8), font)
                self.level_status.configure(text=text, fg=color, bg=self.hud_bg, font=font, width=1, padx=4, pady=2)
                self.level_status.grid(row=0, column=0, sticky="ew", pady=0)
        elif self.level_status.winfo_manager():
            self.level_status.grid_remove()

        if clock_text or boss_text or show_level:
            if not self.telemetry.winfo_manager():
                self.telemetry.grid(row=self._hud_row(4), column=0, sticky="ew")
        elif self.telemetry.winfo_manager():
            self.telemetry.grid_remove()

    def _can_compare_level(self, check):
        return "areaLevel" in check and (self.welcome_sample is not None or not self.app.in_endgame)

    def _show_level(self, check, compare):
        visible = self.welcome_sample.level_visible if self.welcome_sample else self.app.level_visible
        return visible and (compare or check.get("characterLevel") is not None)

    def _update_objective_level(self, state, surface):
        check = state.get("levelCheck", {})
        compare = self._can_compare_level(check)
        if self._show_level(check, compare):
            px = self.layout.px
            font = self.ui_font(9, "bold")
            self._style_level_badge(self.objective_level, check, compare,
                                    self.objective_bar.winfo_width() - 2 * px(OBJECTIVE_INSET), surface, font)
            self.objective_level.grid(row=0, column=0, sticky="w", pady=(0, px(2)))
        else:
            self.objective_level.grid_remove()

    def _style_level_badge(self, label, check, compare, width, surface, font):
        px = self.layout.px
        text, color = self._level_text(check, compare, max(1, width - 2 * px(7)), font, badge=True)
        if self.card_background == "opaque":
            surface = mix_color(self.theme.control, color, .16 if color != self.theme.text else .06)
        label.configure(text=text, fg=color, bg=surface, font=font, width=0, padx=px(7), pady=px(2))

    def _level_text(self, check, compare, max_width, font, *, badge=False):
        level = check.get("characterLevel")
        level_label = "Stufe" if self.display_language == "de" else "Lv"
        prefix = f"{level_label} {level if level is not None else '—'}"
        if not compare:
            return prefix, self.theme.text
        en = self.display_language == "en"
        area = check["areaLevel"]
        area = area if area is not None else "—"
        base = f"{prefix} · {'Area' if en else 'Gebiet'} {area}"
        severity = check.get("severity")
        if not severity:
            if level is None:
                detail = "Waiting for level-up" if en else "Warte auf Level-up"
            else:
                detail = "Waiting for area level" if en else "Warte auf Gebietsstufe"
            text = f"{base} · {detail}"
            return (text if font.measure(text) <= max_width else base), self.theme.text

        names = {"in_range": ("Im Levelbereich", "In range"), "under": ("Unterlevelt", "Underleveled"),
                 "over": ("Überlevelt", "Overleveled")}
        colors = {"green": SUCCESS, "amber": QUEST, "red": HUD_COLLAPSED_RED}
        color = status_color(self.theme, colors[severity])
        status = check["status"]
        xp = f"≈{check['xpMultiplier']:.0%} XP"
        sign = {"in_range": "✓", "under": "↓", "over": "↑"}[status]
        status_label = f"{sign} {names[status][en]}" if badge else names[status][en]
        text = f"{base} · {status_label} · {xp}"
        if font.measure(text) > max_width:
            compact_levels = f"{prefix}/{area} · {status_label} · {xp}"
            if badge and font.measure(compact_levels) <= max_width:
                return compact_levels, color
            short = f"{prefix}/{area} {sign} · {xp}" if badge else f"{level}/{area} {sign} · {xp}"
            text = short if font.measure(short) <= max_width or not badge else f"{sign} {xp}"
        return text, color

    def toggle_content(self, *, automatic=False):
        """Temporarily hide the navigation and content while keeping the quick controls."""
        if self.desktop_mode:
            return
        if not automatic:
            self.app.auto_collapsed_for_context = False
            self.app.ignored_collapse_triggers = self.app.collapse_triggers
        self.content_hidden = not self.content_hidden
        if self.content_hidden:
            self.expanded_height = self.layout.height
            self.layout.expanded_height = self.expanded_height
            self.navigation.grid_remove()
            self.navigation.place_forget()
            self.objective_bar.place_forget()
            self.objective_actions.place_forget()
            self.body.grid_remove()
            self.lookup_bar.grid_remove()
            self.telemetry.grid_remove()
            self.feedback.grid_remove()
            self.shell.grid_rowconfigure(self._hud_row(6), weight=0)
            self._draw_header()
            self.window.update_idletasks()
            padding = 2 * self.layout.px(VERTICAL_SHELL_PADDING) if self.vertical_hud else self.layout.px(10)
            self.layout.collapsed_height = self.shell.winfo_reqheight() + padding
            self.layout.place(self.layout.x, self.layout.y, self.layout.width, self.layout.collapsed_height)
            self._clear_wheel_target()
        else:
            self.layout.collapsed_height = None
            self.shell.grid_rowconfigure(self._hud_row(6), weight=1)
            self._layout_controls()
            self._draw_header()
            self.body.grid(row=self._hud_row(6))
            self.layout.place(self.layout.x, self.layout.y, self.layout.width, self.expanded_height or self.layout.height)
            self.update(self.app.state, force=True)
            if self.showing_atlas:
                self.endgame._fit()
        self._schedule_targets()
        self.app._refresh_speedrun_hud()


class StandaloneOverlay:
    def __init__(self, http, directory, native=None):
        self.http = http
        self.directory = directory
        self.native = native
        # Only a colour-key backend (Windows) can show the HUD background as see-through.
        self.color_key = bool(native and native.color_key)
        register_bundled_fonts(BASE_DIR / "fonts")
        # X11 window class for taskbars and .desktop matching (StartupWMClass).
        self.root = tk.Tk() if IS_WINDOWS else tk.Tk(className="Buildschmiede-Runbook")
        self.root.withdraw()
        self.brand_image = tk.PhotoImage(master=self.root, file=str(BRAND_IMAGES / "buildschmiede-runbook.png"))
        if IS_WINDOWS:
            icon_path = str(BASE_DIR / "runbook.ico")
            self.root.iconbitmap(default=icon_path)
            self.root.iconbitmap(icon_path)
        else:
            self.root.iconphoto(True, self.brand_image)
        self.brand_sizes = {}
        self.root.report_callback_exception = self.callback_error
        families = {family.lower(): family for family in tkfont.families(self.root)}
        self.font_families = families
        candidates = ("fontin", "constantia", "palatino linotype", "georgia", "p052", "liberation serif", "dejavu serif")
        default_family = tkfont.nametofont("TkDefaultFont", root=self.root).actual("family")
        neutral = ("segoe ui", "noto sans", "liberation sans", "dejavu sans")
        self.neutral_family = next((families[name] for name in neutral if name in families), default_family)
        self.ui_family = next((families[name] for name in candidates if name in families), default_family)
        self.title_family = families.get("fontin small caps", self.ui_family)
        self.brand_family = next((families[name] for name in ("cinzel", "trajan pro", "constantia", "georgia")
                                  if name in families), self.title_family)
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.companion = load_companion(COMPANION_FILE)
        self.state = server.load_state()
        self.anonymous_checks = set()
        self.checklist = self.confirmed_checklist(server.checklist_snapshot(self.state))
        self.mode = self.state["guideMode"]
        self.build_id = self.state["guideBuild"]
        self.respec_values = {}
        self.regex_state = RegexState()
        self.crafting_helper = CraftingHelperState()
        self.current = None
        self.visible = False
        self.closed = False
        self.click_through = True
        self.in_endgame = False
        self.last_location = None
        self.in_quiet_hub = False
        self.in_endgame_map = False
        self.endgame_map_entry = None
        self.game_panels = GamePanelDetection(native)
        self.open_game_panels = frozenset()
        self.ignored_collapse_triggers = frozenset()
        self.auto_collapsed_for_context = False
        self.auto_hidden_for_context = False
        self.auto_campaign_boss = ""
        self.hotkeys = queue.Queue()
        self.item_copy_job = None
        self.settings = None
        self.welcome = None
        self.appearance_save = None
        self.prefs_path = directory / "poe2_hud_preferences.json"
        self.tutorial_marker = directory / "tutorial.pending"
        self.prefs = server.load_guide_data(self.prefs_path)
        migrated_themes = {key: DEFAULT_THEME for key in ("theme", "beginner_theme")
                           if self.prefs.get(key) == LEGACY_RED_GREEN_THEME}
        if migrated_themes:
            self.save_preferences(red_green_aid=self.prefs.get("red_green_aid", True), **migrated_themes)
        if self.prefs.get("campaign_live_tracker", self.prefs.get("campaign_focus_mode")) is True:
            self.mode = self.state["guideMode"] = server.save_guide_mode("focus")
            self.save_preferences(campaign_live_tracker=False)
        self.experience_level = saved_experience(self.prefs)
        self.boss_clips = BossClipStore(directory, self.clip_staging)
        self.clip_job = False
        self.companion_update_busy = False
        self.startup_update_checked = False
        if self.prefs.get("card_background") == "glass":
            self.prefs["card_background"] = "translucent"
        self.prefs.pop("level_warnings", None)
        self.theme_name = self._preferred_profile_theme()
        self.theme = self._theme_for(self.theme_name)
        self.style_theme()
        self.checklist_enabled = self.prefs.get("checklist_enabled", "Checkliste" not in self.prefs.get("hidden_sections", []))
        language = self.prefs.get("language")
        self.language = language if isinstance(language, str) and language in LANGUAGES else "hybrid"
        self.timer_visible = self.prefs.get("timer") is True
        self.speedrun_details_open = False
        self.speedrun_hud = None
        self.auto_boss = self.prefs.get("auto_boss", True) is True
        self.boss_started = None
        self.boss_seconds = None
        saved_keys = self.prefs.get("hotkeys")
        saved_keys = saved_keys if isinstance(saved_keys, dict) else {}
        self.keys = {action: str(saved_keys.get(str(action), default)) for action, (_, default) in HUD_HOTKEYS.items()}
        try:
            bindings = timer_bindings(self.keys)
        except ValueError:
            self.keys = {action: default for action, (_, default) in HUD_HOTKEYS.items()}
            bindings = timer_bindings(self.keys)
        self.website = WebsiteContent(directory)
        self.market = MarketStore(directory)
        self.build_import_store = BuildImportStore(directory)
        self.build_import_interface = None
        self._lexicon_snapshot = (None, None)
        self.term_tips = TermTooltips(self)
        self.bundled_plans = bundled_plans()
        for key, plan in self.bundled_plans.items():
            self._register_editor_build(key, plan)
        if self.website_enabled:
            # Website builds from the last valid download; new downloads apply on the next start.
            added = merge_builds(self.companion, self.website.get("builds"))
            if added:
                server.register_builds(added)
        for key in self.build_import_store.plans:
            self.update_imported_build(key)
        self.state.update(server.guide_preferences())
        self.build_id = self.state["guideBuild"]
        self.current = GuideWindow(self)
        self.current.update(self.state)
        self._follow_location()
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(bindings))
            self.native.start_hotkeys(self.hotkeys)
        self.hotkey_job = self.root.after(35, self.poll_hotkeys)
        self.update_job = self.root.after(500, self.update)
        self.panel_job = self.root.after(PANEL_POLL_MS, self.poll_game_panels)

    @property
    def website_enabled(self):
        return self.prefs.get("website_content", True) is True

    @property
    def hud_icon_labels(self):
        return self.prefs.get("hud_icon_labels") is True

    @property
    def vertical_hud_active(self):
        return self.hud_layout == "top_bar" and not self.second_monitor_mode

    @property
    def campaign_context_tips_enabled(self):
        overrides = self.prefs.get("campaign_context_tips")
        enabled = overrides.get(self.experience_level) if isinstance(overrides, dict) else None
        return enabled if isinstance(enabled, bool) else self.experience_level in {"first_steps", "campaign"}

    def set_campaign_context_tips_enabled(self, enabled):
        overrides = self.prefs.get("campaign_context_tips")
        overrides = overrides.copy() if isinstance(overrides, dict) else {}
        overrides[self.experience_level] = bool(enabled)
        self.save_preferences(campaign_context_tips=overrides)
        self.current.refresh_guide()

    def search_bar_visible(self, section):
        if section == "lookup":
            return True
        if self.experience_level == "first_steps":
            return not self.vertical_hud_active
        if self.vertical_hud_active:
            shown = self.prefs.get("shown_vertical_search_bars", ())
            return isinstance(shown, (list, tuple)) and section in shown
        hidden = self.prefs.get("hidden_search_bars", ())
        return not isinstance(hidden, (list, tuple)) or section not in hidden

    def set_search_bar_visible(self, section, visible):
        if (self.experience_level == "first_steps" or section not in SEARCH_BAR_SECTIONS
                or section == "lookup" or self.search_bar_visible(section) == visible):
            return
        default = not self.vertical_hud_active
        preference = "hidden_search_bars" if default else "shown_vertical_search_bars"
        overrides = [key for key in SEARCH_BAR_SECTIONS if key not in (section, "lookup")
                     and self.search_bar_visible(key) != default]
        if visible != default:
            overrides.append(section)
        self.save_preferences(**{preference: sorted(overrides)})
        if self.settings_open():
            variable = self.settings.search_bar_visibility.get(section)
            if variable is not None:
                variable.set(visible)
        if self.current.search_bar_section == section:
            self.current.refresh_guide()

    @property
    def hud_layout(self):
        return "top_bar" if self.prefs.get("hud_layout") == "top_bar" else "standard"

    @property
    def top_bar_edge(self):
        return "bottom" if self.prefs.get("top_bar_edge") == "bottom" else "top"

    @property
    def second_monitor_mode(self):
        return self.prefs.get("second_monitor_mode") is True

    @property
    def click_through(self):
        return self._click_through and not self.second_monitor_mode

    @click_through.setter
    def click_through(self, enabled):
        if enabled:
            self.hud_unlocked_at = None
        elif getattr(self, "_click_through", True):
            self.hud_unlocked_at = time.monotonic()
        self._click_through = enabled

    def set_second_monitor_mode(self, enabled):
        if enabled == self.second_monitor_mode:
            return
        self.save_preferences(second_monitor_mode=enabled)
        guide = self.current
        guide.switch_window_mode(enabled)
        guide.sync_lock_reminder()
        guide.layout.save()
        self._sync_game_panels()
        self._sync_taskbar_window()
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()
        if self.settings_open():
            self.settings.sync_hud_layout()
            self.settings.attributes("-topmost", not enabled)
            if not enabled:
                self.settings.lift()
        if enabled and guide.window.winfo_viewable():
            # The newly decorated desktop window may overlap Options. Raise
            # it after restoring the native styles and the Options stacking.
            guide.window.lift()
            guide.window.focus_force()

    def set_hud_layout(self, layout):
        if layout not in HUD_LAYOUTS or layout == self.hud_layout:
            return
        self.save_preferences(hud_layout=layout)
        guide = self.current
        guide.objective_details = False
        if layout == "top_bar":
            self._close_auto_boss()
        guide.refresh_guide()
        if self.settings_open():
            self.settings.sync_hud_layout()

    def set_top_bar_edge(self, edge):
        if edge not in TOP_BAR_EDGES or edge == self.top_bar_edge:
            return
        self.save_preferences(top_bar_edge=edge)
        guide = self.current
        guide.refresh_guide()
        guide.layout.save()
        if self.settings_open():
            self.settings.sync_hud_layout()

    def allows(self, feature):
        return experience_allows(self.experience_level, feature)

    def _active_bindings(self, bindings):
        return {key: value for key, value in bindings.items() if self._allows_hotkey(key)}

    def _allows_hotkey(self, action):
        if action == HIDEOUT_ACTION:
            return bool(getattr(self.native, "game_chat_hotkey", False))
        if action == ITEM_COPY_ACTION:
            action = ITEM_CHECK_ACTION  # the in-game form of "Item prüfen öffnen"
        if action in TIMER_HOTKEY_ACTIONS:
            return self.allows("timers")
        if action in ADVANCED_HOTKEY_ACTIONS:
            return self.allows("endgame")
        if action == 11:
            return self.allows("campaign_tools")
        return True

    def apply_experience(self, level):
        previous_staging = self.clip_staging
        appearance_changes = (self.experience_level == "first_steps") != (level == "first_steps")
        self.experience_level = level
        self._sync_profile_theme(refresh=appearance_changes)
        if self.clip_staging != previous_staging:
            self.boss_clips = BossClipStore(self.directory, self.clip_staging)
        if not self.allows("campaign_tools"):
            self.auto_campaign_boss = ""
            self.term_tips.hide()
        self.current.refresh_experience()
        self._refresh_speedrun_hud()
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(timer_bindings(self.keys)))

    @property
    def clip_staging(self):
        return self.allows("experimental") and self.prefs.get("boss_clips_staging") is True

    def set_experience(self, level):
        if level not in EXPERIENCE_LEVELS or level == self.experience_level:
            return
        try:
            self.save_preferences(experience_level=level)
        except (OSError, ValueError):
            logging.exception("Funktionsumfang konnte nicht gespeichert werden.")
            self.current.flash("Could not save the experience setting." if self.language == "en"
                               else "Der Funktionsumfang konnte nicht gespeichert werden.")
            return
        settings_open = self.settings_open()
        if settings_open:
            self.settings.destroy()
        self.apply_experience(level)
        self.sync_state()
        if settings_open:
            self.open_settings()

    def run_clip_job(self, action, complete):
        if self.clip_job:
            return False
        self.clip_job = True
        result = queue.Queue(maxsize=1)

        def work():
            try:
                result.put((True, action()))
            except Exception as error:
                logging.exception("Boss-Clips konnten nicht geladen werden.")
                result.put((False, str(error)))

        def poll():
            try:
                ok, value = result.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            self.clip_job = False
            if self.current:
                self.current.refresh_guide()
            complete(ok, value)

        Thread(target=work, name="boss-clips", daemon=True).start()
        self.root.after(100, poll)
        return True

    def _run_companion_update(self, action, complete):
        self.companion_update_busy = True
        result = queue.Queue(maxsize=1)

        def work():
            try:
                result.put((True, action()))
            except Exception as error:
                logging.warning("Runbook-Update: %s", error)
                result.put((False, None))

        def poll():
            try:
                succeeded, value = result.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            self.companion_update_busy = False
            complete(succeeded, value)

        Thread(target=work, name="companion-update", daemon=True).start()
        self.root.after(100, poll)

    def check_companion_update(self, *, manual=False):
        english = self.language == "en"
        title = "Runbook update" if english else "Runbook-Update"
        if self.companion_update_busy:
            if manual:
                messagebox.showinfo(title, "An update operation is already running." if english else
                                    "Die Updateprüfung oder der Download läuft bereits.", parent=self.settings)
            return

        def check():
            if IS_WINDOWS and INSTALLED_BUILD:
                from plattform.companion_update_windows import cleanup_finished_updaters

                cleanup_finished_updaters()
            release = check_for_update(BUILD)
            if release and release.signed and IS_WINDOWS and INSTALLED_BUILD:
                try:
                    from plattform.companion_update_windows import can_install_update, get_update_signer

                    if can_install_update() and (pin := get_update_signer()):
                        return release, verified_setup(release, pin, BUILD)
                except Exception as error:
                    logging.warning("Runbook-Update: Signiertes Setup konnte nicht geprüft werden: %s", error)
            return release, None

        def complete(succeeded, value):
            if not succeeded or value is None:
                if manual:
                    self._offer_companion_download(title, None)
                return
            release, setup = value
            if not release:
                if manual:
                    messagebox.showinfo(title, "No newer release is available." if english else
                                        "Kein neuer freigegebener Build verfügbar.", parent=self.settings)
                return
            if setup is None:
                self._offer_companion_download(title, release)
            elif messagebox.askyesno(
                title, f"Download and install Runbook {release.version}? Runbook will restart." if english else
                f"Runbook {release.version} herunterladen und installieren? Das Runbook startet danach neu.",
                parent=self._companion_update_parent(),
            ):
                self._install_companion_update(title, release, setup)

        self._run_companion_update(check, complete)

    def _companion_update_parent(self):
        if self.settings_open() and self.settings.winfo_viewable():
            return self.settings
        if self.current.window.winfo_viewable():
            return self.current.window
        return self.root

    def _offer_companion_download(self, title, release, *, install_failed=False):
        english = self.language == "en"
        if install_failed:
            question = ("The installation could not be prepared. Open the download page?" if english else
                        "Die Installation konnte nicht vorbereitet werden. Downloadseite öffnen?")
        elif release:
            question = (f"Runbook {release.version} is available. Open the download?" if english else
                        f"Runbook {release.version} ist verfügbar. Download öffnen?")
        else:
            question = ("The update check is unavailable. Open the download page?" if english else
                        "Die Updateprüfung ist gerade nicht verfügbar. Downloadseite öffnen?")
        if not messagebox.askyesno(title, question, parent=self._companion_update_parent()):
            return
        platform = ("windows-setup" if INSTALLED_BUILD else "windows-portable") if IS_WINDOWS else "linux"
        package = (release.packages.get(platform) if release and not install_failed
                   and platform != "windows-setup" else None)
        webbrowser.open(package.url if package else
                        f"{BRAND_URL}companion-hilfe/?sprache={self.language}#companion-download")

    def _install_companion_update(self, title, release, setup):
        from plattform.companion_update_windows import (
            approve_update_install, cancel_update_install, prepare_update_installer, start_update_installer,
        )

        english = self.language == "en"
        language = self.language
        self.current.flash("Downloading the update …" if english else "Update wird heruntergeladen …")

        def download():
            path = stage_setup(setup, self.directory / "update-downloads")
            try:
                if not prepare_update_installer(path, setup.size, setup.sha256):
                    raise UpdateError("Setup signature is not trusted")
                return start_update_installer(path, setup.size, setup.sha256,
                                              payload=release.signed.payload, signature=release.signed.signature,
                                              language=language)
            except Exception:
                path.unlink(missing_ok=True)
                raise

        def complete(succeeded, helper):
            if not succeeded:
                self._offer_companion_download(title, release, install_failed=True)
                return
            committed = False
            try:
                self.close()
                if self.closed:
                    approve_update_install(helper)
                    committed = True
            except (OSError, ValueError) as error:
                logging.warning("Runbook-Setup konnte nicht gestartet werden: %s", error)
                if not self.closed:
                    self._offer_companion_download(title, release, install_failed=True)
            finally:
                if not committed:
                    cancel_update_install(helper)

        self._run_companion_update(download, complete)

    def website_lexicon(self):
        live = self.website.get("lexicon") if self.website_enabled else None
        source, index = self._lexicon_snapshot
        if live is not source or index is None:
            index = merge_published_lexicon(live)
            self._lexicon_snapshot = (live, index)
        return index

    def set_website_enabled(self, enabled):
        self.save_preferences(website_content=enabled)
        if enabled:
            self.website.refresh_in_background()
        else:
            self.term_tips.hide()

    @property
    def can_mirror_background(self):
        """Linux backend: the HUD can be shown see-through through an ARGB mirror window."""
        return bool(self.native and getattr(self.native, "transparent_background", False))

    @property
    def mirrored_background(self):
        # POE2_SHAPE=0 is the emergency switch if the see-through HUD misbehaves on a desktop.
        return (self.can_mirror_background and self.prefs.get("linux_transparent", True) is True
                and os.environ.get("POE2_SHAPE", "1") != "0")

    def translucent_key(self, color, opacity):
        """Key colour (#02xxxx, never 0xFF) the Linux mirror turns into `color` at `opacity`."""
        keys = self.__dict__.setdefault("_translucent_keys", {})
        entry = (color.lower(), round(opacity * 255))
        if entry not in keys:
            index = len(keys) + 1
            keys[entry] = f"#02{index // 250 + 1:02x}{index % 250 + 1:02x}"
        return keys[entry]

    def translucent_colors(self):
        """{(r, g, b) key: ((r, g, b) colour, alpha)} for BackgroundMirror."""
        rgb = lambda value: tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        return {rgb(key): (rgb(color), alpha)
                for (color, alpha), key in self.__dict__.get("_translucent_keys", {}).items()}

    def set_mirrored_background(self, enabled):
        self.save_preferences(linux_transparent=enabled)
        self.current.flash("Wirkt nach dem Neustart" if self.language != "en" else "Applies after restart")

    @property
    def tooltips_enabled(self):
        return self.prefs.get("term_tooltips", True) is True

    def set_tooltips_enabled(self, enabled):
        self.save_preferences(term_tooltips=enabled)
        self.current.endgame.set_term_tooltips(enabled)
        if not enabled:
            self.term_tips.hide()
        if self.current.guide_section == "lookup" and self.current.lookup_entry:
            self.current.refresh_guide()

    def website_status(self):
        en = self.language == "en"
        names = {"lexicon": ("Lexikon", "Glossary"), "builds": ("Builds", "Builds")}
        states = {"current": ("aktuell", "current"), "cached": ("letzter Stand", "last download"),
                  "bundled": ("mitgelieferte Daten", "bundled data")}
        lines = []
        for key, label in names.items():
            state, revision = self.website.status.get(key, ("bundled", ""))
            text = f"{label[en]}: {states[state][en]}"
            digest = revision.removeprefix("sha256:")[:12] if revision.startswith("sha256:") else revision
            lines.append(text + (f" · {digest}" if digest else ""))
        return "\n".join(lines)

    def brand_mark(self, pixels):
        mark = build_icon(self.root, "topics/runbook-brand.png", pixels)
        if mark is not None:
            return mark
        factor = max(1, round(self.brand_image.width() / pixels))
        if factor not in self.brand_sizes:
            self.brand_sizes[factor] = self.brand_image.subsample(factor)
        return self.brand_sizes[factor]

    def _open_taskbar_window(self):
        root = self.root
        root.title(f"{APP_NAME} {BUILD_LABEL}")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", root.iconify)
        root.configure(bg=PREVIEW_BG)
        root.brand_wordmark = self.brand_mark(48)
        tk.Label(root, image=root.brand_wordmark, text=APP_NAME, compound="left", padx=8,
                 bg=PREVIEW_BG, fg=GOLD, font=("TkDefaultFont", 14, "bold")).pack(padx=20, pady=(16, 8))
        controls = tk.Frame(root, bg=PREVIEW_BG)
        controls.pack(padx=12, pady=(0, 12))
        for german, english, action in self._taskbar_actions():
            button = tk.Button(controls, command=action, cursor="hand2", bg=PREVIEW_BG, fg=TEXT,
                               activebackground=ACTIVE_BG, activeforeground=TEXT, bd=0, padx=7, pady=4)
            button.configure(text=english if self.language == "en" else german)
            button.pack(side="left")
        self._sync_taskbar_window()

    def _taskbar_actions(self):
        return (
            ("Runbook anzeigen", "Show Runbook", self.recover),
            ("Willkommen", "Welcome", self.open_welcome),
            ("Optionen", "Settings", self.open_settings),
            ("Beenden", "Quit", self.close),
        )

    def _open_tray_menu(self, x, y):
        """The Linux tray icon offers the taskbar window's actions, since the HUD has no taskbar entry there."""
        menu = tk.Menu(self.root, tearoff=False)
        for german, english, action in self._taskbar_actions():
            if action == self.close:
                menu.add_separator()
            menu.add_command(label=english if self.language == "en" else german, command=action)
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _sync_taskbar_window(self):
        if IS_WINDOWS and hasattr(self.root, "brand_wordmark"):
            if self.second_monitor_mode:
                self.root.withdraw()
            elif self.root.state() == "withdrawn":
                self.root.iconify()

    def callback_error(self, kind, value, trace):
        logging.error("Fehler im Runbook", exc_info=(kind, value, trace))
        if self.current:
            self.current.flash("Fehler im Runbook · Details in Optionen.")

    @property
    def api_base(self):
        return f"http://127.0.0.1:{self.http.server_port}"

    def _open_data_exchange(self, _event):
        query = f"?lang={self.language}&mode={self.current.guide_mode}"
        try:
            webbrowser.open(self.api_base + "/datenaustausch.html" + query)
        except (OSError, webbrowser.Error):
            logging.exception("Datenaustausch konnte nicht geöffnet werden.")
        return "break"

    def open_module(self, module):
        if module == "settings":
            self.open_settings()
            return
        if module == "builds" and self.current.section_available("build"):
            self.current._layout_controls()
            from_results = self.current.guide_section == "lookup" and bool(self.current.lookup_query)
            self.current.select_guide_section("build", preserve_lookup=from_results)
        else:
            self.current._main_home()
        if not self.visible:
            self.toggle_visibility()

    @property
    def font_style(self):
        value = self.prefs.get("font_style")
        return value if isinstance(value, str) and value in FONT_STYLES else DEFAULT_FONT_STYLE

    def set_font_style(self, style):
        if style in FONT_STYLES and style != self.font_style:
            self.save_preferences(font_style=style)
            self.current.apply_theme()
            self._refresh_speedrun_hud()

    def theme_font(self, *, heading=False, fallback=None, theme=None):
        if self.font_style == "poe2":
            return self.ui_family
        treatment = (theme or self.theme).treatment
        families = treatment.heading_fonts + treatment.body_fonts if heading else treatment.body_fonts
        return next((self.font_families[name.lower()] for name in families if name.lower() in self.font_families),
                    fallback or self.neutral_family)

    def style_theme(self):
        theme = self.theme
        style = ttk.Style(self.root)
        field = theme.field_color
        selected = theme.selection_color
        selected_text = theme.selection_text
        for name, inset in (("Atlas.TCombobox", (8, 5)), ("Guide.TCombobox", (12, 8))):
            style.configure(name, fieldbackground=field, foreground=theme.text, background=field,
                            arrowcolor=theme.accent, bordercolor=theme.edge, lightcolor=field,
                            darkcolor=field, arrowsize=15, padding=inset,
                            selectbackground=selected, selectforeground=selected_text)
            style.map(name, fieldbackground=[("readonly", field)], foreground=[("readonly", theme.text)],
                      bordercolor=[("focus", theme.accent), ("active", theme.accent)])
        for key, color in (("background", field), ("foreground", theme.text),
                           ("selectBackground", selected), ("selectForeground", selected_text)):
            self.root.option_add("*TCombobox*Listbox." + key, color)

        # Tk creates the listbox lazily and caches it, including across theme switches.
        def update_popdowns(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Combobox):
                    listbox = str(child) + ".popdown.f.l"
                    if child.tk.getboolean(child.tk.call("winfo", "exists", listbox)):
                        child.tk.call(listbox, "configure", "-background", field, "-foreground", theme.text,
                                      "-selectbackground", selected, "-selectforeground", selected_text)
                update_popdowns(child)
        update_popdowns(self.root)

    def _preferred_profile_theme(self, level=None):
        expert_theme = self.prefs.get("theme")
        if (level or self.experience_level) == "first_steps":
            beginner_theme = self.prefs.get("beginner_theme")
            if isinstance(beginner_theme, str) and beginner_theme in THEMES:
                return beginner_theme
        if expert_theme == "Default":
            return "PoE2"
        return expert_theme if isinstance(expert_theme, str) and expert_theme in THEMES else DEFAULT_THEME

    def _sync_profile_theme(self, *, refresh=False):
        name = self._preferred_profile_theme()
        if name != self.theme_name or self.theme.red_green_aid != self.red_green_aid:
            self._apply_theme_preset(name)
        elif refresh:
            self.current.apply_theme()

    def set_theme(self, name):
        if name not in THEMES or name == self.theme_name:
            return
        background, accents, intensity = THEME_APPEARANCE[name]
        if self.experience_level == "first_steps":
            self.save_preferences(beginner_theme=name, beginner_card_background=background)
        else:
            self.save_preferences(theme=name, card_background=background, card_accents=accents, color_intensity=intensity)
        self._apply_theme_preset(name)

    def _apply_theme_preset(self, name):
        self.theme_name = name
        self.theme = self._theme_for(name)
        self.style_theme()
        self.current.apply_theme()
        self._refresh_speedrun_hud()

    def _theme_for(self, name):
        return THEMES[name]._replace(red_green_aid=True) if self.red_green_aid else THEMES[name]

    def set_red_green_aid(self, enabled):
        if enabled != self.red_green_aid:
            self.save_preferences(red_green_aid=enabled)
            self._sync_profile_theme()

    def _sync_hub_content(self, status):
        enabled = self.prefs.get("collapse_in_hubs") is True
        hub = hub_kind(status.get("zone", ""))
        if not enabled or status.get("status") in ("detected", "last_log_entry"):
            self.in_quiet_hub = enabled and hub in ("clearfell", "town", "hideout", "ziggurat")
        location = status.get("atlasLocation") or {}
        self.in_endgame_map = (status.get("status") in ("detected", "last_log_entry")
                               and not hub and location.get("kind") == "map")
        entry = location.get("entry") if self.in_endgame_map else None
        if entry != self.endgame_map_entry:
            self.ignored_collapse_triggers -= {"endgame_map"}
            self.endgame_map_entry = entry
        self._sync_automatic_collapse()

    @property
    def collapse_when_panels_open(self):
        return self.prefs.get("collapse_when_panels_open", True) is True

    @property
    def game_panel_modes(self):
        saved = self.prefs.get("game_panel_modes")
        legacy_panels = self.prefs.get("collapse_panels")
        has_legacy_modes = any(key in self.prefs for key in (
            "hide_when_panels_open", "collapse_panels", "collapse_controller_menu"))
        legacy_active = "collapse" if has_legacy_modes and self.prefs.get("hide_when_panels_open") is not True else "hide"
        modes = {key: legacy_active if not isinstance(legacy_panels, list) or key in legacy_panels else "visible"
                 for key in PANEL_NAMES}
        modes["interaction"] = "hide"
        modes[CONTROLLER_PANEL] = legacy_active if self.prefs.get("collapse_controller_menu", True) is True else "visible"
        if isinstance(saved, dict):
            for key, mode in saved.items():
                if key in modes and isinstance(mode, str) and mode in PANEL_VISIBILITY_MODES:
                    modes[key] = mode
        return modes

    @property
    def selected_game_panels(self):
        return frozenset(key for key, mode in self.game_panel_modes.items() if mode != "visible"
                         and (key != CONTROLLER_PANEL or self.game_panels.controller_supported))

    def set_game_panel_modes(self, enabled, modes):
        previous = self.game_panel_modes
        updated = {key: modes.get(key, mode) for key, mode in previous.items()}
        self.save_preferences(collapse_when_panels_open=enabled, game_panel_modes=updated)
        self.ignored_collapse_triggers -= {key for key, mode in updated.items() if mode != previous[key]}
        self._sync_game_panels()

    def _sync_game_panels(self):
        overridden_panels = self.open_game_panels & self.ignored_collapse_triggers
        scan_panels = self.collapse_when_panels_open and bool(self.selected_game_panels)
        scan_boss = self.boss_fight_detection_enabled
        active = not self.second_monitor_mode and (self.visible or overridden_panels) and self.welcome is None
        if active and scan_boss:
            self.open_game_panels = self.game_panels.poll(
                keep_unobserved=overridden_panels, detect_boss=True, detect_panels=scan_panels)
        elif active and scan_panels:
            self.open_game_panels = self.game_panels.poll(keep_unobserved=overridden_panels)
        else:
            self.game_panels.reset()
            self.open_game_panels = frozenset()
        self._sync_automatic_collapse()
        if self.settings_open() and hasattr(self.settings, "refresh_panel_status"):
            self.settings.refresh_panel_status()

    def _sync_automatic_collapse(self):
        triggers = self.collapse_triggers
        self.ignored_collapse_triggers &= triggers
        if not self.visible or self.welcome is not None:
            return
        active = triggers - self.ignored_collapse_triggers
        if self.current.keep_hud_for_item_check:
            active -= {"inventory", "stash", "interaction", CONTROLLER_PANEL}
        active -= self.build_guide_panels()
        hide = {key for key, mode in self.game_panel_modes.items() if mode == "hide"}
        if self.prefs.get("hide_in_hubs") is True:
            hide.add("hub")
        if self.endgame_map_visibility == "hide":
            hide.add("endgame_map")
        if self.boss_fight_visibility == "hide":
            hide.add(BOSS_FIGHT)
        hidden = bool(active & hide)
        visibility_changed = self.auto_hidden_for_context != hidden
        self.auto_hidden_for_context = hidden
        if visibility_changed and hidden:
            self._sync_hud_visibility()

        collapse = active - hide
        if not self.current.notes_open:
            if collapse and not self.current.content_hidden:
                self.auto_collapsed_for_context = True
                self.current.toggle_content(automatic=True)
            elif not collapse and self.auto_collapsed_for_context:
                self.auto_collapsed_for_context = False
                if self.current.content_hidden:
                    self.current.toggle_content(automatic=True)

        if visibility_changed and not hidden:
            self._sync_hud_visibility()

    @property
    def build_guide_panels_visible(self):
        return self.prefs.get("build_guide_panels_visible", True) is True

    def set_build_guide_panels_visible(self, enabled):
        self.save_preferences(build_guide_panels_visible=bool(enabled))
        self._sync_game_panels()

    def build_guide_panels(self):
        """Game panels that belong to the open build guide page and leave the HUD as it is."""
        guide = self.current
        if not self.build_guide_panels_visible or guide.guide_section != "build" or guide.notes_open:
            return frozenset()
        panels = self.open_game_panels
        topic = guide.companion.build_topic
        if topic == "skills":
            return frozenset({"gems", *((CONTROLLER_PANEL,) if SKILL_VIEW in panels else ())})
        if topic == "passives" and PASSIVE_VIEW in panels:
            # The passive tree covers the whole game view, so no other panel is open beside it.
            return frozenset({*PANEL_NAMES, CONTROLLER_PANEL})
        return frozenset()

    @property
    def collapse_triggers(self):
        if self.second_monitor_mode:
            return frozenset()
        panels = (self.open_game_panels & self.selected_game_panels
                  if self.collapse_when_panels_open else frozenset())
        if self.in_quiet_hub:
            panels |= {"hub"}
        if self.in_endgame_map and self.current.endgame_mode and self.endgame_map_visibility != "visible":
            panels |= {"endgame_map"}
        if self.boss_fight_detection_enabled and BOSS_FIGHT in self.open_game_panels:
            panels |= {BOSS_FIGHT}
        return panels

    @property
    def boss_fight_visibility(self):
        mode = self.prefs.get("boss_fight_visibility")
        return mode if isinstance(mode, str) and mode in PANEL_VISIBILITY_MODES else "visible"

    @property
    def boss_fight_detection_enabled(self):
        return (self.game_panels.boss_supported and self.boss_fight_visibility != "visible"
                and self.current.showing_objective_bar)

    def set_boss_fight_visibility(self, mode):
        self.save_preferences(boss_fight_visibility=mode)
        self.ignored_collapse_triggers -= {BOSS_FIGHT}
        self._sync_game_panels()

    @property
    def endgame_map_visibility(self):
        mode = self.prefs.get("endgame_map_visibility")
        return mode if isinstance(mode, str) and mode in PANEL_VISIBILITY_MODES else "collapse"

    def set_endgame_map_visibility(self, mode):
        self.save_preferences(endgame_map_visibility=mode)
        self.ignored_collapse_triggers -= {"endgame_map"}
        self._sync_automatic_collapse()

    def set_collapse_in_hubs(self, enabled, *, hide=None):
        changes = {"collapse_in_hubs": enabled}
        if hide is not None:
            if hide != (self.prefs.get("hide_in_hubs") is True):
                self.ignored_collapse_triggers -= {"hub"}
            changes["hide_in_hubs"] = hide
        self.save_preferences(**changes)
        self._sync_hub_content(server.get_location_status())

    def _follow_location(self):
        status = server.get_location_status()
        self._sync_hub_content(status)
        zone = status.get("zone", "")
        location = status.get("atlasLocation", {})
        kind = location.get("kind")
        key = (zone_key(zone), kind, location.get("entry"))
        if key == self.last_location:
            return
        self.last_location = key
        hub = hub_kind(zone)
        if hub == "ziggurat" or (not hub and kind):
            self.in_endgame = True
        elif hub == "hideout":
            pass
        elif hub or key[0] in server.CAMPAIGN_ZONES:
            self.in_endgame = False
        else:
            return
        encounter = self.state.get("bossEncounter") if self.auto_boss and self.allows("campaign_tools") else None
        guide = self.current
        if guide.notes_open:
            return
        if self.in_endgame:
            self._close_auto_boss()
            if not hub and encounter and encounter["phase"] == "endgame" and guide.guide_section != "lookup" and (
                    "endgame" not in self.prefs.get("hidden_hud_tabs", ())):
                guide.open_atlas_tab("boss")
            return
        if (not hub and encounter and encounter["phase"] == "campaign" and not guide.endgame_mode
                and not (guide.guide_section == "quest"
                         and self.live_tracker_for_area(zone, any_mode=guide.showing_objective_bar))
                and guide.guide_section != "lookup"):
            guide._show_boss(encounter, automatic=True)
        else:
            self._close_auto_boss()

    def _close_auto_boss(self):
        if self.auto_campaign_boss:
            guide = self.current
            if guide.guide_section == "boss" and guide.companion.boss_id == self.auto_campaign_boss:
                guide._close_boss()
            self.auto_campaign_boss = ""

    def confirmed_checklist(self, snapshot):
        if snapshot["character"] or snapshot["runId"] != "initial":
            return snapshot
        # The unnamed initial run is shared by unidentified characters across launches.
        return {**snapshot, "checked": {key: True for key in snapshot["checked"]
                                        if key in self.anonymous_checks or key.startswith("setup:")}}

    def check_item(self, ident, checked, *, live_tracker=False):
        if not self.checklist_enabled and not live_tracker:
            return
        try:
            snapshot = server.change_checklist({"id": ident, "checked": checked,
                                                      "character": self.checklist["character"],
                                                      "runId": self.checklist["runId"]})
        except (OSError, ValueError):
            self.current.flash("Checkliste konnte nicht gespeichert werden.")
            return False
        if not snapshot["character"] and snapshot["runId"] == "initial":
            if checked:
                self.anonymous_checks.add(ident)
            else:
                self.anonymous_checks.discard(ident)
        self.checklist = self.confirmed_checklist(snapshot)
        return True

    def start_checklist_run(self, dialog):
        english = self.language == "en"
        title = "New run checklist" if english else "Neue Run-Checkliste"
        message = ("Start a new checklist for the active character? The previous run stays saved." if english else
                   "Eine neue Checkliste für den aktiven Charakter starten? Der bisherige Run bleibt gespeichert.")
        if not messagebox.askyesno(title, message, parent=dialog):
            return
        try:
            self.checklist = server.change_checklist({"action": "new", "character": self.checklist["character"],
                                                       "runId": self.checklist["runId"]})
        except (OSError, ValueError):
            messagebox.showerror(title, "Could not start a new checklist." if english else
                                 "Die neue Checkliste konnte nicht gestartet werden.", parent=dialog)
            return
        self.anonymous_checks.clear()
        self.current.refresh_guide()

    def toggle_mode(self):
        modes = tuple(MODE_LABELS)
        self.set_mode(modes[(modes.index(self.mode) + 1) % len(modes)])

    def set_checklist_enabled(self, enabled):
        self.save_preferences(checklist_enabled=enabled)
        self.checklist_enabled = enabled
        if self.settings_open():
            self.settings.sync_checklist()
        self.current.refresh_guide()

    def set_sections_visible(self, visible, names):
        hidden = set(self.prefs.get("hidden_sections", []))
        hidden.difference_update(("Checkliste", "Questbelohnungen"))
        hidden.update(names)
        hidden.difference_update(visible)
        self._save_hidden_sections(hidden)

    def set_section_visible(self, name, enabled):
        hidden = set(self.prefs.get("hidden_sections", []))
        hidden.difference_update(("Checkliste", "Questbelohnungen"))
        if enabled:
            hidden.discard(name)
        else:
            hidden.add(name)
        self._save_hidden_sections(hidden)

    def _save_hidden_sections(self, hidden):
        self.save_preferences(hidden_sections=sorted(hidden), checklist_enabled=self.checklist_enabled)
        # Intelligent picks the section it opens by itself again, e.g. the tips once the route is hidden.
        self.current.live_tracker_context = None
        self.current.refresh_guide()

    def live_tracker_for_area(self, zone, *, any_mode=False, alternate=None):
        if self.mode != "focus" and not any_mode:
            return None
        location = server.get_location_status()
        visited = location.get("recent_zones", ()) if focus_zone_key(location.get("zone")) == focus_zone_key(zone) else ()
        return focus_view(zone, self.checklist["checked"], self.language, visited=visited, alternate=alternate)

    def _sync_campaign_view_settings(self):
        if self.settings_open() and hasattr(self.settings, "sync_campaign_view"):
            self.settings.sync_campaign_view()

    def set_mode(self, mode):
        self.mode = server.save_guide_mode(mode)
        self._initialize_detailed_zoom()
        self._sync_campaign_view_settings()
        self.sync_state()

    def _initialize_detailed_zoom(self):
        layout = self.current.layout
        if self.mode != "basis" or layout.detailed_zoom_initialized:
            return
        layout.detailed_zoom_initialized = True
        if layout.scale != DETAILED_DEFAULT_ZOOM:
            self.current.zoom(DETAILED_DEFAULT_ZOOM - layout.scale)
        else:
            layout.save()

    def select_build(self, build_id):
        try:
            server.save_guide_setting("build", build_id)
        except (OSError, ValueError):
            logging.exception("Build-Auswahl konnte nicht gespeichert werden.")
            self.current.flash("Build-Auswahl konnte nicht gespeichert werden.")
            return False
        self.sync_state()
        self.current.refresh_guide()
        return True

    def close_build_guide(self):
        if not self.select_build(""):
            return
        guide = self.current
        guide.search_origin = guide.lookup_launch = None
        guide.reset_lookup()
        guide._scroll_widget().yview_moveto(0)
        guide._lookup_controls()

    def update_imported_build(self, key):
        self._register_editor_build(key, self.build_import_store.plans[key])
        if self.current:
            entry = self.current.lookup_entry
            if entry and entry.category == "builds" and isinstance(entry.target, dict) and entry.target.get("id") == key:
                self.current.lookup_entry = None
            self.current.refresh_guide()

    def confirm_delete_imported_build(self, key, parent):
        plan = self.build_import_store.plans.get(key)
        if not plan or key in self.bundled_plans:
            return False
        name = plan["name"]
        english = self.language == "en"
        title = "Delete local build" if english else "Lokalen Build löschen"
        prompt = f'Delete “{name}” from this device?' if english else f'„{name}“ lokal löschen?'
        if not messagebox.askyesno(title, prompt, parent=parent, default="no"):
            return False
        try:
            return self.delete_imported_build(key)
        except OSError as error:
            messagebox.showerror(title, str(error), parent=parent)
            return False

    def delete_imported_build(self, key):
        if key in self.bundled_plans or not self.build_import_store.delete(key):
            return False
        builds = self.companion["builds"]
        builds[:] = [build for build in builds if build["id"] != key]
        sources = self.companion.get("sources", {})
        for ident in tuple(sources):
            if ident.startswith(f"{key}:"):
                del sources[ident]
        server.unregister_build(key)
        entry = self.current.lookup_entry
        if entry and entry.category == "builds" and isinstance(entry.target, dict) and entry.target.get("id") == key:
            self.current.lookup_entry = None
        interface = self.build_import_interface
        if interface is not None and interface.window.winfo_exists():
            interface.build_deleted(key)
        self.sync_state()
        self.current.refresh_guide()
        return True

    def _open_build_import_interface(self, _event):
        if not self.allows("campaign_tools"):
            return "break"
        from poe2_build_import_interface_ui import BuildImportInterfaceWindow

        if self.build_import_interface is None or not self.build_import_interface.window.winfo_exists():
            self.build_import_interface = BuildImportInterfaceWindow(self)
        window = self.build_import_interface.window
        window.deiconify()
        window.lift()
        window.focus_force()
        return "break"

    def _register_editor_build(self, key, plan):
        build = guide_build(key, plan)
        builds = self.companion.setdefault("builds", [])
        index = next((i for i, row in enumerate(builds) if row["id"] == key), len(builds))
        builds[index:index + 1] = [build]
        sources = guide_sources(plan)
        stages = [build, *build["stages"]]
        for stage in stages:
            verified = []
            for ident in stage["sources"]:
                source = sources.get(ident.removeprefix(f"{key}:"))
                if isinstance(source, dict) and all(isinstance(source.get(field), str) for field in ("url", "label")):
                    if source["url"].startswith(("https://", "http://")):
                        self.companion.setdefault("sources", {})[ident] = source
                        verified.append(ident)
            stage["sources"] = verified
        server.register_builds((key,))

    def show_build_guide(self, key, phase_id=None, *, gear_slot=None, topic=None):
        if not self.select_build(key):
            return
        self.open_module("builds")
        panel = self.current.companion
        stage = phase_id or ""
        if gear_slot and stage:
            context = ("build", key, stage)
            panel.gear_selection[context] = gear_slot
            topic = "craft"
        if topic:
            panel.build_topic = topic
        if panel.stage_id != stage or topic:
            panel._pick_stage(stage)

    def import_build(self):
        parent = self.current.window
        english = self.language == "en"
        title = "Import build" if english else "Build importieren"
        path = filedialog.askopenfilename(
            parent=parent, title=title,
            filetypes=[("Build files" if english else "Build-Dateien", "*.json *.build *.zip *.xml *.pob *.pob2 *.txt"),
                       ("All files" if english else "Alle Dateien", "*")],
        )
        if not path:
            return

        first = None
        try:
            for plan in import_plans(path):
                key = next((key for key, saved in self.build_import_store.plans.items() if saved == plan), None)
                if key is None:
                    key = self.build_import_store.save(plan, origin="imported")
                self._register_editor_build(key, self.build_import_store.plans[key])
                first = first or key
        except (OSError, ValueError) as error:
            messagebox.showerror(title, str(error), parent=parent)
        if first:
            self.show_build_guide(first)

    def sync_state(self):
        previous_default = self.state["guideMode"]
        self.state = server.load_state()
        self.checklist = self.confirmed_checklist(server.checklist_snapshot(self.state))
        if self.state["guideMode"] != previous_default:
            self.mode = self.state["guideMode"]
            self._initialize_detailed_zoom()
            if self.live_tracker_for_area(self.state.get("progress", {}).get("currentAct", "")):
                self._close_auto_boss()
            self._sync_campaign_view_settings()
            self.current._draw_header()
        previous_build = self.build_id
        self.build_id = self.state.get("guideBuild", self.build_id)
        if self.experience_level == "first_steps" and self.build_id != previous_build:
            self.current.refresh_experience()
        self._follow_location()
        self.current.update(self.state)
        self._refresh_speedrun_hud()
        if self.settings_open() and hasattr(self.settings, "refresh_manual_level"):
            self.settings.refresh_manual_level()

    def update(self):
        self.update_job = None
        try:
            self.sync_state()
            self.current.sync_lock_reminder()
        finally:
            if not self.closed:
                self.update_job = self.root.after(500, self.update)

    def poll_game_panels(self):
        self.panel_job = None
        try:
            self._sync_game_panels()
        finally:
            if not self.closed:
                self.panel_job = self.root.after(PANEL_POLL_MS, self.poll_game_panels)

    def poll_hotkeys(self):
        self.hotkey_job = None
        try:
            if self.native and self.native.recovery_requested():
                self.recover()
            while True:
                action = self.hotkeys.get_nowait()
                if isinstance(action, tuple):
                    owner, delta = action
                    if (self.hud_visible and owner is self.current
                            and (self.second_monitor_mode or (self.click_through and not self.locked_mouse_passthrough))):
                        owner.scroll_by(delta)
                    continue
                if not self._allows_hotkey(action):
                    continue
                if action == 1:
                    self.toggle_visibility()
                elif action == 2:
                    self.toggle_click_mode()
                elif action == 3:
                    self.close()
                    return
                elif action == 4:
                    self.recover()
                elif action == 5:
                    self.control_timer("toggle")
                elif action == 6:
                    self.control_timer("reset")
                elif action == 7:
                    self.control_boss_timer()
                elif action == 8:
                    self.open_settings()
                elif action == 9 and self.hud_visible:
                    self.current.toggle_content()
                elif action == 10:
                    self.open_lookup()
                elif action == 11:
                    self.toggle_mode()
                elif action == 12:
                    enabled = self.prefs.get("mouse_passthrough_when_locked") is not True
                    self.set_locked_mouse_passthrough(enabled)
                    labels = ("Mausdurchlässigkeit aus", "Mausdurchlässigkeit an") if self.language != "en" else (
                        "Mouse passthrough off", "Mouse passthrough on")
                    self.current.flash(labels[enabled])
                elif action == 13 and self.welcome is None:
                    self.current._open_market_item_check()
                elif action == ITEM_COPY_ACTION and self.welcome is None:
                    self.check_hovered_item()
                elif action == 14:
                    self.open_lookup("market", subcategory="")
                elif action in (15, 16):
                    self._open_hotkey_tab("endgame" if action == 15 else "build")
                elif action == 17 and self.hud_visible:
                    self.current._search_back()
                elif action == 18 and self.welcome is None:
                    self.set_second_monitor_mode(not self.second_monitor_mode)
        except queue.Empty:
            pass
        except (OSError, tk.TclError):
            logging.exception("Runbook-Tastenkürzel fehlgeschlagen.")
        if not self.closed:
            self.hotkey_job = self.root.after(35, self.poll_hotkeys)

    def check_hovered_item(self):
        """Let the game copy the item under the mouse and open it in "Item prüfen"."""
        if self.item_copy_job is not None:
            return
        # The clipboard stays untouched: its copy counter (or its text) tells the fresh copy apart.
        sequence = self.native.clipboard_sequence()
        previous = self._clipboard_text()
        self.native.allow_item_copy()
        self._await_copied_item(sequence, previous, time.monotonic() + 1)

    def _clipboard_text(self):
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ""

    def _await_copied_item(self, sequence, previous, deadline):
        self.item_copy_job = None
        copied = self._clipboard_text()
        waiting = time.monotonic() < deadline
        if sequence is not None:
            fresh = self.native.clipboard_sequence() != sequence
        else:
            # Without a counter the same item copied twice only shows once the wait is over.
            fresh = copied != previous or not waiting
        if fresh and copied.strip():
            self.current._open_market_item_check(copied)
        elif waiting:
            self.item_copy_job = self.root.after(
                40, lambda: self._await_copied_item(sequence, previous, deadline))
        else:
            # Nothing under the mouse: "Item prüfen" opens as before, ready for a pasted item.
            self.current._open_market_item_check()

    def _open_hotkey_tab(self, section):
        if self.welcome is not None:
            return
        if not self.hud_visible:
            self.toggle_visibility()
        if self.current.content_hidden:
            self.current.toggle_content()
        self.current._activate_hud_tab(section)

    def open_lookup(self, category=None, *, subcategory=None, entry=None):
        if self.welcome is not None:
            return
        if not self.visible or (category is not None and not self.hud_visible):
            self.toggle_visibility()
        guide = self.current
        if guide.content_hidden:
            guide.toggle_content()
        guide._remember_lookup_launch()
        guide.select_guide_section("lookup")
        if category is not None:
            guide._set_lookup(category, subcategory=subcategory, entry=entry)
        if self.hud_visible:
            if category is not None:
                guide.window.lift()
            guide.lookup_input.focus_force()

    def toggle_click_mode(self):
        if not self.second_monitor_mode:
            self.set_click_mode(not self.click_through)

    @property
    def locked_mouse_passthrough(self):
        return bool(self.native and self.click_through and self.prefs.get("mouse_passthrough_when_locked") is True)

    def set_locked_mouse_passthrough(self, enabled):
        self.save_preferences(mouse_passthrough_when_locked=enabled)
        if self.settings_open() and hasattr(self.settings, "sync_mouse_passthrough"):
            self.settings.sync_mouse_passthrough()
        if self.hud_visible:
            self.current.set_click_mode(self.click_through)
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()
        self.term_tips.hide()

    def set_click_mode(self, enabled):
        old_mode = self.click_through
        unlocked_at = getattr(self, "hud_unlocked_at", None)
        self.click_through = enabled
        try:
            if self.hud_visible:
                if self.locked_mouse_passthrough:
                    self.term_tips.hide()
                self.current.set_click_mode(enabled)
                if not enabled and self.color_key and not self.settings_visible() and not self.current.lookup_dialog:
                    self.current.window.focus_force()
        except (OSError, tk.TclError):
            self.click_through = old_mode
            self.hud_unlocked_at = unlocked_at
            self.current._draw_header()
            logging.exception("Klickmodus konnte nicht gesetzt werden. Vorgabe: %s", enabled)
            self.current.flash("F9 nicht übernommen · Strg+Umschalt+F9 setzt Bedienung zurück.")
            return
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()

    @property
    def hud_visible(self):
        return self.visible and not self.auto_hidden_for_context and self.welcome is None

    def _sync_hud_visibility(self):
        if self.hud_visible:
            if self.current.window.state() == "withdrawn":
                self.current.enter()
        elif self.current.window.state() != "withdrawn":
            self.term_tips.hide()
            self.current.leave()
        self._refresh_speedrun_hud()

    def toggle_visibility(self):
        if self.visible and self.auto_hidden_for_context:
            self._restore_context_visibility()
            return
        self.visible = not self.visible
        if self.visible:
            self._sync_hub_content(server.get_location_status())
        else:
            self._sync_game_panels()
        self._sync_hud_visibility()

    def _restore_context_visibility(self):
        self.ignored_collapse_triggers = self.collapse_triggers
        self._sync_automatic_collapse()

    def recover(self):
        if self.second_monitor_mode and self.current.window.state() == "iconic":
            self.current.window.deiconify()
            self.current.window.lift()
            return
        self.current.leave()
        if not self.second_monitor_mode:
            self.click_through = False
        self.visible = True
        if self.auto_hidden_for_context:
            self._restore_context_visibility()
        self._sync_hud_visibility()
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()
        self.current.flash("Bedienbar")

    @property
    def card_accents(self):
        value = self.prefs.get("card_accents") if self.experience_level != "first_steps" else None
        return value if isinstance(value, str) and value in CARD_ACCENTS else THEME_APPEARANCE[self.theme_name][1]

    @property
    def card_background(self):
        key = "beginner_card_background" if self.experience_level == "first_steps" else "card_background"
        value = self.prefs.get(key)
        return value if isinstance(value, str) and value in CARD_BACKGROUNDS else THEME_APPEARANCE[self.theme_name][0]

    def _confirm_cards_off(self, parent):
        english = self.language == "en"
        title = "Turn off card effects?" if english else "Kacheleffekte ausschalten?"
        message = ("Turning off all card effects can make the layout look unusual. Select OK to apply." if english else
                   "Wenn alle Kacheleffekte aus sind, kann das Layout ungewohnt aussehen. Wähle OK zum Übernehmen.")
        return messagebox.askokcancel(title, message, parent=parent, icon="warning", default="cancel")

    @property
    def menu_background(self):
        value = self.prefs.get("menu_background") if self.experience_level != "first_steps" else None
        return value if isinstance(value, str) and value in MENU_BACKGROUNDS else "opaque"

    @property
    def color_intensity(self):
        value = self.prefs.get("color_intensity") if self.experience_level != "first_steps" else None
        return value if isinstance(value, str) and value in COLOR_INTENSITY else THEME_APPEARANCE[self.theme_name][2]

    @property
    def red_green_aid(self):
        return self.prefs.get("red_green_aid") is True

    def overlay_alpha(self):
        return max(26, round(255 * (1 - self.prefs.get("transparency", 0) / 100)))

    def settings_open(self):
        return self.settings is not None and self.settings.winfo_exists()

    def settings_visible(self):
        return self.settings_open() and self.settings.winfo_viewable()

    @property
    def show_welcome_on_start(self):
        return (self.prefs.get("welcome_setup_completed") is not True
                or self.prefs.get("show_welcome_on_start") is True)

    @property
    def show_tutorial_on_start(self):
        choice = self.prefs.get("show_tutorial_on_start")
        if isinstance(choice, bool):
            return choice
        return self.prefs.get("tutorial_seen_build") != BUILD or self.tutorial_marker.is_file()

    def open_welcome(self, *, on_done=None, startup=False):
        if self.welcome is not None:
            self.welcome.lift()
            self.welcome.focus_force()
            return
        if self.settings_open():
            self.settings.destroy()
        guide = self.current
        layout = guide.layout
        bounds = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        theme = self.theme
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        self.welcome = dialog
        first_use = not self.prefs_path.is_file()
        language = tk.StringVar(dialog, value="hybrid" if first_use else self.language)
        experience = tk.StringVar(dialog, value=self.experience_level)
        mode = tk.StringVar(dialog, value=DEFAULT_GUIDE_MODE if first_use else self.mode)
        focus_detail = self.prefs.get("focus_detail_mode")
        theme_name = tk.StringVar(dialog, value=self.theme_name)
        background = tk.StringVar(dialog, value=self.card_background)
        accent = tk.StringVar(dialog, value=self.card_accents)
        intensity = tk.StringVar(dialog, value=self.color_intensity)
        customize = tk.BooleanVar(dialog, value=False)
        level_visible = tk.BooleanVar(dialog, value=self.level_visible)
        timer_visible = tk.BooleanVar(dialog, value=self.timer_visible)
        current_level = self.state.get("levelCheck", {}).get("characterLevel")
        character = tk.StringVar(dialog, value="existing" if current_level and current_level > 1 else "new")
        character_level = tk.StringVar(dialog, value=str(current_level) if current_level else "")
        level_error = tk.StringVar(dialog)
        preview = None
        after_welcome = on_done

        appearance_vars = (theme_name, background, accent, intensity)
        appearance_choices = {experience.get() == "first_steps": tuple(var.get() for var in appearance_vars)}

        def switch_appearance(level):
            beginner = level == "first_steps"
            if beginner == (experience.get() == "first_steps"):
                return
            appearance_choices[not beginner] = tuple(var.get() for var in appearance_vars)
            if beginner not in appearance_choices:
                name = self._preferred_profile_theme(level)
                defaults = THEME_APPEARANCE[name]
                if beginner:
                    stored_background = self.prefs.get("beginner_card_background")
                    values = defaults
                    if isinstance(stored_background, str) and stored_background in CARD_BACKGROUNDS:
                        values = (stored_background, *defaults[1:])
                else:
                    stored = (self.prefs.get("card_background"), self.prefs.get("card_accents"),
                              self.prefs.get("color_intensity"))
                    entries = (CARD_BACKGROUNDS, CARD_ACCENTS, COLOR_INTENSITY)
                    values = tuple(value if isinstance(value, str) and value in options else default
                                   for value, options, default in zip(stored, entries, defaults))
                appearance_choices[beginner] = (name, *values)
            for var, value in zip(appearance_vars, appearance_choices[beginner]):
                var.set(value)

        def sample():
            return WelcomeSample(language.get(), mode.get(), background.get(), accent.get(),
                                 theme_name.get(), intensity.get(), experience.get(), focus_detail=focus_detail,
                                 level_visible=level_visible.get(), timer_visible=timer_visible.get())

        def preview_zoom():
            return DETAILED_DEFAULT_ZOOM if mode.get() == "basis" and not layout.detailed_zoom_initialized else layout.scale

        dismiss_next = tk.BooleanVar(dialog, value=self.prefs.get("show_welcome_on_start") is not True)
        font = (self.theme_font(), 10)

        def tr(de, en):
            return en if language.get() == "en" else de

        def forget(event):
            if event.widget is dialog:
                self.welcome = None
                if preview is not None:
                    preview.close()
                    if preview.preview_moved and not self.closed:
                        layout.x, layout.y = preview.layout.x, preview.layout.y
                        layout.has_geometry = True
                        layout.save()
                if not self.closed:
                    self._resume_after_welcome(after_welcome)

        dialog.protocol("WM_DELETE_WINDOW", lambda: None)
        dialog.bind("<Escape>", lambda _event: "break")
        dialog.bind("<Destroy>", forget)
        dialog.bind("<Configure>", lambda event: self.current._schedule_targets()
                    if event.widget is dialog and self.current else None)
        dialog.configure(bg=theme.edge, padx=1, pady=1)
        viewport = tk.Canvas(dialog, bg=theme.panel, bd=0, highlightthickness=0)
        viewport.pack(fill="both", expand=True)
        content_padding = layout.px(14)
        content = tk.Frame(viewport, bg=theme.panel, padx=content_padding, pady=13)
        sheet = viewport.create_window(0, 0, window=content, anchor="nw")
        footer = tk.Frame(dialog, bg=theme.panel, padx=18, pady=12)
        footer.pack(fill="x")
        left, top, right, bottom = bounds
        gap = layout.px(20)
        available_width, available_height = right - left, bottom - top
        beside = available_width >= layout.px(1020)
        preview_reserve = layout.px(310) + gap if beside else 0
        width = max(1, min(layout.px(740), available_width - preview_reserve - 2 * gap))
        columns_fit = 3 if width >= layout.px(560) else 2 if width >= layout.px(385) else 1

        welcome_mark = self.brand_mark(layout.px(43))
        title_pad = layout.px(5)
        title = tk.Label(content, bg=theme.panel, fg=theme.accent,
                         image=welcome_mark, compound="left", padx=title_pad,
                         font=(self.theme_font(heading=True, fallback=self.brand_family), 18), anchor="w",
                         justify="left", wraplength=max(1, width - 2 * (content_padding + title_pad)
                                                       - welcome_mark.width()))
        title.pack(fill="x", pady=(0, 7))
        headings = {}
        cards = {}
        card_rows = []

        def keep_visible(widget):
            bounds = viewport.bbox(sheet)
            if bounds is None:
                return
            top = widget.winfo_rooty() - content.winfo_rooty()
            bottom = top + widget.winfo_height()
            height = viewport.winfo_height()
            visible_top = viewport.canvasy(0)
            if top < visible_top or bottom > visible_top + height:
                target = min(top, bottom - height) if top >= visible_top else top
                viewport.yview_moveto(max(0, target) / max(1, bounds[3]))

        def two_line_width(title, measure):
            words = title.split()
            return min(max(measure(" ".join(words[:i])), measure(" ".join(words[i:])))
                       for i in range(1, len(words) + 1))

        def group(parent, key, variable, values, *, columns=None):
            heading_font = (self.theme_font(heading=True), 11, "bold")
            heading = tk.Label(parent, bg=theme.panel, fg=theme.text, font=heading_font, anchor="w")
            heading.pack(fill="x", pady=(8, 4))
            headings[key] = heading
            row = tk.Frame(parent, bg=theme.panel)
            row.pack(fill="x")
            columns = min(columns or columns_fit, len(values))
            card_gap, card_padding = layout.px(3), layout.px(9)
            text_inset = card_gap + card_padding + layout.px(6)
            card_font = heading_font
            card_space = width - 2 * content_padding
            if key == "experience":
                card_padding = layout.px(6)
                text_inset = card_gap + card_padding + 2
                button_inset = layout.px(8)
                if columns > 1:
                    title_space = card_space // columns - 2 * text_inset - button_inset
                    for points in (11, 10):
                        card_font = (heading_font[0], points, "bold")
                        measure = tkfont.Font(root=dialog, font=card_font).measure
                        title_width = max(two_line_width(title, measure) for labels in EXPERIENCE_LEVELS.values()
                                          for title in labels[:2])
                        marker_width = measure("✓") + 2 * layout.px(2)
                        if title_width + marker_width <= title_space:
                            break
                    else:
                        columns = 1
                        card_font = heading_font
            wrap = max(1, card_space // columns - 2 * text_inset)
            values = tuple(values)
            for col in range(columns):
                row.columnconfigure(col, weight=1, uniform=key)
            for i, value in enumerate(values):
                frame = tk.Frame(row, bd=0, highlightthickness=1, padx=card_padding, pady=layout.px(6))
                frame.grid(row=i // columns, column=i % columns, sticky="nsew", padx=card_gap, pady=layout.px(2))
                frame.columnconfigure(0, weight=1)
                def select(value=value):
                    nonlocal focus_detail
                    if key == "experience" and value != variable.get():
                        switch_appearance(value)
                        if value != "first_steps":
                            focus_detail = None
                    variable.set(value)
                    refresh()
                    resize_sheet()
                button = tk.Button(frame, command=select, font=card_font,
                                   anchor="nw", justify="left", wraplength=wrap, padx=0, pady=0,
                                   bd=0, highlightthickness=1, relief="flat", cursor="hand2")
                button.grid(row=0, column=0, sticky="new")
                button.bind("<FocusIn>", lambda event, frame=frame: keep_visible(frame))
                marker = None
                if key == "experience":
                    marker = tk.Label(frame, text="✓", font=card_font, bd=0,
                                      padx=layout.px(2), pady=1, cursor="hand2")
                    marker_width = marker.winfo_reqwidth()
                    frame.columnconfigure(1, minsize=marker_width)
                    button.configure(wraplength=max(1, wrap - marker_width - button_inset))
                    marker.grid(row=0, column=1, sticky="ne")
                    marker.bind("<Button-1>", lambda event, select=select: select())
                body_wrap = max(1, wrap - 4) if marker else wrap
                description = tk.Label(frame, font=font, anchor="nw", justify="left", wraplength=body_wrap,
                                       padx=1, pady=0, cursor="hand2")
                description.grid(row=1, column=0, columnspan=2 if marker else 1,
                                 sticky="new", pady=(layout.px(2 if marker else 4), 0))
                description.bind("<Button-1>", lambda event, select=select: select())
                frame.bind("<Button-1>", lambda event, select=select: select())
                cards[key, value] = (variable, frame, button, description, marker)
            if columns > 1:
                for i in range(0, len(values), columns):
                    card_rows.append([cards[key, value][2] for value in values[i:i + columns]])

        group(content, "language", language, ("de", "hybrid", "en"),
              columns=3 if width >= layout.px(440) else None)
        group(content, "experience", experience, EXPERIENCE_LEVELS, columns=2)
        group(content, "mode", mode, ("focus", "veteran", "basis"),
              columns=3 if width >= layout.px(440) else None)

        def refresh_welcome_display():
            refresh()
            resize_sheet()

        advanced = tk.Frame(content, bg=theme.panel)
        options_visible = tk.BooleanVar(dialog, value=False)
        def toggle_options():
            options_visible.set(not options_visible.get())
            refresh()
            resize_sheet()
            keep_visible(advanced if options_visible.get() else options_button)
        options_button = tk.Button(content, command=toggle_options, anchor="w", font=font,
                                   bg=theme.control, fg=theme.accent, activebackground=theme.active,
                                   activeforeground=theme.text, padx=9, pady=5, relief="flat", cursor="hand2")
        options_button.pack(fill="x", pady=(9, 2))
        group(advanced, "character", character, ("new", "existing"))
        level_panel = tk.Frame(advanced, bg=theme.panel)
        level_label = tk.Label(level_panel, bg=theme.panel, fg=theme.text, font=font)
        level_label.grid(row=0, column=0, sticky="w", padx=(3, 9))
        level_entry = tk.Entry(level_panel, textvariable=character_level, width=6, justify="center",
                               bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                               selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                               relief="flat", highlightthickness=1, highlightbackground=theme.edge,
                               highlightcolor=theme.accent)
        level_entry.grid(row=0, column=1, sticky="w")
        tk.Label(level_panel, bg=theme.panel, fg=DANGER, font=font, textvariable=level_error,
                 wraplength=width-layout.px(46)).grid(row=2, column=0, columnspan=2, sticky="w", padx=3)
        display_options = tk.Frame(advanced, bg=theme.panel)
        display_options.pack(fill="x", pady=(layout.px(12), 0))
        appearance = tk.Frame(display_options, bg=theme.panel)
        status_options = tk.Frame(display_options, bg=theme.control, padx=layout.px(6), pady=layout.px(2))
        display_options.columnconfigure(0, weight=1)
        appearance.grid(row=0, column=0, sticky="new")
        if width - 2 * content_padding >= layout.px(600):
            display_options.columnconfigure(1, weight=1)
            status_options.grid(row=0, column=1, sticky="new", padx=(layout.px(12), 0))
        else:
            status_options.grid(row=1, column=0, sticky="ew", pady=(layout.px(8), 0))
        family = self.theme_font()
        SettingsSwitch.configure_style(ttk.Style(dialog), theme, family, layout.px)
        level_switch = SettingsSwitch(status_options, variable=level_visible, language=language, px=layout.px,
                                      command=refresh_welcome_display)
        timer_switch = SettingsSwitch(status_options, variable=timer_visible, language=language, px=layout.px,
                                      command=refresh_welcome_display)
        for switch in (level_switch, timer_switch):
            switch.apply_theme(theme, family)
            switch.pack(fill="x")
        timer_hint = tk.Label(status_options, bg=theme.control, fg=theme.text, font=font, anchor="w", justify="left",
                              wraplength=max(1, min(layout.px(270), width - 2 * content_padding - layout.px(12))),
                              padx=layout.px(2), pady=layout.px(2))
        appearance_summary = tk.Label(appearance, bg=theme.panel, fg=theme.accent,
                                      font=(self.theme_font(heading=True), 11, "bold"), anchor="w")
        appearance_summary.pack(fill="x")
        appearance_fields = tk.Frame(appearance, bg=theme.panel)
        appearance_fields.columnconfigure(1, weight=1)

        def toggle_appearance():
            customize.set(not customize.get())
            refresh()
            resize_sheet()
            keep_visible(appearance_fields if customize.get() else appearance_button)

        appearance_button = tk.Button(appearance, command=toggle_appearance, bg=theme.control, fg=theme.text,
                                      activebackground=theme.active, activeforeground=theme.accent, font=font,
                                      padx=9, pady=4, bd=0, relief=theme.treatment.button_relief, cursor="hand2")
        appearance_button.pack(anchor="w", pady=(4, 0))
        def scroll_welcome(steps):
            first, last = viewport.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                viewport.yview_scroll(steps, "units")
            return "break"

        choices = []
        for label_text, variable, entries in (
            (("Theme", "Theme"), theme_name, THEMES),
            (("Kachelhintergrund", "Card background"), background, CARD_BACKGROUNDS),
            (("Abschnittsfarben", "Section colors"), accent, CARD_ACCENTS),
            (("Farbstärke", "Color intensity"), intensity, COLOR_INTENSITY),
        ):
            row = len(choices)
            label = tk.Label(appearance_fields, bg=theme.panel, fg=theme.text, font=font,
                             anchor="w", justify="left", wraplength=width // 3)
            label.grid(row=row, column=0, sticky="ew", padx=(0, 10), pady=3)
            box = ttk.Combobox(appearance_fields, style="Guide.TCombobox", state="readonly", width=14, font=font)
            box.grid(row=row, column=1, sticky="ew", pady=3)
            bind_wheel(box, scroll_welcome)
            choices.append((label, label_text, box, variable, entries))

            def choose(event, box=box, variable=variable, entries=entries):
                index = box.current()
                if index < 0:
                    return
                selected = list(entries)[index]
                if variable == background and selected == "off" and background.get() != "off":
                    if not self._confirm_cards_off(dialog):
                        box.current(list(entries).index(background.get()))
                        return
                if variable == theme_name and selected != theme_name.get():
                    default_background, default_accents, default_intensity = THEME_APPEARANCE[selected]
                    if default_background == "off" and background.get() != "off" and not self._confirm_cards_off(dialog):
                        box.current(list(entries).index(theme_name.get()))
                        return
                    background.set(default_background)
                    accent.set(default_accents)
                    intensity.set(default_intensity)
                variable.set(selected)
                refresh()

            box.bind("<<ComboboxSelected>>", choose)
        checkbox = tk.Checkbutton(footer, variable=dismiss_next, bg=theme.panel, fg=theme.text,
                                  activebackground=theme.panel, activeforeground=theme.text,
                                  selectcolor=theme.control, font=font, anchor="w")
        checkbox.pack(side="left")

        def save():
            nonlocal after_welcome
            level = None
            if character.get() == "existing":
                raw = character_level.get().strip()
                if not (1 <= len(raw) <= 3 and raw.isdecimal() and 1 <= int(raw) <= 100):
                    level_error.set(tr("Gib ein ganzes Level von 1 bis 100 ein.", "Enter a whole level from 1 to 100."))
                    level_entry.focus_set()
                    return
                level = int(raw)
            new_mode = mode.get()
            changed_mode = False
            beginner = experience.get() == "first_steps"
            display_prefs = {"beginner_theme": theme_name.get(), "beginner_card_background": background.get()} if beginner else {
                "theme": theme_name.get(), "card_background": background.get(), "card_accents": accent.get(),
                "color_intensity": intensity.get(), "focus_detail_mode": focus_detail,
            }
            try:
                old_mode = server.load_guide_mode()
                if new_mode != old_mode:
                    server.save_guide_mode(new_mode)
                    changed_mode = True
                self.save_preferences(language=language.get(), experience_level=experience.get(),
                                      show_welcome_on_start=not dismiss_next.get(), welcome_setup_completed=True,
                                      level_visible=level_visible.get(), timer=timer_visible.get(),
                                      **display_prefs)
            except (OSError, ValueError) as error:
                if changed_mode:
                    try:
                        server.save_guide_mode(old_mode)
                    except (OSError, ValueError):
                        logging.exception("Ansichtsmodus konnte nicht zurückgesetzt werden.")
                messagebox.showerror(title.cget("text"), str(error), parent=dialog)
                return
            self.language = language.get()
            self.timer_visible = timer_visible.get()
            if not self.timer_visible:
                self.speedrun_details_open = False
            self.mode = new_mode
            self.apply_experience(experience.get())
            self._initialize_detailed_zoom()
            if level != self.state.get("levelCheck", {}).get("manualLevel"):
                server.set_manual_character_level(level)
            self.sync_state()
            self.current.apply_theme()
            if beginner:
                anchor = (dialog.winfo_x(), dialog.winfo_y(), dialog.winfo_width(), dialog.winfo_height())
                done = self._finish_startup_after_tutorial if startup else on_done
                after_welcome = lambda: self.open_tutorial(on_done=done, startup=startup, anchor=anchor)
            dialog.destroy()

        confirm = tk.Button(footer, command=save, bg=theme.selection_color, fg=theme.selection_text,
                            activebackground=theme.accent, activeforeground=theme.selection_text,
                            font=(self.theme_font(), 11, "bold"), padx=14, pady=4,
                            relief=theme.treatment.button_relief, bd=0)
        confirm.pack(side="right")
        confirm.bind("<Return>", lambda _event: confirm.invoke() or "break")
        level_entry.bind("<Return>", lambda event: save())
        arrows = ScrollArrows(viewport, viewport, theme.control, theme.accent)
        viewport.configure(yscrollcommand=arrows.extent)
        bind_wheel(dialog, scroll_welcome)
        def refresh():
            title.configure(text=tr(f"Willkommen bei {APP_NAME}", f"Welcome to {APP_NAME}"))
            dialog.title(APP_NAME)
            headings["language"].configure(text="Sprache wählen · Choose your language")
            headings["experience"].configure(text=tr("Was kennst du schon aus Path of Exile 2?",
                                                     "What are you familiar with in Path of Exile 2?"))
            beginner = experience.get() == "first_steps"
            headings["mode"].configure(text=tr("Kampagnenansicht", "Campaign view"))
            headings["character"].configure(text=tr("Mit welchem Charakter spielst du?", "Which character are you playing?"))
            level_label.configure(text=tr("Aktuelles Level", "Current level"))
            level_error.set("")
            if character.get() == "existing":
                level_panel.pack(fill="x", pady=(5, 0), before=display_options)
            else:
                level_panel.pack_forget()
            if options_visible.get():
                advanced.pack(fill="x")
                options_button.configure(text=tr("▾ Charakter und Anzeige", "▾ Character and display"))
            else:
                advanced.pack_forget()
                options_button.configure(text=tr("▸ Charakter und Anzeige anpassen", "▸ Customize character and display"))
            level_switch.button.configure(text=tr("Level und XP-Ausbeute anzeigen", "Show level and XP efficiency"))
            timer_switch.button.configure(text=tr("Speedrun-Timer anzeigen", "Show speedrun timer"))
            can_time = experience_allows(experience.get(), "timers")
            timer_switch.state(("!disabled",) if can_time else ("disabled",))
            if can_time:
                timer_hint.pack_forget()
            else:
                timer_hint.configure(text=tr("Verfügbar ab dem dritten Profil.", "Available from the third profile."))
                timer_hint.pack(fill="x")
            labels = {
                ("character", "new"): (tr("Neuer Charakter", "New character"),
                                        tr("Du stehst am Anfang der Kampagne.", "You’re starting the campaign.")),
                ("character", "existing"): (tr("Bestehender Charakter", "Existing character"),
                                             tr("Du spielst schon einen hochstufigen Charakter? Gib dein Level ein.",
                                                "Already playing a high-level character? Enter your level.")),
                ("language", "de"): ("Deutsch", "Deutsche Texte und Spielbegriffe."),
                ("language", "en"): ("English", "English text and game terms."),
                ("language", "hybrid"): ("Hybrid", "Deutsche Texte, englische Spielbegriffe."),
            }
            mode_descriptions = {
                "focus": ("Führt dich Schritt für Schritt durch die Akte 1–4.",
                          "Guides you step by step through Acts 1–4."),
                "veteran": ("Zeigt eine kurze Checkliste für das Gebiet.", "Shows a short area checklist."),
                "basis": ("Zeigt Aufgaben und Hinweise mit Erklärungen.", "Shows tasks and tips with explanations."),
            }
            labels.update({("mode", value): (tr(*MODE_LABELS[value]), tr(*description))
                           for value, description in mode_descriptions.items()})
            profiles = {
                "first_steps": ("Kampagnenroute, Gebietsauswahl und Tipps.", "Campaign route, area selection and tips."),
                "campaign": ("Dazu Builds, Boss-Guides, Lexikon und Atlas.", "Adds builds, boss guides, the lexicon and Atlas."),
                "maps": ("Dazu weitere Werkzeuge fürs Endgame.", "Adds more endgame tools."),
                "experimental": ("Experimentelle Funktionen und Optionen.", "Experimental features and options."),
            }
            labels.update({("experience", value): (tr(*profile[:2]), tr(*profiles[value]))
                           for value, profile in EXPERIENCE_LEVELS.items()})
            for key, (variable, frame, button, description, marker) in cards.items():
                selected = variable.get() == key[1]
                shade = theme.active if selected else theme.control
                frame.configure(bg=shade, highlightbackground=theme.accent if selected else theme.edge)
                button.configure(text=("✓ " if selected and marker is None else "") + labels[key][0],
                                 bg=shade, fg=theme.accent,
                                 activebackground=theme.active, activeforeground=theme.text,
                                 highlightbackground=shade, highlightcolor=theme.accent)
                if marker is not None:
                    marker.configure(text="✓" if selected else "", bg=shade, fg=theme.accent)
                description.configure(text=labels[key][1], bg=shade, fg=theme.text)
            for row in card_rows:
                height = max(button.winfo_reqheight() for button in row)
                for button in row:
                    button.master.rowconfigure(0, minsize=height)
            appearance_summary.configure(text=theme_label(theme_name.get(), language.get()))
            appearance_button.configure(text=tr("Theme-Optionen schließen", "Hide theme options") if customize.get()
                                        else tr("Theme wählen", "Choose theme") if beginner
                                        else tr("Theme anpassen", "Customize theme"))
            if customize.get():
                appearance_fields.pack(fill="x", pady=(6, 0))
            else:
                appearance_fields.pack_forget()
            for label, texts, box, variable, entries in choices:
                if beginner and variable != theme_name:
                    label.grid_remove()
                    box.grid_remove()
                    continue
                label.grid()
                box.grid()
                label.configure(text=tr(*texts))
                box.configure(values=[theme_label(name, language.get()) for name in entries] if variable == theme_name
                              else [tr(*pair) for pair in entries.values()])
                box.current(list(entries).index(variable.get()))
            checkbox.configure(text=tr("Beim nächsten Start nicht mehr anzeigen", "Don't show again at startup"))
            confirm.configure(text="Tutorial" if beginner
                              else tr("Losspielen", "Start playing") if on_done is not None
                              else tr("Speichern", "Save"))
            if preview is not None:
                previous_theme = preview.theme
                previous_experience = preview.welcome_sample.experience_level
                preview.welcome_sample = sample()
                if preview.layout.scale != preview_zoom():
                    preview.layout.scale = preview_zoom()
                    preview.layout._resize_fonts()
                if preview.theme != previous_theme or previous_experience != experience.get():
                    preview.apply_theme()
                else:
                    preview._draw_header()
                    preview.update(self.state, force=True)

        viewport.itemconfigure(sheet, width=width)
        refresh()
        dialog.update_idletasks()
        preview_height = min(layout.px(525), available_height - 2 * gap) if beside else (
            min(layout.px(260), available_height // 4))
        reserved = 0 if beside else preview_height + gap
        max_height = available_height - footer.winfo_reqheight() - layout.px(85) - reserved
        height = min(content.winfo_reqheight(), max_height)
        viewport.configure(width=width, height=max(1, height))
        def update_region(event=None):
            box = viewport.bbox(sheet)
            if box:
                extra = arrows.winfo_reqheight() + 4 if box[3] > viewport.winfo_height() else 0
                viewport.configure(scrollregion=(0, 0, box[2], max(viewport.winfo_height(), box[3] + extra)))
                if not extra:
                    viewport.yview_moveto(0)
        def resize_sheet():
            dialog.update_idletasks()
            x, y = dialog.winfo_x(), dialog.winfo_y()
            work_left, work_top, work_right, work_bottom = layout._work_area(x, y, dialog.winfo_width(),
                                                                             dialog.winfo_height())
            limit = max_height + work_bottom - work_top - available_height
            viewport.configure(height=max(1, min(content.winfo_reqheight(), limit)))
            dialog.update_idletasks()
            y = max(work_top + gap, min(y, work_bottom - gap - dialog.winfo_reqheight() - reserved))
            dialog.geometry(f"+{x}+{y}")
            if not beside and preview is not None and not preview.preview_moved and not preview.layout.gesture:
                sample_x = min(max(x + (dialog.winfo_width() - preview_width) // 2, work_left),
                               work_right - preview_width)
                preview.layout.place(sample_x, y + dialog.winfo_reqheight() + gap, preview_width, preview_height)
        content.bind("<Configure>", update_region)
        viewport.bind("<Configure>", update_region)
        dialog.update_idletasks()
        guide.leave()
        self._refresh_speedrun_hud()
        preview = GuideWindow(self, welcome_sample=sample())
        preview.layout.dpi = layout.dpi
        preview.layout.scale = preview_zoom()
        preview.layout._resize_fonts()
        for button in (*preview.tabs.values(), preview.eye_button,
                       preview.lock_button, preview.options_button, preview.speedrun_clock):
            button.configure(state="disabled", disabledforeground=button.cget("fg"), cursor="arrow")
        dialog_width, dialog_height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
        preview_width = min(layout.width, preview.layout._width_limit(left, right, bottom - top),
                            available_width - dialog_width - 3 * gap if beside else available_width - 2 * gap)
        if beside:
            preview_x = left + (available_width - preview_width - gap - dialog_width) // 2
            dialog_x = preview_x + preview_width + gap
            dialog_y = top + (available_height - dialog_height) // 2
            preview_y = max(top + gap, min(dialog_y, bottom - preview_height - gap))
        else:
            dialog_x = left + (available_width - dialog_width) // 2
            preview_x = left + (available_width - preview_width) // 2
            dialog_y = top + (available_height - dialog_height - preview_height - gap) // 2
            preview_y = dialog_y + dialog_height + gap
        preview.window.deiconify()
        preview.window.update_idletasks()
        preview.layout.place(preview_x, preview_y, preview_width, preview_height)
        preview.set_click_mode(False)
        preview.window.update_idletasks()
        preview.apply_theme()
        dialog.geometry(f"+{dialog_x}+{dialog_y}")
        dialog.deiconify()
        if self.native:
            dialog.update_idletasks()
            self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.lift()
        confirm.focus_set()

    def configured_sample(self, *, fixed_size=False):
        """Preview the HUD exactly as it is configured, as the welcome page showed it before saving."""
        return WelcomeSample(self.language, self.mode, self.card_background, self.card_accents, self.theme_name,
                             self.color_intensity, self.experience_level, fixed_size=fixed_size,
                             focus_detail=self.prefs.get("focus_detail_mode"), level_visible=self.level_visible,
                             timer_visible=self.timer_visible)

    def _resume_after_welcome(self, on_done):
        if self.visible:
            self._sync_hub_content(server.get_location_status())
            self._sync_hud_visibility()
        if on_done is not None:
            self.root.after_idle(on_done)

    def open_tutorial(self, *, on_done=None, startup=False, anchor=None):
        if self.closed:
            return
        if self.welcome is not None:
            self.welcome.lift()
            self.welcome.focus_force()
            return
        if self.settings_open():
            self.settings.destroy()
            if on_done is None:
                on_done = self.open_settings
        guide = self.current
        layout, theme = guide.layout, self.theme
        left, top, right, bottom = layout._work_area(*(anchor or (layout.x, layout.y, layout.width, layout.height)))
        work_width, work_height = right - left, bottom - top
        dpi = (self.native.dpi_for_window(self.native.hwnd(guide.window)) if self.native else 0) or layout.dpi
        dpi_scale = dpi / 96
        side_by_side = work_width >= 1010 * dpi_scale
        scale = min(dpi_scale, work_width / 570, work_height / (540 if side_by_side else 960))

        def px(value):
            return max(1, round(value * scale))

        english = self.language == "en"

        def tr(de, en):
            return en if english else de

        dialog = tk.Toplevel(self.root, bg=theme.edge, padx=1, pady=1)
        dialog.withdraw()
        dialog.title(f"{APP_NAME} · Tutorial")
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        self.welcome = dialog
        self._sync_hud_visibility()
        panel = tk.Frame(dialog, bg=theme.panel, padx=px(22), pady=px(18))
        panel.pack(fill="both", expand=True)
        heading_font = (self.theme_font(heading=True), -px(23), "bold")
        label_font = (self.theme_font(), -px(14), "bold")
        body_font = (self.theme_font(), -px(14))
        muted = mix_color(theme.text, theme.panel, .24)
        width = px(486)
        preview = None
        tk.Frame(panel, width=width, height=1, bg=theme.panel).pack(fill="x")
        progress = tk.Label(panel, bg=theme.panel, fg=muted, font=label_font, anchor="w")
        heading = tk.Label(panel, bg=theme.panel, fg=theme.accent, font=heading_font,
                           anchor="w", justify="left", wraplength=width, padx=0, pady=0)
        heading.pack(fill="x", pady=(0, px(10)))
        content = tk.Frame(panel, bg=theme.panel)
        content.pack(fill="x")
        footer = tk.Frame(panel, bg=theme.panel)
        footer.pack(side="bottom", fill="x", pady=(px(16), 0))

        def button(parent, *, primary=False):
            foreground, surface = ((theme.selection_text, theme.selection_color) if primary
                                   else (theme.text, theme.control))
            control = tk.Button(parent, fg=foreground, bg=surface, activeforeground=theme.selection_text,
                                activebackground=theme.selection_color, font=label_font, padx=px(11), pady=px(5),
                                bd=0, relief="flat", highlightthickness=1, highlightbackground=theme.edge,
                                highlightcolor=theme.accent, cursor="hand2", takefocus=True)
            control.bind("<Return>", lambda _event: control.invoke() or "break")
            return control

        back = button(footer)
        skip = button(footer)
        advance = button(footer, primary=True)
        advance.pack(side="right")
        skip.pack(side="right", padx=(px(7), px(7)))
        step = 0
        beginner = self.experience_level == "first_steps"
        campaign_step = 2 if beginner else 0
        settings_canvas = None
        dialog_position = None
        manually_moved = False
        preview_job = None

        def show_preview(x, y, preview_width, preview_height):
            nonlocal preview
            if preview is None:
                preview = GuideWindow(self, welcome_sample=self.configured_sample(fixed_size=True))
                preview.layout.dpi = dpi
                preview.layout.scale = max(1, round(layout.scale * scale / dpi_scale))
                preview.layout._resize_fonts()
                # Fit the sample beside the tutorial even on monitors with a narrow in-game HUD limit.
                preview.layout.unrestricted_preview = True
                preview.window.protocol("WM_DELETE_WINDOW", lambda: None)
            was_hidden = preview.window.state() == "withdrawn"
            if was_hidden:
                preview.window.geometry(f"{preview_width}x{preview_height}+{x}+{y}")
                preview.window.deiconify()
                preview.window.update_idletasks()
            preview.layout.place(x, y, preview_width, preview_height)
            if was_hidden:
                if self.native:
                    self.native.set_click_mode(preview.window, True, no_activate=True)
                preview.apply_theme()

        def has_preview():
            return campaign_step <= step < campaign_step + 3

        def place_preview(x, y, window_width, window_height, bounds):
            work_left, work_top, work_right, work_bottom = bounds
            gap = px(10)
            preview_width, preview_height = px(432), px(386)
            before, after = x - work_left - gap, work_right - x - window_width - gap
            above, below = y - work_top - gap, work_bottom - y - window_height - gap
            horizontal, vertical = max(before, after), max(above, below)
            if horizontal * preview_height >= vertical * preview_width:
                preview_width = max(1, min(preview_width, horizontal))
                preview_x = x + window_width + gap if after >= before else x - preview_width - gap
                preview_y = max(work_top, min(y + (window_height - preview_height) // 2, work_bottom - preview_height))
            else:
                preview_height = max(1, min(preview_height, vertical))
                preview_x = max(work_left, min(x + (window_width - preview_width) // 2, work_right - preview_width))
                preview_y = y + window_height + gap if below >= above else y - preview_height - gap
            show_preview(preview_x, preview_y, preview_width, preview_height)
            preview.window.lower(dialog)

        def dialog_rect():
            return (dialog.winfo_x(), dialog.winfo_y(), dialog.winfo_width(), dialog.winfo_height())

        def sync_preview():
            nonlocal preview_job, manually_moved
            preview_job = None
            x, y, w, h = dialog_rect()
            if has_preview() and (x, y) != dialog_position:
                manually_moved = True
                place_preview(x, y, w, h, layout._work_area(x, y, w, h))

        def queue_preview(event):
            nonlocal preview_job
            if event.widget is dialog and has_preview() and (dialog.winfo_x(), dialog.winfo_y()) != dialog_position:
                if preview_job is not None:
                    dialog.after_cancel(preview_job)
                preview_job = dialog.after(70, sync_preview)

        def place_dialog():
            nonlocal dialog_position, manually_moved
            dialog.update_idletasks()
            window_width = dialog.winfo_reqwidth()
            window_height = max(dialog.winfo_reqheight(), px(386))
            visible = dialog.state() != "withdrawn"
            current_x, current_y, current_width, current_height = dialog_rect()
            if visible and dialog_position is not None and dialog_position != (current_x, current_y):
                manually_moved = True
            if manually_moved:
                bounds = layout._work_area(current_x, current_y, current_width, current_height)
                work_left, work_top, work_right, work_bottom = bounds
                x = max(work_left, min(current_x, work_right - window_width))
                y = max(work_top, min(current_y, work_bottom - window_height - px(32)))
                if has_preview():
                    place_preview(x, y, window_width, window_height, bounds)
            else:
                x = (left + right - window_width) // 2
                y = (top + bottom - window_height) // 2
                if has_preview():
                    preview_width, preview_height = px(432), px(386)
                    gap = px(22)
                    if side_by_side:
                        x = left + (work_width - window_width - preview_width - gap) // 2
                        preview_x = x + window_width + gap
                        preview_y = y + (window_height - preview_height) // 2
                    else:
                        preview_x = left + (work_width - preview_width) // 2
                        preview_y = top + (work_height - window_height - preview_height - gap - px(32)) // 2
                        y = preview_y + preview_height + gap
                    if visible:
                        show_preview(preview_x, preview_y, preview_width, preview_height)
            if not has_preview() and preview is not None and preview.window.state() != "withdrawn":
                preview.layout.finish(persist=False)
                preview.leave()
            dialog_position = x, y
            dialog.geometry(f"{window_width}x{window_height}+{x}+{y}")

        def finish():
            dialog.destroy()

        def open_game_shortcuts():
            nonlocal on_done
            if on_done == self.open_settings:
                on_done = None
            finish()
            self.root.after_idle(lambda: self.open_lookup("shortcuts", subcategory="game"))

        def close(event):
            if event.widget is dialog:
                if preview_job is not None:
                    dialog.after_cancel(preview_job)
                if preview is not None:
                    preview.close()
                self.welcome = None
                if not self.closed:
                    self._resume_after_welcome(on_done)

        def shortcut(action):
            return self.keys.get(action) or tr("nicht belegt", "unassigned")

        full_lookup = self.allows("campaign_tools")
        tabs = [
            ("lookup", tr("Nachschlagen", "Lookup"),
             tr("Finde Gegenstände, Mechaniken, Guides und mehr. Tags wie #support filtern die Suche nach Themen.",
                "Find items, mechanics, guides, and more. Tags like #support narrow the search by topic.") if full_lookup else
             tr("Finde Gebiete, Gegenstände und Kampagnentipps. Tags wie #support grenzen die Suche ein.",
                "Find areas, items, and campaign tips. Tags like #support narrow the search.")),
        ]
        if guide.section_available("build"):
            tabs.append(("build", tr("Build-Guide", "Build guide"),
                         tr("Sieh dir den ausgewählten Build und seine Empfehlungen an.",
                            "See the selected build and its recommendations.")))
        if guide.section_available("endgame"):
            tabs.append(("endgame", "Endgame", tr("Öffne den Atlas und die Werkzeuge fürs Endgame.",
                                                 "Open the Atlas and endgame tools.")))
        if not full_lookup:
            tabs.insert(0, ("quest", tr("Kampagne", "Campaign"),
                            tr("Beim Gebietswechsel öffnet sich der passende Guide.",
                               "The guide follows you as you enter new areas.")))

        if self.mode == "focus":
            campaign_rows = (
                ("quest", tr("Aktuelles Ziel", "Current objective"),
                 tr("Die Ansicht „Intelligent“ zeigt dir in Akt 1–4 das aktuelle Ziel.",
                    "The Intelligent view shows your current objective in Acts 1–4.")),
                ("checkbox", tr("Erledigt", "Done"),
                 tr("Hake das Ziel ab, um den nächsten Schritt zu sehen.",
                    "Check off the objective to see the next step.")),
                ("detailed", "Route",
                 tr("Kacheln wie Route öffnen zusätzliche Informationen und Tipps zum Gebiet.",
                    "Tiles like Route open extra information and tips for the area.")),
            )
        else:
            overview = (tr("Du siehst kurze Aufgaben und Hinweise für das Gebiet.",
                           "See a short list of tasks and tips for the area.") if self.mode == "veteran" else
                        tr("Du siehst die Aufgaben und Hinweise des Gebiets mit ihren Erklärungen.",
                           "See the area's tasks and tips with their explanations."))
            campaign_rows = (
                ("detailed", tr(*MODE_LABELS[self.mode]), overview),
                ("checkbox", tr("Checkliste", "Checklist"),
                 tr("Hake erledigte Aufgaben ab. Mit einem Klick auf den Titel klappst du einen Abschnitt ein oder aus.",
                    "Check off finished tasks. Click a section title to collapse or expand it.")),
                ("quest", tr("In Städten", "In towns"),
                 tr("Die Jetzt-Kachel zeigt dir die nächste Aufgabe. Darunter findest du die Abschnitte deiner Ansicht.",
                    "The Now card shows your next objective. Your view's sections appear below it.")),
            )
        steps = (
            (tr("Kampagnenansichten", "Campaign views"), (
                *campaign_rows,
                ("settings", tr("Kampagnenansicht", "Campaign view"),
                 tr("Unter Optionen → Spiel wählst du jederzeit zwischen Intelligent, Kompakt und Ausführlich.",
                    "In Options → Gameplay, choose Intelligent, Compact, or Detailed at any time.")),
            )),
            (tr("Was steckt in den Reitern?", "What is in each tab?"), tabs),
            (tr("Die Spielansicht bedienen", "Control the in-game view"), (
                ("settings", tr("Optionen", "Options"),
                 tr("Am Zahnrad neben dem Logo passt du Größe, Transparenz und weitere Einstellungen an.",
                    "Use the gear next to the logo to adjust size, opacity, and other settings.")),
                ("eye", tr("Runbook einklappen", "Collapse Runbook"),
                 tr("Mit dem Auge klappst du das Runbook ein und wieder aus. Die Kopfzeile bleibt sichtbar.",
                    "Use the eye to collapse or expand the Runbook. The header stays visible.")),
                ("locked", tr("Schloss", "Lock"),
                 tr("Entsperre die Spielansicht rechts am Schloss und ziehe sie dann an der Kopfzeile.",
                    "Use the lock on the right to unlock the in-game view, then drag it by the header.")),
            )),
            (tr("Die wichtigsten Runbook-Tastenkürzel", "Essential Runbook shortcuts"), (
                ("eye", shortcut(1), tr("Blendet die gesamte Spielansicht ein oder aus.",
                                        "Shows or hides the entire in-game view.")),
                ("locked", shortcut(2), tr("Sperrt oder entsperrt die Spielansicht.",
                                           "Locks or unlocks the in-game view.")),
                ("settings", tr("Optionen → Tastenkürzel", "Options → Shortcuts"),
                 tr("Hier kannst du die Runbook-Tastenkürzel selbst belegen.",
                    "Assign your own Runbook shortcuts here.")),
            )),
        )
        def beginner_intro_page():
            def paragraph(text):
                tk.Label(content, text=text, bg=theme.panel, fg=theme.text, font=body_font, anchor="w", justify="left",
                         wraplength=width, padx=0, pady=0).pack(fill="x", pady=(0, px(10)))

            paragraph(tr("Mach dich mit der Steuerung vertraut, folge den ersten Aufgaben und probiere Fertigkeiten aus, "
                         "bis du eine findest, die dir Spaß macht.",
                         "Get comfortable with the controls, follow the first quests, and try different skills "
                         "until you find one you enjoy."))
            paragraph(tr("Wenn du auf der Website anfangen möchtest, nimm den Wegweiser. Lass unbekannte Menüs und "
                         "Erklärungen auf der Website und im Runbook erst mal liegen. Du kannst darauf zurückkommen, "
                         "wenn du sie brauchst.",
                         "If you'd like to start on the website, open the site guide. Skip unfamiliar menus and "
                         "explanations on the site and in the Runbook until you need them."))
            link = button(content)
            link.configure(text=tr("Buildschmiede-Wegweiser ↗", "Buildschmiede Site Guide ↗"), fg=FAQ_TOPICS["basics"][2],
                           command=lambda: webbrowser.open(f"{BRAND_URL}wegweiser/?sprache={self.language}"))
            link.pack(anchor="w", pady=(0, px(12)))
            paragraph(tr("Wenn du merkst, dass du Hilfe brauchst, nutze gern einen Guide. Gerade beim ersten Charakter "
                         "ist es völlig in Ordnung, ohne Guide, Website und Runbook zu spielen. Wenn dir vieles noch "
                         "fremd ist, genieß einfach das Spiel und seine schöne Kampagne.",
                         "Use a guide whenever you feel like you could use some help. For your first character, it's "
                         "perfectly fine to play without a guide, the website, or the Runbook. If it all feels unfamiliar, "
                         "take your time and enjoy the game and its campaign."))

        def game_settings_page():
            panel_height = px(360)
            viewer = tk.Frame(content, bg=theme.panel, height=panel_height)
            viewer.pack(fill="x")
            viewer.grid_propagate(False)
            viewer.columnconfigure(0, weight=1)
            viewport = tk.Canvas(viewer, bg=theme.panel, bd=0, highlightthickness=0,
                                 width=1, height=1)
            viewport.grid(row=0, column=0, sticky="ew")
            note = tk.Label(viewer, bg=theme.panel, fg=muted, font=body_font, width=1, wraplength=width,
                            anchor="w", justify="left", padx=0, pady=0,
                            text=tr("Diese Übersicht zeigt nur Einstellungen, für die wir einen bestimmten Wert oder "
                                    "eine Änderung empfehlen. Weitere Optionen findest du im Spiel.",
                                    "This list only shows settings where we recommend a specific value or change. "
                                    "You'll find the other options in the game."))
            note_gap = px(10)
            note.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(note_gap, 0))
            style = ttk.Style(dialog)
            style_name = "Tutorial.Vertical.TScrollbar"
            style.layout(style_name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": True, "sticky": "nswe"}),
            ]})])
            track = theme.control
            thumb = mix_color(theme.accent, track, .42)
            style.configure(style_name, troughcolor=track, bordercolor=track, background=thumb,
                            lightcolor=thumb, darkcolor=thumb, borderwidth=0,
                            arrowsize=px(8), gripsize=0, sliderlength=px(18))
            style.map(style_name, background=[("active", theme.accent)])
            scrollbar = AutoHideScrollbar(viewer, orient="vertical", command=viewport.yview, style=style_name)
            scrollbar.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))
            viewer.columnconfigure(1, minsize=scrollbar.winfo_reqwidth() + px(4))
            viewport.configure(yscrollcommand=scrollbar.set)
            sheet = tk.Frame(viewport, bg=theme.panel)
            item = viewport.create_window(0, 0, window=sheet, anchor="nw")

            def fit_menu(_event=None):
                bounds = viewport.bbox(item)
                if bounds is None:
                    return
                max_height = max(1, panel_height - note_gap - note.winfo_reqheight())
                menu_height = max(1, min(max_height, bounds[3]))
                if viewport.winfo_reqheight() != menu_height:
                    viewport.configure(height=menu_height)
                viewport.configure(scrollregion=(0, 0, bounds[2], max(bounds[3], viewport.winfo_height())))
                if bounds[3] <= viewport.winfo_height():
                    viewport.yview_moveto(0)

            def resize_menu(event):
                viewport.itemconfigure(item, width=event.width)
                fit_menu()

            viewport.bind("<Configure>", resize_menu)
            sheet.bind("<Configure>", fit_menu)

            def font(points, weight="normal"):
                return (self.theme_font(), -px(points * 4 / 3), weight)

            render_settings_panel(sheet, self.language, theme, px, font, on_navigate=lambda: viewport.yview_moveto(0))
            return viewport

        if beginner:
            steps = ((tr("Spiel in deinem Tempo", "Play at your own pace"), beginner_intro_page),
                     (tr("Empfohlene Spieleinstellungen", "Recommended game settings"), game_settings_page), *steps)

        def scroll_settings(units):
            if settings_canvas is not None:
                settings_canvas.yview_scroll(units, "units")
                return "break"

        def show_focused_setting(event):
            if settings_canvas is None or not str(event.widget).startswith(f"{settings_canvas}."):
                return
            offset = event.widget.winfo_rooty() - settings_canvas.winfo_rooty()
            height = settings_canvas.winfo_height()
            delta = offset if offset < 0 else max(0, offset + event.widget.winfo_height() - height)
            if delta and (bounds := settings_canvas.bbox("all")):
                settings_canvas.yview_moveto((settings_canvas.canvasy(0) + delta) / max(1, bounds[3]))

        def render(index):
            nonlocal step, settings_canvas
            step = index
            settings_canvas = None
            for widget in content.winfo_children():
                widget.destroy()
            title, rows = steps[step]
            progress.configure(text=f"{step + 1} / {len(steps)}")
            progress.pack(before=heading, fill="x", pady=(0, px(3)))
            heading.configure(text=title)
            if callable(rows):
                settings_canvas = rows()
                rows = ()
            for icon_name, label, description in rows:
                surface = theme.control
                card = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=theme.edge)
                card.pack(fill="x", pady=(0, px(5)))
                card.columnconfigure(1, weight=1)
                picture = tk.Label(card, bg=surface, bd=0)
                picture.image = hud_icon(picture, icon_name, px(22), theme.accent)
                picture.configure(image=picture.image)
                picture.grid(row=0, column=0, rowspan=2, padx=px(10), pady=px(7))
                tk.Label(card, text=label, bg=surface, fg=theme.text, font=label_font,
                         anchor="w", padx=0, pady=0).grid(row=0, column=1, sticky="ew", pady=(px(7), 0))
                tk.Label(card, text=description, bg=surface, fg=muted, font=body_font, padx=0, pady=0,
                         anchor="w", justify="left", wraplength=width - px(58)).grid(
                             row=1, column=1, sticky="ew", padx=(0, px(7)), pady=(px(2), px(7)))
            if step:
                back.pack(side="left")
                back.configure(text=tr("Zurück", "Back"), command=lambda: render(step - 1))
            else:
                back.pack_forget()
            last = step == len(steps) - 1
            if last:
                skip.pack_forget()
                link = button(content)
                link.reference_icon = hud_icon(link, "external", px(14), theme.accent)
                link.configure(text=tr("PoE-2-Tastenbelegung", "PoE 2 key bindings"),
                               image=link.reference_icon, compound="left", command=open_game_shortcuts)
                link.pack(anchor="w", pady=(px(5), 0))
            else:
                skip.pack(side="right", padx=(px(7), px(7)))
                skip_label = tr("Schließen", "Close")
                if startup:
                    skip_label = (tr("Tutorial überspringen", "Skip tutorial") if step < campaign_step
                                  else tr("Überspringen", "Skip"))
                skip.configure(text=skip_label, command=finish)
            end_label = tr("Losspielen", "Start playing") if startup else tr("Fertig", "Done")
            advance.configure(text=end_label if last else tr("Weiter", "Next"),
                              command=finish if last else lambda: render(step + 1))
            place_dialog()
            advance.focus_set()

        def move_step(event, delta):
            if isinstance(event.widget, tk.Entry):
                return
            index = step + delta
            if 0 <= index < len(steps):
                render(index)
            return "break"

        dialog.protocol("WM_DELETE_WINDOW", finish)
        dialog.bind("<Escape>", lambda _event: finish() or "break")
        dialog.bind("<Left>", lambda event: move_step(event, -1))
        dialog.bind("<Right>", lambda event: move_step(event, 1))
        dialog.bind("<FocusIn>", show_focused_setting)
        dialog.bind("<Configure>", queue_preview)
        dialog.bind("<Destroy>", close)
        bind_wheel(dialog, scroll_settings)
        render(0)
        dialog.deiconify()
        place_dialog()
        if self.native:
            dialog.update_idletasks()
            self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.lift()
        advance.focus_set()

    def open_settings(self, *, page=None):
        if self.welcome is not None:
            self.welcome.lift()
            return
        if self.current.lookup_dialog:
            self.current.lookup_dialog.destroy()
        if self.settings_open():
            if page is not None:
                self.settings.select_page(page)
            if self.settings.state() in {"iconic", "withdrawn"}:
                self.settings.deiconify()
            self.settings.lift()
            self.settings.focus_force()
            return
        # Keep Options independent of HUD remaps and minimization.
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        self.settings = dialog
        style = ttk.Style(dialog)
        guide = self.current
        layout = guide.layout
        px = layout.px
        left, top, right, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        width = min(px(900), right - left - px(24))
        default_height = min(px(700), bottom - top - px(40))
        fit_job = None
        guide._clear_wheel_target()

        def restore_inputs(event):
            if event.widget is dialog:
                if fit_job is not None:
                    dialog.after_cancel(fit_job)
                self.settings = None
                if not self.closed and self.hud_visible and self.current is guide:
                    guide._sync_click_mode()
                    guide._schedule_targets()
        dialog.bind("<Destroy>", restore_inputs)
        dialog.bind("<Configure>", lambda event: guide._schedule_targets() if event.widget is dialog else None)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        labels = []
        def caption(text):
            variable = tk.StringVar(dialog)
            labels.append((variable, text))
            return variable

        def update_labels():
            tr = lambda value: ui_text(value, self.language)
            name = "Settings" if self.language == "en" else "Optionen"
            dialog.title(f"{name} · {APP_NAME}")
            for variable, value in labels:
                variable.set(value(tr) if callable(value) else tr(value))
            sync_page_label()
            welcome_actions.reflow()
            dialog.refresh_manual_level()
            dialog.refresh_panel_status()
            dialog.sync_hud_layout()
            settings_search.set_language(self.language)

        dialog.attributes("-topmost", not self.second_monitor_mode)
        dialog.resizable(True, True)
        dialog.configure(bg=PANEL_EDGE, padx=1, pady=1)
        bar = tk.Frame(dialog, padx=px(14), pady=px(8))
        bar.pack(fill="x")
        trim = tk.Canvas(dialog, bd=0, highlightthickness=0, height=guide.layout.px(8))

        def draw_trim(event=None):
            trim.delete("all")
            paint_rule(trim, self.theme, trim.winfo_width(), trim.winfo_height(), guide.layout.px)

        trim.bind("<Configure>", draw_trim)
        bar.columnconfigure(1, weight=1)
        mark = tk.Label(bar, image=self.brand_mark(px(48)), bd=0)
        mark.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, px(9)))
        title = tk.Label(bar, textvariable=caption(lambda _: APP_NAME),
                         anchor="w", justify="left", bd=0, padx=0, pady=0)
        title.grid(row=0, column=1, sticky="ew")
        title.bind("<Configure>", lambda event: title.configure(wraplength=max(1, event.width)))
        port = tk.Label(bar, text=f"Port {self.http.server_port}", anchor="w", bd=0)
        port.grid(row=1, column=1, sticky="w", pady=(px(1), 0))
        finish_button = tk.Button(bar, textvariable=caption(
            lambda _: "Quit Runbook" if self.language == "en" else "Runbook beenden"),
            command=self.close, cursor="hand2", padx=px(9), pady=px(4))
        finish_button.grid(row=0, column=2, rowspan=2, sticky="e", padx=(px(10), 0))
        ornaments = tk.Canvas(bar, bd=0, highlightthickness=0, takefocus=False, width=1, height=1)
        sidebar_scene_visible = False

        def draw_options_ornaments(event=None):
            ornaments.delete("christmas_ornament")
            ornaments.delete("christmas_scene")
            theme = self.theme
            start = max(title.winfo_x() + title.winfo_reqwidth(), port.winfo_x() + port.winfo_width()) + px(15)
            right = finish_button.winfo_x() - px(12)
            top = px(7)
            height = bar.winfo_height() - top - px(7)
            if theme.treatment.motif != CHRISTMAS_MOTIF or right - start < px(17) or height < px(13):
                ornaments.place_forget()
                return
            ornaments.configure(bg=bar.cget("bg"))
            ornaments.place(x=start, y=top, width=right-start, height=height)
            width = right - start
            if not sidebar_scene_visible and paint_christmas_scene(
                    ornaments, theme, (0, 0, width, height), px):
                return
            paint_christmas_ornaments(ornaments, theme, (0, 0, width, height), px, limit=5)

        for widget in (bar, title, port, finish_button):
            widget.bind("<Configure>", draw_options_ornaments, add="+")

        footer = tk.Frame(dialog, padx=px(10), pady=px(6))
        footer.pack(side="bottom", fill="x")
        settings_body = tk.Frame(dialog, bd=0)
        settings_body.pack(fill="both", expand=True, padx=px(12), pady=px(7))
        settings_body.columnconfigure(1, weight=1)
        settings_body.rowconfigure(0, weight=1)
        pane = tk.Frame(settings_body, bd=0)
        pane.grid(row=0, column=1, sticky="nsew")
        viewport = tk.Canvas(pane, bg=BUTTON_BG, bd=0, highlightthickness=0)
        scroll = ttk.Scrollbar(pane, orient="vertical", command=viewport.yview, style="Settings.Vertical.TScrollbar")

        def sync_scroll(first, last):
            scroll.set(first, last)
            if float(first) > 0 or float(last) < 1:
                if not scroll.winfo_manager():
                    scroll.place(in_=viewport, relx=1, x=-px(2), rely=0.02, relheight=0.96, anchor="ne")
                    scroll.lift()
            elif scroll.winfo_manager():
                scroll.place_forget()

        viewport.configure(yscrollcommand=sync_scroll)
        sheet = tk.Frame(viewport, padx=px(12), pady=px(8))
        experience_keys = tuple(EXPERIENCE_LEVELS)
        experience_index = experience_keys.index(self.experience_level)
        first_steps = self.experience_level == "first_steps"
        campaign_options = self.allows("campaign_tools")
        clip_options = self.allows("endgame")
        timer_options = self.allows("timers")
        experimental_options = self.allows("experimental")
        footer_buttons = []
        hotkey_rows = []
        column_count = None
        action_columns = None
        gap = layout.px(7)  # space between option cards
        row_gap = layout.px(1)  # vertical space between rows inside a card
        inline_buttons = []
        reference_buttons = []

        def group(parent, label, explanation=None):
            panel = tk.LabelFrame(parent, labelanchor="nw")
            heading = tk.Label(panel, textvariable=caption(label), anchor="w")
            panel.configure(labelwidget=heading)
            if explanation:
                heading.bind("<Enter>", lambda _: show_explanation(heading, explanation[self.language == "en"]))
                heading.bind("<Leave>", lambda _: nav_hint.place_forget())
            return panel

        settings_pages = {}
        page_buttons = {}
        available_pages = SETTINGS_TABS.copy()
        if not campaign_options:
            available_pages.pop("website")
        nav = tk.Frame(settings_body, bd=0, highlightthickness=0)
        nav.grid(row=0, column=0, sticky="ns", padx=(0, gap))
        nav.columnconfigure(1, minsize=px(10))
        nav.rowconfigure(0, weight=1)
        nav_view = tk.Canvas(nav, height=1, bd=0, highlightthickness=0)
        nav_view.grid(row=0, column=0, sticky="ns")
        nav_scroll = AutoHideScrollbar(nav, orient="vertical", command=nav_view.yview,
                                       style="Settings.Vertical.TScrollbar")
        nav_scroll.grid(row=0, column=1, sticky="ns")
        nav_view.configure(yscrollcommand=nav_scroll.set)
        nav_divider = tk.Frame(nav, width=px(1), bd=0)
        nav_divider.grid(row=0, column=2, rowspan=3, sticky="ns")
        status_rule = tk.Frame(nav, height=px(1), bd=0)
        status_rule.grid(row=1, column=0, columnspan=2, sticky="ew", padx=px(5))
        nav_status = tk.Frame(nav, padx=px(5), pady=px(4), bd=0)
        nav_status.grid(row=2, column=0, columnspan=2, sticky="ew")
        status_version = tk.Label(nav_status, text=BUILD_LABEL, bd=0, padx=0, pady=0)
        status_version.pack(fill="x", pady=(0, px(3)))
        update_button = tk.Button(nav_status, textvariable=caption(
            lambda _: "Check for updates" if self.language == "en" else "Nach Updates suchen"),
            command=lambda: self.check_companion_update(manual=True), cursor="hand2", takefocus=True)
        update_button.pack(fill="x")
        page_nav = tk.Frame(nav_view, pady=px(5))
        page_nav.columnconfigure(1, weight=1)
        nav_window = nav_view.create_window(0, 0, anchor="nw", window=page_nav)
        page_heading = tk.Frame(pane, bd=0)
        page_heading.pack(fill="x")
        page_heading.columnconfigure(0, weight=1)
        page_title = tk.Label(page_heading, anchor="w", padx=px(12), pady=px(3), bd=0)
        page_title.grid(row=0, column=0, sticky="ew")
        page_subtitle = tk.Label(pane, anchor="w", justify="left", padx=px(12), pady=px(2), bd=0)
        page_subtitle.pack(fill="x")
        page_subtitle.bind("<Configure>", lambda event: page_subtitle.configure(
            wraplength=max(1, event.width - 2 * px(12))))
        viewport.pack(fill="both", expand=True)
        nav.lower(pane)
        nav_hint = tk.Label(dialog, bd=0, highlightthickness=1, padx=px(8), pady=px(4),
                            wraplength=px(260), justify="left")
        active_page = None
        compact_nav = None
        section_labels = []
        page_markers = {}
        page_icons = {"general": "home", "hud": "modifier", "design": "ritual", "hotkeys": "keyboard",
                      "campaign": "quest", "website": "external"}

        def draw_sidebar_christmas():
            nonlocal sidebar_scene_visible
            nav_view.delete("christmas_scene")
            theme = self.theme
            sidebar_scene_visible = (theme.treatment.motif == CHRISTMAS_MOTIF and paint_christmas_scene(
                nav_view, theme, (px(6), page_nav.winfo_reqheight() + px(10),
                                  nav_view.winfo_width() - px(6), nav_view.winfo_height() - px(9)), px))
            draw_options_ornaments()

        def update_nav_region(event=None):
            content_height = page_nav.winfo_reqheight()
            visible_height = nav_view.winfo_height()
            nav_view.configure(scrollregion=(0, 0, nav_view.winfo_width(),
                                             max(content_height, visible_height)))
            if content_height <= visible_height:
                nav_view.yview_moveto(0)
            draw_sidebar_christmas()

        def fit_nav_view(event):
            nav_view.itemconfigure(nav_window, width=event.width)
            update_nav_region()
            button = dialog.focus_get()
            reveal_nav_button(button if button in page_buttons.values() else page_buttons[active_page])

        def reveal_nav_button(button):
            height = nav_view.winfo_height()
            top = nav_view.canvasy(0)
            y = button.winfo_y()
            bottom = y + button.winfo_height()
            if y < top or bottom > top + height:
                nav_view.yview_moveto((y if y < top else bottom - height) / page_nav.winfo_reqheight())

        def show_explanation(widget, message, *, navigation=False):
            nav_hint.configure(text=message)
            x = widget.winfo_rootx() - dialog.winfo_rootx()
            y = widget.winfo_rooty() - dialog.winfo_rooty()
            if navigation:
                x = nav.winfo_rootx() + nav.winfo_width() - dialog.winfo_rootx() + px(3)
            else:
                y += widget.winfo_height() + px(2)
            x = max(0, min(x, dialog.winfo_width() - nav_hint.winfo_reqwidth()))
            y = max(0, min(y, dialog.winfo_height() - nav_hint.winfo_reqheight()))
            nav_hint.place(x=x, y=y)
            nav_hint.lift()

        def show_nav_hint(button, key=None):
            label = button.getvar(button.cget("textvariable"))
            if key is not None:
                detail = page_subtitles[key][self.language == "en"]
                show_explanation(button, f"{label}\n{detail}" if compact_nav else detail, navigation=True)
            elif compact_nav:
                show_explanation(button, label, navigation=True)

        def arrange_navigation(width):
            nonlocal compact_nav
            if width <= 1:
                return
            full_width = px(165)
            compact = width < full_width + px(10) + gap + px(510)
            if compact == compact_nav:
                return
            compact_nav = compact
            nav_hint.place_forget()
            nav_width = px(40) if compact else full_width
            nav_view.configure(width=nav_width)
            for label in section_labels:
                label.grid_remove() if compact else label.grid()
            for button in page_buttons.values():
                button.configure(compound="none" if compact else "left",
                                 anchor="center" if compact else "w")
            status_version.configure(anchor="center" if compact else "w")
            update_button.configure(compound="none" if compact else "left")
            # Keep the dialog's requested width constant when the rail narrows.
            content_request = body_request - nav_width - px(10) - gap - px(1)
            viewport.configure(width=max(1, content_request))
            queue_fit()

        def style_page_buttons():
            theme = self.theme
            rail = mix_color(theme.panel, "#000000", 0.14)
            for key, button in page_buttons.items():
                selected = key == active_page
                color = theme.accent if selected else theme.text
                fill = theme.active if selected else rail
                icon = hud_icon(button, page_icons[key], px(15), color)
                button.nav_icon = icon
                button.configure(image=icon, bg=fill, fg=color, activebackground=theme.control,
                                 activeforeground=theme.accent, highlightbackground=fill, highlightcolor=theme.accent)
                page_markers[key].configure(bg=theme.accent if selected else rail)

        page_subtitles = {
            "general": ("Sprache, Funktionsumfang und was beim Start passiert.",
                        "Language, feature profile, and what happens at startup."),
            "hud": ("Lege fest, welche Reiter und Bedienelemente in der Spielansicht sichtbar sind.",
                    "Choose which tabs and controls appear in the in-game view."),
            "design": ("Passe Darstellung, Größe und Farben des HUDs an.",
                       "Adjust the in-game view’s appearance, size, and colors."),
            "hotkeys": ("Lege Tastenkürzel für das Runbook fest.", "Set keyboard shortcuts for Runbook."),
            "campaign": ("Stelle Kampagnenansicht, Gebietserkennung und Verhalten der Spielansicht ein.",
                         "Set the campaign view, area detection, and in-game view behavior."),
            "website": ("Verwalte Website-Inhalte und Boss-Clips im Runbook.",
                        "Manage website content and boss clips in Runbook."),
        }
        if first_steps:
            page_subtitles.update({
                "hud": ("Wähle die Anordnung und die Schnelleinstellungen der Spielansicht.",
                        "Choose the in-game layout and quick controls."),
                "design": ("Wähle ein Theme und passe die Größe der Spielansicht an.",
                           "Choose a theme and adjust the size of the in-game view."),
            })
        def place_game_settings_link(event=None):
            if active_page == "campaign":
                width = page_heading.winfo_width()
                narrow = 1 < width < page_title.winfo_reqwidth() + game_settings_link.winfo_reqwidth() + 2 * gap
                game_settings_link.grid(row=1 if narrow else 0, column=0 if narrow else 1,
                                        columnspan=2 if narrow else 1, sticky="e", padx=gap, pady=px(2))
            else:
                game_settings_link.grid_remove()
            if event is not None:
                queue_fit()

        def sync_page_label():
            button = page_buttons[active_page]
            page_title.configure(text=button.getvar(button.cget("textvariable")))
            page_subtitle.configure(text=page_subtitles[active_page][self.language == "en"])
            place_game_settings_link()

        page_stage = {"job": None, "key": None, "deadline": 0}

        def cancel_page_stage():
            if page_stage["job"] is not None:
                dialog.after_cancel(page_stage["job"])
                page_stage["job"] = None
            if page_stage["key"] is not None:
                settings_pages[page_stage["key"]].place_forget()
                page_stage["key"] = None

        def finish_page_stage():
            page_stage["job"] = None
            key = page_stage["key"]
            if key is None or not dialog.winfo_exists():
                return
            page = settings_pages[key]
            if time.monotonic() < page_stage["deadline"] and GuideWindow._layout_pending(page):
                page_stage["job"] = dialog.after(ROUTE_STAGE_POLL_MS, finish_page_stage)
                return
            page.place_forget()
            page_stage["key"] = None
            show_page(key)

        def select_page(key, *, staged=False):
            if key not in settings_pages:
                return
            cancel_page_stage()
            width = sheet.winfo_width() - 2 * int(sheet.cget("padx"))
            if staged and self.native and key != active_page and width > 1 and sheet.winfo_ismapped():
                # A page shown for the first time creates its native controls. It is arranged
                # outside the viewport while the current page stays visible.
                settings_pages[key].place(x=-width - px(40), y=0, width=width)
                page_stage.update(key=key, deadline=time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000)
                page_stage["job"] = dialog.after(MENU_LAYOUT_SETTLE_MS, finish_page_stage)
                return
            show_page(key)

        def show_page(key):
            nonlocal active_page
            settings_search.clear_highlight()
            if active_page is not None:
                settings_pages[active_page].pack_forget()
            active_page = key
            sync_page_label()
            style_page_buttons()
            nav_hint.place_forget()
            nav_view.after_idle(lambda: reveal_nav_button(page_buttons[active_page]))
            settings_pages[key].pack(fill="x")
            viewport.yview_moveto(0)
            queue_fit()

        dialog.select_page = select_page

        row = 0
        for name, keys_in_section in (("Runbook", ("general",)),
                                      (("Controls" if self.language == "en" else "Bedienung"), ("hud", "design", "hotkeys")),
                                      ("PoE2", ("campaign", "website"))):
            label = tk.Label(page_nav, text="\u2009".join(name.upper()), anchor="w", bd=0)
            section_labels.append(label)
            label.grid(row=row, column=1, sticky="ew", padx=px(10), pady=(px(7) if row else px(3), px(3)))
            row += 1
            for key in keys_in_section:
                if key not in available_pages:
                    continue
                de, en = available_pages[key]
                settings_pages[key] = tk.Frame(sheet)
                page_markers[key] = tk.Frame(page_nav, width=px(3))
                page_markers[key].grid(row=row, column=0, sticky="ns", padx=(px(3), 0), pady=px(2))
                button = tk.Button(page_nav, cursor="hand2", anchor="w", compound="left", padx=px(5), pady=px(4),
                                   bd=0, relief="flat", highlightthickness=1, takefocus=True, justify="left",
                                   wraplength=px(126),
                                   textvariable=caption(lambda _, de=de, en=en: en if self.language == "en" else de),
                                   command=lambda key=key: select_page(key, staged=True))
                page_buttons[key] = button
                button.grid(row=row, column=1, sticky="ew", padx=(0, px(2)), pady=px(2))
                button.bind("<Enter>", lambda event, key=key: show_nav_hint(event.widget, key))
                button.bind("<Leave>", lambda _: nav_hint.place_forget())
                button.bind("<FocusIn>", lambda event: reveal_nav_button(event.widget))
                row += 1
        nav_view.bind("<Configure>", fit_nav_view)
        page_nav.bind("<Configure>", update_nav_region)
        update_button.bind("<Enter>", lambda event: show_nav_hint(event.widget))
        update_button.bind("<Leave>", lambda _: nav_hint.place_forget())
        update_button.bind("<FocusIn>", lambda event: show_nav_hint(event.widget))
        update_button.bind("<FocusOut>", lambda _: nav_hint.place_forget())
        search_aliases = (
            (("Anordnung der Spielansicht", "In-game view layout"), "position ausrichtung oben mittig vertikal vertical hud layout"),
            (("Suchleiste pro Seite", "Search bar by page"), "suche einblenden ausblenden runbook search show hide"),
            (("Automatische Sichtbarkeit", "Automatic visibility"), "auto hide autohide auto collapse"),
            (("Hotkeys", "Tastenkürzel", "Shortcuts"), "hotkey tastatur shortcut keybind"),
            (("Lagertruhe", "Stash"), "stash lagertruhe"),
            (("Inventar", "Inventory"), "inventory inventar"),
            (("Gebietserkennung", "Area detection"), "client.txt log zonenerkennung"),
            (CAMPAIGN_CONTEXT_TIPS_LABEL, "intelligent fokus focus tipps hints gebiet quest"),
            (("Kampagnenanzeige", "Campaign display"), "kampagnenbuch campaign book hinweise tips"),
            (("Bei passender Build-Guide-Seite sichtbar lassen", "Keep visible beside the matching build guide page"),
             "gem fenster gems passivbaum passive tree build guide sichtbar ausblenden"),
            (("Standardansicht der Kampagne", "Default campaign view"), "intelligent fokus focus kompakt ausführlich compact detailed"),
        )
        settings_search = SettingsSearch(dialog, settings_pages, available_pages, select_page,
                                         viewport, sheet, px, search_text, search_aliases)
        settings_search.pack(before=settings_body, fill="x", padx=px(12), pady=(gap, 0))
        settings_search.lower(settings_body)
        footer.lift(settings_body)
        settings_search.bind("<Configure>", lambda _: queue_fit())
        dialog.bind("<Configure>", lambda event: settings_search.limit_results(2 if event.height < px(390) else 5)
                    if event.widget is dialog else None, add="+")
        frame = settings_pages["general"]

        def detail_group(label, available=True, *, explanation=None):
            panel = group(frame, label, explanation)
            if available:
                panel.pack(fill="x", pady=(0, gap))
            return panel

        def inline_button(parent, **options):
            button = tk.Button(parent, cursor="hand2", **options)
            inline_buttons.append(button)
            return button

        def open_reference(category, **target):
            dialog.withdraw()
            self.open_lookup(category, **target)

        def reference_button(parent, labels, command):
            button = inline_button(parent, textvariable=caption(lambda _: labels[self.language == "en"]),
                                   command=command, compound="left")
            reference_buttons.append(button)
            return button

        game_settings_link = reference_button(
            page_heading, ("Empfohlene Spieleinstellungen", "Recommended game settings"),
            lambda: open_reference("tips", entry=game_settings_guide(self.language)),
        )
        settings_search.page_actions["campaign"] = game_settings_link
        page_heading.bind("<Configure>", place_game_settings_link)
        sheet_window = viewport.create_window(0, 0, anchor="nw", window=sheet)

        def fit_page():
            nonlocal fit_job
            fit_job = None
            page_heading_height = page_heading.winfo_reqheight() + page_subtitle.winfo_reqheight()
            chrome = sum(widget.winfo_reqheight() for widget in (bar, settings_search, footer))
            chrome += page_heading_height + 3 * gap + px(2)
            chrome += trim.winfo_reqheight() if trim.winfo_manager() else 0
            if dialog.winfo_ismapped():
                # The client origin already includes the title bar and top border.
                available_height = bottom - max(top, dialog.winfo_rooty()) - px(8)
            else:
                available_height = bottom - top - px(38)
            available = max(px(90), available_height - chrome)
            rail_minimum = (page_nav.winfo_reqheight() + nav_status.winfo_reqheight()
                            + status_rule.winfo_reqheight() - page_heading_height)
            requested = max(sheet.winfo_reqheight(), rail_minimum, default_height - chrome)
            height = min(requested, available)
            if viewport.winfo_pixels(viewport.cget("height")) != height:
                viewport.configure(height=height)

        def queue_fit():
            nonlocal fit_job
            if fit_job is None:
                fit_job = viewport.after_idle(fit_page)

        def update_region(event=None):
            box = viewport.bbox(sheet_window)
            if box:
                visible_height = viewport.winfo_height()
                viewport.configure(scrollregion=(0, 0, box[2], max(box[3], visible_height)))
                if box[3] <= visible_height:
                    viewport.yview_moveto(0)
            if event is not None and event.widget is sheet:
                queue_fit()

        def arrange_actions(width):
            nonlocal action_columns
            side_padding = 2 * sum(footer.winfo_pixels(footer.cget(option)) for option in ("padx", "highlightthickness"))
            button_width = max(button.winfo_reqwidth() for button in footer_buttons) + 8
            columns = max(1, min(len(footer_buttons), (width - side_padding) // button_width))
            if columns == action_columns:
                return
            action_columns = columns
            single_row = columns == len(footer_buttons)
            for col in range(len(footer_buttons)):
                expanding = col == columns - 1 if single_row else col < columns
                footer.columnconfigure(col, weight=int(expanding),
                                       uniform="actions" if col < columns and not single_row else "")
            for i, button in enumerate(footer_buttons):
                row, column = divmod(i, columns)
                span = columns - column if button is feedback_button else 1
                anchor = ("e" if button is feedback_button else "w") if single_row else "nsew"
                button.grid(row=row, column=column, columnspan=span, sticky=anchor, padx=px(3), pady=px(1))

        def arrange_footer(event):
            arrange_actions(event.width)
            queue_fit()

        def arrange(width):
            nonlocal column_count
            if width <= 1:
                return
            wide = width >= layout.px(670)
            columns = 4 if wide else 2
            if columns != column_count:
                column_count = columns
                hotkey_split = (len(hotkey_rows) + 1) // 2 if wide else len(hotkey_rows)
                for i, (label, entry) in enumerate(hotkey_rows):
                    row, column = i % hotkey_split, (i // hotkey_split) * 2
                    label.grid(row=row, column=column, sticky="w", padx=(layout.px(18) if column else 0, layout.px(10)),
                               pady=row_gap)
                    entry.grid(row=row, column=column+1, sticky="ew", pady=row_gap, ipady=layout.px(2))
                keys.columnconfigure(3, weight=int(wide))
                hotkey_hint.grid(row=hotkey_split, column=0, columnspan=columns, sticky="w", pady=(layout.px(6), 0))
                hotkey_save.grid(row=hotkey_split + 1, column=0, columnspan=columns, sticky="e",
                                 pady=(gap, row_gap))
            viewport.itemconfigure(sheet_window, width=max(1, width - px(4)))
            update_region()
        sheet.bind("<Configure>", update_region)
        viewport.configure(yscrollincrement=layout.px(24))

        def scroll_options(steps):
            first, last = viewport.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                viewport.yview_scroll(steps, "units")
            return "break"

        def scroll_nav(steps):
            nav_hint.place_forget()
            first, last = nav_view.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                nav_view.yview_scroll(steps, "units")
            return "break"

        bind_wheel(dialog, scroll_options)
        for widget in (nav, nav_view, nav_scroll, page_nav, *section_labels,
                       *page_buttons.values(), *page_markers.values()):
            bind_wheel(widget, scroll_nav)

        def settings_dropdown(parent, width):
            box = ttk.Combobox(parent, style="Settings.Guide.TCombobox", state="readonly", width=width)
            bind_wheel(box, scroll_options)
            return box

        experience = group(
            frame, lambda _: "Feature profile" if self.language == "en" else "Funktionsumfang",
            ("Hier wählst du, wie viele Werkzeuge und Menüs das Runbook zeigt.",
             "Choose how many tools and menus Runbook shows."))
        experience.pack(fill="x", pady=(0, gap))
        experience_box = settings_dropdown(experience, width=24)
        experience_box.pack(fill="x")

        def update_experience_choices():
            experience_box.configure(values=[labels[self.language == "en"] for labels in EXPERIENCE_LEVELS.values()])
            experience_box.current(experience_index)

        def select_experience(event):
            index = experience_box.current()
            if index >= 0 and index != experience_index:
                self.set_experience(experience_keys[index])

        update_experience_choices()
        experience_box.bind("<<ComboboxSelected>>", select_experience)
        experience_description = tk.Label(experience, justify="left", anchor="w",
                                          textvariable=caption(lambda _: EXPERIENCE_LEVELS[self.experience_level][
                                              2 + (self.language == "en")]))
        experience_description.pack(fill="x", pady=(layout.px(5), row_gap))
        experience_description.bind("<Configure>", lambda event: experience_description.configure(
            wraplength=event.width) if event.width > 1 else None)

        frame = settings_pages["hud"]
        arrangement = detail_group(lambda _: "In-game view layout" if self.language == "en" else "Anordnung der Spielansicht")
        arrangement_box = settings_dropdown(arrangement, width=24)
        arrangement_box.pack(fill="x")
        edge_controls = tk.Frame(arrangement)
        tk.Label(edge_controls, anchor="w", textvariable=caption(
            lambda _: "Icon bar position" if self.language == "en" else "Position der Symbolleisten")).pack(fill="x")
        edge_box = settings_dropdown(edge_controls, width=24)
        edge_box.pack(fill="x")

        def select_top_bar_edge(_event):
            index = edge_box.current()
            if index >= 0:
                self.set_top_bar_edge(tuple(TOP_BAR_EDGES)[index])

        def sync_hud_layout():
            english = self.language == "en"
            arrangement_box.configure(values=[labels[english] for labels in HUD_LAYOUTS.values()])
            arrangement_box.current(tuple(HUD_LAYOUTS).index(self.hud_layout))
            state = "disabled" if self.second_monitor_mode else "readonly"
            arrangement_box.configure(state=state)
            edge_box.configure(values=[labels[english] for labels in TOP_BAR_EDGES.values()], state=state)
            edge_box.current(tuple(TOP_BAR_EDGES).index(self.top_bar_edge))
            if self.hud_layout == "top_bar":
                edge_controls.pack(after=arrangement_box, fill="x", pady=(row_gap, 0))
            else:
                edge_controls.pack_forget()
            update_search_bar_options()
            dialog.sync_hud_dimensions()

        def select_hud_layout(_event):
            index = arrangement_box.current()
            if index >= 0:
                self.set_hud_layout(tuple(HUD_LAYOUTS)[index])

        dialog.sync_hud_layout = sync_hud_layout
        arrangement_box.bind("<<ComboboxSelected>>", select_hud_layout)
        edge_box.bind("<<ComboboxSelected>>", select_top_bar_edge)
        hud_controls = detail_group(lambda _: "In-game tabs" if self.language == "en" else "Reiter der Spielansicht",
                                    not first_steps)
        search_controls = detail_group(lambda _: "Search bar by page" if self.language == "en" else "Suchleiste pro Seite",
                                       not first_steps)
        quick_controls = detail_group(lambda _: "Quick settings" if self.language == "en" else "Schnelleinstellungen")
        quick_visible = tk.BooleanVar(dialog, self.prefs.get("hud_quick_visible", True))
        hud_visibility_buttons = []
        switch_language = caption(lambda _: self.language)

        def switch(parent, **options):
            return SettingsSwitch(parent, language=switch_language, px=px, **options)

        second_monitor = tk.BooleanVar(dialog, self.second_monitor_mode)
        switch(arrangement, variable=second_monitor,
               textvariable=caption(lambda _: "Second monitor mode" if self.language == "en" else "Zweitmonitor-Modus"),
               command=lambda: self.set_second_monitor_mode(second_monitor.get())).pack(fill="x", pady=row_gap)

        def press_toggle(event):
            # Keep the normal ttk release and keyboard bindings without drawing focus on mouse clicks.
            button = event.widget
            if button.instate(("!disabled",)):
                if dialog.focus_get() == button:
                    dialog.focus_set()
                button.state(("pressed",))
            return "break"

        def visibility_options(container, items, preference):
            icons = {"lookup": "learn", "lock": "locked"}
            for key, (de, en, feature) in items.items():
                if feature is not None and not self.allows(feature):
                    continue
                checked = tk.BooleanVar(dialog, key not in self.prefs.get(preference, ()))
                control = switch(
                    container, variable=checked, compound="left",
                    textvariable=caption(lambda _, de=de, en=en: en if self.language == "en" else de),
                    command=lambda key=key, checked=checked: self.set_hud_visibility(
                        preference, names=(key,), visible=checked.get()))
                control.pack(fill="x", pady=row_gap)
                hud_visibility_buttons.append((control.button, icons.get(key, key)))

        if not first_steps:
            visibility_options(hud_controls, HUD_TABS, "hidden_hud_tabs")

        dialog.search_bar_visibility = {}
        search_layout = tk.StringVar(dialog)
        tk.Label(search_controls, textvariable=search_layout, anchor="w", justify="left").pack(fill="x", pady=row_gap)

        def update_search_bar_options():
            for key, variable in dialog.search_bar_visibility.items():
                variable.set(self.search_bar_visible(key))
            if self.vertical_hud_active:
                search_layout.set("Vertical HUD" if self.language == "en" else "Vertikales HUD")
            else:
                search_layout.set("Classic HUD and second monitor" if self.language == "en"
                                  else "Klassisches HUD und Zweitmonitor")

        for key, (de, en, feature) in (() if first_steps else SEARCH_BAR_SECTIONS.items()):
            if feature and not self.allows(feature):
                continue
            checked = tk.BooleanVar(dialog, self.search_bar_visible(key))
            dialog.search_bar_visibility[key] = checked
            if key == "lookup":
                de, en = "Nachschlagen (immer sichtbar)", "Lookup (always visible)"
            control = switch(search_controls, variable=checked,
                             textvariable=caption(lambda _, de=de, en=en: en if self.language == "en" else de),
                             command=lambda key=key, checked=checked: self.set_search_bar_visible(key, checked.get()))
            if key == "lookup":
                control.state(("disabled",))
            control.pack(fill="x", pady=row_gap)

        def toggle_quick_bar():
            self.set_hud_visibility("hud_quick_visible", visible=quick_visible.get())
            if quick_visible.get():
                quick_visibility.pack(fill="x", pady=(px(5), row_gap))
            else:
                quick_visibility.pack_forget()

        switch(quick_controls, variable=quick_visible,
               textvariable=caption(lambda _: "Show quick settings" if self.language == "en"
                                    else "Schnelleinstellungen anzeigen"),
               command=toggle_quick_bar).pack(fill="x", pady=row_gap)
        quick_visibility = tk.Frame(quick_controls, bd=0, highlightthickness=0)
        if quick_visible.get():
            quick_visibility.pack(fill="x", pady=(px(5), row_gap))
        visibility_options(quick_visibility, HUD_QUICK, "hidden_hud_quick")

        interaction = detail_group(lambda _: "Interaction" if self.language == "en" else "Bedienung")
        hud_labels = tk.BooleanVar(dialog, self.hud_icon_labels)
        switch(interaction, variable=hud_labels,
               textvariable=caption(lambda _: "Show labels below in-game icons" if self.language == "en"
                                    else "Beschriftungen unter Symbolen anzeigen"),
               command=lambda: self.set_hud_icon_labels(hud_labels.get())).pack(fill="x", pady=row_gap)
        frame = settings_pages["design"]
        display = detail_group("Anzeige")
        rect = self.native.display_bounds(guide.window) if self.native else layout._screen()
        resolution = tk.Label(display, text=f"{rect[2]-rect[0]} × {rect[3]-rect[1]}   ·   {layout.dpi} DPI")
        resolution.grid(row=0, columnspan=3, sticky="w", pady=(0, layout.px(4)))

        def dimension_ranges():
            if not self.second_monitor_mode and self.hud_layout == "top_bar":
                return layout.top_bar_dimensions()
            height_max = guide.height_limit()
            height_min = min(height_max, layout.px(HUD_MIN_SIZE[1] * layout.scale / 100))
            return {
                "width": layout.standard_width_limits(),
                "height": (height_min, height_max,
                           min(height_max, self.prefs.get(HUD_HEIGHT_LIMIT, height_max))),
            }

        def adjust(key, value):
            value = int(float(value))
            if key == "zoom":
                guide.zoom(value - layout.scale)
            elif key in ("width", "height") and self.hud_layout == "top_bar":
                layout.set_top_bar_size(key, value)
                guide._fit_objective_bar()
            elif key == "width":
                layout.set_standard_width(value)
            else:
                self.prefs[HUD_HEIGHT_LIMIT if key == "height" else key] = value
                if self.appearance_save:
                    self.root.after_cancel(self.appearance_save)
                self.appearance_save = self.root.after(220, self.flush_appearance)
                if key == "height":
                    if guide.showing_atlas:
                        guide.endgame._fit()
                    else:
                        guide._refit_route()
                    return
                if self.native:
                    if key == "transparency":
                        self.native.set_opacity(guide.window, self.overlay_alpha())
                else:
                    guide.window.attributes("-alpha", self.overlay_alpha()/255)
                if self.speedrun_hud is not None:
                    self.speedrun_hud.apply_opacity()
                guide._schedule_targets()
        ranges = dimension_ranges()
        height_label = caption("Maximale Höhe")
        dimension_sliders = {}
        sliders = [("Transparenz", "transparency", 0, 90, self.prefs.get("transparency", 0)),
                   ("Zoom", "zoom", 80, 160, layout.scale),
                   ("Breite", "width", *ranges["width"]),
                   ("Maximale Höhe", "height", *ranges["height"])]
        for row, (label, key, low, high, initial) in enumerate(sliders, 1):
            tk.Label(display, textvariable=height_label if key == "height" else caption(label)).grid(
                row=row, column=0, sticky="w")
            unit = " px" if key in ("width", "height") else "%"
            number = tk.StringVar(display, value=f"{initial}{unit}")
            def change(value, key=key, unit=unit, number=number):
                adjust(key, value)
                if key in dimension_sliders:
                    dialog.sync_hud_dimensions()
                else:
                    number.set(f"{value}{unit}")
            slider = BrassSlider(display, low, high, initial, change, layout.px)
            slider.configure(height=layout.px(22))
            slider.grid(row=row, column=1, sticky="ew", padx=14, pady=row_gap)
            tk.Label(display, textvariable=number, width=7, anchor="e").grid(row=row, column=2)
            if key in ranges:
                dimension_sliders[key] = slider, number
            if key == "zoom":
                def sync_zoom(window, slider=slider, number=number):
                    if window is guide:
                        slider.set(layout.scale, notify=False)
                        number.set(f"{layout.scale}%")
                        dialog.sync_hud_dimensions()
                dialog.sync_zoom = sync_zoom

        def sync_hud_dimensions():
            for widget in overlay_display_widgets:
                if self.second_monitor_mode:
                    widget.grid_remove()
                else:
                    widget.grid()
            if self.second_monitor_mode:
                desktop_window_hint.grid()
                return
            desktop_window_hint.grid_remove()
            if self.hud_layout == "top_bar":
                height_label.set("Height" if self.language == "en" else "Höhe")
            else:
                height_label.set(ui_text("Maximale Höhe", self.language))
            for key, (low, high, value) in dimension_ranges().items():
                slider, number = dimension_sliders[key]
                new_limits = (low, high) != (slider.low, slider.high)
                slider.low, slider.high = low, high
                slider.set(value, notify=False)
                if new_limits:
                    slider.draw()
                number.set(f"{slider.value} px")

        dialog.sync_hud_dimensions = sync_hud_dimensions
        tk.Label(display, textvariable=caption(lambda _: "Card background" if self.language == "en" else "Kachelhintergrund")).grid(
            row=len(sliders)+1, column=0, sticky="w")
        cards = settings_dropdown(display, width=16)
        cards.grid(row=len(sliders)+1, column=1, columnspan=2, sticky="ew", padx=(14, 0), pady=row_gap)

        def update_card_choices():
            cards.configure(values=[label[self.language == "en"] for label in CARD_BACKGROUNDS.values()])
            cards.current(list(CARD_BACKGROUNDS).index(self.card_background))

        def select_card_background(event):
            index = cards.current()
            if index >= 0:
                value = list(CARD_BACKGROUNDS)[index]
                if value == "off" and self.card_background != "off" and not self._confirm_cards_off(dialog):
                    update_card_choices()
                    return
                key = "beginner_card_background" if self.experience_level == "first_steps" else "card_background"
                self.save_preferences(**{key: value})
                guide.apply_theme()

        update_card_choices()
        cards.bind("<<ComboboxSelected>>", select_card_background)
        tk.Label(display, textvariable=caption(lambda _: "Section colors" if self.language == "en" else "Abschnittsfarben")).grid(
            row=len(sliders)+2, column=0, sticky="w")
        accent_box = settings_dropdown(display, width=16)
        accent_box.grid(row=len(sliders)+2, column=1, columnspan=2, sticky="ew", padx=(14, 0), pady=row_gap)

        def update_accent_choices():
            accent_box.configure(values=[label[self.language == "en"] for label in CARD_ACCENTS.values()])
            accent_box.current(list(CARD_ACCENTS).index(self.card_accents))

        def select_card_accent(event):
            index = accent_box.current()
            if index >= 0:
                self.save_preferences(card_accents=list(CARD_ACCENTS)[index])
                guide.refresh_guide()

        update_accent_choices()
        accent_box.bind("<<ComboboxSelected>>", select_card_accent)
        vivid_colors = tk.BooleanVar(dialog, value=self.color_intensity == "strong")

        def select_intensity():
            self.save_preferences(color_intensity="strong" if vivid_colors.get() else "soft")
            guide.apply_theme()

        switch(display, variable=vivid_colors,
               textvariable=caption(lambda _: "Vivid section colors" if self.language == "en"
                                    else "Kräftige Abschnittsfarben"),
               command=select_intensity).grid(
                   row=len(sliders)+3, column=0, columnspan=3, sticky="ew", pady=row_gap)
        aid_enabled = tk.BooleanVar(dialog, value=self.red_green_aid)
        red_green_control = switch(
            display, variable=aid_enabled,
            textvariable=caption(lambda _: "Red–green color vision aid" if self.language == "en"
                                 else "Rot-Grün-Schwäche"),
            command=lambda: self.set_red_green_aid(aid_enabled.get()))
        red_green_control.grid(row=len(sliders)+4, column=0, columnspan=3, sticky="ew", pady=row_gap)
        tk.Label(display, textvariable=caption(lambda _: "Menu background" if self.language == "en" else "Menüleisten-Hintergrund")).grid(
            row=len(sliders)+5, column=0, sticky="w")
        menu_choices = settings_dropdown(display, width=16)
        menu_choices.grid(row=len(sliders)+5, column=1, columnspan=2, sticky="ew", padx=(14, 0), pady=row_gap)

        def update_menu_choices():
            menu_choices.configure(values=[label[self.language == "en"] for label in MENU_BACKGROUNDS.values()])
            menu_choices.current(list(MENU_BACKGROUNDS).index(self.menu_background))

        def select_menu_background(event):
            self.save_preferences(menu_background=list(MENU_BACKGROUNDS)[menu_choices.current()])
            guide._style_chrome()
            guide._draw_header()
            guide._sync_click_mode()
            guide._schedule_targets()

        update_menu_choices()
        menu_choices.bind("<<ComboboxSelected>>", select_menu_background)
        if experimental_options and self.can_mirror_background:
            shaped = tk.BooleanVar(dialog, self.prefs.get("linux_transparent", True) is True)
            switch(display, variable=shaped,
                   textvariable=caption(lambda _: "See-through background (after restart)" if self.language == "en"
                                        else "Durchsichtiger Hintergrund (nach Neustart)"),
                   command=lambda: self.set_mirrored_background(shaped.get())).grid(
                       row=len(sliders)+6, column=0, columnspan=3, sticky="ew", pady=row_gap)
        if first_steps:
            for widget in display.grid_slaves():
                if widget is not red_green_control and int(widget.grid_info()["row"]) > len(sliders):
                    widget.grid_remove()
        overlay_display_widgets = tuple(widget for widget in display.grid_slaves()
                                        if int(widget.grid_info()["row"]) in {1, 3, 4, len(sliders)+1, len(sliders)+5})
        desktop_window_hint = tk.Label(
            display, justify="left", anchor="w", wraplength=layout.px(288), textvariable=caption(
                lambda _: "Resize the window at its edges or corners. The window and cards are opaque."
                if self.language == "en" else "Die Fenstergröße lässt sich an Kanten und Ecken ändern. "
                                              "Fenster und Kacheln sind deckend."))
        desktop_window_hint.grid(row=len(sliders)+7, column=0, columnspan=3, sticky="ew", pady=(0, row_gap))
        sync_hud_layout()
        display.columnconfigure(1, weight=1)
        themes = group(frame, "Themes")
        themes.pack(before=display, fill="x", pady=(0, gap))
        theme_box = settings_dropdown(themes, width=16)

        def update_theme_choices():
            theme_box.configure(values=[theme_label(name, self.language) for name in THEMES])
            theme_box.current(list(THEMES).index(self.theme_name))

        update_theme_choices()
        theme_box.pack(side="left", padx=(0, px(9)), fill="x", expand=True)
        swatches = tk.Canvas(themes, height=px(17), width=px(75), bg="#151515",
                             highlightthickness=0, bd=0)
        swatches.pack(side="left")
        font_panel = group(frame, lambda _: "Font" if self.language == "en" else "Schriftart",
                           ("Neutral verwendet die Kampagnenschrift. PoE2 verwendet die Serifenschrift.",
                            "Neutral uses the campaign typeface. PoE2 uses the serif typeface."))
        font_panel.pack(before=display, fill="x", pady=(0, gap))
        font_box = settings_dropdown(font_panel, width=16)
        font_box.configure(values=[label[self.language == "en"] for label in FONT_STYLES.values()])
        font_box.current(list(FONT_STYLES).index(self.font_style))
        font_box.pack(fill="x")
        frame = settings_pages["general"]
        language_card = detail_group(
            lambda _: "Language" if self.language == "en" else "Sprache",
            explanation=("Wählt die Sprache der Menüs und Guide-Texte. In Hybrid bleiben Spielbegriffe auf Englisch.",
                         "Choose the language for menus and guides. Hybrid keeps game terms in English."))
        startup = detail_group(
            lambda _: "Startup" if self.language == "en" else "Beim Start",
            explanation=("Lege fest, ob beim Start die Einrichtung und das Tutorial erscheinen.",
                         "Choose whether setup and the tutorial appear when you launch Runbook."))
        language_box = settings_dropdown(language_card, width=16)
        language_box.configure(values=list(LANGUAGES.values()))
        language_box.set(LANGUAGES[self.language])
        language_box.pack(fill="x")
        def select_language(event):
            self.set_language(list(LANGUAGES)[language_box.current()])
            update_labels()
            update_experience_choices()
            update_theme_choices()
            update_card_choices()
            update_menu_choices()
            update_accent_choices()
            sync_campaign_view()
            sync_panel_choice_labels()
            clip_status.set("")
            update_clip_rows()
            dialog.after_idle(lambda: arrange_actions(footer.winfo_width()))
        language_box.bind("<<ComboboxSelected>>", select_language)
        frame = settings_pages["campaign"]
        mode_box = detail_group(lambda _: "Default campaign view" if self.language == "en"
                                else "Standardansicht der Kampagne")
        mode_choice = settings_dropdown(mode_box, width=16)
        mode_choice.pack(fill="x", pady=row_gap)
        focus_hint = tk.Label(mode_box, textvariable=caption(
            lambda _: "Intelligent shows the current objective. Compact and Detailed show the area's tasks as a list."
            if self.language == "en" else
            "Intelligent zeigt das aktuelle Ziel. Kompakt und Ausführlich zeigen die Aufgaben des Gebiets als Liste."),
            anchor="w", justify="left")
        focus_hint.pack(fill="x", pady=(px(3), row_gap))
        focus_hint.bind("<Configure>", lambda event: focus_hint.configure(wraplength=event.width))

        def select_campaign_view(event):
            index = mode_choice.current()
            if index >= 0:
                self.set_mode(tuple(MODE_LABELS)[index])

        mode_choice.bind("<<ComboboxSelected>>", select_campaign_view)

        def sync_campaign_view():
            mode_choice.configure(values=[labels[self.language == "en"] for labels in MODE_LABELS.values()])
            mode_choice.current(tuple(MODE_LABELS).index(self.mode))

        dialog.sync_campaign_view = sync_campaign_view
        sync_campaign_view()
        campaign_display = detail_group(
            lambda _: "Campaign display" if self.language == "en" else "Kampagnenanzeige",
            explanation=("Situative Hinweise ergänzen Intelligent um passende Tipps zum Gebiet. "
                         "Das Kampagnenbuch öffnet alle Kampagnengebiete unter dem Guide.",
                         "Contextual tips add matching area tips to Intelligent. "
                         "The campaign book opens every campaign area below the guide."))
        context_tips = tk.BooleanVar(dialog, self.campaign_context_tips_enabled)
        switch(campaign_display, variable=context_tips,
               textvariable=caption(lambda _: CAMPAIGN_CONTEXT_TIPS_LABEL[self.language == "en"]),
               command=lambda: self.set_campaign_context_tips_enabled(context_tips.get())).pack(fill="x", pady=row_gap)
        book = tk.BooleanVar(dialog, self.prefs.get("campaign_book") is True)

        def set_campaign_book():
            self.save_preferences(campaign_book=book.get())
            guide.refresh_guide()

        switch(campaign_display, variable=book, command=set_campaign_book, textvariable=caption(
            lambda _: "Show campaign book" if self.language == "en" else "Kampagnenbuch anzeigen")).pack(fill="x", pady=row_gap)
        frame = settings_pages["campaign"]
        checklist = detail_group(lambda _: "Checklist" if self.language == "en" else "Checkliste", campaign_options)
        checking = tk.BooleanVar(dialog, self.checklist_enabled)
        options = []

        def sync_checklist():
            checking.set(self.checklist_enabled)
            for option in options:
                option.state(["!disabled"] if checking.get() else ["disabled"])

        dialog.sync_checklist = sync_checklist
        switch(checklist, variable=checking,
               textvariable=caption(lambda _: "Enable checklist" if self.language == "en" else "Checkliste aktivieren"),
               command=lambda: self.set_checklist_enabled(checking.get())).pack(fill="x", pady=row_gap)
        mouse_passthrough = tk.BooleanVar(dialog, self.prefs.get("mouse_passthrough_when_locked") is True)
        dialog.sync_mouse_passthrough = lambda: mouse_passthrough.set(
            self.prefs.get("mouse_passthrough_when_locked") is True)
        mouse_option = switch(interaction, variable=mouse_passthrough,
                              textvariable=caption(lambda _: "Pass mouse input through when locked"
                                                   if self.language == "en" else "Klicks bei gesperrter Spielansicht durchlassen"),
                              command=lambda: self.set_locked_mouse_passthrough(mouse_passthrough.get()))
        mouse_option.pack(fill="x", pady=row_gap)
        if not self.native:
            mouse_option.state(["disabled"])
        for key, default, german, english in (
                ("focus_detail_checklist", False, "Checkliste in Detailkacheln für Intelligent",
                 "Checklist in Intelligent detail cards"),
                ("checklist_fold_completed", True, "Abgeschlossene Abschnitte automatisch einklappen", "Auto-collapse completed sections"),
                ("checklist_hide_completed", False, "Abgeschlossene Abschnitte automatisch ausblenden", "Auto-hide completed sections")):
            variable = tk.BooleanVar(dialog, self.prefs.get(key, default))
            def set_behavior(key=key, variable=variable):
                self.save_preferences(**{key: variable.get()})
                guide.refresh_guide()
            option = switch(checklist, variable=variable,
                            textvariable=caption(lambda _, de=german, en=english: en if self.language == "en" else de),
                            command=set_behavior)
            option.pack(fill="x", pady=row_gap)
            if not checking.get():
                option.state(["disabled"])
            options.append(option)

        inline_button(checklist, command=lambda: self.start_checklist_run(dialog), textvariable=caption(
            lambda _: "New run checklist" if self.language == "en" else "Neue Run-Checkliste")).pack(
                anchor="w", pady=(layout.px(6), row_gap))

        # Every experience level keeps its defaults but may hide guide sections, e.g. to avoid spoilers.
        sections = detail_group(lambda _: "Area sections" if self.language == "en" else "Gebietsabschnitte")
        section_hint = tk.Label(sections, textvariable=caption(
            lambda _: "Applies to lists and Intelligent. Intelligent shows “Now” while Layout or Quests are visible."
            if self.language == "en" else
            "Gilt für Listen und Intelligent. Intelligent zeigt „Jetzt“, solange Layout oder Quests eingeblendet sind."),
            anchor="w", justify="left", padx=0)
        section_hint.pack(fill="x", pady=(0, row_gap))
        section_hint.bind("<Configure>", lambda event: section_hint.configure(wraplength=event.width))
        section_toggles = {}
        for name in GUIDE_SECTIONS:
            if name == "Boss-Guide" and not campaign_options:
                continue
            enabled = tk.BooleanVar(dialog, name not in self.prefs.get("hidden_sections", []))
            label = ("Quests und Questbelohnungen", "Quests and quest rewards") if name == "Quest" else (
                name, ui_text(name, "en"))
            option = switch(sections, textvariable=caption(lambda _, label=label: label[self.language == "en"]),
                            variable=enabled, command=lambda n=name, v=enabled: self.set_section_visible(n, v.get()))
            option.pack(fill="x", pady=row_gap)
            section_toggles[name] = enabled

        def show_sections(names):
            self.set_sections_visible(names, section_toggles)
            for name, variable in section_toggles.items():
                variable.set(name in names)

        section_presets = tk.Frame(sections)
        section_presets.pack(anchor="w", pady=(layout.px(5), row_gap))
        inline_button(section_presets, command=lambda: show_sections({"Tipps"}), textvariable=caption(
            lambda _: "Tips only (no spoilers)" if self.language == "en" else "Nur Tipps (ohne Spoiler)")).pack(
                side="left", padx=(0, gap))
        inline_button(section_presets, command=lambda: show_sections(set(section_toggles)), textvariable=caption(
            lambda _: "Show all" if self.language == "en" else "Alle einblenden")).pack(side="left")
        if campaign_options:
            boss = tk.BooleanVar(dialog, self.auto_boss)
            switch(sections, variable=boss,
                   textvariable=caption("Boss-Guide in bekannten Boss-Gebieten automatisch öffnen"),
                   command=lambda: self.set_auto_boss(boss.get())).pack(fill="x", pady=(layout.px(5), row_gap))

        location = detail_group(lambda _: "Area detection" if self.language == "en" else "Gebietserkennung",
                                not first_steps)
        if not first_steps:
            location.columnconfigure(0, weight=1)
            tk.Label(location, textvariable=caption(server.get_location_status().get("message", "")),
                     wraplength=layout.px(270), justify="left", anchor="w").grid(row=0, column=0, sticky="ew", pady=row_gap)
            inline_button(location, textvariable=caption("Client.txt wählen"), command=self.pick_client_log).grid(
                row=0, column=1, sticky="e", padx=(gap, 0))
        collapse = detail_group(
            lambda _: "Automatic visibility" if self.language == "en" else "Automatische Sichtbarkeit",
            explanation=("Bestimmt, wann Runbook eingeklappt oder ganz ausgeblendet wird.",
                         "Choose when Runbook collapses or hides completely."))
        collapse.columnconfigure(0, weight=1)
        nested_options = (px(12), 0)
        visibility_group_gap = (px(9), row_gap)
        collapse_in_hubs = tk.BooleanVar(dialog, self.prefs.get("collapse_in_hubs") is True)
        hide_in_hubs = tk.BooleanVar(dialog, self.prefs.get("hide_in_hubs") is True)

        def save_hub_visibility():
            self.set_collapse_in_hubs(collapse_in_hubs.get(), hide=hide_in_hubs.get())
            hub_hide_switch.state(["!disabled" if collapse_in_hubs.get() else "disabled"])

        switch(collapse, variable=collapse_in_hubs,
               textvariable=caption(lambda _: "Automatically collapse in towns and hideouts" if self.language == "en"
                                    else "In Städten und Verstecken automatisch einklappen"),
               descriptionvariable=caption(
                   lambda _: "With this off, entering towns or hideouts does not change Runbook’s visibility."
                   if self.language == "en" else
                   "Ist die Einstellung aus, ändern Städte und Verstecke die Sichtbarkeit des Runbooks nicht automatisch."),
               command=save_hub_visibility).grid(row=0, column=0, columnspan=2, sticky="ew", pady=row_gap)
        hub_hide_switch = switch(collapse, variable=hide_in_hubs,
                                 textvariable=caption(lambda _: "Hide the view completely instead" if self.language == "en"
                                                      else "Spielansicht stattdessen ganz ausblenden"),
                                 command=save_hub_visibility)
        hub_hide_switch.grid(row=1, column=0, columnspan=2, sticky="ew", padx=nested_options, pady=row_gap)
        hub_hide_switch.state(["!disabled" if collapse_in_hubs.get() else "disabled"])

        panels_on = tk.BooleanVar(dialog, self.collapse_when_panels_open)
        panel_names = dict(PANEL_NAMES)
        if self.game_panels.controller_supported:
            panel_names[CONTROLLER_PANEL] = CONTROLLER_PANEL_NAME
        panel_controls = {}
        panel_dependents = []

        def sync_panel_choice_states():
            enabled = panels_on.get() and self.game_panels.supported
            for box in (*panel_controls.values(), *panel_dependents):
                box.state(["!disabled" if enabled else "disabled"])

        def sync_panel_choice_labels():
            choices = [labels[self.language == "en"] for labels in PANEL_VISIBILITY_MODES.values()]
            modes = self.game_panel_modes
            for key, box in panel_controls.items():
                box.configure(values=choices)
                box.current(tuple(PANEL_VISIBILITY_MODES).index(modes[key]))
            map_choice.configure(values=choices)
            map_choice.current(tuple(PANEL_VISIBILITY_MODES).index(self.endgame_map_visibility))
            boss_choice.configure(values=choices)
            boss_choice.current(tuple(PANEL_VISIBILITY_MODES).index(self.boss_fight_visibility))

        def save_panel_choices():
            keys = tuple(PANEL_VISIBILITY_MODES)
            modes = {key: keys[box.current()] for key, box in panel_controls.items() if box.current() >= 0}
            self.set_game_panel_modes(panels_on.get(), modes)
            sync_panel_choice_states()

        panel_switch = switch(collapse, variable=panels_on,
                              textvariable=caption(lambda _: "When game panels are open" if self.language == "en"
                                                   else "Bei geöffneten Spielfenstern"),
                              command=save_panel_choices)
        panel_switch.grid(row=2, column=0, columnspan=2, sticky="ew", pady=visibility_group_gap)
        for row, (key, (de, en)) in enumerate(panel_names.items(), start=3):
            label = tk.Label(collapse, textvariable=caption(lambda _, de=de, en=en: en if self.language == "en" else de),
                             anchor="w", padx=0)
            label.grid(row=row, column=0, sticky="ew", padx=nested_options, pady=row_gap)
            box = settings_dropdown(collapse, width=17)
            box.configure(takefocus=True)
            box.grid(row=row, column=1, sticky="ew", pady=row_gap)
            box.bind("<<ComboboxSelected>>", lambda _event: save_panel_choices())
            panel_controls[key] = box
        status_row = 3 + len(panel_names)
        map_label = tk.Label(collapse, textvariable=caption(lambda _: "In Endgame maps" if self.language == "en"
                                                            else "In Endgame-Maps"), anchor="w", padx=0)
        map_label.grid(row=status_row + 1, column=0, sticky="ew", pady=visibility_group_gap)
        map_choice = settings_dropdown(collapse, width=17)
        map_choice.grid(row=status_row + 1, column=1, sticky="ew", pady=visibility_group_gap)

        def save_map_visibility(_event):
            index = map_choice.current()
            if index >= 0:
                self.set_endgame_map_visibility(tuple(PANEL_VISIBILITY_MODES)[index])

        map_choice.bind("<<ComboboxSelected>>", save_map_visibility)
        boss_label = tk.Label(collapse, textvariable=caption(
            lambda _: "During boss fights (vertical view)" if self.language == "en"
            else "Bei Bosskämpfen (vertikale Spielansicht)"), anchor="w", padx=0)
        boss_label.grid(row=status_row + 2, column=0, sticky="ew", pady=row_gap)
        boss_choice = settings_dropdown(collapse, width=17)
        boss_choice.grid(row=status_row + 2, column=1, sticky="ew", pady=row_gap)

        def save_boss_visibility(_event):
            index = boss_choice.current()
            if index >= 0:
                self.set_boss_fight_visibility(tuple(PANEL_VISIBILITY_MODES)[index])

        boss_choice.bind("<<ComboboxSelected>>", save_boss_visibility)
        build_panels = tk.BooleanVar(dialog, self.build_guide_panels_visible)
        build_panel_switch = switch(collapse, variable=build_panels, textvariable=caption(
            lambda _: "Keep visible beside the matching build guide page" if self.language == "en"
            else "Bei passender Build-Guide-Seite sichtbar lassen"),
            command=lambda: self.set_build_guide_panels_visible(build_panels.get()))
        build_panel_switch.grid(row=status_row + 3, column=0, columnspan=2, sticky="ew", pady=(visibility_group_gap[0], 0))
        build_panel_hint = tk.Label(collapse, textvariable=caption(
            lambda _: "The gem window leaves “Skills & Supports” open, the passive tree leaves "
                      "“Passives & Ascendancy” open." if self.language == "en" else
                      "Das Gem-Fenster lässt „Fertigkeiten & Supports“ offen, der Passivbaum "
                      "„Passivbaum & Aszendenz“."),
            anchor="w", justify="left", padx=0)
        build_panel_hint.grid(row=status_row + 4, column=0, columnspan=2, sticky="ew", padx=nested_options,
                              pady=(0, row_gap))
        build_panel_hint.bind("<Configure>", lambda event: build_panel_hint.configure(wraplength=event.width))
        panel_dependents.append(build_panel_switch)
        sync_panel_choice_labels()
        if not self.game_panels.boss_supported:
            boss_choice.state(["disabled"])
        if not self.game_panels.supported:
            panel_switch.state(["disabled"])
            tk.Label(collapse, textvariable=caption(lambda _: "Game panel detection requires Windows OCR or X11 with Tesseract."
                                                     if self.language == "en" else
                                                     "Für die Fenstererkennung ist Windows-OCR oder X11 mit Tesseract nötig."),
                     anchor="w", justify="left", wraplength=px(330), padx=0).grid(
                         row=status_row, column=0, columnspan=2, sticky="w", padx=nested_options, pady=row_gap)
        panel_status = tk.StringVar(dialog)
        status_label = tk.Label(collapse, textvariable=panel_status, anchor="w", justify="left",
                                wraplength=px(410), padx=0)
        status_label.grid(row=status_row, column=0, columnspan=2, sticky="w", padx=nested_options, pady=row_gap)

        def refresh_panel_status():
            status, detected = self.game_panels.last_scan
            watch_panels = self.game_panels.supported and panels_on.get() and self.selected_game_panels
            watch_boss = self.boss_fight_detection_enabled
            boss_detected = watch_boss and BOSS_FIGHT in self.open_game_panels
            if (self.second_monitor_mode or not (watch_panels or watch_boss)
                    or (status in ("waiting", "scanning") and not boss_detected)):
                if status_label.winfo_manager():
                    status_label.grid_remove()
                return
            if not status_label.winfo_manager():
                status_label.grid()
            english = self.language == "en"
            message = PANEL_STATUS[status][english]
            names = [labels[english] for key, labels in panel_names.items() if key in detected and watch_panels]
            if boss_detected:
                names.append("Boss fight" if english else "Bosskampf")
            if names:
                message = ("Detected: " if english else "Erkannt: ") + ", ".join(names)
            message = ("Last check: " if english else "Letzte Prüfung: ") + message
            if panel_status.get() != message:
                panel_status.set(message)

        dialog.refresh_panel_status = refresh_panel_status
        sync_panel_choice_states()

        frame = settings_pages.get("website") or tk.Frame(sheet)
        website = detail_group(lambda _: "Website content" if self.language == "en" else "Website-Inhalte", campaign_options)
        website.columnconfigure(0, weight=1)
        website_on = tk.BooleanVar(dialog, self.website_enabled)
        switch(website, variable=website_on,
               textvariable=caption(lambda _: "Load glossary and builds from buildschmiede.de" if self.language == "en"
                                    else "Lexikon und Builds von buildschmiede.de laden"),
               command=lambda: self.set_website_enabled(website_on.get())).grid(
                   row=0, column=0, sticky="ew", pady=row_gap)
        tooltips_on = tk.BooleanVar(dialog, self.tooltips_enabled)
        switch(website, variable=tooltips_on,
               textvariable=caption(lambda _: "Explain highlighted terms on hover" if self.language == "en"
                                    else "Hervorgehobene Begriffe beim Überfahren erklären"),
               command=lambda: self.set_tooltips_enabled(tooltips_on.get())).grid(
                   row=1, column=0, sticky="ew", pady=row_gap)
        tk.Label(website, textvariable=caption(lambda _: self.website_status()), justify="left", anchor="w").grid(
            row=2, column=0, sticky="w", pady=row_gap)
        tk.Label(website, textvariable=caption(lambda _: "New builds appear after the next start." if self.language == "en"
                                               else "Neue Builds erscheinen nach dem nächsten Start."),
                 justify="left", anchor="w").grid(row=3, column=0, sticky="w", pady=row_gap)

        clips = detail_group(lambda _: "Boss clips" if self.language == "en" else "Boss-Clips", clip_options)
        clips_staging = tk.BooleanVar(dialog, self.prefs.get("boss_clips_staging", False))
        clip_status = tk.StringVar(dialog)

        def clip_text(de, en):
            return en if self.language == "en" else de

        def update_clip_rows():
            for child in clip_rows.winfo_children():
                child.destroy()
            store = self.boss_clips
            acts = sorted({item["act"] for item in store.catalogue.values()})
            for act in acts:
                pending = store.missing(act)
                total = sum(item["act"] == act for item in store.catalogue.values())
                size = sum(item["bytes"] for item in pending)
                megabytes = f"{size / 1_000_000:.1f}".replace(".", clip_text(",", "."))
                label = clip_text(act.replace("Act ", "Akt "), act)
                if pending:
                    label = clip_text(f"{label} herunterladen", f"Download {label}")
                    label += f" · {len(pending)}/{total} · {megabytes} MB"
                    button = self.current.small_button(
                        clip_rows, label, lambda store=store, pending=pending: download_clips(store, pending))
                else:
                    label += " · " + clip_text("offline bereit", "available offline")
                    button = self.current.small_button(clip_rows, label, lambda: None)
                    button.configure(state="disabled")
                button.pack(fill="x", pady=row_gap)

        def finish_clips(ok, count):
            if not clips.winfo_exists():
                return
            if ok:
                status = (clip_text("Clip-Liste geladen.", "Clip list loaded.") if count is None else
                          clip_text(f"{count} Clips jetzt offline verfügbar.", f"{count} clips now available offline."))
                if count is None and not self.boss_clips.catalogue:
                    status = clip_text("Für diese Website sind keine Clips zugeordnet.", "No clips are assigned on this site yet.")
            elif count == "HTTP 401":
                status = clip_text("Diese Website verlangt eine Anmeldung. Lokale Clips sind verfügbar.",
                                   "This website requires sign-in. Local clips are available.")
            else:
                status = clip_text("Abruf fehlgeschlagen. Gespeicherte Clips bleiben verfügbar.",
                                   "Could not load clips. Saved clips are still available.")
            clip_status.set(status)
            update_clip_rows()

        def refresh_clip_list():
            if self.run_clip_job(self.boss_clips.refresh, finish_clips):
                clip_status.set(clip_text("Clip-Liste wird geladen …", "Loading clip list …"))

        def select_clip_source():
            if self.clip_job:
                clips_staging.set(self.prefs.get("boss_clips_staging", False))
                return
            staging = clips_staging.get()
            self.save_preferences(boss_clips_staging=staging)
            self.boss_clips = BossClipStore(self.directory, staging)
            self.current.refresh_guide()
            update_clip_rows()
            refresh_clip_list()

        def download_clips(store, items):
            if self.run_clip_job(lambda: store.download(items), finish_clips):
                clip_status.set(clip_text("Clips werden heruntergeladen …", "Downloading clips …"))

        if experimental_options:
            switch(clips, variable=clips_staging,
                   textvariable=caption(lambda _: clip_text("Testumgebung verwenden", "Use staging website")),
                   command=select_clip_source).pack(fill="x", pady=row_gap)
        inline_button(clips, textvariable=caption(lambda _: clip_text("Clip-Liste laden", "Load clip list")),
                      command=refresh_clip_list).pack(anchor="w", pady=row_gap)
        tk.Label(clips, textvariable=clip_status, justify="left", anchor="w",
                 wraplength=layout.px(300)).pack(anchor="w", pady=row_gap)
        clip_rows = tk.Frame(clips)
        clip_rows.pack(fill="x")
        update_clip_rows()

        frame = settings_pages["campaign"]
        level_box = detail_group(lambda _: "Level display" if self.language == "en" else "Levelanzeige", campaign_options)
        level_box.columnconfigure(0, weight=1)
        level_visible = tk.BooleanVar(dialog, self.level_visible)
        switch(level_box, variable=level_visible,
               textvariable=caption(lambda _: "Show level and XP efficiency" if self.language == "en"
                                    else "Level und XP-Ausbeute anzeigen"),
               command=lambda: self.set_level_visible(level_visible.get())).grid(row=0, column=0, sticky="ew",
                                                                                  pady=row_gap)

        manual_panel = tk.Frame(level_box)
        manual_level = tk.StringVar(dialog)
        manual_feedback = tk.StringVar(dialog)
        current_level_text = tk.StringVar(dialog)

        def refresh_manual_level():
            check = self.state.get("levelCheck", {})
            value = check.get("characterLevel")
            en = self.language == "en"
            if value is None:
                text = "No level detected yet" if en else "Level noch unbekannt"
            else:
                source = ("manual" if en else "manuell") if check.get("manualLevel") else ("automatic" if en else "automatisch")
                text = f"{'Current level' if en else 'Aktuelles Level'} {value} ({source})"
            if current_level_text.get() != text:
                current_level_text.set(text)

        dialog.refresh_manual_level = refresh_manual_level
        manual_entry = tk.Entry(manual_panel, textvariable=manual_level, width=6, justify="center")
        manual_entry.grid(row=0, column=0, padx=(0, 6), ipady=layout.px(2))
        def apply_manual_level(event=None):
            raw = manual_level.get().strip()
            if not (1 <= len(raw) <= 3 and raw.isdecimal() and 1 <= int(raw) <= 100):
                manual_feedback.set("Enter a level from 1 to 100." if self.language == "en"
                                    else "Gib ein Level von 1 bis 100 ein.")
                return
            manual_feedback.set("")
            self.set_manual_level(int(raw))

        def clear_manual_level():
            manual_level.set("")
            manual_feedback.set("")
            self.set_manual_level(None)

        inline_button(manual_panel, textvariable=caption(lambda _: "Apply level" if self.language == "en" else "Level übernehmen"),
                      command=apply_manual_level).grid(row=0, column=1, padx=(0, 6))
        inline_button(manual_panel, textvariable=caption(lambda _: "Automatic" if self.language == "en" else "Automatisch"),
                      command=clear_manual_level).grid(row=0, column=2)
        tk.Label(manual_panel, textvariable=caption(lambda _: "The next detected level-up takes over."
                                                   if self.language == "en" else "Das nächste erkannte Level-up übernimmt automatisch."),
                 anchor="w", justify="left").grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        tk.Label(manual_panel, textvariable=current_level_text, anchor="w").grid(row=2, column=0, columnspan=3, sticky="w")
        tk.Label(manual_panel, textvariable=manual_feedback, anchor="w").grid(row=3, column=0, columnspan=3, sticky="w")
        manual_entry.bind("<Return>", apply_manual_level)

        def toggle_manual_panel():
            if manual_panel.winfo_manager():
                manual_panel.grid_remove()
            else:
                check = self.state.get("levelCheck", {})
                current_level = check.get("characterLevel")
                manual_level.set("" if current_level is None else str(current_level))
                manual_feedback.set("")
                manual_panel.grid(row=2, column=0, columnspan=2, sticky="e", pady=(4, 0))
                manual_entry.focus_set()
                manual_entry.selection_range(0, "end")

        inline_button(level_box, textvariable=caption(lambda _: "Set level manually" if self.language == "en"
                                                       else "Level manuell einstellen"),
                      command=toggle_manual_panel).grid(row=0, column=1, sticky="e", padx=(gap, 0))

        dialog.timer_visible = timer = tk.BooleanVar(dialog, self.timer_visible)
        if timer_options:
            switch(level_box, variable=timer,
                   textvariable=caption(lambda _: "Show speedrun timer" if self.language == "en"
                                        else "Speedrun-Timer anzeigen"),
                   command=lambda: self.set_timer(timer.get())).grid(row=1, column=0, sticky="ew", pady=row_gap)
        show_welcome = tk.BooleanVar(dialog, self.show_welcome_on_start)
        welcome_toggle = switch(
            startup, variable=show_welcome,
            textvariable=caption(lambda _: "Show welcome at startup" if self.language == "en"
                                 else "Willkommen beim Start anzeigen"),
            descriptionvariable=caption(lambda _: "Use the welcome screen to set up Runbook."
                                        if self.language == "en"
                                        else "Im Willkommensfenster kannst du das Runbook einrichten."),
            command=lambda: self.save_preferences(show_welcome_on_start=show_welcome.get(),
                                                  welcome_setup_completed=True),
        )
        welcome_toggle.pack(fill="x", pady=row_gap)
        show_tutorial = tk.BooleanVar(dialog, self.show_tutorial_on_start)
        tutorial_toggle = switch(
            startup, variable=show_tutorial,
            textvariable=caption(lambda _: "Show tutorial at startup" if self.language == "en"
                                 else "Tutorial beim Start anzeigen"),
            descriptionvariable=caption(lambda _: "See tips for getting started and how to use Runbook."
                                        if self.language == "en"
                                        else "Das Tutorial zeigt dir Tipps für den Einstieg und die Bedienung."),
            command=lambda: self.save_preferences(show_tutorial_on_start=show_tutorial.get()),
        )
        tutorial_toggle.pack(fill="x", pady=row_gap)
        welcome_actions = FlowRow(startup, bg=self.theme.control, gap=px(7))
        welcome_actions.pack(fill="x", pady=(px(6), 0))
        inline_button(welcome_actions, command=self.open_welcome,
                      textvariable=caption(lambda _: "Open welcome" if self.language == "en" else "Willkommen öffnen"))
        inline_button(welcome_actions, command=self.open_tutorial,
                      textvariable=caption(lambda _: "Open tutorial" if self.language == "en" else "Tutorial öffnen"))
        frame = settings_pages["hotkeys"]
        keys = detail_group("Hotkeys")
        fields = {}
        for action, (label, _) in HUD_HOTKEYS.items():
            entry = tk.Entry(keys, width=11)
            entry.insert(0, self.keys[action])
            if self._allows_hotkey(action):
                hotkey_rows.append((tk.Label(keys, textvariable=caption(label)), entry))
            fields[action] = entry
        keys.columnconfigure(1, weight=1)
        def hotkey_help(language):
            example = ui_text("Beispiele  9 · F6 · Strg+Alt+R · Num9  |  leer = aus", language)
            if self._allows_hotkey(HIDEOUT_ACTION):
                advice = ("Use /hideout with the chat closed and Enter assigned to open it." if language == "en"
                          else "/hideout bei geschlossenem Spielchat verwenden. Eingabe öffnet den Chat.")
                if self._allows_hotkey(ITEM_CHECK_ACTION):
                    advice += ("\nIn game, the item check takes the item under the mouse along." if language == "en"
                               else "\nIm Spiel übernimmt „Item prüfen öffnen“ das Item unter der Maus.")
            elif IS_LINUX:
                advice = ("The /hideout shortcut requires XTEST." if language == "en"
                          else "Das Kürzel für /hideout benötigt die X11-Erweiterung XTEST.")
            else:
                return example
            return f"{example}\n{advice}"

        hotkey_hint = tk.Label(keys, textvariable=caption(hotkey_help), anchor="w", justify="left")
        hotkey_save = inline_button(keys, textvariable=caption("Hotkeys speichern"),
                                    command=lambda: self.save_hotkeys(fields))
        reference_button(
            frame, ("PoE-2-Tastenbelegung", "PoE 2 key bindings"),
            lambda: open_reference("shortcuts", subcategory="game"),
        ).pack(anchor="w", pady=(0, gap))
        if experimental_options:
            footer_buttons.append(tk.Button(footer, textvariable=caption(
                lambda _: "Error log" if self.language == "en" else "Fehlerprotokoll"),
                command=lambda: webbrowser.open(ERROR_LOG.as_uri()), padx=px(9), pady=px(4)))
        footer_buttons.append(tk.Button(footer, textvariable=caption(
            lambda _: "Reset settings" if self.language == "en" else "Einstellungen zurücksetzen"),
            command=self.reset_options, padx=px(9), pady=px(4)))
        feedback_button = tk.Button(footer, command=self.open_feedback, cursor="hand2", padx=px(9), pady=px(4),
                                    textvariable=caption(lambda _: "Send feedback ↗" if self.language == "en"
                                                         else "Feedback geben ↗"))
        footer_buttons.append(feedback_button)

        def style_panel(widget, surface, family):
            theme = self.theme
            treatment = theme.treatment
            for child in widget.winfo_children():
                child_surface = theme.control if isinstance(child, tk.LabelFrame) else surface
                if isinstance(child, BrassSlider):
                    child.apply_theme(theme._replace(panel=surface))
                if isinstance(child, (tk.Label, tk.LabelFrame, tk.Radiobutton, tk.Checkbutton, tk.Scale, tk.Button)):
                    child.configure(bg=child_surface, fg=theme.text, font=(family, -px(40 / 3)))
                if isinstance(child, SettingsSwitch):
                    child.apply_theme(theme, family)
                elif isinstance(child, tk.Frame):
                    child.configure(bg=surface)
                if isinstance(child, tk.LabelFrame):
                    # One outline per card; the title sits inside the card instead of on a border line.
                    child.configure(bd=0, relief="flat",
                                    highlightthickness=max(1, treatment.card_border),
                                    highlightbackground=theme.edge, highlightcolor=theme.edge,
                                    padx=px(11), pady=px(5))
                if isinstance(child, tk.Button):
                    child.configure(relief="flat", bd=0, bg=theme.control, highlightthickness=1,
                                    highlightbackground=theme.edge, highlightcolor=theme.accent, takefocus=True)
                if isinstance(child, (tk.Button, tk.Checkbutton)):
                    child.configure(activebackground=theme.active, activeforeground=theme.text)
                if isinstance(child, (tk.Checkbutton, tk.Radiobutton)):
                    child.configure(selectcolor=PREVIEW_BG)
                if isinstance(child, (ttk.Checkbutton, ttk.Radiobutton)):
                    child.bind("<ButtonPress-1>", press_toggle)
                if type(child) is tk.Entry:
                    child.configure(bg=theme.field_color,
                                    fg=theme.text, insertbackground=theme.text, font=(family, -px(40 / 3)),
                                    relief="flat", bd=0, highlightthickness=1,
                                    highlightbackground=theme.edge, highlightcolor=theme.accent)
                style_panel(child, child_surface, family)
        def color_settings(event=None):
            if event is not None and event.widget is theme_box and theme_box.current() >= 0:
                name = list(THEMES)[theme_box.current()]
                self.set_theme(name)
                update_card_choices()
                update_accent_choices()
                vivid_colors.set(self.color_intensity == "strong")
            theme = self.theme
            family = self.theme_font()
            heading_family = self.theme_font(heading=True)
            treatment = theme.treatment
            surface = theme.control
            SettingsSwitch.configure_style(style, theme, family, px)
            for button, icon in hud_visibility_buttons:
                button.hud_icon = hud_icon(button, icon, px(15), theme.text)
                button.configure(image=button.hud_icon)
            style.configure("Settings.Guide.TCombobox", padding=(px(8), px(4)), arrowsize=px(13))
            style.configure("Settings.Vertical.TScrollbar", troughcolor=theme.panel, background=theme.field_color,
                            bordercolor=theme.edge, lightcolor=theme.field_color, darkcolor=theme.field_color,
                            arrowcolor=theme.accent, arrowsize=px(10), width=px(10), gripcount=0)
            for box in (experience_box, cards, menu_choices, accent_box, theme_box, font_box, language_box,
                        map_choice, boss_choice, *panel_controls.values()):
                box.configure(font=(family, -px(40 / 3)))
            dialog.configure(bg=theme.panel)
            shade = mix_color(theme.panel, "#000000", 0.24)
            muted = mix_color(theme.text, theme.panel, 0.24)
            bar.configure(bg=shade, highlightthickness=1, highlightbackground=theme.edge)
            mark.configure(bg=shade)
            title.configure(bg=shade, fg=theme.accent, font=(heading_family, -px(52 / 3), "bold"))
            if treatment == CLASSIC:
                trim.pack_forget()
            else:
                trim.configure(bg=shade)
                trim.pack(after=bar, fill="x")
                draw_trim()
            port.configure(bg=shade, fg=muted, font=(family, -px(12)))
            footer.configure(bg=shade, highlightbackground=theme.edge, highlightthickness=1)
            finish_button.configure(bg=theme.control, fg=muted, activebackground=theme.active,
                                    activeforeground=theme.text, relief="flat", bd=0, highlightthickness=1,
                                    font=(family, -px(12)),
                                    highlightbackground=theme.edge, highlightcolor=theme.accent)
            sheet.configure(bg=theme.panel)
            viewport.configure(bg=theme.panel)
            manual_panel.configure(bg=surface)
            swatches.configure(bg=surface)
            swatches.delete("all")
            swatch = theme.edge if treatment == CLASSIC else theme.accent
            for i, shade in enumerate((theme.panel, swatch, theme.text)):
                x = i * px(25)
                swatches.create_rectangle(x+1, 1, x+px(22), px(16), fill=shade, outline=theme.edge)
            style_panel(sheet, theme.panel, family)
            experience_description.configure(fg=muted)
            for toggle in (welcome_toggle, tutorial_toggle):
                toggle.description.configure(fg=muted, font=(family, -px(12)))
            focus_hint.configure(fg=muted)
            rail = mix_color(theme.panel, "#000000", 0.14)
            settings_body.configure(bg=theme.panel)
            pane.configure(bg=theme.panel)
            nav.configure(bg=rail)
            nav_view.configure(bg=rail)
            draw_sidebar_christmas()
            page_nav.configure(bg=rail)
            rail_line = mix_color(theme.edge, rail, 0.34)
            nav_divider.configure(bg=rail_line)
            status_rule.configure(bg=rail_line)
            nav_status.configure(bg=rail)
            status_version.configure(bg=rail, fg=muted, font=(family, -px(11)))
            update_button.status_icon = hud_icon(update_button, "refresh", px(14), theme.accent)
            update_button.configure(image=update_button.status_icon, bg=theme.control, fg=theme.text,
                                    activebackground=theme.active, activeforeground=theme.accent,
                                    relief="flat", bd=0, highlightthickness=1,
                                    highlightbackground=theme.edge, highlightcolor=theme.accent,
                                    font=(family, -px(12)), padx=px(4), pady=px(3))
            nav_hint.configure(bg=theme.control, fg=theme.text, highlightbackground=theme.edge, font=(family, -px(13)))
            page_heading.configure(bg=theme.panel)
            page_title.configure(bg=theme.panel, font=(heading_family, -px(22), "bold"),
                                 fg=theme.text if treatment.motif == CHRISTMAS_MOTIF else theme.accent)
            page_subtitle.configure(bg=theme.panel, fg=muted, font=(family, -px(12)))
            for label in section_labels:
                label.configure(bg=rail, fg=mix_color(theme.accent, rail, 0.29), font=(family, -px(10)))
            settings_search.apply_theme(theme, family)
            for button in page_buttons.values():
                button.configure(font=(family, -px(13)))
            style_panel(footer, theme.panel, family)
            feedback_button.configure(bg=theme.field_color, highlightbackground=theme.accent,
                                      highlightcolor=theme.text, takefocus=True)
            for button in inline_buttons:
                button.configure(bg=theme.field_color, fg=theme.text, padx=layout.px(10), pady=layout.px(2),
                                 highlightthickness=1, highlightbackground=theme.edge, highlightcolor=theme.accent)
            for button in reference_buttons:
                button.reference_icon = hud_icon(button, "external", px(14), theme.accent)
                button.configure(image=button.reference_icon, font=(family, -px(13)))
            place_game_settings_link()
            hotkey_save.configure(padx=px(12), pady=px(4), bg=theme.active, fg=theme.accent,
                                  activebackground=theme.active, activeforeground=theme.accent,
                                  highlightbackground=theme.accent, highlightcolor=theme.text)
            style_page_buttons()
            for panel in (experience, arrangement, hud_controls, search_controls, quick_controls, display, themes, font_panel, language_card, mode_box,
                          campaign_display, checklist, sections, interaction, location, collapse, website, clips, level_box,
                          startup, keys):
                dialog.nametowidget(str(panel.cget("labelwidget"))).configure(
                    bg=surface, fg=theme.accent, font=(heading_family, -px(40 / 3), "bold"), padx=px(9), pady=px(2))
            queue_fit()
            if event is not None:
                arrange_actions(footer.winfo_width())
                arrange_navigation(settings_body.winfo_width())
                if self.native:
                    self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        def select_font_style(event):
            if font_box.current() >= 0:
                self.set_font_style(list(FONT_STYLES)[font_box.current()])
                color_settings(event)

        theme_box.bind("<<ComboboxSelected>>", color_settings)
        font_box.bind("<<ComboboxSelected>>", select_font_style)
        select_page(page if page in settings_pages else "general")
        color_settings()
        update_labels()
        dialog.update_idletasks()
        dialog.minsize(min(width, px(540)), min(bottom - top, px(300)))
        dialog.maxsize(right - left - px(16), bottom - top - px(40))
        body_request = width - 2 * px(12) - 2
        arrange_navigation(body_request)
        arrange(viewport.winfo_pixels(viewport.cget("width")))
        arrange_actions(width - 2)
        viewport.bind("<Configure>", lambda event: arrange(event.width))
        settings_body.bind("<Configure>", lambda event: arrange_navigation(event.width))
        footer.bind("<Configure>", arrange_footer)
        dialog.update_idletasks()
        x = (left + right - dialog.winfo_reqwidth()) // 2
        y = (top + bottom - min(bottom - top, dialog.winfo_reqheight() + px(38))) // 2
        dialog.geometry(f"+{x}+{y}")
        dialog.deiconify()
        dialog.update_idletasks()
        if self.native:
            theme = self.theme
            self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.lift()
        dialog.focus_force()
        guide._schedule_targets()

    def open_feedback(self):
        webbrowser.open(feedback_url(self.language))

    def pick_client_log(self):
        path = filedialog.askopenfilename(parent=self.settings, title=ui_text("PoE2-Spiel-Log auswählen", self.language),
                                          filetypes=[(ui_text("PoE2-Log", self.language), "Client.txt"), (ui_text("Textdateien", self.language), "*.txt")])
        if path:
            server.set_location_config({"enabled": True, "client_log_path": path})
            self.settings.destroy()
            self.current.flash(ui_text("Spiel-Log gespeichert.", self.language))

    def set_language(self, language):
        if language in LANGUAGES and language != self.language:
            self.save_preferences(language=language)
            self.language = language
            guide = self.current
            selected = guide.lookup_entry
            guide.lookup_entry = None
            if selected and selected.category in ("faq", "constructs"):
                guide.lookup_entry = next((entry for entry in editorial_entries(language)
                                           if entry.category == selected.category
                                           and entry.target["id"] == selected.target["id"]), None)
            elif selected and selected.category == "tips" and selected.url:
                guide.lookup_entry = next((entry for entry in editorial_entries(language)
                                           if entry.category == "tips" and entry.target == selected.target), None)
            elif selected and selected.category == "lexicon":
                group = selected.target["group"]
                if group == "terms":
                    ident = selected.target["row"]["id"]
                    if ident in league_guides() or ident in lineage_sources().locations:
                        term = self.website_lexicon().get(ident)
                        if term:
                            guide.lookup_entry = next(published_terms(language, {ident: term}), None)
                elif group == "nodes" and selected.target["facet"] == "support":
                    guide.lookup_entry = lineage_support_entries(language).get(selected.target["ident"])
            guide._draw_header()
            guide._style_nav_icons()
            guide.update(self.state)
            self._refresh_speedrun_hud()

    def set_timer(self, enabled):
        self.save_preferences(timer=enabled)
        self.timer_visible = enabled
        if not enabled:
            self.speedrun_details_open = False
        if self.settings_open():
            self.settings.timer_visible.set(enabled)
        self.current.update(self.state)
        self._refresh_speedrun_hud()

    def toggle_speedrun_details(self):
        self.set_speedrun_details(not self.speedrun_details_open)

    def set_speedrun_details(self, enabled):
        self.speedrun_details_open = enabled and self.timer_visible and self.allows("timers")
        self._refresh_speedrun_hud()

    def _refresh_speedrun_hud(self):
        visible = (self.hud_visible and self.speedrun_details_open and self.timer_visible and self.allows("timers")
                   and not self.current.content_hidden)
        if not visible:
            if self.speedrun_hud is not None:
                self.speedrun_hud.hide()
            return
        if self.speedrun_hud is None:
            self.speedrun_hud = SpeedrunHUD(self)
        self.speedrun_hud.refresh(server.speedrun_snapshot(self.state))
        self.speedrun_hud.show()

    @property
    def level_visible(self):
        return self.prefs.get("level_visible") is True

    def set_level_visible(self, enabled):
        self.save_preferences(level_visible=enabled)
        self.current.update(self.state)

    def set_manual_level(self, level):
        server.set_manual_character_level(level)
        self.sync_state()

    def set_auto_boss(self, enabled):
        self.save_preferences(auto_boss=enabled)
        self.auto_boss = enabled

    def set_hud_visibility(self, key, *, names=(), visible):
        if not names:
            self.save_preferences(**{key: visible})
        else:
            hidden = set(self.prefs.get(key, ()))
            if visible:
                hidden.difference_update(names)
            else:
                hidden.update(names)
            self.save_preferences(**{key: sorted(hidden)})
        guide = self.current
        tabs = [name for name, _ in guide._nav_buttons()]
        if guide.guide_section in guide.tabs and guide.guide_section not in tabs:
            guide.select_guide_section(tabs[0] if tabs else "quest")
        if guide.content_hidden and guide.eye_button not in guide._visible_quick_buttons():
            guide.toggle_content()
        guide._layout_controls()
        guide._style_tabs()
        guide._draw_header()
        guide.refresh_guide()

    def set_hud_icon_labels(self, enabled):
        self.save_preferences(hud_icon_labels=enabled)
        self.current._style_tabs()
        self.current._draw_header()
        if self.current.guide_section == "build":
            self.current.refresh_guide()
        if self.current.content_hidden:
            guide, layout = self.current, self.current.layout
            guide.window.update_idletasks()
            layout.collapsed_height = guide.shell.winfo_reqheight() + layout.px(10)
            layout.place(layout.x, layout.y, layout.width, layout.collapsed_height)
        self.current._schedule_targets()

    def save_preferences(self, **changes):
        prefs = self.prefs | changes
        # Keep the change for this session even if the file stays locked; the next save writes it again.
        self.prefs = prefs
        temporary = self.prefs_path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            replace_file(temporary, self.prefs_path)
        except OSError:
            logging.exception("Einstellungen konnten nicht gespeichert werden.")
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @property
    def favorites(self):
        stored = self.prefs.get("favorites", {})
        return stored if isinstance(stored, dict) else {}

    def toggle_favorite(self, key, label):
        favorites = self.favorites.copy()
        if key in favorites:
            del favorites[key]
        else:
            favorites[key] = label
        self.save_preferences(favorites=favorites)
        return key in favorites

    def flush_appearance(self):
        self.appearance_save = None
        self.save_preferences()

    def reset_options(self):
        english = self.language == "en"
        title = "Reset settings" if english else "Einstellungen zurücksetzen"
        prompt = ("Restore the factory settings for Runbook?" if english
                  else "Möchtest du die Werkseinstellungen des Runbooks wiederherstellen?")
        if not messagebox.askyesno(title, prompt, parent=self.settings, default="no"):
            return
        self.settings.destroy()
        self.set_second_monitor_mode(False)
        self.set_hud_layout("standard")
        self.set_top_bar_edge("top")
        background, accents, intensity = THEME_APPEARANCE[DEFAULT_THEME]
        self.keys = {action: default for action, (_, default) in HUD_HOTKEYS.items()}
        self.prefs.pop(HUD_HEIGHT_LIMIT, None)
        self.prefs.pop("endgame_height_limit", None)
        self.prefs.pop("background_blur", None)
        self.prefs.pop("menu_background", None)
        self.prefs.pop("collapsed_town_tips", None)
        self.prefs.pop("campaign_context_tips", None)
        for key in ("hide_when_panels_open", "collapse_panels", "collapse_controller_menu"):
            self.prefs.pop(key, None)
        self.save_preferences(hotkeys=self.keys, language="hybrid", hidden_sections=[], checklist_enabled=True,
                              theme=DEFAULT_THEME, beginner_theme=DEFAULT_THEME, font_style=DEFAULT_FONT_STYLE,
                              red_green_aid=False,
                              auto_boss=True, timer=False, level_visible=False, transparency=0,
                              collapse_in_hubs=False, hide_in_hubs=False, mouse_passthrough_when_locked=False,
                              collapse_when_panels_open=True, game_panel_modes={}, endgame_map_visibility="collapse",
                              boss_fight_visibility="visible",
                              card_background=background, beginner_card_background=background,
                              card_accents=accents, color_intensity=intensity,
                              focus_detail_mode=None,
                              campaign_book=False, focus_detail_checklist=False,
                              checklist_fold_completed=True, checklist_hide_completed=False,
                              hidden_hud_tabs=[], hidden_search_bars=[], shown_vertical_search_bars=[],
                              hidden_hud_quick=[], hud_quick_visible=True, hud_icon_labels=False)
        self._sync_profile_theme()
        self.language, self.checklist_enabled, self.auto_boss, self.timer_visible = "hybrid", True, True, False
        self.speedrun_details_open = False
        self._sync_game_panels()
        self._sync_hub_content(server.get_location_status())
        if self.hud_visible:
            self.current.set_click_mode(self.click_through)
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(timer_bindings(self.keys)))
        guide, layout = self.current, self.current.layout
        layout.reset_top_bar_geometry()
        layout.reset_second_monitor_geometry()
        layout.scale = 100
        layout._resize_fonts()
        layout.place(layout.x, layout.y, layout.px(HUD_SIZE[0]), layout.px(HUD_SIZE[1]))
        guide.apply_theme()
        guide._schedule_targets()
        if self.native:
            self.native.set_opacity(guide.window, 255)
        else:
            guide.window.attributes("-alpha", 1)
        layout.save()
        self.set_mode(DEFAULT_GUIDE_MODE)
        self.open_settings()

    def save_hotkeys(self, fields):
        keys = {action: entry.get().strip() for action, entry in fields.items()}
        try:
            bindings = self._active_bindings(timer_bindings(keys, lambda text: ui_text(text, self.language)))
            if self.native:
                self.native.configure_hotkeys(bindings, strict=True)
            try:
                self.save_preferences(hotkeys=keys)
            except OSError:
                if self.native:
                    self.native.configure_hotkeys(self._active_bindings(timer_bindings(self.keys)))
                raise
        except HotkeyRegistrationError as error:
            message = ui_text(str(error), self.language).format(key=keys.get(error.action, ""))
            messagebox.showerror(ui_text("Hotkeys", self.language), message, parent=self.settings)
            return
        except (OSError, ValueError) as error:
            messagebox.showerror(ui_text("Hotkeys", self.language), str(error), parent=self.settings)
            return
        self.keys = keys
        self.current.refresh_guide()
        self.current.flash(ui_text("Hotkeys gespeichert", self.language))

    def control_timer(self, action):
        clock = server.run_timer(action)
        if not self.timer_visible:
            self.set_timer(True)
        self.sync_state()
        if action == "reset":
            labels = ("Timer zurückgesetzt", "Timer reset")
        elif action == "finish":
            labels = ("Lauf beendet", "Run finished")
        elif clock["status"] == "live":
            labels = ("Timer läuft", "Timer running")
        else:
            labels = ("Timer pausiert", "Timer paused")
        self.current.flash(labels[self.language == "en"])

    def control_boss_timer(self):
        if self.boss_started is None:
            self.boss_started = time.monotonic()
            self.boss_seconds = 0
            self.current.flash("Boss-Zeit läuft")
        else:
            self.boss_seconds = time.monotonic() - self.boss_started
            self.boss_started = None
            self.current.flash(f"Boss-Zeit {format_time(self.boss_seconds)}")
        self.current.update(self.state)

    def close(self):
        if self.closed:
            return
        if self.build_import_interface is not None and self.build_import_interface.window.winfo_exists():
            self.build_import_interface.close()
            if self.build_import_interface.window.winfo_exists():
                return
        self.closed = True
        self.game_panels.close()
        self.term_tips.stop()
        if self.speedrun_hud is not None:
            self.speedrun_hud.close()
        if self.welcome is not None:
            self.welcome.destroy()
        if self.appearance_save:
            self.root.after_cancel(self.appearance_save)
            self.flush_appearance()
        for job in (self.hotkey_job, self.update_job, self.panel_job, self.item_copy_job):
            if job:
                self.root.after_cancel(job)
        self.current.close()
        self.root.destroy()

    def finish_startup(self):
        if self.closed:
            return
        if not self.visible:
            self.toggle_visibility()
        if IS_WINDOWS:
            self._open_taskbar_window()
        elif show_tray_icon := getattr(self.native, "show_tray_icon", None):
            try:
                show_tray_icon(self.root, self.brand_image, self.recover, self._open_tray_menu)
            except (OSError, tk.TclError):
                logging.warning("Tray-Symbol konnte nicht angelegt werden.", exc_info=True)
        if self.website_enabled:
            self.website.refresh_in_background()
        if not self.startup_update_checked:
            self.startup_update_checked = True
            self.check_companion_update()
        self.term_tips.start()

    def _show_startup_tutorial(self):
        self.open_tutorial(on_done=self._finish_startup_after_tutorial, startup=True)

    def _finish_startup_after_tutorial(self):
        if self.closed:
            return
        try:
            self.save_preferences(tutorial_seen_build=BUILD)
            self.tutorial_marker.unlink(missing_ok=True)
        except OSError:
            logging.exception("Tutorial-Status konnte nicht gespeichert werden.")
        self.finish_startup()

    def run(self):
        next_step = self._show_startup_tutorial if self.show_tutorial_on_start else self.finish_startup
        if self.show_welcome_on_start:
            self.root.after_idle(lambda: self.open_welcome(on_done=next_step, startup=True))
        else:
            self.root.after_idle(next_step)
        self.root.mainloop()


def _rotate_log(path, limit=ERROR_LOG_LIMIT):
    """Keep one previous log as <name>.alt.txt once the log exceeds the limit."""
    try:
        if path.stat().st_size > limit:
            os.replace(path, path.with_name(f"{path.stem}.alt{path.suffix}"))
    except OSError:
        # Missing log, or the previous guide still holds it open: keep appending.
        pass


def main():
    log = ERROR_LOG
    native = None
    http = None
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        set_app_id()
        _rotate_log(log)
        logging.basicConfig(filename=log, encoding="utf-8", format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
        if IS_WINDOWS and INSTALLED_BUILD:
            from plattform.companion_update_windows import update_in_progress

            if sys.argv[1:2] == ["--updated-build"] and sys.argv[2:] != [str(BUILD)]:
                logging.error("Runbook-Update: Installierte Buildnummer passt nicht zur Freigabe.")
                return 2
            if update_in_progress():
                return 0
        native = create_native_overlay()
        if native and not native.claim():
            return 0
        http = server.start_local_server(DATA_DIR, port=server.PORT, allow_alternate_port=True)
        overlay = StandaloneOverlay(http, DATA_DIR, native)
        logging.info("%s %s gestartet.", APP_NAME, BUILD_LABEL)
        overlay.run()
        return 0
    except Exception as error:
        logging.exception("%s konnte nicht starten.", APP_NAME)
        messagebox.showerror(f"{TITLE} · {BUILD_LABEL}", f"{error}\n\nDiagnose: {log}")
        return 1
    finally:
        if http:
            http.stop()
        if native:
            native.close()


if __name__ == "__main__":
    raise SystemExit(main())
