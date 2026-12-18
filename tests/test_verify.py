"""Verify points and whole families, then deliberately damage reported results."""

import json
from pathlib import Path

import pytest
import sympy as sp

from nashgamix import (
    Equilibrium,
    Solution,
    bimatrix_solver,
    matrix_solver,
    read_game,
    tensor_solver,
)
from nashgamix.verify import verify_solution

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize(
    "name", ["three-player", "shapley", "coordination", "traveller", "cournot", "morra"]
)
def test_verify_every_applicable_solver(name):
    game = read_game(EXAMPLES / f"{name}.game")
    solutions = [tensor_solver(game.strategy_sets, game.T)]

    if "bimatrix" in game.applicable_solvers:
        solutions.append(bimatrix_solver(game.strategy_sets, tuple(game.T)))

    if "matrix" in game.applicable_solvers:
        solutions.append(matrix_solver(game.strategy_sets, (game.T[0],)))

    for solution in solutions:
        result = verify_solution(game, solution)

        assert json.loads(json.dumps(result)) == result
        assert result["status"] == "passed"
        assert len(result["checks"]) == 4
        assert all(c["status"] == "passed" and c["detail"] for c in result["checks"])


def _assert_failure(game, solution, expected):
    result = verify_solution(game, solution)

    assert result["status"] == "failed"

    failures = [row for row in result["checks"] if row["status"] == "failed"]

    assert failures[0]["name"] == expected


def test_nonuniform_shapley_and_bad_probabilities():
    game = read_game(EXAMPLES / "shapley.game")
    solution = tensor_solver(game.strategy_sets, game.T)
    row = solution.equilibria[0].probabilities[0]

    row.update(A=sp.S.Half, B=sp.Rational(1, 6))
    _assert_failure(game, solution, "Indifference")

    row["A"] = sp.Rational(1, 4)

    _assert_failure(game, solution, "Probabilities")

    row["A"] = sp.I

    _assert_failure(game, solution, "Probabilities")


def test_closed_endpoint_causes_support_mismatch():
    game = read_game(EXAMPLES / "three-player.game")
    solution = tensor_solver(game.strategy_sets, game.T)
    eq = next(e for e in solution.equilibria if e.parameters and len(e.support_profile[0]) == 1)
    (r,) = eq.parameters
    eq.constraints = (r >= 0) & (r <= sp.Rational(3, 4))

    _assert_failure(game, solution, "Support profile")


def test_best_response_violation_only_at_far_end_of_a_family():
    game = read_game(EXAMPLES / "morra.game")
    solution = tensor_solver(game.strategy_sets, game.T)
    (eq,) = solution.equilibria
    r, s = eq.parameters

    eq.constraints = (
        (r >= sp.Rational(2, 5))
        & (r <= sp.Rational(3, 7) + sp.Rational(1, 10**20))
        & (s >= sp.Rational(2, 5))
        & (s <= sp.Rational(3, 7))
    )

    _assert_failure(game, solution, "Best responses")


def test_decimal_tolerance_does_not_hide_a_profitable_deviation():
    game = read_game(EXAMPLES / "morra.game")
    solution = matrix_solver(game.strategy_sets, (game.T[0],))
    row = solution.equilibria[0].probabilities[0]

    row.update({"12": 0.600000001, "21": 0.399999999})

    assert verify_solution(game, solution)["status"] == "passed"

    row.update({"12": 0.601, "21": 0.399})
    _assert_failure(game, solution, "Best responses")


def test_empty_and_unsupported_domains_never_pass_vacuously():
    game = read_game(EXAMPLES / "morra.game")
    solution = Solution("tensor", "specific_support_profile", [])

    assert verify_solution(game, solution)["status"] == "partial"

    r, s = sp.symbols("r s", real=True)
    support = (frozenset({"12", "21"}),) * 2
    rows = tuple({"11": 0, "12": 1 - p, "21": p, "22": 0} for p in (r, s))

    for constraints in (sp.false, (r > 0) & (s > 0) & (r + s < 1)):
        solution.equilibria = [Equilibrium(support, rows, (r, s), constraints)]

        assert verify_solution(game, solution)["status"] == "partial"
