# AGENTS.md — working on junjisho

Guide for contributors and coding agents. User-facing setup is in [README.md](README.md).

## What it is

Desktop offline Japanese–English dictionary: Tkinter UI, SQLite database built from public dictionary files,
MeCab parser (fugashi + unidic-lite). Windows and Linux. No network at lookup time.

## Layout

| Path | Role |
|---|---|
| `jpdict_app.pyw` | UI (Tk): main window, word strip, detail view, popup, settings page, themes, `--selftest`. Entry point. |
| `jpdict_lookup.py` | Core lookup: parse text → word groups → JMdict entries, pitch, kanji, examples; English search. No UI. |
| `jpdict_build.py` | Build `data/dict.sqlite` from `data/raw/` (JMdict, KANJIDIC2, Kanjium accents, Tanaka examples). |
| `jpdict_fetch.py` | Download the 4 raw files (`data/raw/`, `data/sources.json`); `--check` = HEAD only. |
| `jpdict_clip.py` | Platform dispatch → `jpdict_clip_win.py` or `jpdict_clip_linux.py` (same public names). |
| `jpdict_clip_win.py` | Windows: global hotkey (RegisterHotKey), clipboard, monitor work area, window screenshot (ctypes). |
| `jpdict_clip_linux.py` | Linux: PRIMARY selection, clipboard, monitors (xrandr), pointer (Tk). No global hotkey. |
| `jpdict_tray.py` | Windows tray icon (Shell_NotifyIcon, ctypes) + second-start message to the running copy. |
| `jpdict_ipc.py` | Linux single instance + `--lookup-selection` messages (Unix socket in `$XDG_RUNTIME_DIR`). |
| `jpdict_linux_setup.py` | Linux `.desktop` files (app menu, autostart), GNOME custom shortcut, GNOME extension link. |
| `linux/gnome-extension/junjisho-pointer@joonj-labs/` | GNOME Shell extension (v2): D-Bus `GetPointer` (mouse position + stage size) and `GetPointerButtons` (+ button down) for the popup on Wayland. GNOME loads changes only after a new login. |
| `jpdict_icon.py` | Dev tool: render `assets/junjisho icon.svg` + UI icons to PNG / ICO (headless Chromium-type browser). |
| `jpdict_appid.ps1` | Windows: write the taskbar app ID on `.lnk` files. |
| `jpdict_bench.py`, `jpdict_verify_all.py` | Speed bench; all script checks → `check/verify_all_result.txt`. |
| `tests/` | `test_jpdict.py` (unittest), `fixtures.json` (sentences + words). |
| `verify/fixture_expectations.json` | Expected values for the fixture words, made from the raw files by an independent script (method in the file). |
| `assets/` | App icon (SVG source, PNG sizes, ICO), `ui/` icon PNGs per screen scale, light + `dark` sets. |

Not in git (see `.gitignore`): `data/` (download + build), `check/` (outputs), `jpdict_settings.json` (user
settings), maintainer notes (`HANDOFF.md`, `PLAN.md`, `PROGRESS.md`, `setup/`).

## Set up

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python jpdict_fetch.py && python jpdict_build.py        # about 25 MB download, about 1 minute build
```

Linux needs the system Python with Tkinter (`python3-tk`; standalone Python builds have Tk without Xft = no CJK
fonts), a CJK font (`fonts-noto-cjk`), `wl-clipboard` (Wayland) or `xclip` (X11), and `xrandr` + `xprop`.

## Checks (run before each commit)

| Command | What | Notes |
|---|---|---|
| `python -m unittest tests.test_jpdict -v` | Lookup fixtures, speed, offline imports, Linux helpers, IPC | Needs `data/dict.sqlite`. The Windows hotkey test is skipped unless `JPDICT_GUI_TEST=1`. |
| `python jpdict_verify_all.py` | Database indexes + timing, unit tests, bench | Writes `check/verify_all_result.txt`. |
| `python jpdict_app.pyw --selftest` | UI check: opens windows, popup, settings, themes; writes `check/ui_selftest.txt` | Opens real windows. Windows: also registers the hotkeys and takes screenshots; do not run while junjisho runs. Agents: ask the user first. |

## Rules for changes

- **Keep both platforms working.** Platform code goes only in the platform modules, or behind `WIN`
  (`jpdict_app.pyw`) or `clip.GLOBAL_HOTKEY`. Both `jpdict_clip_*` modules must give the same public names.
- **No network at lookup time.** Only `jpdict_fetch.py` (data update) may import network modules;
  `jpdict_ipc.py` may use `socket` with `AF_UNIX` only. `TestOffline` enforces this.
- **Never send real keys or mouse input in automatic tests.** The Windows GUI hotkey test is opt-in for this
  reason: an earlier version sent keys to the wrong window.
- **Do not commit data or outputs:** `data/`, `check/`, `jpdict_settings.json`.
- **Fixtures:** if you change `tests/fixtures.json` words, make `verify/fixture_expectations.json` again from
  the raw files with an independent script (not with `jpdict_lookup.py`), and update the asserts in the tests.
- **Module docstring** at the top of each script: purpose, Inputs, Outputs, Usage.
- **Icons:** edit the SVG, then run `python jpdict_icon.py`. Do not edit the PNGs by hand.
- Line endings: LF (see `.gitattributes`); `.ps1` files CRLF.
- UI text: short, plain English (Simplified Technical English style: 1 instruction per sentence, active voice).

## Known limits

- Tk does not rescale when a window moves to a monitor with another scale (scale is read at start).
- Linux fonts (Xft) take their size from `Xft.dpi` and ignore `tk scaling`: Text size multiplies the font points
  (`fsize`, `FONT_MULT`); `tk scaling` still sets window sizes and icons. On Windows `tk scaling` scales the fonts.
- Linux / Wayland: XWayland knows the mouse and clicks only over X11 windows. GNOME: the junjisho-pointer extension
  gives the real position (logical coordinates x (X11 screen / stage) = X11 coordinates, `clip.cursor_pos`), and
  the app polls `GetPointerButtons` 10 times per second while a popup is open to close it on a click outside
  (`_popup_click_poll`). Other desktops: old position; popup closes on focus loss or Esc.
- Linux: no tray icon. GNOME on Wayland ignores Tk `iconify`, so the close button hides (`withdraw`) and a second
  start opens the window through `jpdict_ipc`.
- Linux Tk scaling comes from `Xft.dpi` (`linux_dpi`): XWayland can report 96 DPI on a HiDPI screen.
- macOS: not supported (no hotkey, tray or autostart code).
