"""Verify the appendix examples independently of the solver's equations."""

import ast
import json
import re
from io import StringIO
from itertools import product
from math import prod
from pathlib import Path

import pytest
import sympy as sp
from pypdf import PdfReader
from rich.console import Console
from sympy.calculus.util import function_range

from nashgamix import tensor_solver
from nashgamix.game import read_game
from nashgamix.tui import Terminal

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
OUTPUTS = Path(__file__).resolve().parent / "outputs"
GAMES = ("three-player", "shapley", "coordination", "traveller", "cournot", "morra")


def _domains(equilibrium):
    """All archived families have independent, one-dimensional bounds."""

    constraints = sp.sympify(equilibrium.constraints)

    assert not constraints.has(sp.Float)
    assert constraints.free_symbols == set(equilibrium.parameters)

    if not equilibrium.parameters:
        assert constraints is sp.true

        return {}

    terms = sp.And.make_args(constraints)

    assert all(len(term.free_symbols) == 1 for term in terms)

    return {
        p: sp.And(*(term for term in terms if p in term.free_symbols)).as_set()
        for p in equilibrium.parameters
    }


def _assert_throughout(condition, domains):
    """Prove a bound on the entire parameter interval, including closed ends."""

    if not condition.free_symbols:
        assert condition is sp.true

        return

    (p,) = condition.free_symbols

    assert domains[p].is_subset(condition.as_set()), (condition, domains)


def _check_equilibrium(game, equilibrium, domains):
    """Apply §1.2 using the original payoff tensor and every pure deviation."""

    probabilities = equilibrium.probabilities

    for i, (labels, support, row) in enumerate(
        zip(game.strategy_sets, equilibrium.support_profile, probabilities, strict=True)
    ):
        assert support and support <= set(labels)
        assert row.keys() == set(labels)
        assert sp.cancel(sum(row.values()) - 1) == 0

        for label, value in row.items():
            value = sp.sympify(value)

            assert not value.has(sp.Float)

            if label in support:
                _assert_throughout(value > 0, domains)
            else:
                assert value == 0

        # Sum over the Cartesian product, weighting only the opponents.
        payoffs = dict.fromkeys(labels, sp.S.Zero)

        for indices in product(*(range(len(s)) for s in game.strategy_sets)):
            weight = prod(
                probabilities[j][game.strategy_sets[j][k]] for j, k in enumerate(indices) if j != i
            )

            payoffs[labels[indices[i]]] += game.T[(i, *indices)] * weight

        best = payoffs[next(iter(support))]

        for label, payoff in payoffs.items():
            difference = sp.cancel(best - payoff)

            if label in support:
                assert difference == 0
            else:
                _assert_throughout(difference >= 0, domains)


def _reference(name):
    """Index the original text by support profile, ignoring output order."""

    if name == "cournot":
        # The original archive had no A.5 result. With a-c=9/2, q=1 and q=2 tie when
        # the rival's mean quantity is 3/2. Neither 0 nor 3 is a best response.
        one, two = frozenset({"1"}), frozenset({"2"})
        both = one | two

        return {
            (one, two): (False, {(0, "1"): 1, (1, "2"): 1}),
            (two, one): (False, {(0, "2"): 1, (1, "1"): 1}),
            (both, both): (False, {(i, s): sp.S.Half for i in range(2) for s in both}),
        }

    text = (OUTPUTS / f"{name}-nashgamix-tensor.txt").read_text(encoding="utf-8")
    expected = {}

    for block in re.split(r"Equilibrium \d+:\n", text)[1:]:
        supports = tuple(
            frozenset(row.split(", ")) for row in re.findall(r"player(?: \d+)?: \(([^)]+)\)", block)
        )

        # Family formulae and bounds are compared below in probability coordinates.
        fixed = {
            (int(i) - 1, label): sp.Rational(value)
            for i, label, value in re.findall(r"σ\[(\d+)\]\((\w+)\) = ([\d/]+)$", block, re.M)
        }

        expected[supports] = ("Constraints:" in block, fixed)

    assert len(expected) == int(text.split()[1])

    return expected


def _check_family(name, equilibrium, domains):
    rows = equilibrium.probabilities

    def probability_range(value):
        (parameter,) = value.free_symbols

        return function_range(value, parameter, domains[parameter])

    if name == "morra":
        assert len(domains) == 2
        assert rows[0]["21"].free_symbols.isdisjoint(rows[1]["21"].free_symbols)

        for row in rows:
            assert probability_range(row["21"]) == sp.Interval(sp.Rational(2, 5), sp.Rational(3, 7))
            assert sp.cancel(row["12"] + row["21"] - 1) == 0

        # The four vertices must also agree with GameTheory.jl in Appendix B.
        text = (OUTPUTS / "morra-gametheory.txt").read_text(encoding="utf-8")

        expected = {
            tuple(sp.Rational(x) for x in re.findall(r"\d+(?:/\d+)?", line))
            for line in text.replace("//", "/").splitlines()[1:]
        }

        values = [row[label] for row in rows for label in ("11", "12", "21", "22")]
        corners = product(*[(d.start, d.end) for d in domains.values()])

        assert {
            tuple(sp.sympify(v).subs(dict(zip(domains, corner, strict=True))) for v in values)
            for corner in corners
        } == expected
    else:
        assert name == "three-player" and len(domains) == 1

        if len(equilibrium.support_profile[0]) == 1:
            assert probability_range(rows[2]["II"]) == sp.Interval.Lopen(0, sp.Rational(3, 4))
        else:
            probability = rows[1]["R"]

            assert probability_range(probability) == sp.Interval.open(0, 1)
            assert sp.cancel(rows[0]["T"] - 3 * probability / (probability + 2)) == 0
            assert sp.cancel(rows[0]["B"] - 2 * (1 - probability) / (probability + 2)) == 0


