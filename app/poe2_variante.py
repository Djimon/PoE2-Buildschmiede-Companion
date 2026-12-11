"""The permanent-bonus hint of the Runbook tools: which campaign areas hold a permanent bonus, and its text.

Shown by poe2_bonus_hint.BonusHint, a window of the tools' own (the original overlay is not changed).
"""

from poe2_bonus_items import area_hint

BONUS_HINT_MS = 15000      # how long the hint stays
BONUS_BLINKS = 6           # colour changes while it lights up


def permanent_bonuses(clues):
    """Route clues of an area that lead to a permanent bonus (resistances, life, spirit, points ...)."""
    return [clue for clue in clues if "permanent" in str(clue.get("kind", "")).lower()]


def bonus_hint(clues, english=False, area=""):
    """One sentence for all permanent bonuses in the area, or "" if there is none. area: its name in the game log,
    for bonuses the route clues do not mention (act 5: the Mysterious Vial of The Cisterns)."""
    parts = []
    for clue in permanent_bonuses(clues):
        text = " → ".join(dict.fromkeys(filter(None, (clue.get("cue"), clue.get("target")))))
        if text and text not in parts:
            parts.append(text)
    if not parts and area and (text := area_hint(area, english)):
        parts.append(text)
    if not parts:
        return ""
    return ("Permanent bonus here: " if english else "Dauerhafter Bonus hier: ") + "  ·  ".join(parts)
