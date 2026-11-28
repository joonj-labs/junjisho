"""Global hotkey + clipboard helpers for junjisho on Windows (ctypes only, no keyboard hook). Import via jpdict_clip.

Inputs:  hotkey string such as "Ctrl+Alt+D"; callback(text, (x, y)) called from a worker thread.
Outputs: HotkeyListener (copies the current selection with 1 Ctrl+C, restores the previous clipboard text),
         get_text() / set_text() / seq() clipboard helpers, cursor_pos(), work_area((x, y)), on_a_monitor(),
         capture_window_png() (selftest screenshot of 1 window).
Usage:   lst = HotkeyListener("Ctrl+Alt+D", cb); ok = lst.start(); ...; lst.stop()
"""
import collections
import ctypes
import ctypes.wintypes as wt
import threading
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_APP = 0x8000
MOD = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN = 0x11, 0x10, 0x12, 0x5B, 0x5C
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
NAMED_VK = {"space": 0x20, "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
            "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B}
# ranked candidates (PLAN.md section 2.3, S11a); first = default (D15); Ctrl+Shift+D replaces Ctrl+Shift+Alt+J (D36)
HOTKEY_CANDIDATES = ["Ctrl+Alt+D", "Ctrl+Shift+D", "Ctrl+Alt+Space"]

user32.OpenClipboard.argtypes = [wt.HWND]
user32.GetClipboardData.restype = wt.HANDLE
user32.GetClipboardData.argtypes = [wt.UINT]
user32.SetClipboardData.restype = wt.HANDLE
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.GetClipboardSequenceNumber.restype = wt.DWORD
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.MonitorFromPoint.restype = wt.HANDLE
user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
kernel32.GlobalFree.argtypes = [wt.HGLOBAL]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _IU(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _IU)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def seq():
    return user32.GetClipboardSequenceNumber()


def _open(retries=20):
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def get_text():
    """Clipboard text, or None (no text / clipboard busy)."""
    if not _open():
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_text(text):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    if not _open():
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            kernel32.GlobalFree(h)
            return False
        return True
    finally:
        user32.CloseClipboard()


def cursor_pos():
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def work_area(point=None):
    """(left, top, right, bottom) of the work area of the monitor at point (default: cursor)."""
    x, y = point or cursor_pos()
    hmon = user32.MonitorFromPoint(wt.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
    r = mi.rcWork
    return r.left, r.top, r.right, r.bottom


def on_a_monitor(x, y):
    """True if (x, y) is on a connected monitor (saved window positions can point to a removed monitor)."""
    return bool(user32.MonitorFromPoint(wt.POINT(x, y), 0))  # MONITOR_DEFAULTTONULL


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def capture_window_png(hwnd, path):
    """Save 1 window as PNG with PrintWindow (only that window; no screen grab, no keys). Return (w, h)."""
    import struct
    import zlib
    gdi32 = ctypes.WinDLL("gdi32")
    user32.GetWindowDC.restype = wt.HDC
    user32.GetWindowDC.argtypes = [wt.HWND]
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wt.HDC]
    r = wt.RECT()
    user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        user32.PrintWindow(hwnd, mdc, 2)          # PW_RENDERFULLCONTENT
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)
    bgra = buf.raw
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    raw = b"".join(b"\x00" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return w, h


def _key(vk, up=False):
    return INPUT(INPUT_KEYBOARD, _IU(ki=KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, 0)))


def send_ctrl_c():
    seqs = (INPUT * 4)(_key(VK_CONTROL), _key(0x43), _key(0x43, True), _key(VK_CONTROL, True))
    return user32.SendInput(4, seqs, ctypes.sizeof(INPUT))


