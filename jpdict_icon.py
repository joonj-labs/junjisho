"""Render the junjisho app icon (SVG) to PNG sizes + 1 multi-size .ico (headless Edge, stdlib only).

Inputs:  assets\\junjisho icon.svg
Outputs: assets\\junjisho icon <size>.png (16 ... 256 px, transparent), assets\\junjisho.ico (PNG entries),
         assets\\ui\\<name> <scale>.png (gear, back, search, switch on / off at screen scales 1.0 ... 3.0;
         light set + 'dark ' set)
Usage:   python jpdict_icon.py   (run again after each change of the SVG; needs Edge, Chrome, Chromium or Brave;
         other browser: set JPDICT_BROWSER to its path)
"""
import os
import pathlib
import shutil
import struct
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ASSETS = HERE / "assets"
SVG = ASSETS / "junjisho icon.svg"
EDGE = os.environ.get("JPDICT_BROWSER") or next(     # headless Chromium-type browser for SVG -> PNG
    (p for p in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", shutil.which("microsoft-edge"),
                 shutil.which("chromium"), shutil.which("chromium-browser"), shutil.which("google-chrome"),
                 shutil.which("brave-browser"), shutil.which("brave")] if p and pathlib.Path(p).exists()), "msedge")
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256]
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 256]


def png_path(size):
    return ASSETS / f"junjisho icon {size}.png"


def render_all():
    """1 Edge screenshot with every size in a row (Edge hangs on tiny windows), then crop each size with Tk."""
    import tkinter as tk
    src = SVG.read_text(encoding="utf-8")
    x, parts, boxes = 0, [], {}
    for s in SIZES:
        svg = src.replace('width="100" height="100"', f'width="{s}" height="{s}"')
        parts.append(f"<div style='position:absolute;left:{x}px;top:0'>{svg}</div>")
        boxes[s] = x
        x += s + 8
    with tempfile.TemporaryDirectory() as tmp:
        page = pathlib.Path(tmp) / "icons.html"
        sheet = pathlib.Path(tmp) / "sheet.png"
        page.write_text("<!doctype html><html><body style='margin:0;background:transparent'>" + "".join(parts)
                        + "</body></html>", encoding="utf-8")
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--default-background-color=00000000", f"--window-size={x + 20},300",
                        f"--user-data-dir={tmp}\\profile", f"--screenshot={sheet}", page.as_uri()],
                       check=True, capture_output=True, timeout=90)
        root = tk.Tk()
        root.withdraw()
        img = tk.PhotoImage(file=str(sheet))
        for s, left in boxes.items():
            out = tk.PhotoImage(width=s, height=s)
            out.tk.call(out, "copy", img, "-from", left, 0, left + s, s, "-to", 0, 0)
            out.write(str(png_path(s)), format="png")
        root.destroy()


# UI icons (logical px, drawn at each screen scale so they stay sharp).
# Line icons (gear, chevron-left, search): Feather, https://github.com/feathericons/feather,
# Copyright (c) 2013-2023 Cole Bemis, MIT licence.
OLIVE, OLIVE_DARK, HOVER, OFF = "#6B7A2E", "#4A5520", "#E6E6E6", "#D5D5D5"
GEAR = ('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 '
        '0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 '
        '1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 '
        '.33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 '
        '0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 '
        '1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 '
        '2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 '
        '1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>')
BACK = '<polyline points="15 18 9 12 15 6"/>'
HOME = '<path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>'
SEARCH = '<circle cx="11" cy="11" r="7.5"/><line x1="21" y1="21" x2="16.4" y2="16.4"/>'


def _line_icon(body, color, size, hover_fill=None, icon=24):
    off = (size - icon) / 2
    bg = f'<circle cx="{size / 2}" cy="{size / 2}" r="{size / 2}" fill="{hover_fill}"/>' if hover_fill else ""
    return (size, size, bg + f'<g transform="translate({off} {off})" fill="none" stroke="{color}" stroke-width="2" '
                             f'stroke-linecap="round" stroke-linejoin="round">{body}</g>')


def _switch(on, olive=OLIVE, off=OFF, knob_fill="#FFFFFF"):
    knob = 30 if on else 12
    return (42, 24, f'<rect x="0.5" y="0.5" width="41" height="23" rx="11.5" fill="{olive if on else off}"/>'
                    f'<circle cx="{knob}" cy="12" r="9" fill="{knob_fill}"/>')


def _search(fill, glyph):
    return (38, 38, f'<circle cx="19" cy="19" r="19" fill="{fill}"/><g transform="translate(9 9) scale(0.83)" '
                    f'fill="none" stroke="{glyph}" stroke-width="2.6" stroke-linecap="round">{SEARCH}</g>')


