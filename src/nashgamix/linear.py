"""LP and MILP solvers for two players (Sections 3.2 and 3.3)."""

from numbers import Integral

import numpy as np
import pulp

from .backends import solve_model
from .results import Equilibrium, Solution
from .validation import validate_game, validate_sets

BIMATRIX_PARAMETERS = {
    "no_support_restriction": None,
    "support_length_upper_bound": "K",
    "allowed_pure_strategies_profile": "allowed",
    "excluded_pure_strategies_profile": "excluded",
}

BIMATRIX_MODES = tuple(BIMATRIX_PARAMETERS)
MIP_MODES = frozenset({"no_support_restriction", "support_length_upper_bound"})


def _coefficients(payoffs):
    """Keep the original units. Fail explicitly if a distinction is lost."""

    try:
        matrix = np.asarray(payoffs, dtype=float)
    except OverflowError as exc:
        raise ValueError("A payoff exceeds floating-point range. Use the tensor solver.") from exc

    if len(set(matrix.flat)) != len(set(payoffs.flat)):
        raise ValueError(
            "Distinct payoffs coincide at floating-point precision. Use the tensor solver."
        )

    return matrix


def _mixed_strategy(variables):
    probabilities = np.array([v.value() for v in variables], dtype=float)

    if (
        not np.isfinite(probabilities).all()
        or probabilities.min() < -1e-7
        or abs(probabilities.sum() - 1) > 1e-6
    ):
        raise RuntimeError("The backend returned an invalid mixed strategy.")

    probabilities[probabilities < 1e-10] = 0.0

    return probabilities / probabilities.sum()


def _equilibrium(strategy_sets, matrices, variables, permitted=None, K=None):
    mixed = tuple(_mixed_strategy(row) for row in variables)

    probabilities = tuple(
        dict(zip(labels, row.tolist(), strict=True))
        for labels, row in zip(strategy_sets, mixed, strict=True)
    )

    support_profile = tuple(
        frozenset(label for label, p in row.items() if p > 0) for row in probabilities
    )

    for i, (labels, matrix) in enumerate(zip(strategy_sets, matrices, strict=True)):
        payoffs = matrix @ mixed[1 - i]
        support = support_profile[i]
        required = support if permitted is None else permitted[i]

        if not support.issubset(required) or (K is not None and len(support) > K[i]):
            raise RuntimeError("The backend violated a support restriction.")

        best = payoffs.max()
        tolerance = 1e-6 * np.ptp(matrix)

        if any(best - u > tolerance for s, u in zip(labels, payoffs, strict=True) if s in required):
            raise RuntimeError("The backend violated a best-response condition.")

    return Equilibrium(support_profile, probabilities)


def _restrictions(strategy_sets, mode, K, allowed, excluded):
    if not isinstance(mode, str) or mode not in BIMATRIX_MODES:
        raise ValueError(f"Unknown bimatrix mode {mode!r}.")

    required = BIMATRIX_PARAMETERS[mode]

    for name, value in (("K", K), ("allowed", allowed), ("excluded", excluded)):
        if name == required and value is None:
            raise ValueError(f"{mode} requires {name}.")

        if name != required and value is not None:
            raise ValueError(f"{mode} does not accept {name}.")

    if K is not None:
        if not isinstance(K, tuple) or len(K) != 2:
            raise ValueError("K must be a tuple of two integers.")

        for i, (k, labels) in enumerate(zip(K, strategy_sets, strict=True), 1):
            if isinstance(k, bool) or not isinstance(k, Integral) or not 1 <= k <= len(labels):
                raise ValueError(f"K for player {i} must be an integer from 1 to {len(labels)}.")

    if allowed is not None:
        return validate_sets("allowed", allowed, strategy_sets)

    if excluded is not None:
        excluded = validate_sets("excluded", excluded, strategy_sets)

        return tuple(frozenset(s) - e for s, e in zip(strategy_sets, excluded, strict=True))

    return None


def _bimatrix_model(strategy_sets, matrices, K, permitted):
    """Section 3.2. Each row of matrices[i] is a pure strategy of player i."""

    model = pulp.LpProblem("bimatrix", pulp.LpMinimize)
    model += 0

    sigma = [
        [model.add_variable(f"sigma_{i}_{j}", lowBound=0) for j in range(len(labels))]
        for i, labels in enumerate(strategy_sets)
    ]

    for i, matrix in enumerate(matrices):
        value = model.add_variable(f"v_{i}")
        M = float(matrix.max() - matrix.min())

        if permitted is None:
            z = [model.add_variable(f"z_{i}_{j}", cat=pulp.LpBinary) for j in range(len(matrix))]
        else:
            # Substitution of every fixed indicator leaves an LP. Keep all
            # three inequalities, even for an excluded pure strategy.
            z = [int(label in permitted[i]) for label in strategy_sets[i]]

        for j, row in enumerate(matrix):
            gap = value - pulp.lpDot(sigma[1 - i], row.tolist())
            model += gap >= 0, f"value_bound_{i}_{j}"
            model += gap <= M * (1 - z[j]), f"indifference_{i}_{j}"
            model += sigma[i][j] <= z[j], f"support_link_{i}_{j}"

        model += pulp.lpSum(sigma[i]) == 1, f"simplex_{i}"

        if K is not None:
            model += pulp.lpSum(z) <= int(K[i]), f"size_limit_{i}"

    return model, sigma


def bimatrix_solver(
    strategy_sets,
    payoffs,
    mode="no_support_restriction",
    K=None,
    allowed=None,
    excluded=None,
    backend="cbc",
) -> Solution:
    """Find one equilibrium of (A, B), or none if the restrictions are infeasible.

    K bounds each support size. In either fixed-indicator mode, every allowed
    pure strategy must be a best response, even if its probability is zero.
    """

    strategy_sets, (A, B) = validate_game(strategy_sets, payoffs, players=2, tables=2)
    permitted = _restrictions(strategy_sets, mode, K, allowed, excluded)
    matrices = (_coefficients(A), _coefficients(B.T))
    model, sigma = _bimatrix_model(strategy_sets, matrices, K, permitted)

    if not solve_model(
        model, backend, mip=mode in MIP_MODES, restricted=mode != "no_support_restriction"
    ):
        return Solution("bimatrix", mode, [])

    result = _equilibrium(strategy_sets, matrices, sigma, permitted, K)

    return Solution("bimatrix", mode, [result])


def _maximin_model(matrix):
    """Section 3.3. Maximize the guarantee against every opposing column."""

    model = pulp.LpProblem("matrix", pulp.LpMaximize)
    sigma = [model.add_variable(f"sigma_{i}", lowBound=0) for i in range(len(matrix))]
    value = model.add_variable("v")
    model += value

    for j, column in enumerate(matrix.T):
        model += pulp.lpDot(sigma, column.tolist()) >= value, f"value_bound_{j}"

    model += pulp.lpSum(sigma) == 1, "simplex"

    return model, sigma


def matrix_solver(strategy_sets, payoffs, backend="cbc") -> Solution:
    """Find one zero-sum equilibrium from (A,) by solving both maximin LPs."""

    strategy_sets, (A,) = validate_game(strategy_sets, payoffs, players=2, tables=1)
    A = _coefficients(A)
    matrices = (A, -A.T)

    # PuLP variables borrow their model. Keep both models until readout.
    models, sigma = zip(*(_maximin_model(matrix) for matrix in matrices), strict=True)

    for model in models:
        solve_model(model, backend)

    return Solution("matrix", "maximin", [_equilibrium(strategy_sets, matrices, sigma)])
