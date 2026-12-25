# -*- coding: utf-8 -*-
"""
Analyze revision experiment results and emit LaTeX-ready summaries.

Reads:
  results_revision/factorial.csv      (phase x ITE single-process factorial)
  results_revision/flagmode.csv       (global vs local FLAG, ite on)
  results_revision/race.csv           (racing configs with memory/CPU)
  results_revision/noite.csv          (ite-free overhead)
  results/cross_solver.csv            (z3/cvc5/yices variants on the suite)

Prints aggregate statistics used in the paper's new sections.
"""
import csv
import math
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
REV = os.path.join(EXP, "results_revision")

PEN = 2  # PAR-2 penalty factor


def family(inst):
    for f in ["mux_tree", "barrel_shifter", "priority_encoder", "alu_bmc",
              "cond_counter", "ite_random"]:
        if inst.startswith(f):
            return f
    return "other"


def par2(t, timeout, timeout_flag):
    return PEN * timeout if timeout_flag else t


def load_factorial():
    rows = list(csv.DictReader(open(os.path.join(REV, "factorial.csv"))))
    data = {}  # (phase, ite) -> {inst: (time, timeout)}
    for r in rows:
        data.setdefault((r["phase"], r["ite"]), {})[r["instance"]] = (
            float(r["time"]), r["timeout"] == "True")
    return data


def geomean_ratio(times_a, times_b):
    """geomean of a/b over paired instances"""
    xs = [math.log(a / b) for a, b in zip(times_a, times_b) if a > 0 and b > 0]
    return math.exp(sum(xs) / len(xs)) if xs else float("nan")


def bootstrap_ci(ratios, reps=2000, seed=42):
    """95% bootstrap CI for the geomean of paired per-instance ratios a/b."""
    import random
    xs = [math.log(a / b) for a, b in ratios if a > 0 and b > 0]
    if not xs:
        return (float("nan"),) * 3
    rng = random.Random(seed)
    n = len(xs)
    gs = []
    for _ in range(reps):
        s = sum(xs[rng.randrange(n)] for _ in range(n)) / n
        gs.append(math.exp(s))
    gs.sort()
    pt = math.exp(sum(xs) / n)
    return pt, gs[int(0.025 * reps)], gs[int(0.975 * reps)]


def analyze_factorial():
    data = load_factorial()
    insts = sorted(next(iter(data.values())).keys())
    TO = 120.0
    phases = ["def0", "def1", "all0", "all1"]

    print("=== single-process factorial (PAR-2 totals, s) ===")
    print("%-6s %-4s %10s %6s %6s" % ("phase", "ite", "PAR2", "solved", "wins"))
    tot = {}
    for ph in phases:
        for ite in ["off", "on"]:
            d = data[(ph, ite)]
            p2 = sum(par2(t, TO, to) for t, to in d.values())
            solved = sum(1 for t, to in d.values() if not to)
            tot[(ph, ite)] = p2
            print("%-6s %-4s %10.1f %6d" % (ph, ite, p2, solved))

    # per-instance best across the 8 configs
    wins = defaultdict(int)
    for i in insts:
        best = min(data[(ph, ite)][i][0] for ph in phases for ite in ["off", "on"])
        for ph in phases:
            for ite in ["off", "on"]:
                if abs(data[(ph, ite)][i][0] - best) < 1e-9:
                    wins[(ph, ite)] += 1
    print("wins:", dict(wins))

    # ITE effect per phase (geomean speedup ite-on vs ite-off, with 95% CI)
    print("=== ITE effect per phase (geomean speedup, PAR-2 per instance, 95% bootstrap CI) ===")
    for ph in phases:
        pairs = []
        for i in insts:
            t_off, to_off = data[(ph, "off")][i]
            t_on, to_on = data[(ph, "on")][i]
            pairs.append((par2(t_off, TO, to_off), par2(t_on, TO, to_on)))
        pt, lo, hi = bootstrap_ci(pairs)
        # win/tie/loss (tie: within 2%)
        w = sum(1 for a, b in pairs if b < 0.98 * a)
        l = sum(1 for a, b in pairs if b > 1.02 * a)
        t = len(pairs) - w - l
        print("%-6s %.3f [%.3f, %.3f]  win/tie/loss %d/%d/%d" % (ph, pt, lo, hi, w, t, l))

    # virtual best (portfolio oracle) over the four phases, ite off / on
    print("=== virtual best over phases ===")
    for ite in ["off", "on"]:
        vb = sum(min(data[(ph, ite)][i][0] for ph in phases) for i in insts)
        # with PAR-2 on timeouts:
        vb2 = sum(min(par2(*data[(ph, ite)][i], TO, data[(ph, ite)][i][1]) if False else
                      (PEN * TO if data[(ph, ite)][i][1] else data[(ph, ite)][i][0])
                      for ph in phases) for i in insts)
        print("ite=%s  virtual-best total=%.1f (PAR2 %.1f)" % (ite, vb, vb2))

    # single def0 totals for reference
    for ite in ["off", "on"]:
        d = data[("def0", ite)]
        raw = sum(t for t, _ in d.values())
        print("def0 ite=%s raw total=%.1f" % (ite, raw))


