"""The tools' symbol in the notification area of the Windows taskbar (bottom right), with a menu and "quit".

Windows only, with the standard library (ctypes): a hidden window of its own class receives the symbol's mouse
messages in a thread of its own with a message loop. That thread never touches Tk: it only puts actions into a
queue, which the Tk side polls (ToolsApp._poll_hotkeys); the menu's check marks come from a small snapshot the Tk
side keeps up to date. A restarted Explorer ("TaskbarCreated") gets the symbol again.

Other systems (Linux): no tray symbol for now, create_tray() returns None; the gear at the timers stays the way to
the switches and to quitting.
"""

from __future__ import annotations

import logging
import os
import threading

TOOLTIP = "Runbook Werkzeuge"
# (menu id, caption, check mark key or None); id 0 is a separator.
MENU = (
    (1, "Spielzeit-Analyse öffnen", None),
    (2, "Charakter wählen …", None),
    (3, "Timer anzeigen", "timers"),
    (0, "", None),
    (4, "Original-Overlay dazu", "original"),
    (5, "Hinweis bei dauerhaften Boni", "bonus_hint"),
    (6, "Beispiel-Builds anzeigen", "example_builds"),
    (7, "Original-Optionen (Layout, Design) …", None),
    (0, "", None),
    (9, "Werkzeuge beenden", None),
)
ACTIONS = {1: "analysis", 2: "character", 3: "timers", 4: "original", 5: "bonus_hint", 6: "example_builds",
           7: "original_options", 9: "quit"}
CLICK = "analysis"            # a left click on the symbol


def snapshot(app):
    """The menu's check marks, read on the Tk side."""
    prefs = app.prefs
    original = getattr(app, "original", None)
    return {
        "timers": prefs.get("playtime_timers", True) is not False,
        "original": bool(original is not None and original.running()) or prefs.get("original_overlay") is True,
        "bonus_hint": prefs.get("bonus_hint", True) is not False,
        "example_builds": prefs.get("example_builds") is True,
    }


def dispatch(app, action):
    """Carry out a menu action on the Tk side; switches flip their current state."""
    timers = getattr(app, "playtime_timers", None)
    state = snapshot(app)
    if action == "analysis" and timers is not None:
        timers.open_analysis()
    elif action == "character" and timers is not None:
        timers.ask("start")
    elif action == "timers" and timers is not None:
        timers.set_visible(not state["timers"])
    elif action == "original" and getattr(app, "original", None) is not None:
        app.original.set(not state["original"])
    elif action in ("bonus_hint", "example_builds"):
        app.save_preferences(**{action: not state[action]})
    elif action == "original_options" and getattr(app, "original", None) is not None:
        app.original.open_options()
    elif action == "quit":
        app.quit()


def create_tray(on_action, icon_path=None):
    """A started tray symbol (Windows), or None (other systems, or the symbol could not be made)."""
    if os.name != "nt":
        return None
    try:
        tray = WindowsTray(on_action, icon_path)
        tray.start()
        return tray
    except Exception:
        logging.exception("Symbol im Infobereich nicht verfügbar.")
        return None


