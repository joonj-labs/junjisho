"""junjisho: offline Japanese dictionary (side window + hotkey popup, Tkinter, no LLM). Windows + Linux.

Inputs:  data/dict.sqlite, jpdict_settings.json (created on first change), assets/junjisho.ico + icon PNGs,
         selected text via hotkey (Windows) or desktop shortcut + PRIMARY selection (Linux).
Outputs: popup near the mouse cursor and / or side window (word strip + details + example sentences).
         Windows: tray icon; close button = hide to tray. Linux: no tray; close button = hide (start junjisho
         again to open the window).
         Settings saved on each change. Start at sign-in: Windows Startup\\junjisho.lnk,
         Linux ~/.config/autostart/junjisho.desktop (made / removed in Settings).
Usage:   python jpdict_app.pyw  (Windows: pythonw or double-click)  |  --minimized  (start hidden: tray on Windows)
         --startup  (sign-in start: hidden if Settings > Start hidden is on)
         --selftest  (writes check/ log (+ window screenshots on Windows), exits; Windows: registers hotkeys while
         it runs: do not start junjisho at the same time)
         Linux only: --lookup-selection  (bind to a desktop keyboard shortcut: looks up the selected text),
         --install-launcher  (app menu entry), --install-gnome-extension  (popup at the mouse on GNOME Wayland),
         --install-shortcut [KEY]  (GNOME keyboard shortcut, default Ctrl+Shift+D)
"""
import time

T_START = time.perf_counter()

import ctypes
import datetime
import json
import os
import pathlib
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox

WIN = sys.platform == "win32"
if WIN:
    import winreg

try:   # per-monitor DPI (v2): cursor + window coords stay correct on monitors with different scale
    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
except (AttributeError, OSError):
    pass
APP_ID = "junjisho"   # taskbar app ID: own button + junjisho icon (not pythonw.exe); same ID on the .lnk files
try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
except (AttributeError, OSError):
    pass

import jpdict_clip as clip

if WIN:
    import jpdict_tray as tray
else:
    tray = None
    import jpdict_ipc as ipc
    if __name__ == "__main__" and "--lookup-selection" in sys.argv:
        # fast path (before the dictionary import): give the selection to the running copy, then exit
        LOOKUP_TEXT = clip.read_selection()
        if ipc.send({"cmd": "lookup", "text": LOOKUP_TEXT}):
            sys.exit(0)
from jpdict_lookup import Dictionary, kata_to_hira, pitch_pattern

HERE = pathlib.Path(__file__).resolve().parent
SETTINGS = HERE / "jpdict_settings.json"
ICO = HERE / "assets" / "junjisho.ico"
ICON_SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256]
UI_SCALES = [1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0]   # assets\ui PNGs from SVG (jpdict_icon.py)
DEFAULTS = {"hotkey": clip.HOTKEY_CANDIDATES[0], "show_popup": True, "show_side": False, "side_front": False,
            "topmost": False, "geometry": None, "update_days": 30,
            "theme": "system", "start_hidden": True, "check_update": True, "auto_update": False, "text_scale": 1.0,
            "close_hint": True}     # Linux: explain once that the close button hides the window
THEME_MODES = {"system": "System", "light": "Light", "dark": "Dark"}
TEXT_SCALES = [1.0, 1.25, 1.5, 1.75]     # Settings > Window > Text size (x desktop scale)
FONT_MULT = 1.0     # Linux: Xft sizes fonts from Xft.dpi and ignores tk scaling, so Text size multiplies the points
TITLE = "junjisho"
MUTEX = "Local\\junjisho"
if WIN:
    AUTOSTART = pathlib.Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/junjisho.lnk"
else:
    AUTOSTART = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / \
        "autostart" / "junjisho.desktop"
OS_NAME = "Windows" if WIN else "your desktop"
EVENTS = queue.Queue()     # app events: hotkey / tray / IPC threads put, Tk thread polls
SERVER = None              # Linux: jpdict_ipc.Server (single instance + --lookup-selection)
JP_RE = re.compile(r"[぀-ヿ一-鿿㐀-䶿]")
GEOM_RE = re.compile(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$")
FONT = "Yu Gothic UI"     # Windows; Linux: pick_font() chooses an installed CJK font
LINUX_FONTS = ["Noto Sans CJK JP", "Noto Sans JP", "Source Han Sans JP", "IPAexGothic", "IPAGothic",
               "TakaoPGothic", "VL Gothic"]
CC_BY_SA = "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)"
ABOUT = (
    "junjisho (offline Japanese dictionary, no AI)\n\n"
    "Data sources:\n"
    "- JMdict and KANJIDIC2: uses JMdict and KANJIDIC2 files of the Electronic Dictionary Research and "
    "Development Group (EDRDG), used in conformance with the Group's licence "
    f"(https://www.edrdg.org/edrdg/licence.html). Licence: {CC_BY_SA}.\n"
    "- Pitch accent (Kanjium, https://github.com/mifunetoshiro/kanjium): \"The pitch accent notation, verb "
    "particle data, phonetics, homonyms and other additions or modifications to EDICT, KANJIDIC or KRADFILE "
    "were provided by Uros O. through his free database.\" Licence: CC BY-SA 4.0 "
    "(https://github.com/mifunetoshiro/kanjium/blob/master/LICENSE.txt).\n"
    "- Example sentences: Tatoeba (https://tatoeba.org), via the EDRDG Tanaka Corpus file. "
    "Licence: CC BY 2.0 FR (https://tatoeba.org/en/terms_of_use).\n"
    "- Parser: MeCab via fugashi, with UniDic 2.1.2 (unidic-lite, UniDic Consortium, BSD licence).\n"
    "- UI icons: Feather (https://feathericons.com), Copyright (c) 2013-2023 Cole Bemis, MIT licence.\n"
)
MAX_HOTKEY_EN = 3        # hotkey on English: only short selections (a word or short term, not sentences)
NO_TEXT = "The selection has no Japanese text and is not a short English term (1 to 3 words)."
WARN_BOTH_OFF ="⚠ junjisho cannot show the hotkey result. Set the popup or the side window to on."
# light + flat: grey background + outlines, olive accents (CP3 rounds 2 + 3).
# dark: same roles; "olive_dark" = strong accent (lighter olive on dark grey). Icon colours: jpdict_icon.py _set().
THEMES = {
    "light": {"bg": "#F5F5F5", "card": "#FFFFFF", "fg": "#2B2B2B", "muted": "#767676", "olive": "#6B7A2E",
              "olive_dark": "#4A5520", "particle": "#EFEFEF", "soft": "#EDEDED", "chip": "#E6E6E6",
              "border": "#DCDCDC", "hover": "#E2E2E2", "warn": "#B5541C", "on_olive": "#FFFFFF", "thumb": "#C8C8C8"},
    "dark": {"bg": "#1E1F1C", "card": "#2A2B27", "fg": "#E6E6E3", "muted": "#9C9C96", "olive": "#A3B35A",
             "olive_dark": "#C5D17F", "particle": "#33342F", "soft": "#383934", "chip": "#3A3B36",
             "border": "#41423C", "hover": "#45463F", "warn": "#E39A62", "on_olive": "#1E1F1C", "thumb": "#55564F"},
}
C = dict(THEMES["light"])


def system_dark():
    """Windows app mode (Settings > Personalization > Colours); Linux: GNOME colour scheme or GTK_THEME.
    Unknown = light."""
    if not WIN:
        if ":dark" in os.environ.get("GTK_THEME", "").lower():
            return True
        try:
            r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                               capture_output=True, text=True, timeout=2)
            return "dark" in r.stdout
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def linux_dpi(root):
    """Linux: set Tk scaling from Xft.dpi (the desktop's text scale). Tk otherwise takes the DPI from the X screen
    size in mm, which XWayland can report as 96 DPI on a HiDPI display (all text half size)."""
    try:
        out = subprocess.run(["xrdb", "-query"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return
    m = re.search(r"^Xft\.dpi:\s*([\d.]+)", out, re.M)
    if m and 48 <= float(m.group(1)) <= 480:
        root.tk.call("tk", "scaling", float(m.group(1)) / 72.0)


def fsize(points):
    """Font size in points x Text size (Linux; on Windows tk scaling already scales the fonts)."""
    return max(1, round(points * FONT_MULT))


def set_text_scale(root, base_scaling, v):
    """Text size v: tk scaling (window sizes, icons; Windows fonts) + FONT_MULT (Linux Xft fonts)."""
    global FONT_MULT
    root.tk.call("tk", "scaling", base_scaling * v)
    FONT_MULT = 1.0 if WIN else v


def pick_font(root):
    """Linux: first installed CJK font of LINUX_FONTS (Tk default font if none). Windows: keep Yu Gothic UI."""
    global FONT
    if not WIN:
        linux_dpi(root)
        fams = set(tkfont.families(root))
        FONT = next((f for f in LINUX_FONTS if f in fams), "TkDefaultFont")


def set_autostart(on):
    """Make or remove the sign-in start entry. Windows: Startup\\junjisho.lnk (WScript.Shell via PowerShell, no
    window; app ID by jpdict_appid.ps1). Linux: ~/.config/autostart/junjisho.desktop. Raise OSError on failure."""
    if not on:
        AUTOSTART.unlink(missing_ok=True)
        return
    if not WIN:
        import jpdict_linux_setup
        jpdict_linux_setup.write_desktop_entry(AUTOSTART, "--startup")
        return
    ps = ("$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:JS_LNK); $l.TargetPath = $env:JS_EXE; "
          "$l.Arguments = '\"' + $env:JS_APP + '\" --startup'; $l.WorkingDirectory = $env:JS_DIR; "
          "$l.IconLocation = $env:JS_ICO + ',0'; $l.Save(); "
          "& $env:JS_APPID -Lnk $env:JS_LNK -Id $env:JS_ID")
    env = dict(os.environ, JS_LNK=str(AUTOSTART), JS_EXE=str(pathlib.Path(sys.executable).with_name("pythonw.exe")),
               JS_APP=str(HERE / "jpdict_app.pyw"), JS_DIR=str(HERE), JS_ICO=str(ICO),
               JS_APPID=str(HERE / "jpdict_appid.ps1"), JS_ID=APP_ID)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps], env=env,
                       capture_output=True, text=True, timeout=30, creationflags=0x08000000)   # CREATE_NO_WINDOW
    if r.returncode or not AUTOSTART.exists():
        raise OSError(r.stderr.strip() or "shortcut not made")


def kun_text(k):
    """KANJIDIC kun reading: dot marks the okurigana -> はか.る = はか(る)."""
    stem, _, oku = k.partition(".")
    return f"{stem}({oku})" if oku else k


