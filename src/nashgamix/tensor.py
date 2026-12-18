"""Exact support enumeration for finite games with at least two players."""

from itertools import combinations, product
from math import prod

import sympy as sp
from sympy.solvers.solveset import NonlinearError

from .constraints import reduce_constraints
from .results import Equilibrium, Solution, _sigma
from .validation import validate_game, validate_sets


def _supports(size):
    for k in range(1, size + 1):
        yield from combinations(range(size), k)


def _system(tensor, support_profile):
    """Eliminate zero entries, one probability per player and the payoff slacks.

    Indifference makes one reference pure strategy per player sufficient.
    Compare it to every other pure strategy, including excluded ones.
    """

    sigma = []
    variables = []

    for i, support in enumerate(support_profile):
        row = {s: sp.Symbol(f"p_{i}_{s}", real=True) for s in support[1:]}

        variables.extend(row.values())

        row[support[0]] = sp.S.One - sum(row.values())

        sigma.append(row)

    equations, gaps = [], []

    for i, support in enumerate(support_profile):
        # A slice along axis i covers all unilateral deviations at once.
        opponents = [row if j != i else (slice(None),) for j, row in enumerate(support_profile)]
        payoffs = [sp.S.Zero] * tensor.shape[i + 1]

        for choices in product(*opponents):
            weight = prod(sigma[j][s] for j, s in enumerate(choices) if j != i)

            for s, value in enumerate(tensor[(i, *choices)]):
                if value:
                    payoffs[s] += weight * value

        reference = payoffs[support[0]]

        for s, payoff in enumerate(payoffs):
            if s != support[0]:
                difference = sp.expand(reference - payoff)

                if difference != 0:
                    (equations if s in support else gaps).append(difference)

    return sigma, tuple(variables), equations, gaps


def _equalities(equations, variables):
    """Use exact linear elimination when possible and solve nonlinear branches."""

    try:
        roots = sp.linsolve(equations, variables)
    except NonlinearError:
        return _nonlinear(equations, variables)

    return [dict(zip(variables, root, strict=True)) for root in roots]


def _factor_systems(equations, variables):
    """Choose vanishing factors without losing a branch by dividing by zero.

    For example, ab = ac = 0 means a = 0 or b = c = 0. Choosing both a
    and b adds a redundant subsystem. Drop supersets before solving, even
    when only some of the equations have a common factor.
    """

    systems = [frozenset()]

    for equation in equations:
        factors = [f for f, _ in sp.factor_list(equation, *variables)[1]]
        candidates = {system | {factor} for system in systems for factor in factors}
        systems = []

        for candidate in sorted(candidates, key=len):
            if not any(previous < candidate for previous in systems):
                systems.append(candidate)

    return sorted(
        [sorted(system, key=sp.default_sort_key) for system in systems], key=sp.default_sort_key
    )


def _nonlinear(equations, variables):
    roots = []

    for system in _factor_systems(equations, variables):
        roots.extend(_solve_branch(system, variables))

    return roots


def _solve_branch(equations, variables):
    try:
        roots = sp.solve(equations, variables, dict=True)
    except NotImplementedError:
        if not sp.groebner(equations, *variables).is_zero_dimensional:
            raise

        roots = None

    # Real roots of an irreducible cubic can be written with complex radicals.
    # Use isolated algebraic numbers when the sign cannot be decided directly.
    ambiguous = roots is None or any(
        not v.free_symbols and v.is_real is None for root in roots for v in root.values()
    )

    if roots is None or (ambiguous and sp.groebner(equations, *variables).is_zero_dimensional):
        points = sp.solve_triangulated(equations, *variables, extension=True)

        return [dict(zip(variables, point, strict=True)) for point in points]

    return roots