class WindowsTray:
    WM_APP_TRAY = 0x8000 + 1
    WM_NULL, WM_DESTROY, WM_CLOSE, WM_COMMAND = 0x0000, 0x0002, 0x0010, 0x0111
    WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU = 0x0202, 0x0205, 0x007B

    def __init__(self, on_action, icon_path=None):
        self.on_action = on_action
        self.icon_path = icon_path
        self.checks = {}
        self.hwnd = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self.error = None

    def update(self, checks):
        self.checks = dict(checks)          # replaced as a whole: the tray thread only ever reads one dict

    def start(self):
        self.thread.start()
        self.ready.wait(5)
        if self.error is not None:
            raise self.error

    def stop(self, timeout=3):
        if self.hwnd and self.thread.is_alive():
            self._user.PostMessageW(self.hwnd, self.WM_CLOSE, 0, 0)
            self.thread.join(timeout)

    # -- the tray thread ---------------------------------------------------------------------------------------
    def _run(self):
        try:
            self._setup()
        except Exception as error:
            self.error = error
            self.ready.set()
            return
        self.ready.set()
        message = self._wintypes.MSG()
        while self._user.GetMessageW(self._ctypes.byref(message), None, 0, 0) > 0:
            self._user.TranslateMessage(self._ctypes.byref(message))
            self._user.DispatchMessageW(self._ctypes.byref(message))

    def _setup(self):
        import ctypes
        from ctypes import wintypes
        self._ctypes, self._wintypes = ctypes, wintypes
        user, shell, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32"), \
            ctypes.WinDLL("kernel32")
        self._user, self._shell = user, shell
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                        ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                        ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD),
                        ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                        ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
                        ("dwInfoFlags", wintypes.DWORD), ("guidItem", GUID), ("hBalloonIcon", wintypes.HICON)]

        user.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.DefWindowProcW.restype = LRESULT
        user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                         ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                         wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user.CreateWindowExW.restype = wintypes.HWND
        user.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user.RegisterClassW.restype = wintypes.ATOM
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT]
        user.LoadImageW.restype = wintypes.HANDLE
        user.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
        user.LoadIconW.restype = wintypes.HICON
        user.CreatePopupMenu.restype = wintypes.HMENU
        user.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        wintypes.HWND, wintypes.LPVOID]
        user.DestroyMenu.argtypes = [wintypes.HMENU]
        user.SetForegroundWindow.argtypes = [wintypes.HWND]
        user.DestroyWindow.argtypes = [wintypes.HWND]
        user.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        user.RegisterWindowMessageW.restype = wintypes.UINT
        user.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user.DispatchMessageW.restype = LRESULT
        shell.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell.Shell_NotifyIconW.restype = wintypes.BOOL
        kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel.GetModuleHandleW.restype = wintypes.HMODULE

        self._taskbar_created = user.RegisterWindowMessageW("TaskbarCreated")
        self._proc = WNDPROC(self._window_proc)          # kept: the window calls it as long as it lives
        instance = kernel.GetModuleHandleW(None)
        name = f"RunbookWerkzeugeTray{os.getpid()}"
        window_class = WNDCLASSW(lpfnWndProc=self._proc, hInstance=instance, lpszClassName=name)
        if not user.RegisterClassW(ctypes.byref(window_class)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._class = window_class
        # A hidden top-level window (not message-only: those miss the "TaskbarCreated" broadcast).
        self.hwnd = user.CreateWindowExW(0, name, TOOLTIP, 0, 0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        icon = None
        if self.icon_path and os.path.isfile(self.icon_path):
            icon = user.LoadImageW(None, str(self.icon_path), 1, 0, 0, 0x10 | 0x40)   # IMAGE_ICON, from file
        if not icon:
            icon = user.LoadIconW(None, ctypes.c_void_p(32512))                      # IDI_APPLICATION
        data = NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        data.hWnd, data.uID = self.hwnd, 1
        data.uFlags = 0x1 | 0x2 | 0x4                     # NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage, data.hIcon, data.szTip = self.WM_APP_TRAY, icon, TOOLTIP
        self._data = data
        self._add()

    def _add(self):
        if not self._shell.Shell_NotifyIconW(0, self._ctypes.byref(self._data)):          # NIM_ADD
            logging.warning("Symbol im Infobereich konnte nicht angelegt werden.")

    def _remove(self):
        self._shell.Shell_NotifyIconW(2, self._ctypes.byref(self._data))                  # NIM_DELETE

    def _window_proc(self, hwnd, message, wparam, lparam):
        try:
            if message == self.WM_APP_TRAY:
                event = lparam & 0xFFFF
                if event == self.WM_LBUTTONUP:
                    self.on_action(CLICK)
                elif event in (self.WM_RBUTTONUP, self.WM_CONTEXTMENU):
                    self._menu()
                return 0
            if message == self._taskbar_created:            # Explorer restarted: the symbol is gone, add it again
                self._add()
                return 0
            if message == self.WM_CLOSE:
                self._remove()
                self._user.DestroyWindow(hwnd)
                return 0
            if message == self.WM_DESTROY:
                self._user.PostQuitMessage(0)
                return 0
        except Exception:
            logging.exception("Fehler im Symbol des Infobereichs.")
        return self._user.DefWindowProcW(hwnd, message, wparam, lparam)

    def _menu(self):
        user, ctypes, wintypes = self._user, self._ctypes, self._wintypes
        menu = user.CreatePopupMenu()
        checks = self.checks
        for ident, caption, key in MENU:
            if ident == 0:
                user.AppendMenuW(menu, 0x800, 0, None)                                   # MF_SEPARATOR
            else:
                user.AppendMenuW(menu, 0x8 if key and checks.get(key) else 0, ident, caption)   # MF_CHECKED
        point = wintypes.POINT()
        user.GetCursorPos(ctypes.byref(point))
        user.SetForegroundWindow(self.hwnd)               # without it the menu does not close on a click elsewhere
        chosen = user.TrackPopupMenu(menu, 0x100 | 0x2, point.x, point.y, 0, self.hwnd, None)  # RETURNCMD|RIGHTBUTTON
        user.PostMessageW(self.hwnd, self.WM_NULL, 0, 0)
        user.DestroyMenu(menu)
        if chosen in ACTIONS:
            self.on_action(ACTIONS[chosen])
