"""Clipboard / selection / screen helpers for junjisho on Linux (X11 and Wayland; Tk runs on X11 or XWayland).

No global hotkey: a Tk app cannot grab keys on Wayland. The user binds a desktop keyboard shortcut to
`jpdict_app.pyw --lookup-selection`; that command reads the PRIMARY selection (read_selection) and sends it to
the running app (jpdict_ipc). Same public names as jpdict_clip_win, so the app code stays the same.

Inputs:  Tk root (tkinter default root) for clipboard + pointer; wl-paste / wl-copy (Wayland) or xclip / xsel
         (X11) for the selection without a Tk root; xrandr + xprop for monitors and work area (optional);
         GNOME extension junjisho-pointer for the mouse position on Wayland (optional).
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


def _net_workarea():
    """Desktop work area from the window manager (_NET_WORKAREA: screen minus docks / panels), or None."""
    out = _run(["xprop", "-root", "_NET_WORKAREA"]) if shutil.which("xprop") else None
    nums = [int(v) for v in re.findall(r"\d+", (out or "").partition("=")[2])[:4]]
    return (nums[0], nums[1], nums[0] + nums[2], nums[1] + nums[3]) if len(nums) == 4 and nums[2] and nums[3] else None


def monitors():
    """List of (left, top, right, bottom) per monitor (xrandr; else the whole Tk screen), cut to the window
    manager work area (no dock / panel). Cached 5 s."""
    global _mon_cache
    t, mons = _mon_cache
    if mons and time.monotonic() - t < 5:
        return mons
    out = _run(["xrandr", "--listmonitors"]) if shutil.which("xrandr") else None
    mons = [(int(x), int(y), int(x) + int(w), int(y) + int(h))
            for w, h, x, y in _MON_RE.findall(out or "")]
    wa = _net_workarea()
    if wa and mons:
        cut = [(max(l, wa[0]), max(t, wa[1]), min(r, wa[2]), min(b, wa[3])) for l, t, r, b in mons]
        mons = [c if c[0] < c[2] and c[1] < c[3] else m for c, m in zip(cut, mons)]
    if not mons:
        root = _root()
        mons = [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())] if root else [(0, 0, 1920, 1080)]
    _mon_cache = (time.monotonic(), mons)
    return mons


SHELL_POINTER = ["gdbus", "call", "--session", "--dest", "org.gnome.Shell",
                 "--object-path", "/org/joonjlabs/JunjishoPointer",
                 "--method", "org.joonjlabs.JunjishoPointer.GetPointer"]
_PTR_RE = re.compile(r"\((-?\d+), (-?\d+), (\d+), (\d+)\)")


def shell_pointer():
    """GNOME Shell pointer (logical coordinates) + stage size from the junjisho-pointer extension, or None."""
    if not os.environ.get("WAYLAND_DISPLAY") or not shutil.which("gdbus"):
        return None
    m = _PTR_RE.search(_run(SHELL_POINTER, timeout=0.5) or "")
    return tuple(int(v) for v in m.groups()) if m else None


_BTN_RE = re.compile(r"\((-?\d+), (-?\d+), (\d+), (\d+), (true|false)\)")


def pointer_buttons():
    """(x, y, pressed) in X11 coordinates from the junjisho-pointer extension (version 2+), or None.
    pressed = a mouse button is down now, in any window (XWayland does not see clicks in Wayland apps)."""
    root = _root()
    if root is None or not os.environ.get("WAYLAND_DISPLAY") or not shutil.which("gdbus"):
        return None
    cmd = SHELL_POINTER[:-1] + ["org.joonjlabs.JunjishoPointer.GetPointerButtons"]
    m = _BTN_RE.search(_run(cmd, timeout=0.5) or "")
    if not m:
        return None
    x, y, sw, sh = (int(v) for v in m.groups()[:4])
    return (*logical_to_x11(x, y, sw, sh, root.winfo_screenwidth(), root.winfo_screenheight()), m.group(5) == "true")


def logical_to_x11(x, y, stage_w, stage_h, screen_w, screen_h):
    """XWayland (native scaling) uses 1 scale factor for all monitors: X11 = logical x (screen / stage)."""
    if stage_w <= 0 or stage_h <= 0:
        return x, y
    sx, sy = screen_w / stage_w, screen_h / stage_h
    s = sx if abs(sx - sy) <= 0.02 * sx else 1.0
    return round(x * s), round(y * s)


def cursor_pos():
    """Mouse position in X11 (Tk) coordinates. Wayland: from GNOME Shell (extension junjisho-pointer), because
    XWayland knows the pointer only over X11 windows. Else Tk; unknown -> centre of the first monitor."""
    root = _root()
    ptr = shell_pointer()
    if ptr is not None and root is not None:
        return logical_to_x11(*ptr, root.winfo_screenwidth(), root.winfo_screenheight())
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
    """(left, top, right, bottom) of the monitor at point (default: cursor), without docks / panels that the
    window manager reports (_NET_WORKAREA, needs xprop); nearest monitor if outside."""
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
    ptr = shell_pointer()
    out.append(f"GNOME pointer extension: {'OK ' + str(ptr) if ptr else 'not available (Tk pointer used)'}")
    sel = read_selection()
    out.append(f"primary selection read: {'OK' if sel is not None else 'none / not available'}")
    return out
