# -*- coding: utf-8 -*-
"""
Machine-checked verification of the opt_ite rewrite rules with Z3.

Rules (and De Morgan duals), for arbitrary Boolean/data operands:
  R1: ite(s0, ite(s1, a, b), a)  == ite(~s0 | s1, a, b)
  R2: ite(s0, a, ite(s1, a, b))  == ite(s0 | s1, a, b)
  R3: ite(s0, ite(s1, a, b), b)  == ite(s0 & ~s1... )  -- dual forms below
  R4: ...

We verify both for Boolean operands and for bit-vector operands (width 8),
checking the negation of the equivalence is UNSAT for all four patterns.
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "pylibs"))
import z3


def check(name, lhs, rhs):
    s = z3.Solver()
    s.add(lhs != rhs)
    r = s.check()
    print("%-34s %s" % (name, "VERIFIED (equiv)" if r == z3.unsat else "FAILED: %s" % r))
    return r == z3.unsat


def main():
    ok = True

    # Boolean operands
    s0, s1, a, b = z3.Bools("s0 s1 a b")
    ok &= check("R1 bool: ite(s0,ite(s1,a,b),a)",
                z3.If(s0, z3.If(s1, a, b), a),
                z3.If(z3.Or(z3.Not(s0), s1), a, b))
    ok &= check("R2 bool: ite(s0,a,ite(s1,a,b))",
                z3.If(s0, a, z3.If(s1, a, b)),
                z3.If(z3.Or(s0, s1), a, b))
    # De Morgan duals: complementing selects, AND instead of OR
    ok &= check("R3 bool: ite(s0,ite(s1,a,b),b)",
                z3.If(s0, z3.If(s1, a, b), b),
                z3.If(z3.And(s0, s1), a, b))
    ok &= check("R4 bool: ite(s0,b,ite(s1,a,b))",
                z3.If(s0, b, z3.If(s1, a, b)),
                z3.If(z3.And(z3.Not(s0), s1), a, b))

    # Bit-vector operands (width 8), conditions stay Boolean
    s0, s1 = z3.Bools("t0 t1")
    a, b = z3.BitVecs("va vb", 8)
    ok &= check("R1 bv8: ite(s0,ite(s1,a,b),a)",
                z3.If(s0, z3.If(s1, a, b), a),
                z3.If(z3.Or(z3.Not(s0), s1), a, b))
    ok &= check("R2 bv8: ite(s0,a,ite(s1,a,b))",
                z3.If(s0, a, z3.If(s1, a, b)),
                z3.If(z3.Or(s0, s1), a, b))
    ok &= check("R3 bv8: ite(s0,ite(s1,a,b),b)",
                z3.If(s0, z3.If(s1, a, b), b),
                z3.If(z3.And(s0, s1), a, b))
    ok &= check("R4 bv8: ite(s0,b,ite(s1,a,b))",
                z3.If(s0, b, z3.If(s1, a, b)),
                z3.If(z3.And(z3.Not(s0), s1), a, b))

    print("ALL VERIFIED" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
