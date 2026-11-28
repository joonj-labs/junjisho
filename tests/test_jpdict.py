"""Unit tests for junjisho: fixture words (verify/fixture_expectations.json), speed, offline imports,
Linux helpers, hotkey copy (Windows GUI test, opt-in).

Inputs:  data/dict.sqlite (build first: jpdict_fetch.py + jpdict_build.py), tests/fixtures.json.
Outputs: unittest result on stdout.
Usage:   python -m unittest tests.test_jpdict -v   (run from the repo root; the Windows hotkey test opens a small
         test window and runs only with JPDICT_GUI_TEST=1)
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import jpdict_clip as clip  # noqa: E402
import jpdict_clip_linux  # noqa: E402
import jpdict_linux_setup  # noqa: E402
from jpdict_lookup import Dictionary  # noqa: E402

FX = json.loads((HERE / "tests" / "fixtures.json").read_text(encoding="utf-8"))


class TestLookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Dictionary()

    def one(self, text):
        return [w for w in self.d.lookup(text) if w.content]

    def test_conjugated_verb(self):
        (w,) = self.one("食べさせられた")
        self.assertEqual((w.base, w.base_reading), ("食べる", "たべる"))
        self.assertEqual([lab for _, lab in w.chain], ["causative", "passive", "past"])
        self.assertEqual(w.entries[0]["seq"], 1358280)
        self.assertEqual(w.pitch[0][1], [2])

    def test_exact_word(self):
        (w,) = self.one("天気")
        self.assertEqual(w.entries[0]["seq"], 1438690)
        self.assertEqual(w.entries[0]["s"][0]["gloss"][0], "weather")
        self.assertEqual(w.pitch[0][:2], ("てんき", [1]))

    def test_compound_split_by_parser(self):
        self.assertEqual([w.surface for w in self.one("研究生活")], ["研究", "生活"])
        self.assertEqual([w.surface for w in self.one("量子化学的")], ["量子化学", "的"])

    def test_single_kanji(self):
        (w,) = self.one("鬱")
        self.assertEqual(w.entries[0]["seq"], 2036080)
        self.assertIn("ウツ", w.kanji[0][1]["on"])

    def test_no_match_string(self):
        words = self.one(FX["no_match"][0])
        texts = [w.surface for w in words] + [s for w in words for s, _ in w.segments]
        self.assertFalse(any(len(t) >= 2 and self.d.is_word(t) for t in texts))
        self.assertEqual(len({c for w in words for c, _ in w.kanji}), 3)

    def test_fields_and_speed(self):
        for s in FX["sentences"]:
            self.d.lookup(s)
            t0 = time.perf_counter()
            words = self.d.lookup(s)
            self.assertLess(time.perf_counter() - t0, 0.5, s)
            for w in words:
                if w.content and w.entries:
                    self.assertTrue(w.base and w.base_reading and w.pos_ja, w.surface)
                    self.assertTrue(w.entries[0]["s"][0]["gloss"], w.surface)

    def test_examples_lazy(self):
        (w,) = self.one("天気")
        ex = self.d.examples(w, 3)
        self.assertTrue(0 < len(ex) <= 3)


class TestOffline(unittest.TestCase):
    def test_no_network_imports(self):
        for f in list(HERE.glob("jpdict_*.py")) + [HERE / "jpdict_app.pyw"]:
            if f.name == "jpdict_fetch.py":      # update download only, never at lookup
                continue
            src = f.read_text(encoding="utf-8")
            if f.name == "jpdict_ipc.py":        # local Unix socket only (Linux single instance)
                self.assertEqual(set(re.findall(r"socket\.(AF_\w+)", src)), {"AF_UNIX"})
                src = re.sub(r"^import socket$", "", src, flags=re.M)
            self.assertIsNone(re.search(r"^\s*(import|from)\s+(socket|urllib|http|requests)\b", src, re.M), f.name)


class TestLinuxHelpers(unittest.TestCase):
    def test_gnome_key(self):
        self.assertEqual(jpdict_linux_setup.gnome_key("Ctrl+Alt+D"), "<Control><Alt>d")
        self.assertEqual(jpdict_linux_setup.gnome_key("Ctrl+Shift+Space"), "<Control><Shift>space")
        with self.assertRaises(ValueError):
            jpdict_linux_setup.gnome_key("D")

    def test_exec_quote(self):
        q = jpdict_linux_setup._exec_arg
        self.assertEqual(q("/usr/bin/python3"), "/usr/bin/python3")
        self.assertEqual(q("/a b/jpdict_app.pyw"), '"/a b/jpdict_app.pyw"')
        self.assertEqual(q("$x"), '"\\\\$x"')

    def test_work_area_nearest_monitor(self):
        mons = [(0, 1728, 3384, 3984), (312, 0, 3384, 1728)]
        real = jpdict_clip_linux.monitors
        jpdict_clip_linux.monitors = lambda: mons
        try:
            self.assertEqual(jpdict_clip_linux.work_area((500, 100)), mons[1])
            self.assertEqual(jpdict_clip_linux.work_area((10, 3000)), mons[0])
            self.assertEqual(jpdict_clip_linux.work_area((0, 100)), mons[1])      # outside: nearest
            self.assertTrue(jpdict_clip_linux.on_a_monitor(400, 10))
            self.assertFalse(jpdict_clip_linux.on_a_monitor(100, 100))
        finally:
            jpdict_clip_linux.monitors = real

    def test_logical_to_x11(self):
        f = jpdict_clip_linux.logical_to_x11
        self.assertEqual(f(156, 0, 1692, 1992, 3384, 3984), (312, 0))       # native scaling: x 2
        self.assertEqual(f(100, 50, 1920, 1080, 1920, 1080), (100, 50))     # no scaling
        self.assertEqual(f(100, 50, 1000, 1000, 2000, 3000), (100, 50))     # ratios differ: no scaling

    @unittest.skipIf(sys.platform == "win32", "Unix socket single instance is Linux only")
    def test_ipc_round_trip(self):
        import tempfile
        import jpdict_ipc
        got = []
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.get("XDG_RUNTIME_DIR")
            os.environ["XDG_RUNTIME_DIR"] = d
            try:
                srv = jpdict_ipc.Server(got.append)
                self.assertTrue(srv.start())
                self.assertFalse(jpdict_ipc.Server(got.append).start())     # second copy: refused
                self.assertTrue(jpdict_ipc.send({"cmd": "lookup", "text": "天気"}))
                for _ in range(50):
                    if got:
                        break
                    time.sleep(0.02)
                srv.stop()
            finally:
                if old is None:
                    os.environ.pop("XDG_RUNTIME_DIR")
                else:
                    os.environ["XDG_RUNTIME_DIR"] = old
        self.assertEqual(got, [{"cmd": "lookup", "text": "天気"}])


TARGET = """
import tkinter as tk
r = tk.Tk(); r.title("jpdict hotkey test")
e = tk.Entry(r, width=30); e.pack(); e.insert(0, "天気の予報"); e.focus_set()
r.after(8000, r.destroy); r.mainloop()
"""


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("JPDICT_GUI_TEST") == "1",
                     "Windows only; sends real keys to the foreground window; run only on an idle desktop (JPDICT_GUI_TEST=1)")
class TestHotkey(unittest.TestCase):
    def test_copy_selection_in_test_window(self):
        """Separate test window (not Notepad: its tabs can hold user text) with Japanese text selected ->
        hotkey -> listener gets the text; previous clipboard text restored."""
        got = []
        lst = clip.HotkeyListener("Ctrl+Alt+D", lambda text, pos: got.append(text))
        self.assertTrue(lst.start(), lst.error)
        old = "前のクリップボード"
        clip.set_text(old)
        p = subprocess.Popen([sys.executable, "-c", TARGET])
        try:
            time.sleep(1.5)
            ps = ("$w=New-Object -ComObject WScript.Shell; $null=$w.AppActivate('jpdict hotkey test');"
                  "Start-Sleep -m 400; $w.SendKeys('^a'); Start-Sleep -m 200; $w.SendKeys('^%d')")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
            for _ in range(30):
                if got:
                    break
                time.sleep(0.1)
        finally:
            lst.stop()
            p.kill()
        self.assertEqual(got and got[0], "天気の予報")
        self.assertEqual(clip.get_text(), old)


if __name__ == "__main__":
    unittest.main()
