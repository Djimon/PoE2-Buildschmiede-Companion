"""Guide shortcut names and parsing of configurable keys.

Platform neutral: named keys use Windows virtual-key codes where possible.
Printable symbols are resolved against the native keyboard layout.
"""

from __future__ import annotations

import re
from concurrent.futures import Future
from queue import Empty, SimpleQueue
from time import monotonic


HIDEOUT_ACTION = 19
HIDEOUT_COMMAND = "/hideout"
ITEM_CHECK_ACTION = 13
# Internal: "Item prüfen" was pressed in game, which copies the item under the mouse (Ctrl+C) along.
ITEM_COPY_ACTION = 20
# Opens the search and lets the player type right away, even while the HUD is locked.
SEARCH_FOCUS_ACTION = 21
HUD_HOTKEYS = {1: ("HUD anzeigen / verbergen", "F8"), 2: ("HUD bearbeiten", "F9"),
               3: ("Overlay beenden", "F10"), 4: ("Bedienung zurückholen", "Strg+Umschalt+F9"),
               5: ("Start / Pause / Weiter", ""), 6: ("Timer zurücksetzen", ""),
               7: ("Boss-Zeit Start / Stopp", ""), 8: ("Optionen öffnen", ""),
               9: ("HUD-Inhalte ein- / ausblenden", ""), 10: ("Nachschlagen öffnen", ""),
               SEARCH_FOCUS_ACTION: ("In die Suche springen", "Strg+Umschalt+F"),
               11: ("Kompakt / Ausführlich umschalten", ""),
               12: ("Maus bei gesperrtem HUD durchlassen", ""),
               ITEM_CHECK_ACTION: ("Item prüfen öffnen", ""), 14: ("Marktpreise öffnen", ""),
               15: ("Atlas öffnen", ""), 16: ("Build-Guide öffnen", ""),
               17: ("Zurück im Runbook", ""), 18: ("Zweitmonitor-Modus umschalten", ""),
               HIDEOUT_ACTION: ("Zum Versteck reisen (/hideout)", "")}

TIMER_HOTKEY_ACTIONS = {5, 6, 7}
ADVANCED_HOTKEY_ACTIONS = {13, 14, 15, 16, 17, 18}
SYMBOL_KEY = 0x10000
KEYPAD_ENTER = 0x100

MODIFIERS = {"ALT": 1, "CTRL": 2, "CONTROL": 2, "STRG": 2, "SHIFT": 4, "UMSCHALT": 4,
             "WIN": 8, "WINDOWS": 8, "SUPER": 8, "META": 8}
NAMED_KEYS = {
    0x08: ("BACKSPACE", "RÜCKTASTE", "RÜCKSCHRITT"),
    0x09: ("TAB", "TABULATOR"),
    0x0C: ("CLEAR",),
    0x0D: ("ENTER", "RETURN", "EINGABE"),
    0x13: ("PAUSE", "BREAK"),
    0x14: ("CAPSLOCK", "FESTSTELLTASTE"),
    0x1B: ("ESC", "ESCAPE"),
    0x20: ("SPACE", "SPACEBAR", "LEER", "LEERTASTE"),
    0x21: ("PAGEUP", "PGUP", "BILDAUF", "BILDHOCH"),
    0x22: ("PAGEDOWN", "PGDN", "BILDAB", "BILDRUNTER"),
    0x23: ("END", "ENDE"),
    0x24: ("HOME", "POS1"),
    0x25: ("LEFT", "ARROWLEFT", "LINKS", "PFEILLINKS"),
    0x26: ("UP", "ARROWUP", "OBEN", "PFEILHOCH", "PFEILOBEN"),
    0x27: ("RIGHT", "ARROWRIGHT", "RECHTS", "PFEILRECHTS"),
    0x28: ("DOWN", "ARROWDOWN", "UNTEN", "PFEILRUNTER", "PFEILUNTEN"),
    0x2C: ("PRINTSCREEN", "PRINT", "PRTSC", "DRUCK"),
    0x2D: ("INSERT", "INS", "EINFG", "EINFÜGEN"),
    0x2E: ("DELETE", "DEL", "ENTF", "ENTFERNEN"),
    0x5D: ("MENU", "CONTEXTMENU", "MENÜ", "KONTEXTMENÜ"),
    0x6A: ("NUMMULTIPLY", "NUMASTERISK", "NUMMAL"),
    0x6B: ("NUMADD", "NUMPLUS"),
    0x6C: ("NUMSEPARATOR",),
    0x6D: ("NUMSUBTRACT", "NUMMINUS"),
    0x6E: ("NUMDECIMAL", "NUMDOT", "NUMPUNKT", "NUMKOMMA"),
    0x6F: ("NUMDIVIDE", "NUMSLASH", "NUMGETEILT"),
    0x90: ("NUMLOCK", "NUM"),
    0x91: ("SCROLLLOCK", "ROLLEN"),
    0xA6: ("BROWSERBACK",),
    0xA7: ("BROWSERFORWARD",),
    0xA8: ("BROWSERREFRESH",),
    0xA9: ("BROWSERSTOP",),
    0xAA: ("BROWSERSEARCH",),
    0xAB: ("BROWSERFAVORITES",),
    0xAC: ("BROWSERHOME",),
    0xAD: ("VOLUMEMUTE", "MUTE", "STUMM"),
    0xAE: ("VOLUMEDOWN", "LEISER"),
    0xAF: ("VOLUMEUP", "LAUTER"),
    0xB0: ("MEDIANEXT", "NEXTTRACK"),
    0xB1: ("MEDIAPREVIOUS", "PREVIOUSTRACK"),
    0xB2: ("MEDIASTOP",),
    0xB3: ("MEDIAPLAYPAUSE", "PLAYPAUSE"),
    0xB4: ("LAUNCHMAIL", "MAIL"),
    KEYPAD_ENTER: ("NUMENTER", "NUMEINGABE", "NUMRETURN"),
}
KEY_ALIASES = {alias: key for key, aliases in NAMED_KEYS.items() for alias in aliases}
KEY_ALIASES.update({f"NUM{digit}": 0x60 + digit for digit in range(10)})


