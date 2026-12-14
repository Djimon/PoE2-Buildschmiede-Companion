"""Bind Spectre in the planner, as the website's planner has it (rc.1.18, modules/editor/editor.js).

The gem "Bind Spectre" (BindSpectrePlayer) turns into the Spectre of the monster it binds. A skill group keeps that
monster under its English client name in the field "monster"; the group then reads "Spectre: <monster>" and takes
the Spectre's supports (spectreSkill). app/poe2_spectre.json holds the gem and the monsters it can bind, English and
German from the client's MonsterVarieties (tools/import_spectre.py).
"""

from copy import deepcopy
from functools import lru_cache
import json
import logging
from pathlib import Path
import re


DATA = Path(__file__).with_name("poe2_spectre.json")
# "Spectre: {0}" and "Companion: {0}" name the bound monster or beast; without one the placeholder goes.
PLACEHOLDER = re.compile(r"\s*:?\s*\{0\}")


@lru_cache(maxsize=1)
def spectre_data():
    try:
        data = json.loads(DATA.read_bytes())
    except (OSError, ValueError):
        logging.exception("Schemen-Daten konnten nicht geladen werden.")
        return {"skills": {}, "monsters": []}
    return {"skills": data.get("skills") or {}, "monsters": data.get("monsters") or []}


@lru_cache(maxsize=1)
def monsters():
    """English client name -> German client name of every monster Bind Spectre can bind."""
    return {row[0]: row[1] or row[0] for row in spectre_data()["monsters"]
            if isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and row[0]}


def apply_spectre(data):
    """Lay Bind Spectre over the catalogue: a catalogue that already has the gem keeps its record. The gem takes
    the Spectre's supports, as the website's planner sockets them into it."""
    for ident, row in spectre_data()["skills"].items():
        record = data["skills"].setdefault(ident, deepcopy(row))
        base = record.setdefault("spectreSkill", row.get("spectreSkill"))
        compatibility = data.setdefault("skillSupports", {})
        if base in compatibility:
            compatibility[ident] = list(compatibility[base])


def spectre_skill(data, ident):
    """The skill Bind Spectre becomes (SummonSpectrePlayer), or None for other gems."""
    base = (data["skills"].get(ident) or {}).get("spectreSkill") if isinstance(ident, str) else None
    return base if base in data["skills"] else None


def unbound_name(name):
    return PLACEHOLDER.sub("", name).strip() if "{0}" in (name or "") else name


def monster_name(monster, language):
    return (monsters().get(monster) or monster) if language == "de" else monster


def spectre_title(data, ident, monster, language):
    """'Schemen: Abgründiger Fisch' for a Bind Spectre group with a monster, else None. German shows the German
    monster name; English and hybrid show the English one, like the website. The shared German names call the
    Spectre plain "Schemen", without the client's placeholder."""
    base = spectre_skill(data, ident)
    if not base or not isinstance(monster, str) or not monster:
        return None
    record = data["skills"][base]
    name = (record.get("de") if language == "de" else "") or record.get("name") or ""
    shown = monster_name(monster, language)
    return name.replace("{0}", shown).strip() if "{0}" in name else f"{name}: {shown}" if name else shown
