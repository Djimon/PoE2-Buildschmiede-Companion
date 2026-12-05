"""What this Runbook variant adds when the Campaign tab is hidden under Options -> In-game view.

Hiding the tab there only removed its button: start, "back" and "collapse" still opened the campaign. With the tab
hidden, the campaign counts as switched off; only areas with a permanent bonus still get a short, glowing hint.
"""

BONUS_HINT_MS = 15000      # how long the hint stays
BONUS_BLINKS = 6           # colour changes while it lights up


def campaign_hidden(prefs, experience_level=""):
    """The Campaign tab is hidden in the in-game view settings (not offered for "I'm new to PoE 2")."""
    hidden = prefs.get("hidden_hud_tabs", ()) if isinstance(prefs, dict) else ()
    return experience_level != "first_steps" and "quest" in hidden


def permanent_bonuses(clues):
    """Route clues of an area that lead to a permanent bonus (resistances, life, spirit, points ...)."""
    return [clue for clue in clues if "permanent" in str(clue.get("kind", "")).lower()]


def bonus_hint(clues, english=False):
    """One sentence for all permanent bonuses in the area, or "" if there is none."""
    parts = []
    for clue in permanent_bonuses(clues):
        text = " → ".join(dict.fromkeys(filter(None, (clue.get("cue"), clue.get("target")))))
        if text and text not in parts:
            parts.append(text)
    if not parts:
        return ""
    return ("Permanent bonus here: " if english else "Dauerhafter Bonus hier: ") + "  ·  ".join(parts)
