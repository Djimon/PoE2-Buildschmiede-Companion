"""Stand-in for plattform/windows_shell.py, which upstream v.1.0 and v.1.0.1 import on Windows but do not ship.

Without it nothing that needs plattform.windows starts: neither our hotkeys nor the original. The file holds the
original's tray icon, the taskbar jump list and the channel for the jump list's commands; the stand-in offers the
same names, doing nothing. The original can still be quit: from its taskbar window, with its hotkey and from the
tools. install() only acts while the file is really missing; once an update brings it, the real one is used.

As a program it starts the original with the stand-in in place, otherwise like a direct start of its script.
"""

import os
from pathlib import Path
import sys
from types import ModuleType

NAME = "plattform.windows_shell"
ORIGINAL_SCRIPT = Path(__file__).resolve().with_name("poe2_standalone_overlay.py")


class CommandEvents:
    def requested(self):
        return ()

    def close(self):
        pass


class TrayIcon:
    def __init__(self, root, icon, title, activate, menu):
        pass

    def close(self):
        pass


def set_jump_list(app_id, tasks, icon=None):
    pass


def send_command(name):
    return False                        # no running Runbook listens


def install():
    """Whether the file is missing; the stand-in then takes its place."""
    if os.name != "nt":
        return False
    try:
        module = __import__(NAME, fromlist=["TrayIcon"])
    except ModuleNotFoundError as error:
        if error.name != NAME:
            raise
        module = sys.modules[NAME] = ModuleType(NAME)
        module.CommandEvents, module.TrayIcon = CommandEvents, TrayIcon
        module.set_jump_list, module.send_command = set_jump_list, send_command
        module.STAND_IN = True
    return hasattr(module, "STAND_IN")


if __name__ == "__main__":
    import runpy
    install()
    runpy.run_path(str(ORIGINAL_SCRIPT), run_name="__main__")
