"""Class symbols and ascendancy portraits (app/class_art, from the Path of Exile 2 wiki, see DRITTANBIETER.md).

The log names a character's class as it is now: the base class before the ascendancy ("Druid"), the ascendancy
after it ("Oracle"). The symbol is always the base class's; the portrait is the ascendancy's once ascended.
"""

from __future__ import annotations

from pathlib import Path
import tkinter as tk

ART = Path(__file__).with_name("class_art")
SYMBOL_HEIGHTS = (16, 24, 40)
PORTRAIT_ALIASES = {"abyssal-lich": "lich"}      # no picture of its own


def _ascendancies():
    try:
        from poe2_game_build import interchange_ids
        return {ascendant.casefold(): base for base, ascendant in interchange_ids()["ascendancies"].values()}
    except Exception:
        return {}


def slug(name):
    return (name or "").strip().casefold().replace(" ", "-")


def base_class(name):
    """"Oracle" -> "Druid", "Druid" -> "Druid", "" -> ""."""
    name = (name or "").strip()
    return _ascendancies().get(name.casefold(), name)


def ascended(name):
    return bool(name) and name.strip().casefold() in _ascendancies()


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
    """The square portrait (96x96, small: 64x64): the ascendancy's once ascended, before that the base class's if there
    is one; None without a picture."""
    key = slug(name) if ascended(name) else slug(base_class(name))
    if not key:
        return None
    key = PORTRAIT_ALIASES.get(key, key)
    return _image(master, ART / "portraits" / f"{key}{'_s' if small else ''}.png")