def analyze_flagmode():
    rows = list(csv.DictReader(open(os.path.join(REV, "flagmode.csv"))))
    data = {}
    for r in rows:
        data.setdefault((r["phase"], r["flagmode"]), {})[r["instance"]] = (
            float(r["time"]), r["timeout"] == "True")
    TO = 120.0
    print("=== global vs local FLAG (ite on), PAR-2 totals ===")
    for ph in ["def0", "def1", "all0", "all1"]:
        for fm in ["global", "local"]:
            d = data[(ph, fm)]
            p2 = sum((PEN * TO if to else t) for t, to in d.values())
            print("%-5s %-7s %10.1f" % (ph, fm, p2))
    # race-relevant: min over phases per flagmode
    insts = sorted(next(iter(data.values())).keys())
    for fm in ["global", "local"]:
        vb = sum(min((PEN * TO if data[(ph, fm)][i][1] else data[(ph, fm)][i][0])
                     for ph in ["def0", "def1", "all0", "all1"]) for i in insts)
        print("virtual-best %-7s PAR2 %.1f" % (fm, vb))


def analyze_race():
    rows = list(csv.DictReader(open(os.path.join(REV, "race.csv"))))
    by_cfg = defaultdict(list)
    for r in rows:
        by_cfg[r["config"]].append(r)
    print("=== racing (min of reps) ===")
    print("%-18s %4s %9s %9s %9s %9s %6s" %
          ("config", "n", "wall(s)", "pkConcMB", "sumPkMB", "cpuTotal", "solved"))
    for c, rs in sorted(by_cfg.items()):
        n = len(rs)
        wall = sum(float(r["time"]) for r in rs)
        pk = sum(float(r["peak_concurrent_mb"]) for r in rs)
        sp = sum(float(r["sum_peak_mb"]) for r in rs)
        cpu = sum(float(r["cpu_total_s"]) for r in rs)
        solved = sum(1 for r in rs if r["timeout"] != "True")
        print("%-18s %4d %9.1f %9.0f %9.0f %9.0f %6d" % (c, n, wall, pk, sp, cpu, solved))
    # winner phase histogram for race4
    hist = defaultdict(int)
    for r in by_cfg.get("race4_iteoff", []):
        hist[r["winner_phase"]] += 1
    print("race4_iteoff winner phases:", dict(hist))
    hist = defaultdict(int)
    for r in by_cfg.get("race4_iteon", []):
        hist[r["winner_phase"]] += 1
    print("race4_iteon winner phases:", dict(hist))


def analyze_noite():
    rows = list(csv.DictReader(open(os.path.join(REV, "noite.csv"))))
    n = len(rows)
    ident = sum(1 for r in rows if r["identical"] == "True")
    med_orig = sum(float(r["orig_med"]) for r in rows)
    med_off = sum(float(r["iteoff_med"]) for r in rows)
    med_on = sum(float(r["iteon_med"]) for r in rows)
    min_orig = sum(float(r["orig_min"]) for r in rows)
    min_on = sum(float(r["iteon_min"]) for r in rows)
    # per-instance relative overhead of iteon vs orig (median)
    rel = [(float(r["iteon_med"]) - float(r["orig_med"])) / max(float(r["orig_med"]), 1e-3)
           for r in rows]
    rel.sort()
    print("=== ite-free overhead ===")
    print("instances:", n, "identical result/decisions/conflicts:", ident)
    print("median-time totals: orig %.3f  ite-off %.3f  ite-on %.3f (s)" %
          (med_orig, med_off, med_on))
    print("min-time totals:    orig %.3f  ite-on %.3f (s)" % (min_orig, min_on))
    print("per-instance rel. overhead (iteon vs orig, median): "
          "median %.2f%%, p95 %.2f%%, max %.2f%%" %
          (100 * rel[n // 2], 100 * rel[int(0.95 * n)], 100 * rel[-1]))


def analyze_cross():
    rows = list(csv.DictReader(open(os.path.join(EXP, "results", "cross_solver.csv"))))
    solvers = ["orig", "modsel", "z3", "modg", "cvc5"]
    n = len(rows)
    print("=== cross-solver (G4 suite) ===")
    for s in solvers:
        tot = sum(float(r[s + "_time"]) for r in rows)
        to = sum(1 for r in rows if r[s + "_result"] == "unknown")
        g = math.exp(sum(math.log(float(r["orig_time"]) / float(r[s + "_time"]))
                         for r in rows) / n)
        print("%-7s total %9.2f  timeouts %2d  geomean-vs-orig %.3f" % (s, tot, to, g))


if __name__ == "__main__":
    import sys
    which = sys.argv[1:] or ["factorial", "flagmode", "race", "noite", "cross"]
    for w in which:
        {"factorial": analyze_factorial, "flagmode": analyze_flagmode,
         "race": analyze_race, "noite": analyze_noite,
         "cross": analyze_cross}[w]()
        print()
