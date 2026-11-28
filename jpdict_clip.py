"""Platform dispatch for the clipboard / hotkey / screen helpers of junjisho.

Windows: jpdict_clip_win (ctypes: RegisterHotKey, clipboard, monitor work area, PrintWindow).
Linux:   jpdict_clip_linux (Tk clipboard, PRIMARY selection, xrandr monitors; no global hotkey:
         the desktop runs `jpdict_app.pyw --lookup-selection` from a keyboard shortcut).
Both modules give the same names: GLOBAL_HOTKEY, HOTKEY_CANDIDATES, seq, get_text, set_text, cursor_pos,
work_area, on_a_monitor, capture_window_png, HotkeyListener, register_first_free, selftest.
Usage:   import jpdict_clip as clip   |   python jpdict_clip.py  (selftest)
"""
import sys

if sys.platform == "win32":
    from jpdict_clip_win import *  # noqa: F401,F403
    GLOBAL_HOTKEY = True
else:
    from jpdict_clip_linux import *  # noqa: F401,F403

if __name__ == "__main__":
    print("\n".join(selftest()))  # noqa: F405
