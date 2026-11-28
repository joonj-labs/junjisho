"""Clipboard / selection / screen helpers for junjisho on Linux (X11 and Wayland; Tk runs on X11 or XWayland).

No global hotkey: a Tk app cannot grab keys on Wayland. The user binds a desktop keyboard shortcut to
`jpdict_app.pyw --lookup-selection`; that command reads the PRIMARY selection (read_selection) and sends it to
the running app (jpdict_ipc). Same public names as jpdict_clip_win, so the app code stays the same.

Inputs:  Tk root (tkinter default root) for clipboard + pointer; wl-paste / wl-copy (Wayland) or xclip / xsel
         (X11) for the selection without a Tk root; xrandr for monitor rectangles (optional).
Outputs: read_selection(), get_text() / set_text(), cursor_pos(), work_area(), on_a_monitor(), monitors().
Usage:   import jpdict_clip as clip  (dispatches here on Linux)
"""
import os
import re
import shutil
import subprocess
import time
import tkinter

GLOBAL_HOTKEY = False
# suggested key for the desktop shortcut; the app does not register it itself
HOTKEY_CANDIDATES = ["Ctrl+Shift+D"]   # Ubuntu GNOME uses Ctrl+Alt+D (show desktop)
_MON_RE = re.compile(r"(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)")
_mon_cache = (0.0, [])


def _root():
    return getattr(tkinter, "_default_root", None)


def _run(cmd, data=None, timeout=2):
    try:
        r = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def _put(cmd, data, timeout=2):
    """Run a clipboard setter. wl-copy / xclip stay in the background as the owner: no output pipes."""
    try:
        return subprocess.run(cmd, input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=timeout).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY")) and shutil.which("wl-paste") is not None


def read_selection():
    """Text of the PRIMARY selection (the text the user selected in any app), or None."""
    if _wayland():
        return _run(["wl-paste", "--primary", "--no-newline", "--type", "text"])
    if shutil.which("xclip"):
        return _run(["xclip", "-o", "-selection", "primary"])
    if shutil.which("xsel"):
        return _run(["xsel", "-o", "-p"])
    root = _root()
    if root is not None:
        try:
            return root.selection_get(selection="PRIMARY")
        except tkinter.TclError:
            return None
    return None


def seq():
    """Clipboard change counter: not available on Linux (Windows only); constant."""
    return 0


def get_text():
    """Clipboard text, or None."""
    root = _root()
    if root is not None:
        try:
            return root.clipboard_get()
        except tkinter.TclError:
            return None
    if _wayland():
        return _run(["wl-paste", "--no-newline", "--type", "text"])
    if shutil.which("xclip"):
        return _run(["xclip", "-o", "-selection", "clipboard"])
    return None


def set_text(text):
    root = _root()
    if root is not None:
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update_idletasks()
        return True
    if _wayland() and shutil.which("wl-copy"):
        return _put(["wl-copy"], text.encode("utf-8"))
    if shutil.which("xclip"):
        return _put(["xclip", "-i", "-selection", "clipboard"], text.encode("utf-8"))
    return False


def monitors():
    """List of (left, top, right, bottom) per monitor (xrandr; else the whole Tk screen). Cached 5 s."""
    global _mon_cache
    t, mons = _mon_cache
    if mons and time.monotonic() - t < 5:
        return mons
    out = _run(["xrandr", "--listmonitors"]) if shutil.which("xrandr") else None
    mons = [(int(x), int(y), int(x) + int(w), int(y) + int(h))
            for w, h, x, y in _MON_RE.findall(out or "")]
    if not mons:
        root = _root()
        mons = [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())] if root else [(0, 0, 1920, 1080)]
    _mon_cache = (time.monotonic(), mons)
    return mons


def cursor_pos():
    """Mouse position from Tk. On Wayland, XWayland knows the pointer only over X11 windows: the value can be
    the last position over a junjisho window. Unknown -> centre of the first monitor."""
    root = _root()
    if root is not None:
        x, y = root.winfo_pointerxy()
        if x >= 0 and y >= 0:
            return x, y
    l, t, r, b = monitors()[0]
    return (l + r) // 2, (t + b) // 2


def _dist(m, x, y):
    l, t, r, b = m
    return max(l - x, 0, x - r + 1) + max(t - y, 0, y - b + 1)


def work_area(point=None):
    """(left, top, right, bottom) of the monitor at point (default: cursor); nearest monitor if outside.
    Panels (top bar, dock) are not subtracted: the window manager keeps windows clear of them."""
    x, y = point or cursor_pos()
    return min(monitors(), key=lambda m: _dist(m, x, y))


def on_a_monitor(x, y):
    return any(_dist(m, x, y) == 0 for m in monitors())


def capture_window_png(hwnd, path):
    """Window screenshot for the selftest: Windows only. Return None (skipped)."""
    return None


class HotkeyListener:
    """No global hotkey on Linux (see module docstring). start() returns False."""

    def __init__(self, hotkey, callback, restore_clipboard=True):
        self.hotkey, self.callback = hotkey, callback
        self.ok = False
        self.error = "A global hotkey is not available on Linux. Use a desktop keyboard shortcut."

    def start(self):
        return False

    def stop(self):
        pass


def register_first_free(callback, preferred=None):
    return None, [HotkeyListener(preferred, callback).error]


def selftest():
    out = [f"session: {'Wayland' if os.environ.get('WAYLAND_DISPLAY') else 'X11'}",
           f"monitors: {monitors()}"]
    old = get_text()
    ok = set_text("テスト 天気") and get_text() == "テスト 天気"
    out.append(f"clipboard round trip: {'OK' if ok else 'FAIL'}")
    if old is not None:
        set_text(old)
    sel = read_selection()
    out.append(f"primary selection read: {'OK' if sel is not None else 'none / not available'}")
    return out
