"""Run from the package directory after installation. No network or files written."""

import argparse
from statistics import median
from time import perf_counter

import sympy as sp
from sympy.solvers.solveset import NonlinearError
from test_regression import EXAMPLES, GAMES, assert_tensor_result

from nashgamix import read_game
from nashgamix.tensor import _equalities, _run, reduce_constraints


def solve(equations, variables):
    return sp.solve(equations, variables, dict=True)


def solve_sets(equations, variables):
    try:
        roots = sp.linsolve(equations, variables)
    except NonlinearError:
        roots = sp.nonlinsolve(equations, variables)

    if roots is sp.EmptySet:
        return []

    if not isinstance(roots, sp.FiniteSet):
        raise NotImplementedError(f"unresolved equality solution set {roots}")

    return [dict(zip(variables, root, strict=True)) for root in roots]


def reduce(conditions, parameters):
    conjunction = sp.And(*conditions)

    if conjunction in (sp.true, sp.false):
        return conjunction

    try:
        return sp.reduce_inequalities(sp.And.make_args(conjunction), parameters)
    except NotImplementedError:
        return conjunction


def solve_intervals(conditions, parameters):
    conjunction = sp.And(*conditions)

    if conjunction in (sp.true, sp.false):
        return conjunction

    domains = dict.fromkeys(parameters, sp.S.Reals)

    for relation in sp.And.make_args(conjunction):
        if len(relation.free_symbols) != 1:
            raise NotImplementedError("coupled parameter domain")

        (symbol,) = relation.free_symbols
        interval = sp.solveset(relation, symbol, domain=sp.S.Reals)

        if interval.has(sp.ConditionSet):
            raise NotImplementedError(f"unresolved inequality {relation}")

        domains[symbol] = domains[symbol].intersect(interval)

    return sp.And(*(d.as_relational(x) for x, d in domains.items()))


def benchmark(repeats):
    print(f"SymPy {sp.__version__}, median seconds over {repeats} runs")

    methods = [
        ("solve/reduce", solve, reduce),
        ("linear+nonlinear/sets", solve_sets, solve_intervals),
        ("package", _equalities, reduce_constraints),
    ]

    for name in GAMES:
        game = read_game(EXAMPLES / f"{name}.game")

        for method, equalities, inequalities in methods:
            times = []

            for _ in range(repeats):
                sp.core.cache.clear_cache()

                start = perf_counter()

                solution = _run(
                    game.strategy_sets,
                    game.T,
                    "support_enumeration",
                    None,
                    equalities,
                    inequalities,
                )

                times.append(perf_counter() - start)
                assert_tensor_result(name, game, solution)

            families = [str(e.constraints) for e in solution.equilibria if e.parameters]

            print(
                name, method, len(solution.equilibria), f"{median(times):.4f}", families, flush=True
            )

    x, y = sp.symbols("x y", real=True)

    print("solveset(x + y < 1, x) =", sp.solveset(x + y < 1, x, domain=sp.S.Reals))

    impossible = [x > 0, y > 0, x + y < 1, x * y >= sp.Rational(1, 4)]

    assert reduce_constraints(impossible, (x, y)) is sp.false


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("--repeats", type=int, default=3)
    benchmark(parser.parse_args().repeats)