class HotkeyRegistrationError(ValueError):
    def __init__(self, reason, action=None):
        self.reason = reason
        self.action = action
        super().__init__({
            "layout": "{key} kann auf dieser Tastatur nicht als eigenes globales Tastenkürzel verwendet werden.",
            "duplicate": "{key} ist im Guide bereits belegt.",
            "busy": "{key} konnte nicht global registriert werden. Die Taste oder Kombination ist möglicherweise belegt.",
            "worker": "Globale Tastenkürzel sind momentan nicht verfügbar.",
        }[reason])


class HotkeyUpdates:
    """Submit a preference change to the thread which owns the native hotkeys."""

    def __init__(self):
        self.requests = SimpleQueue()

    def apply(self, bindings):
        result = Future()
        self.requests.put((bindings, result))
        try:
            result.result(timeout=1)
        except TimeoutError:
            if result.cancel():
                raise HotkeyRegistrationError("worker") from None
            # A started update must finish before another change can use its result.
            result.result()

    def take(self):
        while True:
            try:
                bindings, result = self.requests.get_nowait()
            except Empty:
                return None, None
            if result.set_running_or_notify_cancel():
                return bindings, result


class HideoutHotkey:
    """Keep the request bound to the game that was focused when the key was pressed.

    With ``ready`` (a threading.Event) the keys also wait until the guide is prepared for what the game answers.
    """

    def __init__(self, active_window, released, send, ready=None):
        self.active_window = active_window
        self.released = released
        self.send = send
        self.ready = ready
        self.pending = None

    def press(self, key):
        if target := self.active_window():
            if self.ready is not None:
                self.ready.clear()
            self.pending = target, key, monotonic() + 1
            return True
        return False

    def poll(self):
        if self.pending is None:
            return
        target, key, deadline = self.pending
        if monotonic() >= deadline or self.active_window() != target:
            self.pending = None
        elif self.released(key) and (self.ready is None or self.ready.is_set()):
            self.pending = None
            self.send(target)


def _parts(text):
    if text == "+":
        return [], "+"
    *prefix, name = [piece.strip() for piece in text.split("+")]
    if not name and prefix and not prefix[-1]:
        return prefix[:-1], "+"
    return prefix, name


def _key_code(name):
    upper = name.upper()
    if re.fullmatch(r"F(?:[1-9]|1[0-9]|2[0-4])", upper):
        return 0x6F + int(upper[1:])
    if re.fullmatch(r"[A-Z0-9]", upper):
        return ord(upper)
    if len(name) == 1 and name.isprintable():
        lower = name.lower()
        return SYMBOL_KEY + ord(lower if len(lower) == 1 else name)
    named = re.sub(r"[\s_-]+", "", upper)
    for prefix in ("NUMPAD", "KEYPAD", "ZIFFERNBLOCK", "ZAHLENBLOCK"):
        if named.startswith(prefix):
            named = "NUM" + named[len(prefix):]
            break
    return KEY_ALIASES.get(named)


def timer_bindings(values, translate=str):
    bindings = {}
    used = set()
    for action in HUD_HOTKEYS:
        text = values.get(action, "").strip()
        if not text:
            continue
        prefix, name = _parts(text)
        if any(piece.upper() not in MODIFIERS for piece in prefix):
            raise ValueError(translate("Unbekannte Kombination: {key}").format(key=text))
        flags = 0
        for piece in prefix:
            flags |= MODIFIERS[piece.upper()]
        key = _key_code(name)
        if key is None:
            raise ValueError(translate("Ungültige Taste {key}. Nutze z. B. 9, F6 oder Strg+Alt+R.").format(key=text))
        binding = flags, key
        if binding in used:
            raise ValueError(translate("{key} ist im Guide bereits belegt.").format(key=text))
        used.add(binding)
        bindings[action] = binding
    return bindings
