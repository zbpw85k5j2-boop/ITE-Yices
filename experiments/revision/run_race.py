# -*- coding: utf-8 -*-
"""
Multi-process racing (portfolio of phase schemes) with resource measurement.

For each instance and each racing configuration, launch N solver processes
with distinct (or identical) phase policies, first-finisher kills the rest.
Measure:
  - wall time of the race (winner's finish time),
  - winner result,
  - true peak concurrent RSS (time-series sampling of the process group),
  - sum of per-process peak RSS (the old upper-bound metric),
  - total CPU time summed over processes.

Configs:
  race4_iteon / race4_iteoff : def0, def1, all0, all1  (ite on/off)
  race2_iteon / race2_iteoff : def0, all0              (ite on/off)
  same4_iteon / same4_iteoff : def0 x4                 (ite on/off, control)

Output: results_revision/race.csv
"""
import csv
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
BENCH_DIR = os.path.join(EXP, "benchmarks")
OUT_DIR = os.path.join(EXP, "results_revision")
FLEX = os.path.join(EXP, "bin", "yices_smt2_flex3.exe")

TIMEOUT = 120
SAMPLE_INTERVAL = 0.02  # s
REPS = 3
WORKERS = 3

RACE4 = ["def0", "def1", "all0", "all1"]
RACE2 = ["def0", "all0"]
SAME4 = ["def0", "def0", "def0", "def0"]

# (schemes, ite, flagmode)
CONFIGS = {
    "race4_iteon": (RACE4, "on", "global"),
    "race4_iteoff": (RACE4, "off", "global"),
    "race4_iteon_local": (RACE4, "on", "local"),
    "race2_iteon": (RACE2, "on", "global"),
    "race2_iteoff": (RACE2, "off", "global"),
    "same4_iteon": (SAME4, "on", "global"),
    "same4_iteoff": (SAME4, "off", "global"),
}


def rss_of(proc):
    try:
        return proc.memory_info().rss
    except psutil.Error:
        return 0


def run_race(path, schemes, ite, flagmode="global"):
    """One race. Returns dict with wall time, winner result, memory stats."""
    procs = []
    for ph in schemes:
        env = dict(os.environ)
        env["YICES_PHASE"] = ph
        env["YICES_ITE"] = ite
        env["YICES_FLAGMODE"] = flagmode
        env.update({"YICES_F": "0.5", "YICES_A": "1.5", "YICES_B": "1.25"})
        p = subprocess.Popen([FLEX, "--timeout=%d" % TIMEOUT, path],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True, env=env)
        procs.append((ph, p, psutil.Process(p.pid)))

    t0 = time.perf_counter()
    peak_concurrent = 0
    per_proc_peak = [0] * len(procs)
    last_cpu = [0.0] * len(procs)
    winner = None
    winner_result = ""

    while winner is None:
        alive = False
        concurrent = 0
        for i, (ph, p, ps) in enumerate(procs):
            if p.poll() is None:
                alive = True
                try:
                    last_cpu[i] = sum(ps.cpu_times()[:2])
                except psutil.Error:
                    pass
                r = rss_of(ps)
                per_proc_peak[i] = max(per_proc_peak[i], r)
                concurrent += r
            else:
                # process exited: grab final cpu time while the handle may live
                try:
                    last_cpu[i] = sum(ps.cpu_times()[:2])
                except psutil.Error:
                    pass
        peak_concurrent = max(peak_concurrent, concurrent)
        # check for a winner among finished processes
        for i, (ph, p, ps) in enumerate(procs):
            if p.poll() is not None:
                out = p.stdout.read() if p.stdout else ""
                res = ""
                for ln in out.strip().splitlines():
                    s = ln.strip()
                    if s in ("sat", "unsat"):
                        res = s
                        break
                if res:
                    winner = (ph, p)
                    winner_result = res
                    break
                # finished without verdict (e.g. timeout/error): ignore, keep waiting
        if winner is None and not alive:
            break  # all dead without verdict
        if time.perf_counter() - t0 > TIMEOUT + 30:
            break
        time.sleep(SAMPLE_INTERVAL)

    wall = time.perf_counter() - t0

    # kill the losers
    for ph, p, ps in procs:
        if p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass
    cpu_total = sum(last_cpu)
    for ph, p, ps in procs:
        try:
            p.wait(timeout=10)
        except Exception:
            pass
        try:
            if p.stdout:
                p.stdout.close()
        except Exception:
            pass

    return {
        "result": winner_result or "unknown",
        "time": wall,
        "peak_concurrent_mb": peak_concurrent / 2**20,
        "sum_peak_mb": sum(per_proc_peak) / 2**20,
        "cpu_total_s": cpu_total,
        "winner_phase": winner[0] if winner else "",
        "timeout": winner is None,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # hard subset: instances whose baseline (def0, ite=off) time >= 1s in factorial cache
    fc = json.load(open(os.path.join(OUT_DIR, "factorial_cache.json")))
    benches = sorted(f for f in os.listdir(BENCH_DIR) if f.endswith(".smt2"))
    hard = [b for b in benches
            if fc.get("%s|def0|off" % b, {}).get("time", 0) >= 1.0]
    if not hard:  # fallback: use all
        hard = benches
    print("racing instances:", len(hard))

    out_csv = os.path.join(OUT_DIR, "race.csv")
    cache_file = os.path.join(OUT_DIR, "race_cache.json")
    cache = {}
    if os.path.exists(cache_file):
        cache = json.load(open(cache_file))

    for b in hard:
        path = os.path.join(BENCH_DIR, b)
        pending = [(b, cname, s) for cname, (s, ite, fm) in CONFIGS.items()
                   if "%s|%s" % (b, cname) not in cache]

        def work(t):
            bb, cname, (schemes, ite, flagmode) = t[0], t[1], CONFIGS[t[1]]
            best = None
            for _ in range(REPS):
                r = run_race(os.path.join(BENCH_DIR, bb), schemes, ite, flagmode)
                if best is None or r["time"] < best["time"]:
                    best = r
                if r["timeout"]:
                    break
            return "%s|%s" % (bb, cname), best

        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            for key, best in ex.map(work, pending):
                cache[key] = best
                print("%s: %s %.2fs peak %.0fMB cpu %.1fs" %
                      (key, best["result"], best["time"],
                       best["peak_concurrent_mb"], best["cpu_total_s"]))
                json.dump(cache, open(cache_file, "w"))

    with open(out_csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["instance", "config", "result", "time", "peak_concurrent_mb",
                    "sum_peak_mb", "cpu_total_s", "winner_phase", "timeout"])
        for b in hard:
            inst = b[:-5]
            for cname in CONFIGS:
                r = cache.get("%s|%s" % (b, cname))
                if r:
                    w.writerow([inst, cname, r["result"], "%.4f" % r["time"],
                                "%.1f" % r["peak_concurrent_mb"],
                                "%.1f" % r["sum_peak_mb"],
                                "%.2f" % r["cpu_total_s"], r["winner_phase"],
                                r["timeout"]])
    print("wrote", out_csv)


if __name__ == "__main__":
    main()
