"""Speed bench for the lookup core (AC13): lookup() per sentence and examples() per word.

Inputs:  data\\dict.sqlite, tests\\fixtures.json (10 sentences).
Outputs: list of result lines (also printed); PASS if max lookup() < 0.5 s and max examples() < 0.5 s.
Usage:   python jpdict_bench.py
"""
import json
import pathlib
import statistics
import time

from jpdict_lookup import Dictionary

HERE = pathlib.Path(__file__).resolve().parent
LIMIT_S = 0.5
RUNS = 5


def bench():
    """1 warm-up, then 5 runs per sentence. Return (ok, lines)."""
    d = Dictionary()
    sentences = json.loads((HERE / "tests" / "fixtures.json").read_text(encoding="utf-8"))["sentences"]
    lines, ok = [], True
    look_all, ex_all = [], []
    for s in sentences:
        d.lookup(s)
        times = []
        for _ in range(RUNS):
            t0 = time.perf_counter()
            words = d.lookup(s)
            times.append(time.perf_counter() - t0)
        ex = []
        for w in words:
            if w.content and (w.entries or w.segments):
                t0 = time.perf_counter()
                d.examples(w, 3)
                ex.append(time.perf_counter() - t0)
        look_all += times
        ex_all += ex
        good = max(times) < LIMIT_S and (not ex or max(ex) < LIMIT_S)
        ok &= good
        lines.append(f"{'PASS' if good else 'FAIL'} lookup median {statistics.median(times) * 1000:.1f} ms "
                     f"max {max(times) * 1000:.1f} ms; examples max {max(ex, default=0) * 1000:.1f} ms "
                     f"({len(ex)} words) {s}")
    lines.append(f"ALL lookup median {statistics.median(look_all) * 1000:.1f} ms max {max(look_all) * 1000:.1f} ms; "
                 f"examples median {statistics.median(ex_all) * 1000:.1f} ms max {max(ex_all) * 1000:.1f} ms "
                 f"(limit {LIMIT_S * 1000:.0f} ms)")
    d.close()
    return ok, lines


if __name__ == "__main__":
    ok, lines = bench()
    print("\n".join(lines))
    print("RESULT", "PASS" if ok else "FAIL")
