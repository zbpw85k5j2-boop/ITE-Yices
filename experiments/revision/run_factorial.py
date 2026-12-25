# -*- coding: utf-8 -*-
"""
Full-factorial ablation: phase scheme {def0,def1,all0,all1} x ITE {on,off},
single process, on the synthetic ITE-dense suite (experiments/benchmarks).

Each (instance, config) runs REPS times, min wall time kept; skip remaining
reps after a timeout. Results appended to results_revision/factorial.csv.
"""
import csv
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
BENCH_DIR = os.path.join(EXP, "benchmarks")
OUT_DIR = os.path.join(EXP, "results_revision")
FLEX = os.path.join(EXP, "bin", "yices_smt2_flex3.exe")

# paper-adopted sharp parameter triple
SHARP = {"YICES_F": "0.5", "YICES_A": "1.5", "YICES_B": "1.25"}

TIMEOUT = 120
REPS = 3
WORKERS = 4

STAT_RE = {
    "decisions": re.compile(r":decisions\s+(\d+)"),
    "conflicts": re.compile(r":conflicts\s+(\d+)"),
}

PHASES = ["def0", "def1", "all0", "all1"]
ITES = ["on", "off"]


def run_once(path, phase, ite):
    env = dict(os.environ)
    env["YICES_PHASE"] = phase
    env["YICES_ITE"] = ite
    env.update(SHARP)
    t0 = time.perf_counter()
    try:
        r = subprocess.run([FLEX, "-s", "--timeout=%d" % TIMEOUT, path],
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
    d = {"result": result or "error", "time": wall, "timeout": result == "unknown"}
    for k, rx in STAT_RE.items():
        m = rx.search(out)
        d[k] = int(m.group(1)) if m else None
    return d


def run_cfg(path, phase, ite):
    best = None
    for _ in range(REPS):
        r = run_once(path, phase, ite)
        if best is None or r["time"] < best["time"]:
            best = r
        if r["timeout"]:
            break
    return best


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    benches = sorted(f for f in os.listdir(BENCH_DIR) if f.endswith(".smt2"))
    out_csv = os.path.join(OUT_DIR, "factorial.csv")
    cache_file = os.path.join(OUT_DIR, "factorial_cache.json")
    cache = {}
    if os.path.exists(cache_file):
        cache = json.load(open(cache_file))

    tasks = []
    for b in benches:
        for ph in PHASES:
            for ite in ITES:
                key = "%s|%s|%s" % (b, ph, ite)
                if key not in cache:
                    tasks.append((b, ph, ite, key))

    print("benchmarks=%d, pending tasks=%d" % (len(benches), len(tasks)))
    t0 = time.time()

    def work(t):
        b, ph, ite, key = t
        r = run_cfg(os.path.join(BENCH_DIR, b), ph, ite)
        return key, r

    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for key, r in ex.map(work, tasks):
            cache[key] = r
            done += 1
            if done % 40 == 0:
                json.dump(cache, open(cache_file, "w"))
                print("  %d/%d done (%.0fs)" % (done, len(tasks), time.time() - t0))
    json.dump(cache, open(cache_file, "w"))

    with open(out_csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["instance", "phase", "ite", "result", "time", "decisions", "conflicts", "timeout"])
        for b in benches:
            inst = b[:-5]
            for ph in PHASES:
                for ite in ITES:
                    r = cache["%s|%s|%s" % (b, ph, ite)]
                    w.writerow([inst, ph, ite, r["result"], "%.4f" % r["time"],
                                r.get("decisions"), r.get("conflicts"), r["timeout"]])
    print("wrote", out_csv, "elapsed %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