def _check_reported(name, game, equilibrium, reference):
    family, fixed = reference
    domains = _domains(equilibrium)

    assert bool(domains) == family

    for (i, label), value in fixed.items():
        assert equilibrium.probabilities[i][label] == value

    if family:
        _check_family(name, equilibrium, domains)

    _check_equilibrium(game, equilibrium, domains)


def assert_tensor_result(name, game, solution):
    """Check all six benchmarks by the same criteria for each SymPy method."""

    expected = _reference(name)

    assert len(solution.equilibria) == len(expected)
    assert {e.support_profile for e in solution.equilibria} == expected.keys()

    for equilibrium in solution.equilibria:
        _check_reported(name, game, equilibrium, expected[equilibrium.support_profile])

    if name == "three-player":
        text = (OUTPUTS / "three-player-quantecon.txt").read_text(encoding="utf-8")

        pure = {
            tuple(
                labels.index(next(iter(s)))
                for labels, s in zip(game.strategy_sets, e.support_profile, strict=True)
            )
            for e in solution.equilibria
            if all(len(s) == 1 for s in e.support_profile)
        }

        assert pure == set(ast.literal_eval(text))


@pytest.mark.parametrize("name", GAMES)
def test_tensor_enumeration(name):
    game = read_game(EXAMPLES / f"{name}.game")
    solution = tensor_solver(game.strategy_sets, game.T)

    assert solution.solver == "tensor" and solution.mode == "support_enumeration"

    assert_tensor_result(name, game, solution)


@pytest.mark.parametrize("name", GAMES)
def test_specific_support_profiles(name):
    game = read_game(EXAMPLES / f"{name}.game")
    mode = "specific_support_profile"

    for supports, reference in _reference(name).items():
        result = tensor_solver(game.strategy_sets, game.T, mode=mode, Q=supports)

        assert result.solver == "tensor" and result.mode == mode

        (equilibrium,) = result.equilibria

        assert equilibrium.support_profile == supports

        _check_reported(name, game, equilibrium, reference)


@pytest.mark.parametrize("labels", [{"11"}, {"11", "12", "21", "22"}])
def test_morra_infeasible_support_profile(labels):
    game = read_game(EXAMPLES / "morra.game")

    result = tensor_solver(
        game.strategy_sets, game.T, mode="specific_support_profile", Q=(labels, labels)
    )

    assert result.equilibria == []


@pytest.mark.parametrize(
    "name,free_probabilities",
    [
        ("morra", {"σ[1](21)", "σ[2](21)"}),
        ("three-player", {"σ[3](II)", "σ[2](R)"}),
    ],
)
def test_family_output_uses_probabilities_as_parameters(name, free_probabilities, tmp_path):
    game = read_game(EXAMPLES / f"{name}.game")
    solution = tensor_solver(game.strategy_sets, game.T)

    assert {p.name for eq in solution.equilibria for p in eq.parameters} == free_probabilities

    result = json.loads(solution.to_json())

    assert {p for eq in result["equilibria"] for p in eq["parameters"]} == free_probabilities

    stream = StringIO()

    Terminal(Console(file=stream, width=160, color_system=None)).results(solution)

    for text in (str(solution), stream.getvalue()):
        for probability in free_probabilities:
            assert f"1 - {probability}" in text
            assert f"{probability} = {probability}" not in text

        if name == "morra":
            assert "2/5 <= σ[1](21) <= 3/7" in text
            assert "2/5 <= σ[2](21) <= 3/7" in text
        else:
            assert "0 < σ[3](II) <= 3/4" in text
            assert "0 < σ[2](R) < 1" in text
            assert "3*σ[2](R)/(σ[2](R) + 2)" in text

    source = solution.to_typst()

    assert "  Constraints: " in str(solution)
    assert "*Support profile:*" in source and "*Constraints:*" in source
    assert "$, $Q_2" in source and "$, $sigma_1" in source

    for probability in free_probabilities:
        player, label = re.fullmatch(r"σ\[(\d+)\]\((\w+)\)", probability).groups()
        typeset = f'sigma_{player}("{label}")'

        assert f"1 - {typeset}" in source
        assert f"{typeset} = {typeset}" not in source

    path = tmp_path / f"{name}.pdf"

    solution.write_pdf(path)

    pdf_text = "\n".join(page.extract_text() for page in PdfReader(path).pages)

    assert "Support profile:" in pdf_text and "Constraints:" in pdf_text

    if name == "morra":
        assert "∧" in pdf_text
