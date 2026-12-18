"""Cases beyond the examples, including multiple and non-real roots."""

from fractions import Fraction
from itertools import product

import numpy as np
import pytest
import sympy as sp
from pypdf import PdfReader

from nashgamix import tensor_solver

SPECIFIC = "specific_support_profile"
BINARY = ("0", "1")


def _quadratic(c):
    # For probabilities x, y, z of "1", indifference gives x=z and x=y,
    # then yz - (y+z)/2 + c = 0. This forces x^2 - x + c = 0.
    tensor = np.zeros((3, 2, 2, 2), dtype=object)

    for i, j, k in product(range(2), repeat=3):
        tensor[0, i, j, k] = i * (j * k - Fraction(j + k, 2) + c)
        tensor[1, i, j, k] = j * (i - k)
        tensor[2, i, j, k] = k * (i - j)

    return tensor_solver((BINARY,) * 3, tensor, SPECIFIC, (set(BINARY),) * 3)


@pytest.mark.parametrize("c", [Fraction(1, 2), 0, -1])
def test_complex_boundary_and_outside_roots(c):
    assert not _quadratic(c).equilibria


def test_two_irrational_points_for_one_support_profile(tmp_path):
    result = _quadratic(Fraction(1, 8))

    assert len(result.equilibria) == 2

    expected = {sp.S.Half - sp.sqrt(2) / 4, sp.S.Half + sp.sqrt(2) / 4}

    assert {e.probabilities[0]["1"] for e in result.equilibria} == expected

    for eq in result.equilibria:
        assert not eq.parameters and eq.constraints is sp.true

        x, y, z = [row["1"] for row in eq.probabilities]

        assert 0 < x < 1 and x == y == z
        assert all(sp.simplify(sum(row.values())) == 1 for row in eq.probabilities)
        assert sp.simplify(y * z - (y + z) / 2 + sp.Rational(1, 8)) == 0

    output = tmp_path / "roots.pdf"

    result.write_pdf(output)

    assert "Equilibrium 2" in PdfReader(output).pages[0].extract_text()


def test_nonempty_coupled_domain_and_four_players():
    labels = (("a", "b", "c"), ("x",), ("y",), ("z",))
    tensor = np.zeros((4, 3, 1, 1, 1))
    result = tensor_solver(labels, tensor, SPECIFIC, tuple(map(set, labels)))
    (eq,) = result.equilibria
    r, s = eq.parameters

    assert eq.probabilities[0] == {"a": 1 - r - s, "b": r, "c": s}
    assert all(list(row.values()) == [1] for row in eq.probabilities[1:])
    assert eq.constraints == sp.And(r > 0, s > 0, 1 - r - s > 0)

    # All payoffs vanish identically, so every pure strategy is a best response.
    assert eq.constraints.subs({r: sp.S.Half, s: sp.Rational(1, 3)}) is sp.true
    assert eq.constraints.subs({r: sp.S.Half, s: sp.S.Half}) is sp.false


@pytest.mark.parametrize("n", [3, 4])
def test_common_factor_preserves_both_families(n):
    tensor = np.zeros((n,) + (2,) * n, dtype=int)

    for i, j, k, *other in product(range(2), repeat=n):
        tensor[1, i, j, k, *other] = (1 - j) * (2 * i - 1) * (2 * k - 1)
        tensor[2, i, j, k, *other] = (1 - k) * (2 * i - 1) * (2 * j - 1)

        if other:
            tensor[0, i, j, k, *other] = (1 - i) * (2 * other[0] - 1)

    result = tensor_solver((BINARY,) * n, tensor, SPECIFIC, (set(BINARY),) * n)

    assert sorted(len(eq.parameters) for eq in result.equilibria) == [1, 2]

    for eq in result.equilibria:
        x, y, z, *w = [row["1"] for row in eq.probabilities]

        assert w == [sp.S.Half] * (n - 3)
        assert (2 * x - 1) * (2 * y - 1) == (2 * x - 1) * (2 * z - 1) == 0

        assert eq.constraints == sp.And(
            *(sp.Interval.open(0, 1).as_relational(p) for p in eq.parameters)
        )

        assert (x, y, z) in [(sp.S.Half, *eq.parameters), (*eq.parameters, sp.S.Half, sp.S.Half)]


