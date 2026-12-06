"""One Tk for all tests of a run: creating several Tk instances one after another in one process fails on Windows
now and then ("Can't find a usable tk.tcl")."""

import tkinter as tk

_root = None


def root():
    """The shared, hidden Tk; raises tk.TclError without a display."""
    global _root
    if _root is None:
        _root = tk.Tk()
        _root.withdraw()
    return _root
