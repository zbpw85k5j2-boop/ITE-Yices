# -*- coding: utf-8 -*-
"""
Parameter sensitivity: several (F,a,b) triples satisfying the constraints,
evaluated per benchmark family on G4 (def0, ite on). Tuning/evaluation
separation is documented in the paper; here we measure sensitivity, not tune.
Output: results_revision/params.csv
"""
import csv
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
BENCH_DIR = os.path.join(EXP, "benchmarks")
OUT_DIR = os.path.join(EXP, "results_revision")
FLEX = os.path.join(EXP, "bin", "yices_smt2_flex3.exe")

TIMEOUT = 120
REPS = 3
WORKERS = 4

# (F, a, b) triples satisfying F*a*b < 1 and a*b < 1/F, a > b > 1
TRIPLES = [
    ("0.5", "1.5", "1.25"),    # adopted (sharp)
    ("0.75", "1.2", "1.11"),   # mild
    ("0.6", "1.4", "1.15"),
    ("0.4", "1.6", "1.3"),
    ("0.6", "1.35", "1.2"),
    ("0.55", "1.45", "1.22"),
]


def run_once(path, f, a, b):
    env = dict(os.environ)
    env.update({"YICES_PHASE": "def0", "YICES_ITE": "on",
                "YICES_F": f, "YICES_A": a, "YICES_B": b})
    t0 = time.perf_counter()
    try:
        r = subprocess.run([FLEX, "--timeout=%d" % TIMEOUT, path],
                           capture_output=True, text=True, timeout=TIMEOUT + 30,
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
    return {"result": result or "error", "time": wall, "timeout": result == "unknown"}


def run_cfg(path, f, a, b):
    best = None
    for _ in range(REPS):
        r = run_once(path, f, a, b)
        if best is None or r["time"] < best["time"]:
            best = r
        if r["timeout"]:
            break
    return best


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    benches = sorted(x for x in os.listdir(BENCH_DIR) if x.endswith(".smt2"))
    cache_file = os.path.join(OUT_DIR, "params_cache.json")
    cache = {}
    if os.path.exists(cache_file):
        cache = json.load(open(cache_file))

    tasks = []
    for bn in benches:
        for t in TRIPLES:
            key = "%s|%s" % (bn, ",".join(t))
            if key not in cache:
                tasks.append((bn, t, key))
    print("pending:", len(tasks))
    t0 = time.time()

    def work(t):
        bn, tr, key = t
        return key, run_cfg(os.path.join(BENCH_DIR, bn), *tr)

    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for key, r in ex.map(work, tasks):
            cache[key] = r
            done += 1
            if done % 40 == 0:
                json.dump(cache, open(cache_file, "w"))
                print("  %d/%d (%.0fs)" % (done, len(tasks), time.time() - t0))
    json.dump(cache, open(cache_file, "w"))

    out_csv = os.path.join(OUT_DIR, "params.csv")
    with open(out_csv, "w", newline="") as fo:
        w = csv.writer(fo)
        w.writerow(["instance", "F", "a", "b", "result", "time", "timeout"])
        for bn in benches:
            inst = bn[:-5]
            for t in TRIPLES:
                r = cache["%s|%s" % (bn, ",".join(t))]
                w.writerow([inst, t[0], t[1], t[2], r["result"],
                            "%.4f" % r["time"], r["timeout"]])
    print("wrote", out_csv, "elapsed %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
