"""Class symbols and portraits (app/class_art; portraits from poe2db, symbols from the Path of Exile 2 wiki, see
DRITTANBIETER.md).

The log names a character's class as it is now: the base class before the ascendancy ("Druid"), the ascendancy
after it ("Oracle"). The symbol is always the base class's; the portrait is the ascendancy's once ascended.
"""

from __future__ import annotations

from pathlib import Path
import tkinter as tk

ART = Path(__file__).with_name("class_art")
SYMBOL_HEIGHTS = (16, 24, 40)
# The 1.0 ascendancies: the interchange data does not list them yet (its entries win once it does). Classes as in the
# original's passive tree (poe2_ascendancies) and on poe2db; a test compares them.
NEW_ASCENDANCIES = {"Master at Arms": "Duelist", "Knight": "Duelist", "Assassin": "Shadow", "Infiltrator": "Shadow"}
# Other spellings: GGG's posts and poe2db write "Master-at-Arms"; the German names are those of the same tree.
SPELLINGS = {"master-at-arms": "Master at Arms", "waffenmeister": "Master at Arms", "ritter": "Knight",
             "assassine": "Assassin", "spion": "Infiltrator", "duellant": "Duelist", "schatten": "Shadow"}
PORTRAIT_ALIASES = {}                            # ascendancies without a picture of their own -> another one


def _ascendancies():
    result = {ascendant.casefold(): base for ascendant, base in NEW_ASCENDANCIES.items()}
    try:
        from poe2_game_build import interchange_ids
        result.update({ascendant.casefold(): base for base, ascendant in interchange_ids()["ascendancies"].values()})
    except Exception:
        pass
    return result


def _english(name):
    name = (name or "").strip()
    return SPELLINGS.get(name.casefold(), name)


def slug(name):
    return _english(name).casefold().replace(" ", "-")


def base_class(name):
    """"Oracle" -> "Druid", "Druid" -> "Druid", "" -> ""."""
    name = _english(name)
    return _ascendancies().get(name.casefold(), name)


def ascended(name):
    return _english(name).casefold() in _ascendancies()


def _image(master, path):
    root = master._root()
    cache = root.__dict__.setdefault("_poe2_class_art", {})
    if path not in cache:
        try:
            cache[path] = tk.PhotoImage(master=root, file=str(path)) if path.is_file() else None
        except tk.TclError:
            cache[path] = None
    return cache[path]


def symbol(master, name, height=16):
    """The base class symbol for a class or ascendancy name, about `height` pixels high; None if unknown."""
    base = slug(base_class(name))
    if not base:
        return None
    size = next((h for h in SYMBOL_HEIGHTS if h >= height), SYMBOL_HEIGHTS[-1])
    return _image(master, ART / "symbols" / f"{base}_{size}.png")


def portrait(master, name, small=False):
    """The portrait (116x91, small: 76x60): the ascendancy's once ascended, before that the base class's;
    None without a picture."""
    key = slug(name) if ascended(name) else slug(base_class(name))
    if not key:
        return None
    key = PORTRAIT_ALIASES.get(key, key)
    return _image(master, ART / "portraits" / f"{key}{'_s' if small else ''}.png")
