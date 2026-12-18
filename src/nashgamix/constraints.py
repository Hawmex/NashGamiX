"""Reduce parameter intervals and rule out empty coupled domains exactly."""

import math
import operator
from functools import cache

import sympy as sp


def _feasible(conditions):
    """Test joint feasibility over the reals without discarding the constraints.

    Translate the small arithmetic subset used by the payoff equations
    structurally. Denominators must be nonzero. Exact real radicals use an
    auxiliary root with a sign condition. Never round a strict inequality.
    """

    import z3

    solver = z3.SolverFor("QF_NRA")

    relations = {
        "<": operator.lt,
        "<=": operator.le,
        ">": operator.gt,
        ">=": operator.ge,
        "==": operator.eq,
        "!=": operator.ne,
    }

    @cache
    def convert(expr):
        if expr.is_Rational:
            return z3.Q(int(expr.p), int(expr.q))

        if expr.is_Symbol:
            return z3.Real(str(expr))

        if expr.is_Add:
            return sum(map(convert, expr.args))

        if expr.is_Mul:
            return math.prod(map(convert, expr.args))

        if expr.is_Pow and expr.exp.is_Rational:
            base = convert(expr.base)
            p, q = int(expr.exp.p), int(expr.exp.q)

            if q != 1:
                root = z3.FreshReal("root")

                solver.add(root >= 0, root**q == base)

                base = root

            if p < 0:
                solver.add(base != 0)

                return 1 / (base**-p)

            return base**p

        if expr.is_Relational:
            return relations[expr.rel_op](convert(expr.lhs), convert(expr.rhs))

        raise NotImplementedError(f"cannot certify feasibility of {expr}")

    for condition in conditions:
        solver.add(convert(condition))

    result = solver.check()

    if result == z3.unknown:
        raise NotImplementedError(f"parameter feasibility undecided: {solver.reason_unknown()}")

    return result == z3.sat


def reduce_constraints(conditions, parameters):
    """Reduce independent intervals. Keep coupled inequalities as a conjunction."""

    conjunction = sp.And(*conditions)

    if conjunction in (sp.true, sp.false):
        return conjunction

    conditions = sp.And.make_args(conjunction)

    if all(len(c.free_symbols) == 1 for c in conditions):
        try:
            intervals = []

            for symbol in parameters:
                group = [c for c in conditions if symbol in c.free_symbols]

                if group:
                    reduced = sp.reduce_inequalities(group, symbol)

                    intervals.append(reduced.as_set().as_relational(symbol))

            return sp.And(*intervals)
        except (NotImplementedError, ValueError, TypeError, sp.PolynomialError):
            pass

    return conjunction if _feasible(conditions) else sp.false
