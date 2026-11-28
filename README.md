# junjisho

Offline Japanese–English dictionary for the desktop. Select Japanese text in any app, push a key, and junjisho
shows each word with its reading, pitch accent, meanings, example sentences and kanji. No AI and no network at
lookup time: all data is in a local SQLite database.

- Sentence → words: the MeCab parser (fugashi + UniDic) splits text and finds the dictionary form of conjugated
  words (食べさせられた → 食べる, causative + passive + past).
- Popup near the mouse cursor and / or a side window with a clickable word strip.
- English → Japanese search (type `weather` to see 天気, 天候, …).
- Light and dark themes (or follow the system), start at sign-in, dictionary data update from Settings.

## Platforms

| | Windows 10 / 11 | Linux (X11 or Wayland) |
|---|---|---|
| Lookup from other apps | Global hotkey (Ctrl+Alt+D, Ctrl+Shift+D or Ctrl+Alt+Space). The app copies the selection. | A desktop keyboard shortcut runs `jpdict_app.pyw --lookup-selection`. It reads the selected text (PRIMARY selection). |
| Tray icon | Yes. The close button hides the window to the tray. | No. The close button hides the window; start junjisho again to open it. |
| Start at sign-in | `Startup\junjisho.lnk` | `~/.config/autostart/junjisho.desktop` |
| System theme | Windows app mode | GNOME colour scheme (or `GTK_THEME=…:dark`) |

Tested on Windows 11 (Python 3.14, Tk 9.0) and Ubuntu 26.04 GNOME 50 on Wayland (system Python 3.14, Tk 8.6).

## Install

You need Python 3.12 or later with Tkinter, and about 550 MB of disk space (dictionary data about 240 MB,
parser dictionary about 250 MB).

```bash
git clone https://github.com/joonj-labs/junjisho.git
cd junjisho
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux: source .venv/bin/activate
pip install -r requirements.txt
python jpdict_fetch.py     # downloads 4 data files (about 25 MB) to data/raw/
python jpdict_build.py     # makes data/dict.sqlite (about 210 MB, about 1 minute)
```

Linux packages (Debian / Ubuntu names):

```bash
sudo apt install python3-tk python3-venv fonts-noto-cjk wl-clipboard x11-utils x11-xserver-utils
# X11 session: xclip instead of wl-clipboard
```

Use the system Python on Linux (`/usr/bin/python3`). Standalone Python builds (for example uv-managed or
python-build-standalone) include a Tk without Xft: Tk then cannot use the installed fonts and shows no Japanese
text.

## Run

```bash
python jpdict_app.pyw            # Windows: pythonw jpdict_app.pyw (no console window)
```

### Linux: keyboard shortcut and app menu entry

junjisho cannot register a global key on Linux (Wayland does not allow it). Add a desktop keyboard shortcut that
runs the lookup command. Settings > Lookup shows the exact command and has a **Copy command** button.

GNOME can do it in one step:

```bash
python jpdict_app.pyw --install-shortcut Ctrl+Shift+D  # GNOME custom shortcut "junjisho lookup"
python jpdict_app.pyw --install-launcher              # app menu entry with the junjisho icon
python jpdict_app.pyw --install-gnome-extension       # popup at the mouse + click-to-close on Wayland (log out + in once)
```

Ubuntu uses Ctrl+Alt+D for "show desktop", so the Linux default is Ctrl+Shift+D. GNOME takes the key in all apps.

Other desktops (KDE, Xfce, …): add a custom shortcut in the keyboard settings with the command from
Settings > Lookup. If junjisho is not running, the command starts it without a window and shows the popup.

On Linux, the close button hides the window and junjisho keeps running, so the shortcut is fast (about 0.1 s).
To open the window again, start junjisho again (app menu or `python jpdict_app.pyw`). Settings > Quit ends it.

Popup on Wayland: junjisho runs on XWayland, which sees the mouse and clicks only over X11 windows. The small
GNOME Shell extension in `linux/gnome-extension/` gives junjisho the real mouse position and button state: the
popup opens at the mouse and closes when you click anywhere outside it. GNOME loads a new or updated extension
only after you log out and log in. Without the extension (other desktops), the popup can open at an old position
and closes only with Esc: use the side window (Settings > Hotkey result) instead.

Text size: on a high-density screen the text can look small. Use Settings > Window > Text size (100–175 %).
It scales the text, the popup, the side window and the icons together.

## Use

- Select Japanese text in any app, then push the hotkey (Windows) or your shortcut (Linux).
- Or type or paste text in the box, then push Enter. Type an English word to see Japanese words for it.
- Click a word for its meanings, pitch, examples and kanji. Right-click a word to copy it.
- Settings (gear icon): popup and side window, theme, text size (100–175 %), start at sign-in, data check and update,
  About (credits).

## Update the dictionary data

Settings > Data > **Update dictionary data**, or run `python jpdict_fetch.py && python jpdict_build.py`.
junjisho can check the server for new data at each start (HEAD requests only). It downloads only when you
click Update, or when you turn on automatic update.

## Development

See [AGENTS.md](AGENTS.md) for the module map, the checks and the rules for changes.

```bash
python -m unittest tests.test_jpdict -v   # needs data/dict.sqlite
python jpdict_verify_all.py               # database checks + unit tests + speed bench -> check/
```

## License

Code: [MIT](LICENSE). Icons and data credits: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
The dictionary data is not in this repository. You download it at setup. It is under CC BY-SA 4.0 (JMdict,
KANJIDIC2, Kanjium) and CC BY 2.0 FR (Tatoeba sentences).
