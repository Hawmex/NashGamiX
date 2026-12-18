"""Recompute the equilibrium conditions from the original game, independently."""

from itertools import product
from math import prod

import sympy as sp
from sympy.calculus.util import continuous_domain

from .game import Game
from .results import Solution

_TOL = sp.Rational(1, 10**6)
_NAMES = ("Probabilities", "Support profile", "Indifference", "Best responses")
_RANK = {"passed": 0, "partial": 1, "failed": 2}


def _domains(equilibrium):
    """Prove nonemptiness before using a family to verify universal statements."""

    constraints = sp.sympify(equilibrium.constraints, strict=True)

    if constraints is sp.true and not equilibrium.parameters:
        return {}

    terms = sp.And.make_args(constraints)

    if (
        constraints.has(sp.Float)
        or constraints.free_symbols != set(equilibrium.parameters)
        or any(len(term.free_symbols) != 1 for term in terms)
    ):
        raise NotImplementedError

    domains = {}

    for symbol in equilibrium.parameters:
        bounds = sp.And(*(c for c in terms if symbol in c.free_symbols))
        domain = bounds.as_set()

        if domain.is_empty is not False or domain.has(sp.ConditionSet):
            raise NotImplementedError

        domains[symbol] = domain

    return domains


def _throughout(condition, domains):
    """Test the entire reported domain, including every closed endpoint."""

    if not condition.free_symbols:
        result = sp.simplify(condition)

        if result is sp.true or result is sp.false:
            return bool(result)
    elif len(condition.free_symbols) == 1:
        (symbol,) = condition.free_symbols
        result = domains[symbol].is_subset(condition.as_set())

        if result is not None:
            return result

    raise NotImplementedError


def _check(game, equilibrium, numeric, report):
    labels = game.strategy_sets
    rows = equilibrium.probabilities
    supports = equilibrium.support_profile

    if len(labels) != len(rows) or any(
        row.keys() != set(s) for row, s in zip(rows, labels, strict=True)
    ):
        report(0, "failed", "A player's probability labels do not match the game.")

        return

    if len(labels) != len(supports) or any(
        not support or not support <= set(s) for support, s in zip(supports, labels, strict=True)
    ):
        report(1, "failed", "A support is empty or contains an unknown pure strategy.")

        return

    domains = _domains(equilibrium)

    if numeric and domains:
        raise NotImplementedError

    tolerance = _TOL if numeric else sp.S.Zero
    probabilities = []

    for i, (row, support) in enumerate(zip(rows, supports, strict=True), 1):
        mixed = {}

        for label, value in row.items():
            p = sp.sympify(value, strict=True)

            if not isinstance(p, sp.Expr) or p.has(sp.nan, sp.zoo) or p.is_real is False:
                report(0, "failed", f"Player {i} has a non-real or undefined probability.")

                return

            if numeric:
                # Preserve the input's shortest round-tripping decimal representation.
                p = sp.Rational(str(value))
            elif p.has(sp.Float):
                report(0, "failed", f"Player {i} has an inexact tensor probability.")

                return

            if not p.free_symbols <= domains.keys() or len(p.free_symbols) > 1:
                raise NotImplementedError

            if p.free_symbols and not p.is_polynomial():
                (symbol,) = p.free_symbols
                valid = continuous_domain(p, symbol, sp.S.Reals)

                if not domains[symbol].is_subset(valid):
                    raise NotImplementedError

            if not _throughout((p >= 0) & (p <= 1), domains):
                report(0, "failed", f"Player {i} has a probability outside [0, 1].")

                return

            if not _throughout(p > 0 if label in support else sp.Eq(p, 0), domains):
                report(
                    1, "failed", f"Player {i}'s support differs from the positive probabilities."
                )

                return

            mixed[label] = p

        total = sp.cancel(sum(mixed.values()) - 1)

        if not _throughout(sp.Abs(total) <= tolerance, domains):
            report(0, "failed", f"Player {i}'s probabilities do not sum to one.")

            return

        probabilities.append(mixed)

    for i, (names, support) in enumerate(zip(labels, supports, strict=True)):
        # Weight by all opponents, leaving the deviating player's choice open.
        payoffs = dict.fromkeys(names, sp.S.Zero)

        for indices in product(*(range(len(row)) for row in labels)):
            weight = prod(probabilities[j][labels[j][k]] for j, k in enumerate(indices) if i != j)
            payoffs[names[indices[i]]] += game.T[(i, *indices)] * weight

        bound = tolerance * (game.T[i].max() - game.T[i].min()) if numeric else sp.S.Zero

        # Comparing to the minimum prevents two rounding errors of opposite
        # signs from hiding a gain greater than the payoff tolerance.
        reference = (
            min(payoffs[s] for s in support)
            if numeric
            else payoffs[next(s for s in names if s in support)]
        )

        for label, payoff in payoffs.items():
            difference = sp.cancel(payoff - reference)

            if label in support:
                if not _throughout(sp.Abs(difference) <= bound, domains):
                    report(
                        2,
                        "failed",
                        f"Player {i + 1}'s supported pure strategies earn different payoffs.",
                    )

                    return
            elif not _throughout(difference <= bound, domains):
                report(3, "failed", f"Player {i + 1} can gain by playing {label!r}.")

                return


def verify_solution(game: Game, solution: Solution) -> dict:
    """Check reported equilibria, without claiming that enumeration is complete.

    Exact families are verified across independent real parameter domains.
    Unsupported domains are marked partial. Decimal probabilities are read
    as rationals before checking their sums and payoff differences.
    """

    numeric = solution.solver in ("matrix", "bimatrix")

    details = [
        "Each player's probabilities lie in [0, 1] and sum to one.",
        "Each support contains exactly the pure strategies played with positive probability.",
        "All pure strategies in each support earn equal payoffs.",
        "No player gains by switching to a pure strategy outside their support.",
    ]

    if numeric:
        details[0] += " Sum tolerance is 1e-6."
        details[2] += " Payoff tolerance is 1e-6 of each player's payoff range."
        details[3] += " The same payoff tolerance applies."

    checks = [
        {"name": name, "status": "passed", "detail": detail}
        for name, detail in zip(_NAMES, details, strict=True)
    ]

    def incomplete(detail, start=0):
        for row in checks[start:]:
            if row["status"] == "passed":
                row.update(status="partial", detail=detail)

    def report(index, status, detail):
        row = checks[index]

        if _RANK[status] > _RANK[row["status"]]:
            row.update(status=status, detail=f"Equilibrium {number}. {detail}")

        incomplete("The remaining conditions could not all be verified.", 2 if index >= 2 else 0)

    if not solution.equilibria:
        incomplete("No equilibrium was returned to check.")

    for number, equilibrium in enumerate(solution.equilibria, 1):
        try:
            _check(game, equilibrium, numeric, report)
        except (NotImplementedError, ValueError, TypeError, ArithmeticError, sp.PolynomialError):
            incomplete(f"Equilibrium {number}. Could not prove the full parameter domain.")

    status = max((row["status"] for row in checks), key=_RANK.get)

    return {"status": status, "checks": checks}