def test_real_cubic_roots_with_complex_intermediate_radicals():
    tensor = np.zeros((4, 2, 2, 2, 2), dtype=int)

    for x, y, z, w in product(range(2), repeat=4):
        tensor[:, x, y, z, w] = (
            (1 - x) * (y - z),
            (1 - y) * (z - w),
            (1 - z) * (w - x),
            (1 - w) * (16 * (2 * x - 1) * (2 * y - 1) * (2 * z - 1) - 16 * x + 9),
        )

    result = tensor_solver((BINARY,) * 4, tensor, SPECIFIC, (set(BINARY),) * 4)

    assert len({eq.probabilities[0]["1"] for eq in result.equilibria}) == 3

    for eq in result.equilibria:
        x, y, z, w = [row["1"] for row in eq.probabilities]

        assert 0 < x < 1 and x == y == z == w
        assert (16 * (2 * x - 1) ** 3 - 16 * x + 9).equals(0)


def test_inconsistent_coupled_domain():
    # The sole supported column would require both b and c to have
    # probability at least 3/5. Each bound alone would be feasible.
    labels = (("a", "b", "c"), ("x", "y", "z"))
    B = np.array([[0, 3, 3], [0, -2, 3], [0, 3, -2]])
    result = tensor_solver(labels, [np.zeros_like(B), B], SPECIFIC, (set(labels[0]), {"x"}))

    assert result.equilibria == []


def test_inequalities_can_pin_a_single_point():
    labels = (("A", "B", "C"), ("x", "y"))
    A = np.array([[0, 0], [1, -1], [-1, 1]])
    result = tensor_solver(labels, [A, np.zeros_like(A)], SPECIFIC, ({"A"}, {"x", "y"}))
    (eq,) = result.equilibria

    assert eq.probabilities[1] == {"x": sp.S.Half, "y": sp.S.Half}
    assert not eq.parameters and eq.constraints is sp.true


def test_decimal_payoffs_and_quoted_labels(tmp_path):
    labels = (('a"] #panic("x")', "V"), ("T", "S"))
    A = np.array([[0.1, 0], [0, 0.2]])
    solution = tensor_solver(labels, [A, -A])
    (eq,) = solution.equilibria

    for row in eq.probabilities:
        assert list(row.values()) == [sp.Rational(2, 3), sp.Rational(1, 3)]

    # Both pure strategies earn 1/15 for player 1 and -1/15 for player 2.
    assert "σ[2](S) = 1/3" in str(solution)
    assert "@preview" not in solution.to_typst()

    solution.write_pdf(tmp_path / "escaped.pdf")


def test_shared_probability_keeps_cross_player_equality_and_escapes_labels(tmp_path):
    # Player 3 is indifferent exactly when the other two players assign
    # equal probabilities to their respective second pure strategies.
    label = 'a") #panic("x")'
    labels = (("up", "down"), ("left", label), ("in", "out"))
    tensor = np.zeros((3, 2, 2, 2), dtype=int)

    for x, y in product(range(2), repeat=2):
        tensor[2, x, y, 0] = x - y

    result = tensor_solver(labels, tensor, SPECIFIC, tuple(map(set, labels)))
    (eq,) = result.equilibria
    shared = eq.probabilities[1][label]

    assert shared in eq.parameters and shared == eq.probabilities[0]["down"]
    assert str(shared) == r'σ[2]("a\") #panic(\"x\")")'
    assert f"σ[1](down) = {shared}" in str(result)
    assert f"{shared} = {shared}" not in str(result)
    assert 'sigma_1("down") = sigma_2(' in result.to_typst()

    result.write_pdf(tmp_path / "escaped-family.pdf")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mode": "bad"},
        {"Q": ({"0"}, {"1"})},
        {"mode": SPECIFIC},
        {"mode": SPECIFIC, "Q": ({"1"},)},
        {"mode": SPECIFIC, "Q": (set(), {"0"})},
        {"mode": SPECIFIC, "Q": ({"unknown"}, {"0"})},
        {"mode": SPECIFIC, "Q": (["0"], {"0"})},
        {"mode": SPECIFIC, "Q": [{"0"}, {"1"}]},
    ],
)
def test_invalid_mode(kwargs):
    with pytest.raises(ValueError):
        tensor_solver((BINARY, BINARY), np.zeros((2, 2, 2)), **kwargs)


@pytest.mark.parametrize(
    "labels, tensor",
    [
        ((BINARY,), np.zeros((1, 2))),
        ((BINARY, BINARY), np.zeros((1, 2, 2))),
        ((("x", "x"), BINARY), np.zeros((2, 2, 2))),
        (((1, 2), BINARY), np.zeros((2, 2, 2))),
        (((), BINARY), np.zeros((2, 0, 2))),
        ((BINARY, BINARY), np.full((2, 2, 2), np.nan)),
        ((BINARY, BINARY), np.full((2, 2, 2), 1j)),
        ((BINARY, BINARY), np.full((2, 2, 2), "1")),
    ],
)
def test_invalid_game(labels, tensor):
    with pytest.raises(ValueError):
        tensor_solver(labels, tensor)
