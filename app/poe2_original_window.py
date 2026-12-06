"""Bring the original overlay's own control window to the front, from the tools' process.

The original (Buildschmiede Runbook, its own program) has a small window in the taskbar with the buttons
"Runbook anzeigen | Willkommen | Optionen | Beenden" (its Tk root, usually minimised). It offers no other way in
from outside: its local web interface has no route for the options, the single-instance handover only "recovers"
the HUD, and its hotkey for the options is unset by default. So the tools restore that window (Windows only); one
click on "Optionen" there opens the layout and theme settings. Nothing of the original is changed.
"""

from __future__ import annotations

import os


def _title():
    from poe2_overlay_version import APP_NAME, BUILD_LABEL
    return APP_NAME, f"{APP_NAME} {BUILD_LABEL}"


def find_control_window():
    """The original's control window (handle), or None: a top-level window of another process whose title is the
    original's "<name> <version>" (or starts with its name)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32", use_last_error=True)
    prefix, exact = _title()
    own = os.getpid()
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _param):
        length = user.GetWindowTextLengthW(hwnd)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user.GetWindowTextW(hwnd, buffer, length + 1)
            title = buffer.value
            if title.startswith(prefix):
                pid = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value != own:
                    found.append((title != exact, not user.IsIconic(hwnd), hwnd))
        return True

    user.EnumWindows(callback_type(visit), 0)
    # The exact title first, then the minimised one (the control window lives minimised in the taskbar).
    return min(found)[2] if found else None


def show_control_window():
    """Restore the original's control window and bring it to the front. False if there is none (yet)."""
    hwnd = find_control_window()
    if hwnd is None:
        return False
    import ctypes
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.ShowWindow(hwnd, 9)                # SW_RESTORE
    user.SetForegroundWindow(hwnd)
    return True
