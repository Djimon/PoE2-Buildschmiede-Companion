"""Copy the hovered item's advanced text from the game and give the player their clipboard back.

Flow for the crafting check hotkey (default Strg+Alt+E):
1. check that the game is the foreground window (key presses go there),
2. remember the current clipboard text,
3. wait until Shift is released (or release it), so the game receives Ctrl+Alt+C, not Ctrl+Shift+Alt+C,
4. send Ctrl+Alt+C once, one key per game frame (a batch of all keys at once can fall into one frame),
5. wait for the clipboard to change (at most ``timeout`` seconds),
6. read the item text,
7. put the remembered text back (or empty the clipboard), but only while the item text is still there.

Only text is restored; a picture on the clipboard is lost when the game copies the item. Windows only for now.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import os
import sys
import time

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
VK_SHIFT, VK_CONTROL, VK_MENU, VK_C = 0x10, 0x11, 0x12, 0x43
VK_LSHIFT, VK_RSHIFT = 0xA0, 0xA1
KEY_GAP = .03          # seconds between key events, about two frames at 60 fps
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY, TOKEN_ELEVATION = 0x0008, 20
ELEVATED_GAME = ("Path of Exile 2 läuft mit Administratorrechten, der Companion nicht. Windows lässt dann keine "
                 "Tastendrücke vom Companion ins Spiel. Spiel ohne Administratorrechte starten (auch Steam nicht "
                 "als Administrator) oder den Companion als Administrator starten.")
GAME_PROCESS = "pathofexile"   # PathOfExile.exe, PathOfExileSteam.exe, PathOfExile_x64*.exe
ITEM_HEADERS = ("Item Class:", "Gegenstandsklasse:")
_game_window = None    # the game's window from the last capture, to hand the keyboard back to it


@dataclass
class Capture:
    text: str | None
    reason: str = ""
    details: dict = field(default_factory=dict)   # what happened, for the capture log


class ClipboardError(OSError):
    pass


class WindowsClipboard:
    """Minimal Win32 clipboard and keyboard access through ctypes."""

    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w

        self.c, self.w = c, w
        user = c.WinDLL("user32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)

        def bind(dll, name, result, *args):
            function = getattr(dll, name)
            function.restype, function.argtypes = result, args
            return function

        class KeyboardInput(c.Structure):
            _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD),
                        ("extra", c.c_size_t)]

        class MouseInput(c.Structure):
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                        ("extra", c.c_size_t)]

        class InputUnion(c.Union):
            _fields_ = [("ki", KeyboardInput), ("mi", MouseInput)]

        class Input(c.Structure):
            _fields_ = [("type", w.DWORD), ("u", InputUnion)]

        self.KeyboardInput, self.Input = KeyboardInput, Input
        self.open = bind(user, "OpenClipboard", w.BOOL, w.HWND)
        self.close = bind(user, "CloseClipboard", w.BOOL)
        self.empty = bind(user, "EmptyClipboard", w.BOOL)
        self.get_data = bind(user, "GetClipboardData", w.HANDLE, w.UINT)
        self.set_data = bind(user, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)
        self.available = bind(user, "IsClipboardFormatAvailable", w.BOOL, w.UINT)
        self.count_formats = bind(user, "CountClipboardFormats", c.c_int)
        self.sequence = bind(user, "GetClipboardSequenceNumber", w.DWORD)
        self.key_state = bind(user, "GetAsyncKeyState", c.c_short, c.c_int)
        self.send_input = bind(user, "SendInput", w.UINT, w.UINT, c.POINTER(Input), c.c_int)
        self.map_key = bind(user, "MapVirtualKeyW", w.UINT, w.UINT, w.UINT)
        self.foreground_window = bind(user, "GetForegroundWindow", w.HWND)
        self.set_foreground = bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
        self.is_window = bind(user, "IsWindow", w.BOOL, w.HWND)
        self.window_text = bind(user, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.window_process = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
        self.open_process = bind(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self.close_handle = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        advapi = c.WinDLL("advapi32", use_last_error=True)
        self.open_token = bind(advapi, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, c.POINTER(w.HANDLE))
        self.token_info = bind(advapi, "GetTokenInformation", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD,
                               c.POINTER(w.DWORD))
        self.image_name = bind(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR,
                               c.POINTER(w.DWORD))
        self.alloc = bind(kernel, "GlobalAlloc", w.HGLOBAL, w.UINT, c.c_size_t)
        self.free = bind(kernel, "GlobalFree", w.HGLOBAL, w.HGLOBAL)
        self.lock = bind(kernel, "GlobalLock", w.LPVOID, w.HGLOBAL)
        self.unlock = bind(kernel, "GlobalUnlock", w.BOOL, w.HGLOBAL)

    def _opened(self):
        for _ in range(20):
            if self.open(None):
                return True
            time.sleep(.01)
        raise ClipboardError("Die Zwischenablage ist gerade von einem anderen Programm belegt.")

    def has_only_text(self):
        """True for an empty clipboard or one holding text (which can be restored faithfully enough)."""
        self._opened()
        try:
            return self.count_formats() == 0 or bool(self.available(CF_UNICODETEXT))
        finally:
            self.close()

    def read_text(self):
        self._opened()
        try:
            if not self.available(CF_UNICODETEXT):
                return None
            handle = self.get_data(CF_UNICODETEXT)
            pointer = self.lock(handle) if handle else None
            if not pointer:
                return None
            try:
                return self.c.wstring_at(pointer)
            finally:
                self.unlock(handle)
        finally:
            self.close()

    def write_text(self, text):
        """Replace the clipboard with text; None empties it."""
        self._opened()
        try:
            self.empty()
            if text is None:
                return
            data = text.encode("utf-16-le") + b"\0\0"
            handle = self.alloc(GMEM_MOVEABLE, len(data))
            pointer = self.lock(handle) if handle else None
            if not pointer:
                raise ClipboardError("Speicher für die Zwischenablage konnte nicht belegt werden.")
            self.c.memmove(pointer, data, len(data))
            self.unlock(handle)
            if not self.set_data(CF_UNICODETEXT, handle):
                self.free(handle)
                raise ClipboardError("Die Zwischenablage konnte nicht beschrieben werden.")
        finally:
            self.close()

    def held(self, key):
        return bool(self.key_state(key) & 0x8000)

    def foreground(self):
        """(process id, exe name, window title, window handle) of the window that receives key presses."""
        c, w = self.c, self.w
        hwnd = self.foreground_window()
        if not hwnd:
            return 0, "", "", None
        title = c.create_unicode_buffer(256)
        self.window_text(hwnd, title, 256)
        pid = w.DWORD()
        self.window_process(hwnd, c.byref(pid))
        exe = ""
        process = self.open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if process:
            try:
                path, size = c.create_unicode_buffer(1024), w.DWORD(1024)
                if self.image_name(process, 0, path, c.byref(size)):
                    exe = path.value.replace("/", "\\").rsplit("\\", 1)[-1]
            finally:
                self.close_handle(process)
        return pid.value, exe, title.value, hwnd

    def activate(self, hwnd):
        """Bring a window to the front; allowed because our own window is in front when this runs."""
        return bool(hwnd and self.is_window(hwnd) and self.set_foreground(hwnd))

    def elevated(self, pid):
        """True/False for a process's admin elevation; None if Windows does not say (then assume a higher level
        than ours only if we are not elevated ourselves, which the caller decides)."""
        c, w = self.c, self.w
        process = self.open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not process:
            return None
        try:
            token = w.HANDLE()
            if not self.open_token(process, TOKEN_QUERY, c.byref(token)):
                return None
            try:
                value, size = w.DWORD(), w.DWORD()
                if not self.token_info(token, TOKEN_ELEVATION, c.byref(value), 4, c.byref(size)):
                    return None
                return bool(value.value)
            finally:
                self.close_handle(token)
        finally:
            self.close_handle(process)

    def _send(self, key, up):
        """One key event with virtual key and scan code; games reading either see the press."""
        slot = (self.Input * 1)()
        slot[0].type = INPUT_KEYBOARD
        slot[0].u.ki = self.KeyboardInput(key, self.map_key(key, 0), KEYEVENTF_KEYUP if up else 0, 0, 0)
        if self.send_input(1, slot, self.c.sizeof(self.Input)) != 1:
            raise ClipboardError("Die Tastenfolge Strg+Alt+C konnte nicht gesendet werden "
                                 "(läuft das Spiel als Administrator?).")

    def send_advanced_copy(self, release_wait=.4):
        deadline = time.monotonic() + release_wait
        while self.held(VK_SHIFT) and time.monotonic() < deadline:
            time.sleep(.01)
        shift_forced = self.held(VK_SHIFT)
        if shift_forced:
            for key in (VK_LSHIFT, VK_RSHIFT, VK_SHIFT):
                self._send(key, True)
        ctrl_held = self.held(VK_CONTROL)
        # Ctrl is pressed by us as well: if the player lets go of it meanwhile, the game still sees Ctrl+Alt+C.
        for key, up in ((VK_CONTROL, False), (VK_MENU, False), (VK_C, False), (VK_C, True), (VK_MENU, True),
                        (VK_CONTROL, True)):
            self._send(key, up)
            time.sleep(KEY_GAP)
        return {"shift_forced": shift_forced, "ctrl_held": ctrl_held}


def is_item_text(text):
    return bool(text) and text.lstrip().startswith(ITEM_HEADERS)


def capture_item(timeout=1.5, release_wait=.4, clipboard=None, send_copy=None) -> Capture:
    """Run the whole flow. ``send_copy`` replaces the key presses (tests, other platforms)."""
    if clipboard is None:
        if sys.platform != "win32":
            return Capture(None, "Die Item-Erfassung gibt es bisher nur unter Windows.")
        clipboard = WindowsClipboard()
    global _game_window
    details = {}
    try:
        if send_copy is None:
            pid, exe, title, hwnd = clipboard.foreground()
            if pid == os.getpid() and clipboard.activate(_game_window):
                # Our window had the keyboard (the player clicked in it): give it back to the game first.
                details["refocused"] = True
                time.sleep(.12)
                pid, exe, title, hwnd = clipboard.foreground()
            details.update(foreground=exe or "?", title=title)
            if pid == os.getpid():
                return Capture(None, "Das Crafting-Fenster hatte den Tastaturfokus. Einmal ins Spiel klicken, "
                                     "dann die Taste erneut drücken.", details)
            if exe and GAME_PROCESS not in exe.lower():
                return Capture(None, f"Path of Exile 2 ist nicht im Vordergrund (aktiv: {exe}).", details)
            game, own = clipboard.elevated(pid), clipboard.elevated(os.getpid())
            details.update(game_admin=game, own_admin=own)
            if game and not own:
                return Capture(None, ELEVATED_GAME, details)
            if exe:
                _game_window = hwnd
        previous = clipboard.read_text() if clipboard.has_only_text() else None
        before = clipboard.sequence()
        started = time.monotonic()
        if send_copy is None:
            details.update(clipboard.send_advanced_copy(release_wait))
        else:
            send_copy()
        deadline = time.monotonic() + timeout
        while clipboard.sequence() == before and time.monotonic() < deadline:
            time.sleep(.01)
        details["waited_ms"] = round((time.monotonic() - started) * 1000)
        if clipboard.sequence() == before:
            details["clipboard"] = "unchanged"
            return Capture(None, "Kein Item unter der Maus: Das Spiel hat nichts kopiert.", details)
        text = clipboard.read_text()
        copied = clipboard.sequence()
        time.sleep(.02)
        if clipboard.sequence() == copied:
            # Nothing else wrote to the clipboard since: put the player's text back.
            clipboard.write_text(previous)
        stripped = (text or "").strip()
        details["first_line"] = stripped.splitlines()[0][:60] if stripped else ""
        if not is_item_text(text):
            return Capture(None, "Kein Item unter der Maus: Die Zwischenablage enthält keinen Itemtext.", details)
        return Capture(text, "", details)
    except ClipboardError as error:
        return Capture(None, str(error), details)


def return_focus():
    """Hand the keyboard back to the game if our own window took it (WASD must keep moving the character)."""
    if sys.platform != "win32" or not _game_window:
        return False
    try:
        board = WindowsClipboard()
        if board.foreground()[0] != os.getpid():
            return False
        return board.activate(_game_window)
    except (OSError, AttributeError):
        return False


def describe(capture: Capture, note=""):
    result = "ok" if capture.text is not None else capture.reason
    facts = " ".join(f"{key}={value!r}" for key, value in capture.details.items())
    return f"{datetime.now():%Y-%m-%d %H:%M:%S} Crafting-Check: {result}{note} | {facts}"


def append_log(path, capture: Capture, keep=200, note=""):
    """One line per attempt, newest last, so a failed live test can be read afterwards."""
    line = describe(capture, note)
    print(line, flush=True)
    try:
        from pathlib import Path
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        path.write_bytes(("\n".join((lines + [line])[-keep:]) + "\n").encode("utf-8"))
    except (OSError, ValueError):
        pass  # the log is a help, never a reason to fail
