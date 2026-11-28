"""Linux desktop integration for junjisho: app menu entry, sign-in start entry, GNOME keyboard shortcut.

Inputs:  this Python (sys.executable) + jpdict_app.pyw path; GNOME gsettings for the shortcut.
Outputs: ~/.local/share/applications/junjisho.desktop (--install-launcher),
         ~/.config/autostart/junjisho.desktop (Settings > Start, via write_desktop_entry),
         GNOME extension junjisho-pointer (--install-gnome-extension; popup at the mouse on Wayland),
         GNOME custom keybinding 'junjisho lookup' (--install-shortcut [KEY], default Ctrl+Shift+D; Ubuntu uses Ctrl+Alt+D for show desktop).
Usage:   python jpdict_app.pyw --install-launcher   |   python jpdict_app.pyw --install-shortcut Ctrl+Shift+D
"""
import ast
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE / "jpdict_app.pyw"
ICON = HERE / "assets" / "junjisho icon 256.png"
MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
KB_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/junjisho/"
_RESERVED = set(" \t\n\"'\\><~|&;$*?#()`")


def _exec_arg(a):
    """Quote 1 argument for the Exec key (Desktop Entry spec)."""
    if not any(c in _RESERVED for c in a):
        return a
    esc = {'"': '\\\\"', "`": "\\\\`", "$": "\\\\$", "\\": "\\\\\\\\"}   # spec escape, then string escape
    return '"' + "".join(esc.get(c, c) for c in a) + '"'


def write_desktop_entry(path, *args, autostart=None):
    """Write a .desktop file that starts this app with args. Raise OSError on failure."""
    path = pathlib.Path(path)
    exec_line = " ".join(_exec_arg(a) for a in [sys.executable, str(APP), *args])
    lines = ["[Desktop Entry]", "Type=Application", "Name=junjisho", "Comment=Offline Japanese dictionary",
             f"Exec={exec_line}", f"Icon={ICON}", "Terminal=false", "Categories=Office;Dictionary;",
             "StartupWMClass=junjisho"]
    if autostart if autostart is not None else "autostart" in path.parts:
        lines.append("X-GNOME-Autostart-enabled=true")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def install_launcher():
    base = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local" / "share")
    path = base / "applications" / "junjisho.desktop"
    write_desktop_entry(path, autostart=False)
    return path


def gnome_key(hotkey):
    """'Ctrl+Alt+D' -> '<Control><Alt>d'."""
    mods = {"ctrl": "<Control>", "control": "<Control>", "alt": "<Alt>", "shift": "<Shift>",
            "super": "<Super>", "win": "<Super>"}
    parts = [p.strip() for p in hotkey.split("+") if p.strip()]
    if len(parts) < 2 or any(p.lower() not in mods for p in parts[:-1]):
        raise ValueError(f"not a valid key: {hotkey}")
    return "".join(mods[p.lower()] for p in parts[:-1]) + parts[-1].lower()


def _gs(*args):
    r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
    if r.returncode:
        raise OSError(r.stderr.strip() or f"gsettings {' '.join(args)} failed")
    return r.stdout.strip()


def install_gnome_shortcut(command, hotkey="Ctrl+Shift+D"):
    """Add or update the GNOME custom shortcut 'junjisho lookup'. Raise OSError / ValueError on failure."""
    binding = gnome_key(hotkey)
    cur = _gs("get", MEDIA_KEYS, "custom-keybindings")
    paths = list(ast.literal_eval(cur.replace("@as ", "", 1)))
    if KB_PATH not in paths:
        _gs("set", MEDIA_KEYS, "custom-keybindings", str(paths + [KB_PATH]))
    schema = f"{MEDIA_KEYS}.custom-keybinding:{KB_PATH}"
    _gs("set", schema, "name", "junjisho lookup")
    _gs("set", schema, "command", command)
    _gs("set", schema, "binding", binding)
    return binding


EXT_UUID = "junjisho-pointer@joonj-labs"
EXT_SRC = HERE / "linux" / "gnome-extension" / EXT_UUID


def install_gnome_extension():
    """Link the pointer extension into ~/.local/share/gnome-shell/extensions and add it to the enabled list.
    GNOME on Wayland loads a new extension only after the next log in. Return the link path."""
    base = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local" / "share")
    link = base / "gnome-shell" / "extensions" / EXT_UUID
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        if link.resolve() != EXT_SRC.resolve():
            raise OSError(f"{link} exists and is not this extension")
    else:
        link.symlink_to(EXT_SRC, target_is_directory=True)
    cur = _gs("get", "org.gnome.shell", "enabled-extensions")
    enabled = list(ast.literal_eval(cur.replace("@as ", "", 1)))
    if EXT_UUID not in enabled:
        _gs("set", "org.gnome.shell", "enabled-extensions", str(enabled + [EXT_UUID]))
    return link


def main(argv, command):
    if "--install-launcher" in argv:
        print(f"App menu entry: {install_launcher()}")
    if "--install-gnome-extension" in argv:
        try:
            print(f"GNOME extension: {install_gnome_extension()}\n"
                  "Log out and log in again: then the popup opens at the mouse.")
        except (OSError, ValueError, SyntaxError) as ex:
            print(f"The extension was not installed: {ex}")
            return 1
    if "--install-shortcut" in argv:
        i = argv.index("--install-shortcut")
        key = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else "Ctrl+Shift+D"
        if "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
            print("This is not GNOME. Add a keyboard shortcut in your desktop settings with this command:\n"
                  f"  {command}")
            return 1
        try:
            b = install_gnome_shortcut(command, key)
        except (OSError, ValueError, SyntaxError) as ex:
            print(f"The shortcut was not made: {ex}")
            return 1
        print(f"GNOME shortcut {b} runs: {command}\n"
              "If the key does nothing, another shortcut uses it: run again with another key, "
              "for example --install-shortcut Ctrl+Alt+J.")
    return 0
