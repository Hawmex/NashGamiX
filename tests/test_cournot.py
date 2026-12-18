"""Section 4.1. Compare both grids with the continuous Cournot duopoly."""

from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

from nashgamix import bimatrix_solver, read_game, tensor_solver

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
GRIDS = (("cournot", Fraction(1)), ("cournot-fine", Fraction(1, 3)))
ALPHA = Fraction(11, 2)
COST = 1
MARGIN = ALPHA - COST
CONTINUOUS = MARGIN / 3


def _profit(q, rival):
    price = max(ALPHA - q - rival, 0)

    return q * (price - COST)


def _expected_profit(q, rival):
    return sum(p * _profit(q, r) for r, p in rival.items())


def _best_response(rival):
    return max(0, (MARGIN - rival) / 2)


@pytest.mark.parametrize("name,h", GRIDS)
def test_payoff_tables(name, h):
    game = read_game(EXAMPLES / f"{name}.game")
    labels = tuple(map(str, range(int(3 / h) + 1)))

    assert game.kind == "bimatrix" and game.strategy_sets == (labels, labels)

    for i, j in product(range(len(labels)), repeat=2):
        x, y = h * i, h * j

        assert game.T[0, i, j] == _profit(x, y)
        assert game.T[1, i, j] == _profit(y, x)


def test_refinement_brackets_continuous_equilibrium():
    assert _best_response(MARGIN) == _best_response(ALPHA) == 0
    assert _best_response(CONTINUOUS) == CONTINUOUS == Fraction(3, 2)
    assert _profit(CONTINUOUS, CONTINUOUS) == Fraction(9, 4)

    intervals = []

    for name, h in GRIDS:
        game = read_game(EXAMPLES / f"{name}.game")
        quantities = [h * int(label) for label in game.strategy_sets[0]]
        low = max(q for q in quantities if q < CONTINUOUS)
        high = min(q for q in quantities if q > CONTINUOUS)

        assert high - CONTINUOUS == CONTINUOUS - low == h / 2

        intervals.append((low, high))

    assert intervals == [(1, 2), (Fraction(4, 3), Fraction(5, 3))]


def _check_equilibrium(eq, h, expected_payoffs, *, exact=False):
    """Recompute profits and gains from deviations using the demand curve."""

    tol = 0 if exact else Fraction(1, 10**7)

    assert not eq.parameters and bool(eq.constraints)
    assert eq.support_profile in expected_payoffs

    expected = expected_payoffs[eq.support_profile]
    rows = [{int(k) * h: Fraction(str(p)) for k, p in mixed.items()} for mixed in eq.probabilities]

    for i, support in enumerate(eq.support_profile):
        own, rival = rows[i], rows[1 - i]

        assert set(own) == {j * h for j in range(int(3 / h) + 1)}
        assert abs(sum(own.values()) - 1) <= tol
        assert {k for k, p in eq.probabilities[i].items() if p > 0} == support

        for p in own.values():
            assert p == 0 or abs(p - Fraction(1, len(support))) <= tol

        profits = {q: _expected_profit(q, rival) for q in own}
        value = sum(p * profits[q] for q, p in own.items())

        assert abs(value - expected[i]) <= tol

        for q, p in own.items():
            assert profits[q] - value <= tol

            if p:
                assert abs(profits[q] - value) <= tol

        # Against these equilibrium supports the price stays positive up to
        # the grid endpoint. Larger deviations cannot improve on the peak.
        assert max(own) + max(r for r, p in rival.items() if p) < ALPHA

        rival_mean = sum(r * p for r, p in rival.items())
        continuous_gain = _expected_profit(_best_response(rival_mean), rival) - value

        assert abs(continuous_gain - h**2 / (16 if len(support) == 1 else 4)) <= tol


@pytest.mark.parametrize("name,h", GRIDS)
def test_grid_equilibria_and_continuous_deviations(name, h):
    game = read_game(EXAMPLES / f"{name}.game")
    low, high = CONTINUOUS - h / 2, CONTINUOUS + h / 2
    left = frozenset({str(low / h)})
    right = frozenset({str(high / h)})

    # A grid tie requires a half-integral opposing mean in grid units.
    # Both firms must then mix equally over adjacent grid points.
    expected = {
        (left, right): (low * CONTINUOUS, high * CONTINUOUS),
        (right, left): (high * CONTINUOUS, low * CONTINUOUS),
        (left | right,) * 2: (CONTINUOUS**2 - h**2 / 4,) * 2,
    }

    args = game.strategy_sets, tuple(game.T)

    # A backend may return any of the three. Recover each one separately.
    (chosen,) = bimatrix_solver(*args).equilibria

    _check_equilibrium(chosen, h, expected)

    for allowed in expected:
        result = bimatrix_solver(*args, mode="allowed_pure_strategies_profile", allowed=allowed)
        (eq,) = result.equilibria

        assert eq.support_profile == allowed

        _check_equilibrium(eq, h, expected)

    # Only the coarse grid has a small enough enumeration for this test.
    if name == "cournot":
        result = tensor_solver(game.strategy_sets, game.T)

        assert len(result.equilibria) == len(expected)
        assert {eq.support_profile for eq in result.equilibria} == expected.keys()

        for eq in result.equilibria:
            _check_equilibrium(eq, h, expected, exact=True)