def _candidate(labels, sigma, variables, equations, gaps, root, reducer):
    """Recheck a symbolic branch and retain the admissible real parameter domain."""

    values = [root.get(x, x) for x in variables]

    if any(not isinstance(x, sp.Expr) for x in values):
        raise NotImplementedError("SymPy returned an implicit set of probabilities")

    # Keep neutral indices during elimination. Name every remaining unknown by
    # the probability it represents, in the original player and label order.
    free = set().union(*(x.free_symbols for x in values))

    rename = {
        variable: sp.Symbol(_sigma(i, names[s]), real=True)
        for i, (row, names) in enumerate(zip(sigma, labels, strict=True), 1)
        for s, variable in row.items()
        if variable in free
    }

    if free != rename.keys():
        raise NotImplementedError(
            "SymPy returned an auxiliary parameter unrelated to a probability"
        )

    parameters = tuple(rename.values())
    substitutions = {x: v.xreplace(rename) for x, v in zip(variables, values, strict=True)}
    conditions = []
    probabilities = []
    support_profile = []

    for row, names in zip(sigma, labels, strict=True):
        mixed = dict.fromkeys(names, sp.S.Zero)

        for s, expr in row.items():
            p = sp.cancel(expr.xreplace(substitutions))

            if p.is_real is False or p.is_finite is False or p.has(sp.nan, sp.zoo):
                return None

            if p.is_positive is False:
                return None

            if p.is_real is None and not p.free_symbols:
                p = sp.simplify(sp.expand_complex(p))

                if p.is_real is not True:
                    raise NotImplementedError(f"cannot establish reality of probability {p}")

            # Principal fractional powers and denominators restrict real domains.
            for power in p.atoms(sp.Pow):
                if power.exp.is_Rational and power.exp.q != 1 and power.base.free_symbols:
                    conditions.append(power.base >= 0)

                if power.exp.is_negative and power.base.free_symbols:
                    conditions.append(sp.Ne(power.base, 0))

            if p.has(sp.I):
                conditions.append(sp.Eq(sp.im(p), 0))

                p = sp.re(p)

            conditions.append(p > 0)

            mixed[names[s]] = p

        probabilities.append(mixed)
        support_profile.append(frozenset(names[s] for s in row))

    for equation in equations:
        residual = sp.cancel(equation.xreplace(substitutions))

        if residual != 0:
            conditions.append(sp.Eq(sp.simplify(residual), 0))

    for gap in gaps:
        slack = sp.cancel(gap.xreplace(substitutions))

        if slack.is_negative is True:
            return None

        conditions.append(slack >= 0)

    constraints = reducer(conditions, parameters)

    if constraints is sp.false:
        return None

    # Two opposite weak inequalities can fix a probability exactly.
    fixed = {}

    for relation in sp.And.make_args(constraints):
        if isinstance(relation, sp.Equality):
            if relation.lhs in parameters and not relation.rhs.free_symbols:
                fixed[relation.lhs] = relation.rhs
            elif relation.rhs in parameters and not relation.lhs.free_symbols:
                fixed[relation.rhs] = relation.lhs

    if fixed:
        parameters = tuple(p for p in parameters if p not in fixed)
        constraints = constraints.xreplace(fixed)
        probabilities = [{s: p.xreplace(fixed) for s, p in row.items()} for row in probabilities]

    return Equilibrium(tuple(support_profile), tuple(probabilities), parameters, constraints)


def _run(strategy_sets, T, mode, Q, equalities, reducer):
    labels, exact = validate_game(strategy_sets, T)

    if mode == "support_enumeration":
        if Q is not None:
            raise ValueError("support_enumeration does not accept Q")

        candidates = product(*(_supports(len(row)) for row in labels))
    elif mode == "specific_support_profile":
        if Q is None:
            raise ValueError("specific_support_profile requires Q")

        selected = validate_sets("Q", Q, labels, nonempty=True)

        candidates = [
            tuple(
                tuple(i for i, s in enumerate(row) if s in support)
                for row, support in zip(labels, selected, strict=True)
            )
        ]
    else:
        raise ValueError(f"unknown tensor mode {mode!r}")

    tensor = exact.copy()

    for j, value in enumerate(exact.flat):
        tensor.flat[j] = sp.Rational(value.numerator, value.denominator)

    equilibria = []

    for support_profile in candidates:
        system = _system(tensor, support_profile)
        _, variables, equations, _ = system

        # No nontrivial equality means every remaining variable is free.
        roots = equalities(equations, variables) if equations else [{}]

        for root in roots:
            candidate = _candidate(labels, *system, root, reducer)

            if candidate is not None:
                equilibria.append(candidate)

    return Solution("tensor", mode, equilibria)


def tensor_solver(strategy_sets, T, mode="support_enumeration", Q=None) -> Solution:
    """Return one point or constrained family per feasible symbolic solution.

    T has shape (n, |S_1|, ..., |S_n|). For specific_support_profile, Q is a
    tuple of nonempty sets of pure strategy labels. Nonlinear completeness
    depends on SymPy. Touching families are kept separate.
    """

    return _run(strategy_sets, T, mode, Q, _equalities, reduce_constraints)
