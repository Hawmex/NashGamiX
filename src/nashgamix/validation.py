"""Common checks for labelled finite games and support restrictions."""

from decimal import Decimal
from fractions import Fraction
from numbers import Rational

import numpy as np


def _payoff(value):
    if isinstance(value, Rational) and not isinstance(value, bool):
        return Fraction(int(value.numerator), int(value.denominator))

    if isinstance(value, (float, np.floating, Decimal)):
        # Preserve the decimal spelling of a floating-point API input.
        return Fraction(str(value))

    raise ValueError("expected a finite real payoff")


def validate_game(strategy_sets, payoffs, *, players=None, tables=None):
    """Return ordered pure strategy labels and exact tables in player order."""

    if not isinstance(strategy_sets, (tuple, list)) or len(strategy_sets) < 2:
        raise ValueError("a game requires at least two players")

    if players is not None and len(strategy_sets) != players:
        raise ValueError(f"this solver requires exactly {players} players")

    for i, labels in enumerate(strategy_sets, 1):
        if not isinstance(labels, (tuple, list)) or not labels:
            raise ValueError(f"player {i} needs an ordered, nonempty tuple of pure strategies")

        if any(not isinstance(s, str) or not s for s in labels):
            raise ValueError(f"pure strategy labels for player {i} must be nonempty strings")

        if len(set(labels)) != len(labels):
            raise ValueError(f"duplicate pure strategy label for player {i}")

    labels = tuple(map(tuple, strategy_sets))

    if tables is not None and not isinstance(payoffs, tuple):
        raise ValueError(f"expected a tuple of {tables} payoff table(s)")

    expected = (tables or len(labels), *map(len, labels))

    try:
        array = np.asarray(payoffs, dtype=object)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"expected payoff shape {expected}") from exc

    if array.shape != expected:
        raise ValueError(f"expected payoff shape {expected}, got {array.shape}")

    exact = np.empty(expected, dtype=object)

    for index, value in np.ndenumerate(array):
        try:
            exact[index] = _payoff(value)
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise ValueError(f"payoff at {index} must be a finite real number") from exc

    return labels, exact


def validate_sets(name, value, strategy_sets, *, nonempty=False):
    """Validate a tuple of pure strategy sets without imposing a label order."""

    if not isinstance(value, tuple) or len(value) != len(strategy_sets):
        raise ValueError(f"{name} must be a tuple with one set per player")

    for i, (chosen, labels) in enumerate(zip(value, strategy_sets, strict=True), 1):
        if not isinstance(chosen, (set, frozenset)):
            raise ValueError(f"{name} for player {i} must be a set of pure strategies")

        if nonempty and not chosen:
            raise ValueError(f"{name} for player {i} must be nonempty")

        if unknown := chosen.difference(labels):
            raise ValueError(f"unknown pure strategy labels for player {i} in {name}: {unknown}")

    return tuple(map(frozenset, value))
