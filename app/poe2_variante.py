"""Schalter dieser Runbook-Variante: Funktionen, die sich unter Optionen -> Funktionen ganz abschalten lassen.

Die Schalter liegen in den Einstellungen unter "variant_features" ({Schlüssel: False} für abgeschaltet).
Alles, was dort nicht steht, ist eingeschaltet.
"""

PREF_KEY = "variant_features"

PAGE = ("Funktionen", "Features")
PAGE_SUBTITLE = ("Schalte ganze Bereiche des Runbooks ein oder aus.",
                 "Turn whole parts of Runbook on or off.")

# Schlüssel: (Name de, Name en, Erklärung de, Erklärung en)
FEATURES = {
    "campaign_help": (
        "Akt- und Quest-Hilfe", "Act and quest help",
        "Der Reiter Kampagne mit Route, Fokus-Schritten, Questzielen, Leiste mit dem aktuellen Ziel und Checkliste. "
        "Ausgeschaltet öffnet die Spielansicht den Build-Guide oder Nachschlagen.",
        "The Campaign tab with route, focus steps, quest goals, the current-goal bar and the checklist. "
        "When off, the in-game view opens the build guide or Lookup.",
    ),
    "crafting_check": (
        "Crafting-Check", "Crafting check",
        "Für das Item unter der Maus: Chancen jeder Währung (Standard Strg+Alt+E) und ob es zu deinem Build passt (Standard Strg+Alt+B).",
        "For the item under the mouse: the odds of each currency (default Ctrl+Alt+E) and whether it suits your build (default Ctrl+Alt+B).",
    ),
}

# Tastenkürzel-Platz, der nur mit seiner Funktion aktiv ist.
HOTKEY_FEATURES = {98: "crafting_check", 99: "crafting_check"}


def enabled(prefs, key):
    """Ein Schalter ist an, solange er nicht ausdrücklich auf False steht."""
    values = prefs.get(PREF_KEY) if isinstance(prefs, dict) else None
    return not (isinstance(values, dict) and values.get(key) is False)


def with_feature(prefs, key, on):
    """Die neue Schalterliste für save_preferences."""
    if key not in FEATURES:
        raise KeyError(key)
    values = dict(prefs.get(PREF_KEY) or {}) if isinstance(prefs, dict) else {}
    if on:
        values.pop(key, None)
    else:
        values[key] = False
    return values


def hotkey_enabled(prefs, action):
    feature = HOTKEY_FEATURES.get(action)
    return feature is None or enabled(prefs, feature)


# -- Hinweis auf dauerhafte Boni, solange die Akt- und Quest-Hilfe aus ist -------------------------------------

BONUS_HINT_MS = 15000      # so lange bleibt der Hinweis stehen
BONUS_BLINKS = 6           # Farbwechsel beim Aufleuchten


def permanent_bonuses(clues):
    """Route-Hinweise eines Gebiets, die zu einem dauerhaften Bonus führen (Resistenzen, Leben, Spirit, Punkte ...)."""
    return [clue for clue in clues if "permanent" in str(clue.get("kind", "")).lower()]


def bonus_hint(clues, english=False):
    """Ein Satz für alle dauerhaften Boni im Gebiet, oder "" wenn es keinen gibt."""
    parts = []
    for clue in permanent_bonuses(clues):
        text = " → ".join(dict.fromkeys(filter(None, (clue.get("cue"), clue.get("target")))))
        if text and text not in parts:
            parts.append(text)
    if not parts:
        return ""
    return ("Permanent bonus here: " if english else "Dauerhafter Bonus hier: ") + "  ·  ".join(parts)