def load_settings():
    s = dict(DEFAULTS)
    try:
        saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    if saved.get("display") in ("popup", "side"):      # S21 file: 1 display mode -> 2 toggles
        saved.setdefault("show_popup", saved["display"] == "popup")
        saved.setdefault("show_side", saved["display"] == "side")
    for k, v in saved.items():                          # keep only known keys with the default's type
        if k in DEFAULTS and (DEFAULTS[k] is None or type(v) is type(DEFAULTS[k])):
            s[k] = v
    if s["hotkey"] not in clip.HOTKEY_CANDIDATES:
        s["hotkey"] = DEFAULTS["hotkey"]
    if s["theme"] not in THEME_MODES:
        s["theme"] = DEFAULTS["theme"]
    if s["text_scale"] not in TEXT_SCALES:
        s["text_scale"] = DEFAULTS["text_scale"]
    return s


def _ipc_message(msg):
    """Linux IPC thread -> app event queue (pos None = use the mouse position at show time)."""
    if msg["cmd"] == "lookup":
        EVENTS.put(("hotkey", msg.get("text"), None))
    else:
        EVENTS.put(("tray", "open", None))


def another_copy_runs():
    """Single instance: if junjisho runs already, ask it to open its window. Return True if it runs.
    Linux: the first copy listens on a Unix socket (jpdict_ipc)."""
    global SERVER
    if not WIN:
        SERVER = ipc.Server(_ipc_message)
        if SERVER.start():
            return False
        ipc.send({"cmd": "open"})
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    another_copy_runs.handle = k32.CreateMutexW(None, False, MUTEX)      # keep handle for process life
    if ctypes.get_last_error() != 183:                 # ERROR_ALREADY_EXISTS
        return False
    tray.ask_running_copy_to_open()
    return True


def dwm_style(hwnd, border=None, caption=None, text=None, dark=False):
    """Windows 11: round corners + border / title bar colours (no effect on older Windows)."""
    try:
        dwm = ctypes.windll.dwmapi
        h = ctypes.c_void_p(hwnd)
        dwm.DwmSetWindowAttribute(h, 33, ctypes.byref(ctypes.c_int(2)), 4)          # corner = round
        dwm.DwmSetWindowAttribute(h, 20, ctypes.byref(ctypes.c_int(int(dark))), 4)  # dark title bar buttons
        for attr, col in ((34, border), (35, caption), (36, text)):
            if col:
                ref = ctypes.c_uint(int(col[5:7] + col[3:5] + col[1:3], 16))        # COLORREF = 0x00BBGGRR
                dwm.DwmSetWindowAttribute(h, attr, ctypes.byref(ref), 4)
    except (AttributeError, OSError):
        pass


_CORNERS = {}


def _rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _corner(cv, r, which, fill, bg, outline):
    """Anti-aliased r x r corner image (4 x 4 samples per pixel), blended on the known background colour."""
    key = (r, which, fill, bg, outline)
    if key in _CORNERS:
        return _CORNERS[key]
    cx = r if which in ("tl", "bl") else 0
    cy = r if which in ("tl", "tr") else 0
    f, b, o = _rgb(fill), _rgb(bg), _rgb(outline or fill)
    rows = []
    for j in range(r):
        row = []
        for i in range(r):
            nf = no = 0
            for sj in range(4):
                for si in range(4):
                    d = ((i + (si + 0.5) / 4 - cx) ** 2 + (j + (sj + 0.5) / 4 - cy) ** 2) ** 0.5
                    if d <= r - 1:
                        nf += 1
                    elif d <= r:
                        no += 1
            nb = 16 - nf - no
            row.append("#%02x%02x%02x" % tuple(round((f[k] * nf + o[k] * no + b[k] * nb) / 16) for k in range(3)))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=cv, width=r, height=r)
    img.put(" ".join(rows))
    _CORNERS[key] = img
    return img


