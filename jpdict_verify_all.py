"""Run all script checks of the JP dictionary app and write 1 result file (S17 / S22).

Checks:  AC07 db indexes + 1000 random key lookups (median < 1 ms, max < 20 ms); AC11 / AC12 / AC16 unit tests
         (tests\\test_jpdict.py; GUI key test stays skipped unless JPDICT_GUI_TEST=1); AC13 speed bench.
         UI selftest (pythonw jpdict_app.pyw --selftest) is separate: it opens windows.
Inputs:  data\\dict.sqlite, tests\\.
Outputs: check/verify_all_result.txt
Usage:   python jpdict_verify_all.py
"""
import datetime
import io
import pathlib
import random
import sqlite3
import statistics
import time
import unittest

import jpdict_bench

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "check" / "verify_all_result.txt"
INDEXES = {"i_kform": "kform", "i_rform": "rform", "i_kanji": "kanji", "i_ex": "ex_link"}


def check_db():
    """AC07: index per key column + timing of 1000 random single-key lookups."""
    con = sqlite3.connect(f"file:{HERE / 'data' / 'dict.sqlite'}?mode=ro", uri=True)
    idx = {name: tbl for name, tbl in con.execute("SELECT name, tbl_name FROM sqlite_master WHERE type='index'")}
    lines, ok = [], True
    for name, tbl in INDEXES.items():
        have = name in idx or (tbl == "kanji" and "sqlite_autoindex_kanji_1" in idx)   # kanji: PRIMARY / UNIQUE
        ok &= have
        lines.append(f"{'PASS' if have else 'FAIL'} index on {tbl} ({name if name in idx else 'autoindex'})")
    keys = [r[0] for r in con.execute("SELECT text FROM kform")]
    random.seed(1)
    times = []
    for k in random.sample(keys, 1000):
        t0 = time.perf_counter()
        con.execute("SELECT seq, rank FROM kform WHERE text=?", (k,)).fetchall()
        times.append(time.perf_counter() - t0)
    med, mx = statistics.median(times) * 1000, max(times) * 1000
    good = med < 1 and mx < 20
    ok &= good
    lines.append(f"{'PASS' if good else 'FAIL'} 1000 kform lookups median {med:.3f} ms max {mx:.2f} ms "
                 "(limit 1 / 20 ms)")
    con.close()
    return ok, lines


def run_unittests():
    buf = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromName("tests.test_jpdict")
    res = unittest.TextTestRunner(stream=buf, verbosity=2).run(suite)
    lines = buf.getvalue().strip().splitlines()
    return res.wasSuccessful(), lines


def main():
    parts = [("AC07 db", check_db), ("AC11 AC12 AC16 unit tests", run_unittests), ("AC13 bench", jpdict_bench.bench)]
    out, ok_all = [f"verify_all {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} (local time)"], True
    for title, fn in parts:
        ok, lines = fn()
        ok_all &= ok
        out += ["", f"== {title}: {'PASS' if ok else 'FAIL'}"] + lines
    out += ["", f"RESULT {'PASS' if ok_all else 'FAIL'}"]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
