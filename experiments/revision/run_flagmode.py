# -*- coding: utf-8 -*-
"""
Single-process global vs process-local FLAG comparison (review: key ablation).

Configs: phase in {def0,def1,all0,all1}, ite=on, flagmode in {global,local}.
Full synthetic suite, REPS reps, min wall time.
Output: results_revision/flagmode.csv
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

PHASES = ["def0", "def1", "all0", "all1"]


def run_once(path, phase, flagmode):
    env = dict(os.environ)
    env["YICES_PHASE"] = phase
    env["YICES_ITE"] = "on"
    env.update({"YICES_F": "0.5", "YICES_A": "1.5", "YICES_B": "1.25"})
    env["YICES_FLAGMODE"] = flagmode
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
    return {"result": result or "error", "time": wall, "timeout": result == "unknown"}


def run_cfg(path, phase, flagmode):
    best = None
    for _ in range(REPS):
        r = run_once(path, phase, flagmode)
        if best is None or r["time"] < best["time"]:
            best = r
        if r["timeout"]:
            break
    return best


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    benches = sorted(f for f in os.listdir(BENCH_DIR) if f.endswith(".smt2"))
    cache_file = os.path.join(OUT_DIR, "flagmode_cache.json")
    cache = {}
    if os.path.exists(cache_file):
        cache = json.load(open(cache_file))

    tasks = []
    for b in benches:
        for ph in PHASES:
            for fm in ["global", "local"]:
                key = "%s|%s|%s" % (b, ph, fm)
                if key not in cache:
                    tasks.append((b, ph, fm, key))
    print("pending:", len(tasks))
    t0 = time.time()

    def work(t):
        b, ph, fm, key = t
        return key, run_cfg(os.path.join(BENCH_DIR, b), ph, fm)

    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for key, r in ex.map(work, tasks):
            cache[key] = r
            done += 1
            if done % 40 == 0:
                json.dump(cache, open(cache_file, "w"))
                print("  %d/%d (%.0fs)" % (done, len(tasks), time.time() - t0))
    json.dump(cache, open(cache_file, "w"))

    out_csv = os.path.join(OUT_DIR, "flagmode.csv")
    with open(out_csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["instance", "phase", "flagmode", "result", "time", "timeout"])
        for b in benches:
            inst = b[:-5]
            for ph in PHASES:
                for fm in ["global", "local"]:
                    r = cache["%s|%s|%s" % (b, ph, fm)]
                    w.writerow([inst, ph, fm, r["result"], "%.4f" % r["time"], r["timeout"]])
    print("wrote", out_csv, "elapsed %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