def set_window_icon(hwnd):
    """Title bar + Alt+Tab icon from the .ico (WM_SETICON; Tk sets only the class icon)."""
    try:
        u32 = ctypes.windll.user32
        u32.LoadImageW.restype = ctypes.c_void_p
        u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_uint]
        u32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
        for kind, metric in ((0, 49), (1, 11)):            # ICON_SMALL / SM_CXSMICON, ICON_BIG / SM_CXICON
            size = u32.GetSystemMetrics(metric)
            h = u32.LoadImageW(None, str(ICO), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u32.SendMessageW(ctypes.c_void_p(hwnd), 0x80, kind, ctypes.c_void_p(h))   # WM_SETICON
    except (AttributeError, OSError):
        pass


def round_rect(cv, x1, y1, x2, y2, r, fill, bg, outline=None, tags=()):
    """Smooth round rectangle on a canvas: 4 anti-aliased corner images + flat rectangles (Tk polygons are
    not anti-aliased). Covers pixels x1 .. x2-1, y1 .. y2-1. Outline = 1 px."""
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    r = int(max(1, min(r, (x2 - x1) // 2, (y2 - y1) // 2)))
    kw = {"width": 0, "fill": fill, "tags": tags}
    cv.create_rectangle(x1 + r, y1, x2 - r, y2, **kw)
    cv.create_rectangle(x1, y1 + r, x2, y2 - r, **kw)
    if outline:
        for line in ((x1 + r, y1, x2 - r, y1), (x1 + r, y2 - 1, x2 - r, y2 - 1),
                     (x1, y1 + r, x1, y2 - r), (x2 - 1, y1 + r, x2 - 1, y2 - r)):
            cv.create_line(*line, fill=outline, width=1, tags=tags)
    for which, x, y in (("tl", x1, y1), ("tr", x2 - r, y1), ("bl", x1, y2 - r), ("br", x2 - r, y2 - r)):
        cv.create_image(x, y, image=_corner(cv, r, which, fill, bg, outline), anchor="nw", tags=tags)


class Pill(tk.Canvas):
    """Round flat button. kind: solid (olive), soft (light grey), seg (segment, selected = solid)."""

    def __init__(self, parent, text, command, font, px, kind="soft", bg=None, padx=28, pady=12):
        self.font, self.px, self.kind, self.command = font, px, kind, command
        self.text, self.enabled, self.selected, self.hover = text, True, False, False
        w = font.measure(text) + px(padx)
        h = font.metrics("linespace") + px(pady)
        super().__init__(parent, width=w, height=h, bg=bg or C["bg"], highlightthickness=0, cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Button-1>", lambda e: self.enabled and self.command and self.command())
        self._draw()

    def _set_hover(self, on):
        self.hover = on
        self._draw()

    def set_enabled(self, on):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self._draw()

    def set_selected(self, on):
        self.selected = on
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = int(self["width"]), int(self["height"])
        solid = self.kind == "solid" or (self.kind == "seg" and self.selected)
        if not self.enabled:
            fill, fg = C["particle"], C["muted"]
        elif solid:
            fill, fg = (C["olive_dark"] if self.hover else C["olive"]), C["on_olive"]
        else:
            fill, fg = (C["hover"] if self.hover else C["soft"]), C["olive_dark"]
        round_rect(self, 0, 0, w, h, h / 2, fill, self["bg"])
        self.create_text(w / 2, h / 2, text=self.text, font=self.font, fill=fg)


class Switch(tk.Label):
    """Tomoshi-style on / off switch bound to a BooleanVar (SVG-rendered images, sharp at each screen scale)."""

    def __init__(self, parent, var, command, img_on, img_off, bg):
        self.var, self.command, self.imgs = var, command, (img_off, img_on)
        super().__init__(parent, image=self.imgs[var.get()], bg=bg, bd=0, cursor="hand2")
        self.bind("<Button-1>", self._click)
        var.trace_add("write", lambda *a: self.configure(image=self.imgs[self.var.get()]))

    def _click(self, e):
        self.var.set(not self.var.get())
        self.command()


class RoundBox(tk.Canvas):
    """Round card with 1 child widget inside (flat, light border)."""

    def __init__(self, parent, px, fill=None, outline=None, radius=14, pad=8, outer=None, **kw):
        self.px, self.fill, self.outline = px, fill or C["card"], outline or C["border"]
        self.r, self.pad, self.win = px(radius), px(pad), None
        kw.setdefault("width", 1)                       # width comes from pack / window, not from the canvas
        super().__init__(parent, bg=outer or C["bg"], highlightthickness=0, **kw)
        self.bind("<Configure>", lambda e: self._draw())

    def put(self, widget):
        self.win = self.create_window(self.pad, self.pad, window=widget, anchor="nw")
        return widget

    def fit(self):
        """Height = child height (for cards with a Frame of rows)."""
        self.update_idletasks()
        child = self.nametowidget(self.itemcget(self.win, "window"))
        self.configure(height=child.winfo_reqheight() + 2 * self.pad)

    def _draw(self):
        self.delete("bg")
        w, h = self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 0, w, h, self.r, self.fill, self["bg"], outline=self.outline, tags=("bg",))
        self.tag_lower("bg")
        if self.win:
            self.itemconfigure(self.win, width=max(w - 2 * self.pad, 1), height=max(h - 2 * self.pad, 1))


class OverlayBar(tk.Canvas):
    """Thin scroll bar on the right edge of a canvas. Shows only if the mouse is near the right edge, while
    scrolling (1 s) or while dragging; wider + darker under the mouse. Click on the track = jump there."""

    def __init__(self, parent, target, px):
        super().__init__(parent, width=px(12), bg=C["bg"], highlightthickness=0)
        self.target, self.px = target, px
        self.first, self.last, self.until = 0.0, 1.0, 0.0
        self.shown = self.hover = False
        self.drag = None
        target.configure(yscrollcommand=self.set)
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", lambda e: self.drag is not None and self._move_to(e.y - self.drag))
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._draw()

    def flash(self):
        self.until = time.monotonic() + 1.0

    def update_state(self, near, over):
        shown = self.last - self.first < 0.999 and (near or self.drag is not None or time.monotonic() < self.until)
        if (shown, over) != (self.shown, self.hover):
            self.shown, self.hover = shown, over
            self._draw()

    def _track(self):
        pad = self.px(3)
        return pad, max(self.winfo_height() - 2 * pad, 1)

    def _thumb(self):
        pad, h = self._track()
        y1, y2 = pad + self.first * h, pad + self.last * h
        short = self.px(28) - (y2 - y1)
        if short > 0:                                    # minimum thumb length
            y1, y2 = max(pad, y1 - short / 2), min(pad + h, y2 + short / 2)
        return y1, y2

    def _move_to(self, y_top):
        pad, h = self._track()
        self.target.yview_moveto((y_top - pad) / h)

    def _press(self, e):
        y1, y2 = self._thumb()
        if not (y1 <= e.y <= y2):                       # track: centre the thumb on the click
            self._move_to(e.y - (y2 - y1) / 2)
            y1, y2 = self._thumb()
        self.drag = e.y - y1

    def _draw(self):
        self.delete("all")
        if not self.shown:
            return
        active = self.hover or self.drag is not None
        w = self.px(8 if active else 4)
        x2 = self.winfo_width() - self.px(3)
        y1, y2 = self._thumb()
        round_rect(self, x2 - w, y1, x2, y2, w / 2, C["muted"] if active else C["thumb"], C["bg"])


def draw_pitch(parent, reading, n, size=11, bg=None):
    """Canvas with the kana, a line over the high morae and a short down tick at the pitch drop."""
    f = tkfont.Font(family=FONT, size=fsize(size))
    pat = pitch_pattern(reading, n)
    pad, top = 2, 3
    em = abs(f.actual("size")) * parent.winfo_fpixels("1p")
    gap = max(0, round(f.metrics("ascent") - 0.9 * em))   # empty font space above the kana glyphs
    text_y = top + 3 - gap                                 # pitch line 3 px above the glyphs (CP3)
    tick = max(4, round(em / 3))
    widths = [f.measure(m) for m, _ in pat]
    w = sum(widths) + pad * 2 + 8
    h = text_y + f.metrics("linespace") + 1
    cv = tk.Canvas(parent, width=w, height=h, bg=bg or C["card"], highlightthickness=0)
    x = pad
    for i, ((m, high), mw) in enumerate(zip(pat, widths)):
        cv.create_text(x, text_y, text=m, anchor="nw", font=f, fill=C["fg"])
        if high:
            cv.create_line(x, top, x + mw, top, fill=C["olive"], width=2)
            if i + 1 < len(pat) and not pat[i + 1][1]:
                cv.create_line(x + mw, top, x + mw, top + tick, fill=C["olive"], width=2)
        x += mw
    if n != 0 and n == len(pat):        # odaka: drop after the last mora (on the particle)
        cv.create_line(x, top, x + 6, top, fill=C["olive"], width=2)
        cv.create_line(x + 6, top, x + 6, top + tick, fill=C["olive"], width=2)
    elif n == 0:                         # heiban: stays high on the particle
        cv.create_line(x, top, x + 6, top, fill=C["olive"], width=2)
    return cv


class App(tk.Tk):
    def __init__(self, selftest=False):
        if WIN:
            super().__init__()
        else:
            super().__init__(className="junjisho")    # WM_CLASS: matches StartupWMClass of the .desktop files
        pick_font(self)
        self.selftest = selftest
        self.s = load_settings()
        self.base_scaling = float(self.tk.call("tk", "scaling"))        # desktop DPI / 72
        set_text_scale(self, self.base_scaling, self.s["text_scale"])
        self.dark = self._want_dark()
        C.update(THEMES["dark" if self.dark else "light"])
        self.title(TITLE)
        self.configure(bg=C["bg"])
        self.scale = self.winfo_fpixels("1p") * 0.75           # 1.0 at 96 dpi, 1.5 at 144 dpi
        self.autostart = AUTOSTART.exists()
        self.check_msg = "The check for new data is off." if not self.s["check_update"] else "Not checked yet."
        self.checking = False
        self.theme_t = time.monotonic()
        self.q = EVENTS
        self.words = []
        self.sel = None
        self.popup = None
        self.hotkey = None
        self.tray = None
        self.updating = False
        self.alive = True
        self.last_ms = self.last_ex_ms = 0.0
        self.last_seq = clip.seq()
        self.icons = {}
        self.dict = Dictionary()
        self._set_app_icon()
        self._build_ui()
        self._set_min_size()
        self._place_side_window()
        self.attributes("-topmost", self.s["topmost"])
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<Button-1>", lambda e: self.close_popup(), add="+")
        self.update_idletasks()
        self._style_frame()
        set_window_icon(int(self.wm_frame(), 16))
        self._start_hotkey()
        self._start_tray()
        self._update_warning()
        self._check_data_age()
        if self.s["check_update"] and not selftest:
            self.after(3000, self.check_server)
        self.after(50, self._poll)
        self.startup_s = time.perf_counter() - T_START

    def px(self, n):
        return max(1, round(n * self.scale))

    def icon(self, size):
        """App icon PhotoImage near size (logical px, DPI scaled)."""
        want = self.px(size)
        s = next((x for x in ICON_SIZES if x >= want), ICON_SIZES[-1])
        if s not in self.icons:
            self.icons[s] = tk.PhotoImage(file=str(HERE / "assets" / f"junjisho icon {s}.png"))
        return self.icons[s]

    def ui_img(self, name):
        """UI icon PNG rendered from SVG at the scale nearest to this screen (assets\\ui)."""
        sc = min(UI_SCALES, key=lambda x: abs(x - self.scale))
        name = ("dark " if self.dark else "") + name
        key = (name, sc)
        if key not in self.icons:
            self.icons[key] = tk.PhotoImage(file=str(HERE / "assets" / "ui" / f"{name} {sc:g}.png"))
        return self.icons[key]

    def _set_app_icon(self):
        try:
            self.iconbitmap(default=str(ICO))      # Windows .ico; Tk on Linux cannot read it
        except tk.TclError:
            pass
        try:
            self.iconphoto(True, self.icon(64), self.icon(32), self.icon(16))
        except tk.TclError:
            pass

    # ---------- layout ----------
    def _build_ui(self):
        F = lambda size, bold=False: tkfont.Font(family=FONT, size=fsize(size), weight="bold" if bold else "normal")
        self.f_word, self.f_norm, self.f_small, self.f_tiny = F(20, True), F(11), F(9), F(8)
        self.f_pop, self.f_pop_b = F(10), F(11, True)
        self.f_chip, self.f_chip_b, self.f_head = F(13), F(13, True), F(10, True)
        self.f_title, self.f_welcome = F(14, True), F(24, True)
        px = self.px

        head = tk.Frame(self, bg=C["bg"])
        head.pack(fill="x", padx=px(12), pady=(px(10), px(6)))
        tk.Label(head, image=self.icon(26), bg=C["bg"]).pack(side="left")
        tk.Label(head, text=TITLE, font=self.f_title, fg=C["olive_dark"], bg=C["bg"]).pack(side="left", padx=px(6))
        self.btn_gear = self._icon_button(head, "gear", self.show_settings)
        self.btn_gear.pack(side="right")
        self.btn_home = self._icon_button(head, "home", self.go_home)
        self.btn_home.pack(side="right", padx=(0, px(4)))

        self.body = tk.Frame(self, bg=C["bg"])
        self.body.pack(fill="both", expand=True)
        self._build_main()
        self._build_settings()
        self.page_main.pack(fill="both", expand=True)

        self.status = tk.Label(self, text="", anchor="w", font=self.f_small, fg=C["muted"], bg=C["bg"])
        self.status.pack(fill="x", padx=px(14), pady=(px(2), px(6)))
        self.menu_word = tk.Menu(self, tearoff=0, bg=C["card"], fg=C["fg"], activebackground=C["olive"],
                                 activeforeground=C["on_olive"], font=self.f_small)

    def _icon_button(self, parent, name, command, bg=None):
        """Image button with hover image (gear, back, search; SVG-rendered, sharp at each screen scale)."""
        b = tk.Label(parent, image=self.ui_img(name), bg=bg or C["bg"], bd=0, cursor="hand2")
        b.bind("<Enter>", lambda e: b.configure(image=self.ui_img(name + " hover")))
        b.bind("<Leave>", lambda e: b.configure(image=self.ui_img(name)))
        b.bind("<Button-1>", lambda e: command())
        return b

    def _build_main(self):
        px = self.px
        pm = self.page_main = tk.Frame(self.body, bg=C["bg"])
        row = tk.Frame(pm, bg=C["bg"])
        row.pack(fill="x", padx=px(12), pady=(0, px(6)))
        self.btn_look = self._icon_button(row, "search", self.lookup_input)
        self.btn_look.pack(side="right", padx=(px(8), 0), anchor="n", pady=px(2))
        box = RoundBox(row, px, height=self.f_norm.metrics("linespace") * 3 + px(20), radius=16, pad=9)
        box.pack(side="left", fill="x", expand=True)
        self.inp = box.put(tk.Text(box, font=self.f_norm, wrap="char", relief="flat", bd=0, bg=C["card"],
                                   fg=C["fg"], insertbackground=C["olive"], highlightthickness=0))
        self.inp.bind("<Return>", lambda e: (self.lookup_input(), "break")[1])
        self.inp.bind("<Shift-Return>", lambda e: None)

        # welcome page (shows while no lookup result)
        wel = self.welcome = tk.Frame(pm, bg=C["bg"])
        tk.Label(wel, image=self.icon(96), bg=C["bg"]).pack(pady=(px(28), px(8)))
        tk.Label(wel, text=TITLE, font=self.f_welcome, fg=C["olive_dark"], bg=C["bg"]).pack()
        tk.Label(wel, text="Offline Japanese dictionary", font=self.f_norm, fg=C["muted"], bg=C["bg"]).pack()
        self.lbl_wel_data = tk.Label(wel, text="", font=self.f_small, fg=C["muted"], bg=C["bg"])
        self.lbl_wel_data.pack(pady=(px(4), 0))
        card = RoundBox(wel, px, fill=C["card"], outline=C["border"], radius=16, pad=14)
        card.pack(fill="x", padx=px(24), pady=(px(22), 0))
        self.tips = card.put(tk.Label(card, text="", font=self.f_norm, fg=C["fg"], bg=C["card"],
                                      justify="left", anchor="nw"))
        self.tips_card = card
        card.bind("<Configure>", lambda e: (card._draw(), self.tips.configure(wraplength=max(e.width - px(30), 50))),
                  add="+")

        # results: word strip + detail card
        res = self.results = tk.Frame(pm, bg=C["bg"])
        self.strip = tk.Canvas(res, height=px(40), bg=C["bg"], highlightthickness=0)
        self.strip.pack(fill="x", padx=px(12))
        self.strip.bind("<Configure>", lambda e: self._strip_resized(e.width))
        self.strip_w = 0
        det_box = RoundBox(res, px, radius=16, pad=12)
        det_box.pack(fill="both", expand=True, padx=px(12), pady=(px(6), 0))
        self.det = det_box.put(tk.Text(det_box, font=self.f_norm, wrap="word", bg=C["card"], fg=C["fg"],
                                       relief="flat", bd=0, spacing1=2, spacing3=2, cursor="arrow",
                                       highlightthickness=0))
        for t, kw in {"word": {"font": self.f_word, "foreground": C["olive_dark"]},
                      "read": {"foreground": C["olive"], "font": self.f_chip},
                      "muted": {"foreground": C["muted"], "font": self.f_small},
                      "head": {"font": self.f_head, "foreground": C["olive_dark"], "spacing1": 12},
                      "kanji": {"font": self.f_word, "foreground": C["olive"]}}.items():
            self.det.tag_configure(t, **kw)
        self.det.configure(state="disabled")
        self._show_welcome(True)

    def _build_settings(self):
        px = self.px
        ps = self.page_settings = tk.Frame(self.body, bg=C["bg"])
        top = tk.Frame(ps, bg=C["bg"])
        top.pack(fill="x", padx=px(8), pady=(0, px(4)))
        self._icon_button(top, "back", self.show_main).pack(side="left")
        tk.Label(top, text="Settings", font=self.f_title, fg=C["olive_dark"], bg=C["bg"]).pack(side="left",
                                                                                                padx=px(4))
        # cards scroll with the mouse wheel (more cards than window height on small screens)
        sc = self.set_canvas = tk.Canvas(ps, bg=C["bg"], highlightthickness=0, width=1, yscrollincrement=px(20))
        sc.pack(fill="both", expand=True)
        inner = tk.Frame(sc, bg=C["bg"])
        win = sc.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: sc.configure(scrollregion=(0, 0, e.width, e.height)))
        sc.bind("<Configure>", lambda e: sc.itemconfigure(win, width=e.width))
        self.set_bar = OverlayBar(ps, sc, px)          # over the right card margin (cards have 12 px padx)
        self.set_bar.place(in_=sc, relx=1.0, rely=0, relheight=1.0, anchor="ne")
        self.bind("<MouseWheel>", self._settings_wheel)
        if not WIN and tk.TkVersion < 8.7:              # Tk 8.6 on X11: wheel = buttons 4 / 5
            self.bind("<Button-4>", lambda e: self._wheel_units(-3))
            self.bind("<Button-5>", lambda e: self._wheel_units(3))
        try:                                            # Tk 9: precision touchpad sends its own event
            self.bind("<TouchpadScroll>", self._settings_touchpad)
        except tk.TclError:
            pass
        self.v_popup = tk.BooleanVar(value=self.s["show_popup"])
        self.v_side = tk.BooleanVar(value=self.s["show_side"])
        self.v_front = tk.BooleanVar(value=self.s["side_front"])
        self.v_top = tk.BooleanVar(value=self.s["topmost"])
        self.v_hotkey = tk.StringVar(value=self.s["hotkey"])
        self.v_autostart = tk.BooleanVar(value=self.autostart)
        self.v_hidden = tk.BooleanVar(value=self.s["start_hidden"])
        self.v_check = tk.BooleanVar(value=self.s["check_update"])
        self.v_auto_update = tk.BooleanVar(value=self.s["auto_update"])
        self.card_frames = []

        def card(title):
            tk.Label(inner, text=title, font=self.f_head, fg=C["muted"], bg=C["bg"]).pack(anchor="w", padx=px(18),
                                                                                       pady=(px(10), px(3)))
            box = RoundBox(inner, px, radius=16, pad=10)
            box.pack(fill="x", padx=px(12))
            fr = tk.Frame(box, bg=C["card"])
            self.card_frames.append(fr)
            return box, fr

        def switch_row(fr, label, var, cmd):
            r = tk.Frame(fr, bg=C["card"])
            r.pack(fill="x", pady=px(3))
            tk.Label(r, text=label, font=self.f_norm, fg=C["fg"], bg=C["card"], anchor="w").pack(side="left")
            Switch(r, var, cmd, self.ui_img("switch on"), self.ui_img("switch off"), C["card"]).pack(side="right")

        box, fr = card("Hotkey result")
        switch_row(fr, "Show in popup near cursor", self.v_popup, self._toggle_show)
        switch_row(fr, "Show in side window", self.v_side, self._toggle_show)
        switch_row(fr, "Bring side window to front", self.v_front, self._toggle_show)
        self.lbl_warn = tk.Label(fr, text="", font=self.f_small, fg=C["warn"], bg=C["card"], anchor="w",
                                 justify="left", wraplength=px(300))
        box.put(fr)
        self.cards = [box]

        box, fr = card("Lookup")
        r = tk.Frame(fr, bg=C["card"])
        r.pack(fill="x", pady=px(4))
        self.hk_pills = {}
        if not clip.GLOBAL_HOTKEY:                      # Linux: the desktop runs the lookup command
            tk.Label(fr, text="Set a keyboard shortcut in your desktop settings that runs this command:",
                     font=self.f_small, fg=C["fg"], bg=C["card"], anchor="w", justify="left").pack(fill="x")
            cmd = tk.Entry(fr, font=self.f_small, fg=C["fg"], bg=C["soft"], relief="flat", bd=0,
                           readonlybackground=C["soft"], highlightthickness=0)
            cmd.insert(0, lookup_command())
            cmd.configure(state="readonly")
            cmd.pack(fill="x", pady=px(4), ipady=px(4))
            r = tk.Frame(fr, bg=C["card"])
            r.pack(fill="x", pady=px(4))
            Pill(r, "Copy command", lambda: (self._copy(lookup_command()),
                                             self.set_status("The command is on the clipboard.")),
                 self.f_small, px, bg=C["card"]).pack(side="left")
            box.put(fr)
            self.cards.append(box)
            clip_candidates = []
        else:
            tk.Label(r, text="Hotkey", font=self.f_norm, fg=C["fg"], bg=C["card"]).pack(side="left")
            clip_candidates = clip.HOTKEY_CANDIDATES
        for hk in reversed(clip_candidates):
            p = Pill(r, hk, lambda hk=hk: self._change_hotkey(hk), self.f_small, px, kind="seg", bg=C["card"])
            p.pack(side="right", padx=(px(4), 0))
            self.hk_pills[hk] = p
        if clip.GLOBAL_HOTKEY:
            box.put(fr)
            self.cards.append(box)

        box, fr = card("Window")
        switch_row(fr, "Keep window on top", self.v_top, self._toggle_top)
        r = tk.Frame(fr, bg=C["card"])
        r.pack(fill="x", pady=px(4))
        tk.Label(r, text="Move window to", font=self.f_norm, fg=C["fg"], bg=C["card"]).pack(side="left")
        Pill(r, "Right edge", lambda: self._place_side_window(force=True, side="right"), self.f_small, px,
             bg=C["card"]).pack(side="right")
        Pill(r, "Left edge", lambda: self._place_side_window(force=True, side="left"), self.f_small, px,
             bg=C["card"]).pack(side="right", padx=(0, px(6)))
        r = tk.Frame(fr, bg=C["card"])
        r.pack(fill="x", pady=px(4))
        tk.Label(r, text="Theme", font=self.f_norm, fg=C["fg"], bg=C["card"]).pack(side="left")
        self.theme_pills = {}
        for mode in reversed(THEME_MODES):
            p = Pill(r, THEME_MODES[mode], lambda mode=mode: self._set_theme(mode), self.f_small, px, kind="seg",
                     bg=C["card"])
            p.pack(side="right", padx=(px(4), 0))
            p.set_selected(mode == self.s["theme"])
            self.theme_pills[mode] = p
        r = tk.Frame(fr, bg=C["card"])
        r.pack(fill="x", pady=px(4))
        tk.Label(r, text="Text size", font=self.f_norm, fg=C["fg"], bg=C["card"]).pack(side="left")
        self.size_pills = {}
        for v in reversed(TEXT_SCALES):
            p = Pill(r, f"{round(v * 100)}%", lambda v=v: self._set_text_scale(v), self.f_small, px, kind="seg",
                     bg=C["card"])
            p.pack(side="right", padx=(px(4), 0))
            p.set_selected(v == self.s["text_scale"])
            self.size_pills[v] = p
        box.put(fr)
        self.cards.append(box)

        box, fr = card("Start")
        switch_row(fr, f"Start junjisho when you sign in to {'Windows' if WIN else 'the computer'}",
                   self.v_autostart, self._toggle_autostart)
        switch_row(fr, "At sign-in, start in the tray (no window)" if WIN else "At sign-in, start hidden (no window)",
                   self.v_hidden, self._toggle_hidden)
        box.put(fr)
        self.cards.append(box)

        box, fr = card("Data")
        switch_row(fr, "Check for new dictionary data at each start", self.v_check, self._toggle_check)
        switch_row(fr, "Update automatically when new data is available", self.v_auto_update,
                   self._toggle_auto_update)
        self.lbl_data = tk.Label(fr, text="", font=self.f_small, fg=C["muted"], bg=C["card"], anchor="w",
                                 justify="left")
        self.lbl_data.pack(fill="x", pady=(px(2), 0))
        self.lbl_check = tk.Label(fr, text="", font=self.f_small, fg=C["muted"], bg=C["card"], anchor="w",
                                  justify="left", wraplength=px(300))
        self.lbl_check.pack(fill="x", pady=(0, px(4)))
        r = tk.Frame(fr, bg=C["card"])
        r.pack(fill="x", pady=px(4))
        self.btn_update = Pill(r, "Update dictionary data", self.update_data, self.f_small, px, bg=C["card"])
        self.btn_update.pack(side="left")
        self.btn_update.set_enabled(not self.updating)
        self.btn_check = Pill(r, "Check now", self.check_server, self.f_small, px, bg=C["card"])
        self.btn_check.pack(side="left", padx=(px(8), 0))
        Pill(r, "About junjisho", lambda: messagebox.showinfo("About junjisho", ABOUT + self._data_line()),
             self.f_small, px, bg=C["card"]).pack(side="left", padx=(px(8), 0))
        box.put(fr)
        self.cards.append(box)
        fr.bind("<Configure>", lambda e: self.lbl_check.configure(wraplength=max(e.width, 50)), add="+")

        Pill(inner, "Quit junjisho", self.quit_app, self.f_small, px).pack(anchor="w", padx=px(14),
                                                                          pady=(px(14), px(10)))
        self._mark_hotkey()
        self._refresh_data_labels()

    def _fit_cards(self):
        for b in self.cards:
            b.fit()

    def show_settings(self):
        self.close_popup()
        self.page_main.pack_forget()
        self.page_settings.pack(fill="both", expand=True)
        self._fit_cards()

    def go_home(self):
        """Home button: welcome page, empty input box, no lookup result."""
        self.close_popup()
        self.show_main()
        self.inp.delete("1.0", "end")
        self.words, self.sel = [], None
        self.render_strip()
        self._show_welcome(True)
        self.inp.focus_set()

    def show_main(self):
        self.page_settings.pack_forget()
        self.page_main.pack(fill="both", expand=True)

    def _show_welcome(self, on):
        if on:
            self.results.pack_forget()
            self.welcome.pack(fill="both", expand=True)
            self.after_idle(self.tips_card.fit)
        else:
            self.welcome.pack_forget()
            self.results.pack(fill="both", expand=True)

    def _update_tips(self):
        hk = self.hotkey.hotkey if self.hotkey else "the hotkey" if WIN else "your junjisho keyboard shortcut"
        self.tips.configure(text=(
            f"•  Select Japanese text in any app, then push {hk}.\n"
            "•  You can also type or paste text in the box above, then push Enter.\n"
            "•  Type an English word to see the Japanese words for it.\n"
            "•  Click a word to see its meanings, pitch, examples and kanji.\n"
            "•  Right-click a word to copy it.\n"
            + ("•  If you close the window, junjisho stays in the tray." if WIN else
             "•  If you close the window, junjisho keeps running. Start junjisho again to open the window.")))
        self.after_idle(self.tips_card.fit)

    def _set_min_size(self):
        """Minimum window size: widest settings row + card padding, so no control is cut (CP3 round 3)."""
        self.update_idletasks()
        rows = max(fr.winfo_reqwidth() for fr in self.card_frames)
        self.min_w = max(rows + 2 * self.px(10) + 2 * self.px(12) + self.px(8), self.px(340))
        self.minsize(self.min_w, self.px(480))

    def _place_side_window(self, force=False, side="right"):
        g = GEOM_RE.match(self.s.get("geometry") or "")
        if g and not force and clip.on_a_monitor(int(g[3]) + 20, int(g[4]) + 20):
            self.geometry(self.s["geometry"])
            return
        l, t, r, b = clip.work_area()
        w = max(self.px(460), self.min_w)
        x = l + 8 if side == "left" else r - w - 8
        self.geometry(f"{w}x{b - t - 40}+{x}+{t}")

    # ---------- settings ----------
    def _save(self):
        """Write settings now (each change), so a crash or sign-out does not lose them. Selftest: no write."""
        if self.selftest:
            return
        if self.state() == "normal":
            self.s["geometry"] = self.geometry()
        try:
            SETTINGS.write_text(json.dumps(self.s, indent=1), encoding="utf-8")
        except OSError as ex:
            self.set_status(f"junjisho cannot save the settings: {ex}")

    def _toggle_show(self):
        self.s["show_popup"] = self.v_popup.get()
        self.s["show_side"] = self.v_side.get()
        self.s["side_front"] = self.v_front.get()
        self._update_warning()
        self._save()

    def _update_warning(self):
        both_off = not (self.s["show_popup"] or self.s["show_side"])
        self.lbl_warn.configure(text=WARN_BOTH_OFF if both_off else "")
        if both_off:
            self.lbl_warn.pack(fill="x")
            self.set_status(WARN_BOTH_OFF)
        else:
            self.lbl_warn.pack_forget()
        if self.page_settings.winfo_ismapped():
            self._fit_cards()

    def _toggle_top(self):
        self.s["topmost"] = self.v_top.get()
        self.attributes("-topmost", self.s["topmost"])
        self._save()

    def _toggle_auto_update(self):
        self.s["auto_update"] = self.v_auto_update.get()
        self._save()

    def _settings_wheel(self, e):
        """Mouse wheel: 1 notch (delta 120) = 3 units of 20 px; high-resolution wheels send smaller deltas."""
        if self.page_settings.winfo_ismapped() and e.delta:
            n = -round(e.delta / 40) or (-1 if e.delta > 0 else 1)
            self.set_canvas.yview_scroll(n, "units")
            self.set_bar.flash()

    def _wheel_units(self, n):
        if self.page_settings.winfo_ismapped():
            self.set_canvas.yview_scroll(n, "units")
            self.set_bar.flash()

    def _settings_touchpad(self, e):
        if self.page_settings.winfo_ismapped():
            dx, dy = self.tk.splitlist(self.tk.call("tk::PreciseScrollDeltas", e.delta))
            if float(dy):
                self.tk.call("tk::ScrollByPixels", str(self.set_canvas), 0, dy)
                self.set_bar.flash()

    def _update_bar(self):
        """Settings scroll bar: near = mouse in the right 48 px of the settings area (poll, no Motion bindings)."""
        if not self.page_settings.winfo_ismapped():
            return
        sc, bar = self.set_canvas, self.set_bar
        x, y = self.winfo_pointerxy()
        inside = sc.winfo_rooty() <= y < sc.winfo_rooty() + sc.winfo_height() and \
            sc.winfo_rootx() <= x < sc.winfo_rootx() + sc.winfo_width()
        near = inside and x >= sc.winfo_rootx() + sc.winfo_width() - self.px(48)
        bar.update_state(near, inside and x >= bar.winfo_rootx())

    # ---------- theme ----------
    def _want_dark(self):
        return self.s["theme"] == "dark" or (self.s["theme"] == "system" and system_dark())

    def _style_frame(self):
        dwm_style(int(self.wm_frame(), 16), caption=C["bg"], text=C["fg"], border=C["border"], dark=self.dark)

    def _set_theme(self, mode):
        self.s["theme"] = mode
        for m, p in self.theme_pills.items():
            p.set_selected(m == mode)
        self._save()
        self._apply_theme()

    def _apply_theme(self):
        """Colours are read when widgets are made: make the window content again with the new colours."""
        dark = self._want_dark()
        if dark == self.dark:
            return
        self.dark = dark
        C.update(THEMES["dark" if dark else "light"])
        self._rebuild()

    def _set_text_scale(self, v):
        """Settings > Window > Text size: all fonts, sizes and icons x v (on top of the desktop scale)."""
        self.s["text_scale"] = v
        self._save()
        set_text_scale(self, self.base_scaling, v)
        self.scale = self.winfo_fpixels("1p") * 0.75
        self.icons.clear()
        self._rebuild()
        self._set_min_size()

    def _rebuild(self):
        """Make the window content again (colours and sizes are read when widgets are made); keep input + words."""
        self.close_popup()
        on_settings = self.page_settings.winfo_ismapped()
        text, words, sel, status = self.inp.get("1.0", "end-1c"), self.words, self.sel, self.status.cget("text")
        for w in self.winfo_children():
            w.destroy()
        self.configure(bg=C["bg"])
        self._build_ui()
        self.inp.insert("1.0", text)
        self.words = words
        if words:
            self._show_welcome(False)
            self.after_idle(self.render_strip)
            if sel is not None:
                self.after_idle(lambda: self.select(sel))
        self._update_tips()
        self._update_warning()
        if on_settings:
            self.show_settings()
        self.set_status(status)
        self._style_frame()

    # ---------- start + data check ----------
    def _toggle_autostart(self):
        on = self.v_autostart.get()

        def work():
            try:
                set_autostart(on)
                msg = None
            except (OSError, subprocess.SubprocessError) as ex:
                msg = str(ex)
            self.q.put(("autostart", msg, on))
        threading.Thread(target=work, daemon=True).start()

    def _autostart_done(self, err, on):
        self.autostart = AUTOSTART.exists()
        self.v_autostart.set(self.autostart)
        if err:
            self.set_status(f"junjisho cannot change the start at sign-in: {err}")
        else:
            where = "Windows" if WIN else "the computer"
            self.set_status(f"junjisho starts when you sign in to {where}." if on
                            else f"junjisho does not start when you sign in to {where}.")

    def _toggle_hidden(self):
        self.s["start_hidden"] = self.v_hidden.get()
        self._save()

    def _toggle_check(self):
        self.s["check_update"] = self.v_check.get()
        self._save()

    def check_server(self):
        """HEAD requests only (no download) in a thread; result shows in Settings > Data and in the status line."""
        if self.checking or self.updating:
            return
        self.checking = True
        self.check_msg = "junjisho checks the server for new dictionary data."
        self._refresh_data_labels()

        def work():
            try:
                import jpdict_fetch
                self.q.put(("checked", jpdict_fetch.check_new(), None))
            except Exception as ex:  # no network, server error: report only
                self.q.put(("checked", None, ex))
        threading.Thread(target=work, daemon=True).start()

    def _check_done(self, new, err):
        self.checking = False
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        if err is not None:
            self.check_msg = f"Last check {now}: the check did not complete ({err})."
        elif new:
            self.check_msg = f"Last check {now}: new data is available ({', '.join(new)})."
            self.set_status("New dictionary data is available. Use Settings > Update dictionary data.")
            if self.s["auto_update"] and not self.selftest:
                self._refresh_data_labels()
                self.update_data(confirm=False)
                return
        else:
            self.check_msg = f"Last check {now}: your dictionary data is up to date."
        self._refresh_data_labels()

    def _refresh_data_labels(self):
        try:
            built = self._built()
            days = (datetime.date.today() - datetime.datetime.strptime(built, "%Y-%m-%d %H:%M").date()).days
            ago = "today" if days == 0 else "1 day ago" if days == 1 else f"{days} days ago"
            line = f"Dictionary data updated: {built} ({ago})"
        except (sqlite3.Error, KeyError, ValueError, AttributeError):
            line = "Dictionary data updated: unknown"
        self.lbl_data.configure(text=line)
        self.lbl_wel_data.configure(text=line)
        self.lbl_check.configure(text=self.check_msg)
        self.btn_check.set_enabled(not (self.checking or self.updating))
        if self.page_settings.winfo_ismapped():
            self._fit_cards()

    def _change_hotkey(self, hk):
        self.s["hotkey"] = hk
        self._start_hotkey()
        self._save()

    def _mark_hotkey(self):
        for hk, p in self.hk_pills.items():
            p.set_selected(hk == self.s["hotkey"])

    def _start_hotkey(self):
        if not clip.GLOBAL_HOTKEY:
            self.hotkey = None
            self.set_status("Lookup from other apps: set a desktop keyboard shortcut (Settings > Lookup).")
            self._update_tips()
            return
        if self.hotkey:
            self.hotkey.stop()
        self.hotkey, msgs = clip.register_first_free(lambda text, pos: self.q.put(("hotkey", text, pos)),
                                                     self.s["hotkey"])
        if self.hotkey:
            self.s["hotkey"] = self.hotkey.hotkey
            note = (msgs[0] + ". ") if msgs else ""
            self.set_status(f"{note}Hotkey: select text in any app, then push {self.hotkey.hotkey}.")
        else:
            self.set_status("No hotkey is available. " + " / ".join(msgs))
        self._mark_hotkey()
        self._update_tips()

    def _start_tray(self):
        if tray is None:          # Linux: no tray icon; close button minimizes
            return
        self.tray = tray.Tray(ICO, TITLE, lambda name: self.q.put(("tray", name, None)))
        if not self.tray.start():
            self.set_status("The tray icon is not available. The close button minimizes the window.")

    def _built(self):
        return dict(self.dict.con.execute("SELECT key, value FROM meta"))["built"]

    def _data_line(self):
        try:
            built = self._built()
        except (sqlite3.Error, KeyError):
            built = "unknown"
        return f"\nDictionary data built: {built}"

    def _check_data_age(self):
        try:
            age = (datetime.datetime.now() - datetime.datetime.strptime(self._built(), "%Y-%m-%d %H:%M")).days
        except (sqlite3.Error, KeyError, ValueError):
            self.after(1500, lambda: self.set_status("The date of the dictionary data is unknown."))
            return
        if age > self.s["update_days"]:
            self.after(1500, lambda: self.set_status(
                f"Dictionary data is {age} days old. Use Settings > Update dictionary data."))

    def set_status(self, text):
        self.status.configure(text=text)

    def _blocked(self):
        if self.updating:
            self.set_status("The update is in progress. Lookup is not available.")
        return self.updating

    # ---------- events ----------
    def _poll(self):
        try:
            self._poll_once()
        except Exception as ex:  # keep the hotkey alive after any lookup error
            self.set_status(f"Lookup error: {ex}")
        finally:
            if self.alive:
                self.after(50, self._poll)

    def _poll_once(self):
        try:
            while True:
                kind, text, pos = self.q.get_nowait()
                if kind == "hotkey":
                    if pos is None:                     # Linux IPC: mouse position now
                        pos = clip.cursor_pos()
                    english = text and self.dict.is_english(text) and len(text.split()) <= MAX_HOTKEY_EN
                    if text and (JP_RE.search(text) or english):
                        self.show_result(text, pos)
                    elif text is None:
                        self.set_status("junjisho did not get text. Select text, then push the hotkey.")
                    else:
                        self.set_status(NO_TEXT)
                elif kind == "tray":
                    if text == "quit":
                        self.quit_app()
                        return
                    self.bring_to_front()
                    if text == "settings":
                        self.show_settings()
                elif kind == "updated":
                    self._update_done(text)
                elif kind == "checked":
                    self._check_done(text, pos)
                elif kind == "autostart":
                    self._autostart_done(text, pos)
        except queue.Empty:
            pass
        if self.s["theme"] == "system" and time.monotonic() - self.theme_t > 2:   # follow Windows app mode
            self.theme_t = time.monotonic()
            self._apply_theme()
        self._update_bar()

    def show_result(self, text, pos):
        if self._blocked():
            return
        popup, side = self.s["show_popup"], self.s["show_side"]
        if not (popup or side):
            self.set_status(WARN_BOTH_OFF + " (Settings)")
            return
        if side:
            self.show_main()
            self.set_input(text)
            self.lookup_input()
            if self.s["side_front"] or not popup:    # side window only: always to front, else nothing shows
                self.bring_to_front()
        if popup:
            self.show_popup(text, pos)

    def bring_to_front(self):
        self.deiconify()
        self.attributes("-topmost", True)
        self.lift()
        self.focus_force()
        self.after(200, lambda: self.attributes("-topmost", self.s["topmost"]))

    def set_input(self, text):
        self.inp.delete("1.0", "end")
        self.inp.insert("1.0", text.strip())

    def _copy(self, text):
        clip.set_text(text)

    # ---------- lookup + render ----------
    def lookup_input(self):
        if self._blocked():
            return
        text = self.inp.get("1.0", "end").strip()
        t0 = time.perf_counter()
        self.words = self.dict.lookup(text) if text else []
        self.sel = None
        self._show_welcome(not self.words)
        self.render_strip()
        first = next((i for i, w in enumerate(self.words) if w.content), 0 if self.words else None)
        if first is not None:
            self.select(first)
        ms = (time.perf_counter() - t0) * 1000
        self.last_ms = ms
        if text and self.dict.is_english(text):
            if not self.dict.has_english:
                self.set_status("English search needs new dictionary data. Use Settings > Update dictionary data.")
            elif not self.words:
                self.set_status("junjisho found no Japanese word for this English text.")
            else:
                self.set_status(f"{len(self.words)} Japanese words for \"{text[:40]}\", {ms:.0f} ms")
            return
        self.set_status(f"{len(self.words)} words, {ms:.0f} ms")

    def _strip_resized(self, width):
        if abs(width - self.strip_w) > 4 and self.words:
            self.render_strip()

    def _chip_colors(self, i):
        w = self.words[i]
        if i == self.sel:
            return C["olive"], C["on_olive"]
        return (C["chip"], C["olive_dark"]) if w.content else (C["card"], C["muted"])

    def render_strip(self):
        cv, px = self.strip, self.px
        cv.delete("all")
        width = cv.winfo_width() if cv.winfo_width() > 50 else self.winfo_width() - px(24)
        self.strip_w = width
        h, gap = self.f_chip.metrics("linespace") + px(10), px(6)
        x = y = 2
        self.chip_fill = []
        for i, w in enumerate(self.words):
            tw = self.f_chip.measure(w.surface) + px(20)
            if x + tw > width - 2 and x > 2:
                x, y = 2, y + h + gap
            fill, fg = self._chip_colors(i)
            tag = f"c{i}"
            round_rect(cv, x, y, x + tw, y + h, h / 2, fill, C["bg"], tags=(tag,))
            t = cv.create_text(x + tw / 2, y + h / 2, text=w.surface, font=self.f_chip, fill=fg, tags=(tag,))
            cv.tag_bind(tag, "<Button-1>", lambda e, i=i: self.select(i))
            cv.tag_bind(tag, "<Button-3>", lambda e, i=i: self.word_menu(e, i))
            cv.tag_bind(tag, "<Enter>", lambda e: cv.configure(cursor="hand2"))
            cv.tag_bind(tag, "<Leave>", lambda e: cv.configure(cursor="arrow"))
            self.chip_fill.append(fill)
            x += tw + gap
        cv.configure(height=(y + h + 4) if self.words else 1)

    def select(self, i):
        if self._blocked():
            return
        self.sel = i
        self.render_strip()                       # chip corners are images: redraw strip with new colours
        self.render_detail(self.words[i])

    def word_menu(self, e, i):
        w = self.words[i]
        m = self.menu_word
        m.delete(0, "end")
        m.add_command(label="Copy word", command=lambda: self._copy(w.surface))
        m.add_command(label="Copy reading", command=lambda: self._copy(w.reading))
        m.add_command(label="Copy dictionary form", command=lambda: self._copy(w.base))
        if w.kanji:
            m.add_command(label="Look up kanji", command=lambda: (self.select(i), self.det.see("kanji_start")))
        m.tk_popup(e.x_root, e.y_root)

    def _ins(self, text, *tags):
        self.det.insert("end", text, tags)

    def _pitch_line(self, w, target=None, size=11):
        target = target or self.det
        for rd, nums, src in w.pitch[:2]:
            for n in nums[:2]:
                target.window_create("end", window=draw_pitch(target, rd, n, size))
                target.insert("end", f" [{n}]  ", ("muted",))
            if src == "UniDic":
                target.insert("end", "(pitch from UniDic) ", ("muted",))

    def render_detail(self, w):
        d = self.det
        d.configure(state="normal")
        d.delete("1.0", "end")
        self._ins(w.base if w.chain else w.surface, "word")
        self._ins("\n")
        if w.pitch:
            self._pitch_line(w)
            self._ins("\n")
        facts = [f"reading {w.base_reading}" if w.base_reading else "",
                 f"dictionary form {w.base}" if w.base else "", w.pos_ja]
        self._ins("  ·  ".join(x for x in facts if x) + "\n", "muted")
        if w.chain:
            self._ins(w.base + "".join(f" + {s} ({lab})" for s, lab in w.chain) + "\n")
        for k, e in enumerate(w.entries[:4]):
            if k == 1:
                self._ins("Other entries\n", "head")
            if k >= 1:
                forms = "、".join([x["t"] for x in e["k"][:3]] + [x["t"] for x in e["r"][:2]])
                self._ins(forms + "\n", "read")
            elif e["k"] or len(e["r"]) > 1:
                forms = "、".join([x["t"] for x in e["k"][:4]] + [x["t"] for x in e["r"][:3]])
                self._ins(forms + "\n", "muted")
            for j, s in enumerate(e["s"][:8 if k == 0 else 3]):
                pos = ", ".join(self.dict.pos_label(p) for p in s["pos"])
                extra = ", ".join(self.dict.pos_label(p) for p in s["misc"] + s["field"])
                if pos and (j == 0 or s["pos"] != e["s"][j - 1]["pos"]):
                    self._ins(pos + "\n", "muted")
                self._ins(f"{j + 1}. " + "; ".join(s["gloss"]))
                if extra:
                    self._ins(f"  ({extra})", "muted")
                self._ins("\n")
        if w.segments:
            self._ins("No exact match. Parts of the word:\n", "head")
            for text, ents in w.segments:
                gl = "; ".join(ents[0]["s"][0]["gloss"][:3]) if ents else "-"
                rd = ents[0]["r"][0]["t"] if ents else ""
                self._ins(f"{text} ", "read")
                self._ins(f"{rd}  {gl}\n")
        if not w.entries and not w.segments and not w.kanji:
            self._ins("No dictionary entry.\n", "muted")
        if w.entries or w.segments:
            self._ins("Example sentences\n", "head")
            t0 = time.perf_counter()
            ex = self.dict.examples(w, 3)       # query only for the selected word (lookup() stays lazy)
            self.last_ex_ms = (time.perf_counter() - t0) * 1000
            if not ex:
                self._ins("There are no example sentences.\n", "muted")
            for ja, en in ex:
                self._ins(f"{ja}\n")
                self._ins(f"{en}\n", "muted")
        if w.kanji:
            d.mark_set("kanji_start", d.index("end-1c"))
            self._ins("Kanji\n", "head")
            for ch, k in w.kanji:
                self._ins(ch + "  ", "kanji")
                self._ins("; ".join(k["mean"][:5]) + "\n")
                if k["on"]:
                    self._ins("on: " + "、".join(k["on"]) + "   ", "muted")
                if k["kun"]:
                    self._ins("kun: " + "、".join(kun_text(x) for x in k["kun"][:6]), "muted")
                meta = [f"{k['strokes']} strokes" if k.get("strokes") else "",
                        f"school grade {k['grade']}" if k.get("grade") else "",
                        f"JLPT N{k['jlpt']}" if k.get("jlpt") else ""]
                self._ins("\n" + "  ".join(x for x in meta if x) + "\n", "muted")
        d.configure(state="disabled")
        d.yview_moveto(0)

    # ---------- popup ----------
    def show_popup(self, text, pos):
        if self._blocked():
            return
        self.close_popup()
        t0 = time.perf_counter()
        px = self.px
        words = self.dict.lookup(text)
        self.words_popup = words
        p = tk.Toplevel(self)
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.configure(bg=C["card"])
        txt = tk.Text(p, font=self.f_pop, wrap="word", bg=C["card"], fg=C["fg"], relief="flat", bd=0, width=38,
                      height=1, padx=px(10), pady=px(8), spacing1=1, cursor="arrow", highlightthickness=0)
        txt.pack(fill="both", expand=True)
        txt.tag_configure("word", font=self.f_pop_b, foreground=C["olive_dark"])
        txt.tag_configure("read", foreground=C["olive"])
        txt.tag_configure("kanji", foreground=C["olive"], font=self.f_pop)
        txt.tag_configure("kmean", font=self.f_tiny, foreground=C["fg"])
        txt.tag_configure("muted", foreground=C["muted"], font=self.f_tiny)
        content = [w for w in words if w.content] or words
        seen = set()
        for w in content[:8]:
            txt.insert("end", w.surface + "  ", ("word",))
            if w.base_reading and kata_to_hira(w.surface) != w.base_reading and not w.pitch:
                txt.insert("end", w.base_reading + "  ", ("read",))
            self._pitch_line(w, txt, 9)
            txt.insert("end", "\n")
            if w.chain:
                txt.insert("end", w.base + "".join(f" + {lab}" for _, lab in w.chain) + "\n", ("muted",))
            if w.entries:
                txt.insert("end", "; ".join(w.entries[0]["s"][0]["gloss"][:4]) + "\n")
            elif w.segments:
                txt.insert("end", " + ".join(s for s, _ in w.segments) + "\n", ("muted",))
            for ch, k in w.kanji:                      # 1 short line per kanji (CP3), each kanji 1 time
                if ch in seen:
                    continue
                seen.add(ch)
                txt.insert("end", "   " + ch + "  ", ("kanji",))
                txt.insert("end", "; ".join(k["mean"][:3]), ("kmean",))
                rd = "、".join(k["on"][:2] + [kun_text(x) for x in k["kun"][:2]])
                txt.insert("end", (f"  {rd}" if rd else "") + "\n", ("muted",))
        if len(content) > 8:
            txt.insert("end", f"+ {len(content) - 8} more words\n", ("muted",))
        txt.configure(height=22, state="disabled")
        bar = tk.Frame(p, bg=C["card"])
        bar.pack(side="bottom", fill="x", padx=px(8), pady=(0, px(8)), before=txt)
        Pill(bar, "Open in side window", lambda: (self.close_popup(), self.show_main(), self.bring_to_front(),
                                                  self.set_input(text), self.lookup_input()),
             self.f_tiny, px, bg=C["card"], padx=16, pady=6).pack(side="left")
        tk.Label(bar, text="Push Esc to close the popup", font=self.f_tiny, fg=C["muted"], bg=C["card"]).pack(side="right")
        # Tk knows the wrapped text height only after the window is mapped: map it invisible, measure, then fit
        p.attributes("-alpha", 0.0)
        p.geometry(f"+{pos[0]}+{pos[1]}")
        p.update()
        ypix = txt.count("1.0", "end-1c", "update", "ypixels")
        ypix = ypix[0] if isinstance(ypix, tuple) else ypix
        text_h = min(ypix or 0, 22 * self.f_pop.metrics("linespace")) + 2 * px(8) + px(4)   # exact px, no empty line
        l, t, r, b = clip.work_area(pos)
        pw, ph = p.winfo_reqwidth(), text_h + bar.winfo_reqheight() + px(8)
        x = min(max(pos[0] + 12, l), r - pw)
        y = pos[1] + 16 if pos[1] + 16 + ph <= b else max(pos[1] - ph - 8, t)
        p.geometry(f"{pw}x{ph}+{x}+{y}")
        p.update_idletasks()
        dwm_style(int(p.wm_frame(), 16), border=C["border"])
        p.attributes("-alpha", 1.0)
        p.bind("<Escape>", lambda e: self.close_popup())
        p.bind("<FocusOut>", lambda e: self.after(100, self._popup_focus_check))
        self.popup, self.popup_txt = p, txt
        p.lift()
        p.focus_force()
        self.popup_ms = (time.perf_counter() - t0) * 1000
        self.popup_xy = (x, y, pw, ph)
        if not WIN:
            self.after(150, lambda: self._popup_click_poll(p))

    def _popup_click_poll(self, popup):
        """Linux (GNOME extension): close the popup on a mouse click outside it. A click in a Wayland app does not
        reach XWayland, so FocusOut alone is not enough. Polls 10 times per second while the popup is open."""
        if self.popup is not popup or not self.alive:
            return
        st = clip.pointer_buttons()
        if st is None:                       # no extension (other desktop / old version): FocusOut + Esc only
            return
        x, y, pressed = st
        if pressed:
            x0, y0 = popup.winfo_rootx(), popup.winfo_rooty()
            if not (x0 <= x < x0 + popup.winfo_width() and y0 <= y < y0 + popup.winfo_height()):
                self.close_popup()
                return
        self.after(100, lambda: self._popup_click_poll(popup))

    def _popup_focus_check(self):
        if self.popup and self.focus_get() is None:
            self.close_popup()

    def close_popup(self):
        if self.popup:
            self.popup.destroy()
            self.popup = None

    # ---------- update + close ----------
    def update_data(self, confirm=True):
        """confirm=False: automatic update after the check (Settings > Update automatically)."""
        if self.updating:
            return
        if confirm and not messagebox.askyesno("Update dictionary data",
                                   "Download the 4 data files again (approximately 25 MB) and make the database "
                                   "again? This takes approximately 1 minute. You cannot use lookup during the "
                                   "update."):
            return
        self.updating = True
        self.close_popup()
        self.btn_update.set_enabled(False)
        self.btn_check.set_enabled(False)
        self.dict.close()
        self.set_status("junjisho updates the dictionary data. Please wait.")

        def work():
            try:
                import jpdict_build
                import jpdict_fetch
                jpdict_fetch.fetch_all(progress=lambda m: None)
                c = jpdict_build.build(progress=lambda m: None)
                msg = f"The update is complete: {c['entry']} words, {c['kanji']} kanji."
            except Exception as ex:  # report, keep old data
                msg = f"The update did not complete: {ex}. junjisho keeps the old data."
            self.q.put(("updated", msg, None))
        threading.Thread(target=work, daemon=True).start()

    def _update_done(self, msg):
        try:
            self.dict = Dictionary()
        finally:
            self.updating = False
            self.btn_update.set_enabled(True)
        self.check_msg = "Not checked since the update."
        self._refresh_data_labels()
        self.set_status(msg)

    def hide(self):
        """Hide to the tray (no taskbar button). Linux: hide; starting junjisho again opens the window (IPC).
        Windows without a tray icon: minimize, so the window stays reachable."""
        if (self.tray and self.tray.ok) or not WIN:     # Linux: iconify is ignored by GNOME on Wayland
            self.withdraw()
        else:
            self.iconify()

    def on_close(self):
        """Close button: hide to the tray. The hotkey stays on (like DeepL)."""
        self._save()
        self.close_popup()
        if not WIN and self.s["close_hint"] and not self.selftest:
            messagebox.showinfo("junjisho keeps running", (
                "junjisho keeps running without a window, so your keyboard shortcut works fast.\n\n"
                "To open the window, start junjisho again (app menu or command).\n"
                "To end junjisho, use Settings > Quit junjisho."), parent=self)
            self.s["close_hint"] = False
            self._save()
        self.hide()

    def quit_app(self):
        self.alive = False
        self._save()
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.stop()
        if SERVER:
            SERVER.stop()
        self.destroy()


def run_selftest():
    """Start app, look up fixture sentences in UI, popup + toggle + tray + error checks, 4 screenshots, write log.
    No keys are sent. Settings file is not written. Exit code 0 = pass."""
    log = []
    ok = True

    def check(good, line):
        nonlocal ok
        ok &= bool(good)
        log.append(f"{'PASS' if good else 'FAIL'} {line}")

    def shot(hwnd, name):
        path = HERE / "check" / f"{name.replace(' ', '_')}.png"
        size = clip.capture_window_png(hwnd, path)
        log.append(f"screenshot {name} {size if size else 'skipped (Windows only)'}")

    def pump(n=10):
        for _ in range(n):
            if not app.alive:
                return
            app.update()
            time.sleep(0.03)

    mtime = SETTINGS.stat().st_mtime if SETTINGS.exists() else None
    (HERE / "check").mkdir(exist_ok=True)
    app = App(selftest=True)
    pump()
    check(app.startup_s < 3.0, f"startup_s {app.startup_s:.2f} (limit 3.0)")
    app.s["theme"] = "light"                 # fixed theme for the screenshots (System follows Windows)
    app._apply_theme()
    pump()
    check(app.lbl_wel_data.cget("text").startswith("Dictionary data updated: 20"),
          f"data date on welcome page: {app.lbl_wel_data.cget('text')}")
    log.append(f"hotkey {app.hotkey.hotkey if app.hotkey else 'NONE'}")
    if WIN:
        check(app.tray and app.tray.ok, "tray icon added")
    else:
        check(app.tray is None and "keyboard shortcut" in app.tips.cget("text"), "Linux: no tray, shortcut tip")
    check(app.welcome.winfo_ismapped() and "push" in app.tips.cget("text"), "welcome page at start")
    hwnd = int(app.wm_frame(), 16)
    shot(hwnd, "ui welcome screenshot")
    fx = json.loads((HERE / "tests" / "fixtures.json").read_text(encoding="utf-8"))
    for s in fx["sentences"] + fx["words"]:
        app.set_input(s)
        app.lookup_input()
        app.update()
        check(app.last_ms < 500 and app.last_ex_ms < 500,
              f"ui_ms {app.last_ms:.0f} ex_ms {app.last_ex_ms:.0f} words {len(app.words)} {s}")
    app.set_input("天気の予報を食べさせられた")
    app.lookup_input()
    i = next(i for i, w in enumerate(app.words) if w.surface == "天気")
    app.select(i)
    pump()
    body = app.det.get("1.0", "end")
    check("Example sentences" in body and "Kanji" in body and "reading てんき" in body,
          "side detail: reading + dictionary form line, example sentences inline, kanji block")
    check(app.chip_fill[i] == C["olive"] and app.chip_fill[i + 2] == C["chip"], "selected chip olive, other chips grey")
    shot(hwnd, "ui screenshot")
    pos = clip.cursor_pos()
    app.show_popup("天気の予報", pos)
    pump(5)
    x, y, pw, ph = app.popup_xy
    l, t, r, b = clip.work_area(pos)
    inside = l <= x and x + pw <= r and t <= y and y + ph <= b
    near = abs(x - pos[0]) <= 50 or x == r - pw
    check(inside and app.popup_ms < 500, f"popup_ms {app.popup_ms:.0f} inside_work_area {inside} near_cursor {near}")
    ptxt = app.popup_txt.get("1.0", "end")
    check("weather" in ptxt and "heavens" in ptxt and "spirit" in ptxt, "popup kanji lines (天 気)")
    check(app.popup_txt.tag_cget("word", "font") == str(app.f_pop_b), "popup word bold")
    shot(int(app.popup.wm_frame(), 16), "ui popup screenshot")
    app.close_popup()
    # settings page + toggles: both on -> popup + side filled; both off -> warning
    app.q.put(("tray", "settings", None))
    pump()
    check(app.page_settings.winfo_ismapped(), "tray Settings opens settings page")
    app.geometry(f"{app.winfo_width()}x{app.px(480)}")     # small window: settings must scroll for the checks
    pump(3)
    y0 = app.set_canvas.yview()[0]
    if tk.TkVersion >= 9:                    # Tk 9: precision touchpad event
        app.cards[1].event_generate("<TouchpadScroll>", delta=65536 - 40, x=3, y=3)
    else:                                    # Tk 8.6 on X11: wheel = button 5
        app.cards[1].event_generate("<Button-5>", x=3, y=3)
    app.update()
    y1 = app.set_canvas.yview()[0]
    app.cards[1].event_generate("<MouseWheel>", delta=-120, x=3, y=3)
    app.update()
    y2 = app.set_canvas.yview()[0]
    check(y0 < y1 < y2 or app.set_canvas.yview()[1] - y0 >= 1.0, f"settings scroll: touchpad + wheel {y0:.2f} {y1:.2f} {y2:.2f}")
    app.set_canvas.yview_moveto(0)
    bar = app.set_bar
    bar.until = 0.0
    bar.update_state(False, False)
    hidden = not bar.find_all()
    bar.update_state(True, False)
    thin_w = bar.bbox("all")[2] - bar.bbox("all")[0] if bar.find_all() else 0
    shot(hwnd, "ui settings scroll bar screenshot")
    bar.update_state(True, True)
    wide_w = bar.bbox("all")[2] - bar.bbox("all")[0]
    thin, wide = 0 < thin_w, wide_w > thin_w
    bar.event_generate("<Button-1>", x=app.px(6), y=bar.winfo_height() - 2)
    bar.event_generate("<ButtonRelease-1>", x=app.px(6), y=bar.winfo_height() - 2)
    app.update()
    jumped = app.set_canvas.yview()[1] > 0.99
    check(hidden and thin and wide and jumped, f"scroll bar: hidden far, thin near, wide on hover, track click "
                                              f"{hidden} {bool(thin)} {wide} {jumped}")
    app.set_canvas.yview_moveto(0)
    bar.update_state(False, False)
    shot(hwnd, "ui settings screenshot")
    app.v_popup.set(True)
    app.v_side.set(True)
    app.v_front.set(False)
    app._toggle_show()
    app.set_input("")
    app.show_result("学校", pos)
    pump(3)
    check(app.popup is not None and [w.surface for w in app.words] == ["学校"] and app.page_main.winfo_ismapped(),
          "both on: popup + side window")
    app.close_popup()
    app.v_popup.set(False)
    app.v_side.set(False)
    app._toggle_show()
    check(app.lbl_warn.cget("text") == WARN_BOTH_OFF, "both off: warning shown in settings")
    app.v_popup.set(True)
    app._toggle_show()
    check(app.lbl_warn.cget("text") == "", "popup on again: warning removed")
    if clip.GLOBAL_HOTKEY:
        app._change_hotkey(app.s["hotkey"])
        check(app.hk_pills[app.s["hotkey"]].selected, "hotkey pill marked")
    # poll survives an error (X1)
    real = app.show_result
    app.show_result = lambda *a: 1 / 0
    app.q.put(("hotkey", "天気", pos))
    pump()
    app.show_result = real
    app.q.put(("hotkey", "this is a long English sentence", pos))
    pump()
    check(app.status.cget("text") == NO_TEXT, "poll alive after lookup error; long English selection refused")
    # English search: Japanese words for an English word (needs English index in the database)
    app.close_popup()
    app.show_main()
    app.set_input("weather")
    app.lookup_input()
    check(not app.dict.has_english or (app.words and app.words[0].surface == "天気"),
          f"English search: weather -> {[w.surface for w in app.words[:3]]} (index {app.dict.has_english})")
    if app.dict.has_english:
        shot(hwnd, "ui english screenshot")
    # update in progress blocks lookup (X2)
    app.updating = True
    app.lookup_input()
    check(app.status.cget("text").startswith("The update is in progress"), "lookup blocked during update")
    app.updating = False
    # minimum width: nothing cut (search button, settings rows); left / right edge
    app.show_main()
    app.geometry(f"{app.px(200)}x{app.px(600)}")
    pump(3)
    check(app.winfo_width() >= app.min_w, f"min width {app.min_w} px kept (asked {app.px(200)})")
    bx = app.btn_look.winfo_rootx() + app.btn_look.winfo_width() - app.winfo_rootx()
    check(bx <= app.winfo_width(), "search button not cut at min width")
    app.show_settings()
    pump(3)
    cut = [fr for fr in app.card_frames if fr.winfo_width() < fr.winfo_reqwidth()]
    check(not cut, "settings rows not cut at min width")
    # data date + server check result lines (no network in selftest), start settings shown
    check(app.lbl_data.cget("text").startswith("Dictionary data updated: 20"), "data date in settings")
    app._check_done(["JMdict_e.gz"], None)
    check("new data is available (JMdict_e.gz)" in app.lbl_check.cget("text")
          and app.status.cget("text").startswith("New dictionary data"), "check result: new data")
    check(not app.updating, "auto update off: no update after new data")
    if WIN:
        check(clip.HOTKEY_CANDIDATES == ["Ctrl+Alt+D", "Ctrl+Shift+D", "Ctrl+Alt+Space"]
              and not hasattr(app, "v_auto"), "hotkeys Ctrl+Alt+D / Ctrl+Shift+D / Ctrl+Alt+Space; no copy auto-lookup switch")
    app._check_done(None, OSError("no network"))
    check("did not complete (no network)" in app.lbl_check.cget("text"), "check result: error")
    check(app.v_autostart.get() == AUTOSTART.exists(), f"start at sign-in switch = shortcut ({app.autostart})")
    # dark theme: content made again, input + words kept; then light again
    app.show_main()
    app.set_input("天気の予報")
    app.lookup_input()
    app._set_theme("dark")
    pump()
    check(app.dark and app.det.cget("bg") == THEMES["dark"]["card"] and app.inp.get("1.0", "end-1c") == "天気の予報"
          and len(app.words) > 0 and app.theme_pills["dark"].selected, "dark theme: window made again, input kept")
    shot(hwnd, "ui dark screenshot")
    app.show_settings()
    pump(3)
    shot(hwnd, "ui dark settings screenshot")
    app._set_theme("light")
    pump()
    check(not app.dark and app.det.cget("bg") == THEMES["light"]["card"], "light theme again")
    h1 = app.f_norm.metrics("linespace")
    app._set_text_scale(1.5)
    pump()
    h2 = app.f_norm.metrics("linespace")
    check(h2 > 1.3 * h1 and app.size_pills[1.5].selected and app.inp.get("1.0", "end-1c") == "天気の予報",
          f"text size 150%: line height {h1} -> {h2} px, input kept")
    app._set_text_scale(1.0)
    pump()
    app.show_settings()
    app.go_home()
    pump(3)
    check(app.welcome.winfo_ismapped() and not app.words and app.inp.get("1.0", "end-1c") == ""
          and not app.page_settings.winfo_ismapped(), "home button: welcome page, empty input, settings closed")
    shot(hwnd, "ui home screenshot")
    app.show_main()
    for side in ("left", "right"):
        app._place_side_window(force=True, side=side)
        pump(3)
        l, t, r, b = clip.work_area()
        x = app.winfo_rootx()
        good = abs(x - l) < app.px(40) if side == "left" else abs(x + app.winfo_width() - r) < app.px(40)
        check(good, f"move window to {side} edge")
    # close button = hide to tray; tray Open = back
    app.on_close()
    pump(3)
    check(app.state() == "withdrawn", "close button hides window")
    app.q.put(("tray", "open", None))
    pump()
    check(app.state() == "normal", "tray Open shows window")
    app.q.put(("tray", "quit", None))
    pump(3)
    check(not app.alive, "tray Quit ends app")
    check((SETTINGS.stat().st_mtime if SETTINGS.exists() else None) == mtime, "settings file not changed")
    out = HERE / "check" / "ui_selftest.txt"
    out.write_text("\n".join(log) + f"\nRESULT {'PASS' if ok else 'FAIL'}\n", encoding="utf-8")
    return 0 if ok else 1


def lookup_command():
    """Linux: the command for the desktop keyboard shortcut (this Python + this app)."""
    import shlex
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(HERE / 'jpdict_app.pyw'))} --lookup-selection"


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(run_selftest())
    if not WIN and any(a in sys.argv for a in ("--install-launcher", "--install-shortcut", "--install-gnome-extension")):
        import jpdict_linux_setup
        sys.exit(jpdict_linux_setup.main(sys.argv[1:], lookup_command()))
    if another_copy_runs():
        sys.exit(0)
    app = App()
    if "--minimized" in sys.argv or ("--startup" in sys.argv and app.s["start_hidden"]):
        app.hide()
    if not WIN and "--lookup-selection" in sys.argv:    # no copy was running: start hidden, then look up
        app.hide()
        EVENTS.put(("hotkey", LOOKUP_TEXT, None))
    app.mainloop()
