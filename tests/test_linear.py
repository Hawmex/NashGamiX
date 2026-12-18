"""Numerical regressions against Appendix A and the Section 1.2 conditions."""

import re
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from nashgamix.game import read_game
from nashgamix.linear import bimatrix_solver, matrix_solver

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
OUTPUTS = Path(__file__).resolve().parent / "outputs"
DEFAULT = "no_support_restriction"
BOUNDED = "support_length_upper_bound"
ALLOWED = "allowed_pure_strategies_profile"
EXCLUDED = "excluded_pure_strategies_profile"
LABELS = (("a", "b"), ("x", "y"))
A = np.array([[1, -1], [-1, 1]])


def _check(solution, labels, payoffs):
    """Recompute every pure deviation using the original payoff tables."""

    (eq,) = solution.equilibria

    assert not eq.parameters and bool(eq.constraints)
    assert len(eq.support_profile) == len(eq.probabilities) == 2

    x, y = (
        np.array([mixed[s] for s in row])
        for row, mixed in zip(labels, eq.probabilities, strict=True)
    )

    returns = np.asarray(payoffs[0], float) @ y, x @ np.asarray(payoffs[1], float)

    for i, row in enumerate(labels):
        mixed = eq.probabilities[i]

        assert mixed.keys() == set(row)
        assert all(isinstance(p, float) and 0 <= p <= 1 for p in mixed.values())
        assert sum(mixed.values()) == pytest.approx(1, abs=1e-8)

        support = {s for s, p in mixed.items() if p > 0}

        assert eq.support_profile[i] == support

        for label, payoff in zip(row, returns[i], strict=True):
            if label in support:
                assert payoff == pytest.approx(max(returns[i]), abs=1e-7)

    return eq


def _compare_reference(eq, name, solver="bimatrix"):
    text = (OUTPUTS / f"{name}-nashgamix-{solver}.txt").read_text(encoding="utf-8")

    expected = {
        (int(player), label): float(probability)
        for player, label, probability in re.findall(r"σ\[(\d+)\]\((\w+)\) = ([\d.]+)", text)
    }

    actual = {
        (i, label): probability
        for i, row in enumerate(eq.probabilities, 1)
        for label, probability in row.items()
        if probability > 0
    }

    assert actual == pytest.approx(expected, abs=5e-5)


@pytest.mark.parametrize("name", ["shapley", "traveller", "coordination", "cournot"])
def test_bimatrix_examples(name):
    game = read_game(EXAMPLES / f"{name}.game")
    args = game.strategy_sets, tuple(game.T)
    solution = bimatrix_solver(*args)

    assert (solution.solver, solution.mode) == ("bimatrix", DEFAULT)

    eq = _check(solution, *args)

    if name == "cournot":
        # The coarse grid admits two pure equilibria and one mixture.
        assert eq.support_profile in [({"1"}, {"2"}), ({"2"}, {"1"}), ({"1", "2"}, {"1", "2"})]
    else:
        if name == "coordination":
            # The MILP may select any of the seven equilibria. Require the
            # full indifference conditions to recover this archived solution.
            allowed = tuple(map(set, game.strategy_sets))
            eq = _check(bimatrix_solver(*args, mode=ALLOWED, allowed=allowed), *args)
            pure = _check(bimatrix_solver(*args, mode=BOUNDED, K=(1, 1)), *args)

            assert all(len(s) == 1 for s in pure.support_profile)

        _compare_reference(eq, name)


@pytest.mark.parametrize(
    "mode, parameters",
    [
        ("maximin", {}),
        (DEFAULT, {}),
        (BOUNDED, {"K": (2, 2)}),
        (ALLOWED, {"allowed": ({"12", "21"},) * 2}),
        (EXCLUDED, {"excluded": ({"11", "22"},) * 2}),
    ],
)
def test_morra_all_numeric_modes(mode, parameters):
    game = read_game(EXAMPLES / "morra.game")
    labels, payoffs = game.strategy_sets, tuple(game.T)

    if mode == "maximin":
        solution = matrix_solver(labels, (payoffs[0],))

        assert solution.solver == "matrix"
    else:
        solution = bimatrix_solver(labels, payoffs, mode=mode, **parameters)

        assert solution.solver == "bimatrix"

    assert solution.mode == mode

    eq = _check(solution, labels, payoffs)

    assert eq.support_profile == ({"12", "21"},) * 2

    for mixed in eq.probabilities:
        assert 2 / 5 - 1e-8 <= mixed["21"] <= 3 / 7 + 1e-8


@pytest.mark.parametrize(
    "solver, allowed",
    [
        ("bimatrix", ({"11", "12", "21"}, {"11", "12", "21"})),
        ("matrix", ({"11", "12", "21"}, {"12", "21", "22"})),
    ],
)
def test_morra_archived_points(solver, allowed):
    # The backend can choose any point of the rectangle. To reproduce each
    # specific corner independently of pivot order, require indifference to
    # 11 (opponent plays 12 with probability 3/5) or 22 (probability 4/7).
    game = read_game(EXAMPLES / "morra.game")
    args = game.strategy_sets, tuple(game.T)
    eq = _check(bimatrix_solver(*args, mode=ALLOWED, allowed=allowed), *args)

    _compare_reference(eq, "morra", solver)

    # The third allowed pure strategy must tie for best response even
    # though its probability is zero. Only 12 and 21 enter the support.
    for i, permitted in enumerate(allowed):
        labels = game.strategy_sets[i]
        opponent = eq.probabilities[1 - i]
        matrix = game.T[0] if i == 0 else game.T[1].T
        payoffs = matrix.astype(float) @ [opponent[s] for s in game.strategy_sets[1 - i]]

        assert eq.support_profile[i] == {"12", "21"}

        (unused,) = permitted - eq.support_profile[i]

        assert eq.probabilities[i][unused] == 0
        assert payoffs[labels.index(unused)] == pytest.approx(max(payoffs), abs=1e-7)