def _set(olive, olive_dark, hover, off, on_olive, knob, prefix=""):
    """1 icon set per theme; dark set names start with 'dark ' (same colours as THEMES in jpdict_app.pyw)."""
    return {prefix + k: v for k, v in {
        "gear": _line_icon(GEAR, olive_dark, 32), "gear hover": _line_icon(GEAR, olive_dark, 32, hover),
        "back": _line_icon(BACK, olive_dark, 32), "back hover": _line_icon(BACK, olive_dark, 32, hover),
        "home": _line_icon(HOME, olive_dark, 32), "home hover": _line_icon(HOME, olive_dark, 32, hover),
        "search": _search(olive, on_olive), "search hover": _search(olive_dark, on_olive),
        "switch on": _switch(True, olive, off, knob), "switch off": _switch(False, olive, off, knob),
    }.items()}


UI = {**_set(OLIVE, OLIVE_DARK, HOVER, OFF, "#FFFFFF", "#FFFFFF"),
      **_set("#A3B35A", "#C5D17F", "#45463F", "#55564F", "#1E1F1C", "#F0F0F0", prefix="dark ")}
UI_SCALES = [1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0]


def ui_path(name, scale):
    return ASSETS / "ui" / f"{name} {scale:g}.png"


def render_ui():
    """1 Edge screenshot per screen scale (device scale factor), then crop each UI icon with Tk."""
    import tkinter as tk
    (ASSETS / "ui").mkdir(exist_ok=True)
    slot = 64                                  # logical px per icon: integer px at every scale in UI_SCALES
    parts = [f"<svg style='position:absolute;left:{k * slot}px;top:0' width='{w}' height='{h}' "
             f"viewBox='0 0 {w} {h}' xmlns='http://www.w3.org/2000/svg'>{body}</svg>"
             for k, (w, h, body) in enumerate(UI.values())]
    root = tk.Tk()
    root.withdraw()
    with tempfile.TemporaryDirectory() as tmp:
        page = pathlib.Path(tmp) / "ui.html"
        page.write_text("<!doctype html><html><body style='margin:0;background:transparent'>" + "".join(parts)
                        + "</body></html>", encoding="utf-8")
        for sc in UI_SCALES:
            sheet = pathlib.Path(tmp) / f"ui {sc:g}.png"
            subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            f"--force-device-scale-factor={sc}", "--default-background-color=00000000",
                            f"--window-size={slot * len(UI) + 20},200", f"--user-data-dir={tmp}\\profile",
                            f"--screenshot={sheet}", page.as_uri()], check=True, capture_output=True, timeout=90)
            img = tk.PhotoImage(file=str(sheet))
            for k, (name, (w, h, _)) in enumerate(UI.items()):
                x0, pw, ph = round(k * slot * sc), round(w * sc), round(h * sc)
                out = tk.PhotoImage(width=pw, height=ph)
                out.tk.call(out, "copy", img, "-from", x0, 0, x0 + pw, ph, "-to", 0, 0)
                out.write(str(ui_path(name, sc)), format="png")
    root.destroy()


def read_png_rgba(path):
    """Decode 8-bit RGBA PNG (as Tk writes it) to (w, h, bytes RGBA). Stdlib only."""
    import zlib
    raw = pathlib.Path(path).read_bytes()
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(raw):
        n, tag = struct.unpack(">I4s", raw[pos:pos + 8])
        body = raw[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", body[:10])
            assert (depth, ctype) == (8, 6), f"{path}: need 8-bit RGBA"
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    data, stride, out, prev = zlib.decompress(idat), w * 4, bytearray(), bytearray(w * 4)
    for y in range(h):
        f, line = data[y * (stride + 1)], bytearray(data[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - 4] if i >= 4 else 0
            b, c = prev[i], (prev[i - 4] if i >= 4 else 0)
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out += line
        prev = line
    return w, h, bytes(out)


def bmp_entry(size):
    """32-bit BGRA DIB icon entry (classic format: Tk title bar + old readers), AND mask all 0 (alpha used)."""
    w, h, rgba = read_png_rgba(png_path(size))
    rows = [rgba[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    xor = b"".join(bytes(v for i in range(0, len(r), 4) for v in (r[i + 2], r[i + 1], r[i], r[i + 3]))
                   for r in reversed(rows))
    mask = bytes(((w + 31) // 32) * 4 * h)
    head = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(xor) + len(mask), 0, 0, 0, 0)
    return head + xor + mask


def build_ico():
    """ICO: BMP entries <= 48 px (title bar, tray), PNG entries above (Windows Vista and later)."""
    data = [bmp_entry(s) if s <= 48 else png_path(s).read_bytes() for s in ICO_SIZES]
    head = struct.pack("<HHH", 0, 1, len(data))
    off = 6 + 16 * len(data)
    entries = b""
    for s, d in zip(ICO_SIZES, data):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(d), off)
        off += len(d)
    (ASSETS / "junjisho.ico").write_bytes(head + entries + b"".join(data))


if __name__ == "__main__":
    render_all()
    for s in SIZES:
        print("png", s, png_path(s).stat().st_size)
    build_ico()
    print("ico", (ASSETS / "junjisho.ico").stat().st_size)
    render_ui()
    print("ui", len(list((ASSETS / "ui").glob("*.png"))), "png (", len(UI), "icons x", len(UI_SCALES), "scales)")
