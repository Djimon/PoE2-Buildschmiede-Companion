"""Copy the hovered item's advanced text from the game and give the player their clipboard back.

Flow for the crafting check hotkey (Strg+Umschalt+D):
1. remember the current clipboard text,
2. wait until Shift is released (or release it), so the game receives Ctrl+Alt+C, not Ctrl+Shift+Alt+C,
3. send Ctrl+Alt+C once,
4. wait for the clipboard to change (at most ``timeout`` seconds),
5. read the item text,
6. put the remembered text back (or empty the clipboard), but only while the item text is still there.

Only text is restored; a picture on the clipboard is lost when the game copies the item. Windows only for now.
"""

from __future__ import annotations

from dataclasses import dataclass
import sys
import time

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
VK_SHIFT, VK_CONTROL, VK_MENU, VK_C = 0x10, 0x11, 0x12, 0x43
VK_LSHIFT, VK_RSHIFT = 0xA0, 0xA1


@dataclass
class Capture:
    text: str | None
    reason: str = ""


class ClipboardError(OSError):
    pass


class WindowsClipboard:
    """Minimal Win32 clipboard and keyboard access through ctypes."""

    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w

        self.c = c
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

    def _send(self, events):
        inputs = (self.Input * len(events))()
        for slot, (key, up) in zip(inputs, events):
            slot.type = INPUT_KEYBOARD
            slot.u.ki = self.KeyboardInput(key, 0, KEYEVENTF_KEYUP if up else 0, 0, 0)
        if self.send_input(len(events), inputs, self.c.sizeof(self.Input)) != len(events):
            raise ClipboardError("Die Tastenfolge Strg+Alt+C konnte nicht gesendet werden.")

    def send_advanced_copy(self, release_wait=.4):
        deadline = time.monotonic() + release_wait
        while self.held(VK_SHIFT) and time.monotonic() < deadline:
            time.sleep(.01)
        if self.held(VK_SHIFT):
            self._send([(VK_LSHIFT, True), (VK_RSHIFT, True), (VK_SHIFT, True)])
        ctrl_held = self.held(VK_CONTROL)
        events = [] if ctrl_held else [(VK_CONTROL, False)]
        events += [(VK_MENU, False), (VK_C, False), (VK_C, True), (VK_MENU, True)]
        if not ctrl_held:
            events.append((VK_CONTROL, True))
        self._send(events)


def capture_item(timeout=.5, release_wait=.4, clipboard=None, send_copy=None) -> Capture:
    """Run the whole flow. ``send_copy`` replaces the key presses (tests, other platforms)."""
    if clipboard is None:
        if sys.platform != "win32":
            return Capture(None, "Die Item-Erfassung gibt es bisher nur unter Windows.")
        clipboard = WindowsClipboard()
    try:
        previous = clipboard.read_text() if clipboard.has_only_text() else None
        before = clipboard.sequence()
        if send_copy is None:
            clipboard.send_advanced_copy(release_wait)
        else:
            send_copy()
        deadline = time.monotonic() + timeout
        while clipboard.sequence() == before and time.monotonic() < deadline:
            time.sleep(.01)
        if clipboard.sequence() == before:
            return Capture(None, "Kein Item unter der Maus.")
        text = clipboard.read_text()
        copied = clipboard.sequence()
        time.sleep(.02)
        if clipboard.sequence() == copied:
            # Nothing else wrote to the clipboard since: put the player's text back.
            clipboard.write_text(previous)
        if not text or not text.startswith("Item Class:"):
            return Capture(None, "Kein Item unter der Maus.")
        return Capture(text)
    except ClipboardError as error:
        return Capture(None, str(error))
