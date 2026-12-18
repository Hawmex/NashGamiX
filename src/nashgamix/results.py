"""Shared result objects for exact and decimal mixed strategy profiles."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import sympy as sp
from sympy.logic.boolalg import Boolean


@dataclass
class Equilibrium:
    """Probabilities include zero entries, indexed by player then pure strategy label."""

    support_profile: tuple[frozenset[str], ...]
    probabilities: tuple[dict[str, sp.Expr | float], ...]
    parameters: tuple[sp.Symbol, ...] = ()
    constraints: Boolean = sp.true

    def support_labels(self, player: int) -> tuple[str, ...]:
        """Return this player's support in input order, using a zero-based index."""

        return tuple(s for s in self.probabilities[player] if s in self.support_profile[player])

    def _assignments(self, player: int):
        """Skip a free probability's identity, keeping equalities to other probabilities."""

        for label, value in self.probabilities[player].items():
            if isinstance(value, sp.Symbol) and value.name == _sigma(player + 1, label):
                continue

            yield label, value


def _label(label: str) -> str:
    if re.fullmatch(r"[\w.-]+", label):
        return label

    return json.dumps(label, ensure_ascii=False)


def _sigma(player: int, label: str) -> str:
    """Canonical probability name with a one-based player index."""

    return f"σ[{player}]({_label(label)})"


def _number(value):
    if isinstance(value, float):
        rounded = f"{value:.4f}"

        if value not in (0, 1) and float(rounded) in (0, 1):
            return str(value)

        return rounded

    return str(value)


def _constraints(expr, render=str, separator=" & "):
    """Format simple parameter intervals as chained inequalities."""

    pieces = sorted(sp.And.make_args(expr), key=sp.default_sort_key)

    if not all(isinstance(p, (sp.LessThan, sp.StrictLessThan)) for p in pieces):
        return separator.join(map(render, pieces)) if render is not str else str(expr)

    remaining = list(pieces)
    intervals = []

    for symbol in sorted(expr.free_symbols, key=str):
        low = [p for p in remaining if p.rhs == symbol and not p.lhs.free_symbols]
        high = [p for p in remaining if p.lhs == symbol and not p.rhs.free_symbols]

        if len(low) == len(high) == 1:
            left, right = low[0], high[0]

            intervals.append(f"{render(left)} {right.rel_op} {render(right.rhs)}")
            remaining.remove(left)
            remaining.remove(right)

    return separator.join(intervals + list(map(render, remaining)))


@dataclass
class Solution:
    """A solver run. An infeasible restriction gives an empty list."""

    solver: str
    mode: str
    equilibria: list[Equilibrium]

    def to_dict(self) -> dict:
        """Return JSON-ready data. Keep exact expressions as strings, decimals as numbers."""

        return {
            "solver": self.solver,
            "mode": self.mode,
            "equilibria": [
                {
                    "support_profile": [
                        list(eq.support_labels(i)) for i in range(len(eq.probabilities))
                    ],
                    "probabilities": [
                        {s: p if isinstance(p, float) else str(p) for s, p in row.items()}
                        for row in eq.probabilities
                    ],
                    "parameters": list(map(str, eq.parameters)),
                    "constraints": (
                        _constraints(eq.constraints) if eq.constraints is not sp.true else None
                    ),
                }
                for eq in self.equilibria
            ],
        }

    def to_json(self) -> str:
        """Serialize this result for scripted use."""

        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, allow_nan=False)

    def __str__(self):
        n = len(self.equilibria)
        noun = "equilibrium" if n == 1 else "equilibria"
        lines = [f"{self.solver} / {self.mode}", f"Found {n} Nash {noun}"]

        for k, eq in enumerate(self.equilibria, 1):
            lines.extend(["", f"Equilibrium {k}", "  Support profile"])

            for i in range(len(eq.probabilities)):
                labels = ", ".join(map(_label, eq.support_labels(i)))

                lines.append(f"    player {i + 1}: ({labels})")

            lines.append("  Mixed strategies")

            for i in range(len(eq.probabilities)):
                for label, p in eq._assignments(i):
                    lines.append(f"    {_sigma(i + 1, label)} = {_number(p)}")

            if eq.constraints is not sp.true:
                lines.append(f"  Constraints: {_constraints(eq.constraints)}")

        return "\n".join(lines)

    def to_typst(self) -> str:
        """Return self-contained Typst source for a typeset solution."""

        from .render import to_typst

        return to_typst(self)

    def write_pdf(self, path: str | Path) -> None:
        """Compile the solution locally and write a PDF after a successful compile."""

        import typst

        Path(path).write_bytes(typst.compile(self.to_typst().encode("utf-8")))
