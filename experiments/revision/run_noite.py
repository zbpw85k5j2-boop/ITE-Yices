# -*- coding: utf-8 -*-
"""
ITE-free overhead experiment (review: 'zero overhead' / 'never slower' claims).

Select ite-free QF_BV/QF_AUFBV instances from the yices2 regress suite,
run three configurations:
  orig        : stock yices_smt2_orig.exe
  flex_iteoff : flex binary, YICES_ITE=off  (code path present, disabled)
  flex_iteon  : flex binary, YICES_ITE=on   (forest empty -> degenerate case)
REPS repetitions, min and median wall time; decisions/conflicts must be
identical across configurations (same search => heuristic degenerates).

Output: results_revision/noite.csv
"""
import csv
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
OUT_DIR = os.path.join(EXP, "results_revision")
ORIG = os.path.join(EXP, "bin", "yices_smt2_orig.exe")
FLEX = os.path.join(EXP, "bin", "yices_smt2_flex3.exe")

REGRESS = os.path.join(EXP, os.pardir, "yices2", "tests", "regress")
REGRESS = os.path.abspath(REGRESS)

TIMEOUT = 60
REPS = 9
MAX_INSTANCES = 80

STAT_RE = {
    "decisions": re.compile(r":decisions\s+(\d+)"),
    "conflicts": re.compile(r":conflicts\s+(\d+)"),
}


def run_once(exe, path, env_extra=None):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    t0 = time.perf_counter()
    try:
        r = subprocess.run([exe, "-s", "--timeout=%d" % TIMEOUT, path],
                           capture_output=True, text=True, timeout=TIMEOUT + 15,
                           env=env)
        wall = time.perf_counter() - t0
        out = r.stdout or ""
    except subprocess.TimeoutExpired:
        return {"result": "unknown", "time": float(TIMEOUT), "timeout": True}
    result = ""
    for ln in out.strip().splitlines():
        s = ln.strip()
        if s in ("sat", "unsat", "unknown"):
            result = s
            break
    d = {"result": result or "error", "time": wall, "timeout": result == "unknown"}
    for k, rx in STAT_RE.items():
        m = rx.search(out)
        d[k] = int(m.group(1)) if m else None
    return d


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # select ite-free QF_BV / QF_AUFBV instances
    cands = []
    for root, _, files in os.walk(REGRESS):
        for fn in files:
            if not fn.endswith(".smt2"):
                continue
            p = os.path.join(root, fn)
            try:
                txt = open(p, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            if "(set-logic QF_BV" not in txt and "(set-logic QF_AUFBV" not in txt \
               and "(set-logic QF_ABV" not in txt:
                continue
            if re.search(r"\bite\b", txt):
                continue
            if "check-sat" not in txt:
                continue
            cands.append(p)
    cands.sort()
    cands = cands[:MAX_INSTANCES]
    print("ite-free instances:", len(cands))

    rows = []
    mismatch = 0
    for i, p in enumerate(cands):
        name = os.path.relpath(p, REGRESS).replace(os.sep, "/")
        times = {"orig": [], "iteoff": [], "iteon": []}
        sigs = {}
        for _ in range(REPS):
            r = run_once(ORIG, p)
            times["orig"].append(r["time"]); sigs["orig"] = (r["result"], r.get("decisions"), r.get("conflicts"))
            r = run_once(FLEX, p, {"YICES_ITE": "off"})
            times["iteoff"].append(r["time"]); sigs["iteoff"] = (r["result"], r.get("decisions"), r.get("conflicts"))
            r = run_once(FLEX, p, {"YICES_ITE": "on", "YICES_F": "0.5",
                                   "YICES_A": "1.5", "YICES_B": "1.25"})
            times["iteon"].append(r["time"]); sigs["iteon"] = (r["result"], r.get("decisions"), r.get("conflicts"))
        same = sigs["orig"] == sigs["iteoff"] == sigs["iteon"]
        if not same:
            mismatch += 1
        rows.append([name, sigs["orig"][0],
                     "%.5f" % min(times["orig"]), "%.5f" % median(times["orig"]),
                     "%.5f" % min(times["iteoff"]), "%.5f" % median(times["iteoff"]),
                     "%.5f" % min(times["iteon"]), "%.5f" % median(times["iteon"]),
                     sigs["orig"][1], sigs["iteoff"][1], sigs["iteon"][1],
                     sigs["orig"][2], sigs["iteoff"][2], sigs["iteon"][2],
                     same])
        if (i + 1) % 10 == 0:
            print("  %d/%d (mismatches=%d)" % (i + 1, len(cands), mismatch))

    out_csv = os.path.join(OUT_DIR, "noite.csv")
    with open(out_csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["instance", "result",
                    "orig_min", "orig_med", "iteoff_min", "iteoff_med",
                    "iteon_min", "iteon_med",
                    "dec_orig", "dec_iteoff", "dec_iteon",
                    "conf_orig", "conf_iteoff", "conf_iteon", "identical"])
        w.writerows(rows)
    print("wrote", out_csv, "mismatches:", mismatch)


if __name__ == "__main__":
    main()