def test_morra_allowing_every_pure_strategy_requires_incompatible_payoff_equalities():
    game = read_game(EXAMPLES / "morra.game")
    all_four = {"11", "12", "21", "22"}
    pair = {"12", "21"}

    # Let x be the opponent's total probability on 11 and 12. Each payoff
    # difference is a*x + b*(1-x). Indifference requires x = -b/(a-b).
    for matrix in (game.T[0], game.T[1].T):
        required = []

        for gap in (matrix[0] - matrix[1], matrix[2] - matrix[3]):
            a, b = gap[0], gap[2]

            assert list(gap) == [a, a, b, b]

            required.append(-b / (a - b))

        assert required == [Fraction(3, 5), Fraction(4, 7)]

    for allowed in ((all_four, all_four), (all_four, pair), (pair, all_four)):
        solution = bimatrix_solver(game.strategy_sets, tuple(game.T), mode=ALLOWED, allowed=allowed)

        assert solution.equilibria == []


@pytest.mark.parametrize(
    "mode, parameters",
    [
        (BOUNDED, {"K": (1, 1)}),
        (ALLOWED, {"allowed": ({"11"}, {"11"})}),
        (ALLOWED, {"allowed": (set(), {"12", "21"})}),
        (EXCLUDED, {"excluded": ({"12"}, {"21"})}),
        (EXCLUDED, {"excluded": (set(), set())}),
    ],
)
def test_morra_infeasible_restrictions(mode, parameters):
    game = read_game(EXAMPLES / "morra.game")
    result = bimatrix_solver(game.strategy_sets, tuple(game.T), mode=mode, **parameters)

    assert result.equilibria == []


def test_fixed_indicators_require_indifference_even_at_zero_probability():
    # Both pure strategies are best responses only when the opponent plays
    # the first one with probability 1. The support omits the second one.
    row = np.array([[0, 1], [0, 0]])
    args = LABELS, (row, row.T)
    eq = _check(bimatrix_solver(*args, mode=EXCLUDED, excluded=(set(), set())), *args)

    assert eq.support_profile == ({"a"}, {"x"})


@pytest.mark.parametrize(
    "payoff",
    [
        np.array([[3, -1, 4], [1, 2, 5]]),
        np.array([[-3, -3, -3]]),
        np.zeros((2, 1)),
    ],
)
def test_rectangular_and_constant_games(payoff):
    labels = tuple(tuple(map(str, range(n))) for n in payoff.shape)
    payoffs = payoff, -payoff

    _check(matrix_solver(labels, (payoff,)), labels, payoffs)
    _check(bimatrix_solver(labels, payoffs), labels, payoffs)


def test_payoffs_that_collapse_to_one_float_are_reported():
    payoff = 10**50 + A * Fraction(1, 10**50)

    with pytest.raises(ValueError, match="precision"):
        matrix_solver(LABELS, (payoff,))

    with pytest.raises(ValueError, match="precision"):
        bimatrix_solver(LABELS, (payoff, -payoff))


@pytest.mark.parametrize(
    "mode, kwargs",
    [
        ("unknown", {}),
        (DEFAULT, {"K": (1, 1)}),
        (BOUNDED, {}),
        (BOUNDED, {"K": [1, 2]}),
        (BOUNDED, {"K": (1,)}),
        (BOUNDED, {"K": (True, 1)}),
        (BOUNDED, {"K": (1.0, 2)}),
        (BOUNDED, {"K": (0, 1)}),
        (BOUNDED, {"K": (1, 3)}),
        (ALLOWED, {}),
        (ALLOWED, {"allowed": ({"x"}, {"y"})}),
        (ALLOWED, {"allowed": ({"a"}, {"x"}), "excluded": (set(), set())}),
        (EXCLUDED, {}),
        (EXCLUDED, {"excluded": ({"a"},)}),
        (EXCLUDED, {"excluded": (set(), ["y"])}),
    ],
)
def test_invalid_bimatrix_parameters(mode, kwargs):
    with pytest.raises(ValueError):
        bimatrix_solver(LABELS, (A, -A), mode=mode, **kwargs)


@pytest.mark.parametrize("solver, tables", [(matrix_solver, (A,)), (bimatrix_solver, (A, -A))])
def test_invalid_linear_game_and_backend(solver, tables):
    with pytest.raises(ValueError, match="players"):
        solver((*LABELS, ("z",)), tables)

    with pytest.raises(ValueError, match="shape"):
        solver(LABELS, (*tables, A))

    with pytest.raises(ValueError, match="shape"):
        solver(LABELS, (A[:, :1],) * len(tables))

    with pytest.raises(ValueError, match="backend"):
        solver(LABELS, tables, backend="unknown")