def parse_hotkey(text):
    """'Ctrl+Alt+D' -> (modifiers, vk). Raise ValueError if not valid."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(text)
    mods = 0
    for p in parts[:-1]:
        mods |= MOD[{"control": "ctrl"}.get(p, p)]
    k = parts[-1]
    if k in NAMED_VK:
        vk = NAMED_VK[k]
    elif len(k) == 1 and k.isalnum():
        vk = ord(k.upper())
    else:
        raise ValueError(text)
    return mods, vk


def copy_selection(timeout=0.5):
    """Copy the selection of the foreground app with 1 Ctrl+C. Return (text or None, previous text)."""
    # wait until the user releases the hotkey keys (else the app gets Ctrl+Alt+C)
    t_end = time.time() + 1.0
    while time.time() < t_end and any(user32.GetAsyncKeyState(k) & 0x8000
                                       for k in (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN)):
        time.sleep(0.01)
    prev = get_text()
    before = seq()
    send_ctrl_c()
    t_end = time.time() + timeout
    while time.time() < t_end and seq() == before:
        time.sleep(0.01)
    if seq() == before:
        return None, prev          # nothing selected (or app does not copy)
    time.sleep(0.03)               # some apps write several formats
    return get_text(), prev


class HotkeyListener:
    """RegisterHotKey on its own thread + message loop. callback(text, (x, y)) runs on that thread."""

    HOTKEY_ID = 0xB001

    def __init__(self, hotkey, callback, restore_clipboard=True):
        self.hotkey = hotkey
        self.callback = callback
        self.restore = restore_clipboard
        self.own_seqs = collections.deque(maxlen=20)  # clipboard changes made by this app (auto-lookup skips)
        self.busy = threading.Event()                 # set while the hotkey copy runs (auto-lookup waits)
        self._thread = None
        self._tid = None
        self._ready = threading.Event()
        self.ok = False
        self.error = ""

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(2)
        return self.ok

    def stop(self):
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        if self._thread:
            self._thread.join(2)

    def _run(self):
        self._tid = kernel32.GetCurrentThreadId()
        try:
            mods, vk = parse_hotkey(self.hotkey)
        except (ValueError, KeyError):
            self.error = f"Hotkey {self.hotkey} is not valid"
            self._ready.set()
            return
        self.ok = bool(user32.RegisterHotKey(None, self.HOTKEY_ID, mods | MOD_NOREPEAT, vk))
        if not self.ok:
            self.error = f"Hotkey {self.hotkey} is in use by another app"
            self._ready.set()
            return
        self._ready.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                    self._on_hotkey()
        finally:
            self.unregistered = bool(user32.UnregisterHotKey(None, self.HOTKEY_ID))

    def _on_hotkey(self):
        self.busy.set()
        try:
            pos = cursor_pos()
            text, prev = copy_selection()
            self.own_seqs.append(seq())
            if text is not None and self.restore and prev is not None and prev != text:
                set_text(prev)
                self.own_seqs.append(seq())
        finally:
            self.busy.clear()
        self.callback(text, pos)


def register_first_free(callback, preferred=None):
    """Try preferred, then the ranked candidates. Return (listener or None, messages)."""
    msgs = []
    for hk in dict.fromkeys([preferred] + HOTKEY_CANDIDATES if preferred else HOTKEY_CANDIDATES):
        lst = HotkeyListener(hk, callback)
        if lst.start():
            return lst, msgs
        msgs.append(lst.error)
    return None, msgs


def selftest():
    """Register / unregister each candidate; clipboard set / get round trip. Return list of result lines."""
    out = []
    old = get_text()
    ok = set_text("テスト 天気") and get_text() == "テスト 天気"
    out.append(f"clipboard round trip: {'OK' if ok else 'FAIL'}")
    if old is not None:
        set_text(old)
    for hk in HOTKEY_CANDIDATES:
        lst = HotkeyListener(hk, lambda *a: None)
        r = lst.start()
        lst.stop()
        out.append(f"{hk}: register {'OK' if r else 'FAIL (' + lst.error + ')'}, "
                   f"unregister {'OK' if getattr(lst, 'unregistered', False) else '-'}")
    return out


if __name__ == "__main__":
    print("\n".join(selftest()))
