"""Self-contained Typst output. Pure strategy labels are always string literals."""

import json
from functools import partial

import sympy as sp

from .results import _constraints, _number, _sigma


def _literal(text):
    return json.dumps(str(text), ensure_ascii=False)


def _typeset_sigma(player, label):
    return f"sigma_{player}({_literal(label)})"


def _math(symbols, value):
    if isinstance(value, float):
        return _number(value)

    if isinstance(value, sp.Symbol):
        return symbols.get(value.name, _literal(value))

    if value.is_Integer:
        return str(value)

    render = partial(_math, symbols)

    if value.is_Relational:
        sign = "=" if value.rel_op == "==" else value.rel_op

        return f"{render(value.lhs)} {sign} {render(value.rhs)}"

    if isinstance(value, (sp.And, sp.Or)):
        joiner = " and " if isinstance(value, sp.And) else " or "

        return "(" + joiner.join(map(render, value.args)) + ")"

    if value.is_Add:
        parts = []
        terms = value.as_ordered_terms()

        if terms[0].could_extract_minus_sign():
            terms.sort(key=lambda t: t.could_extract_minus_sign())

        for term in terms:
            if term.could_extract_minus_sign():
                parts.append("- " + render(-term))
            else:
                parts.append(("+ " if parts else "") + render(term))

        return " ".join(parts)

    if value.could_extract_minus_sign():
        return "- " + render(-value)

    top, bottom = sp.fraction(value)

    if bottom != 1:
        return f"frac({render(top)}, {render(bottom)})"

    if value.is_Mul:
        return " dot ".join(f"({render(a)})" if a.is_Add else render(a) for a in value.args)

    if value.is_Pow:
        if value.exp == sp.S.Half:
            return f"sqrt({render(value.base)})"

        return f"({render(value.base)})^({render(value.exp)})"

    return _literal(value)


def to_typst(solution):
    count = len(solution.equilibria)
    noun = "equilibrium" if count == 1 else "equilibria"

    lines = [
        '#let ink = rgb("#17324b")',
        '#let teal = rgb("#05685d")',
        '#set page(paper: "a4", margin: (x: 20mm, y: 16mm), numbering: "1 / 1")',
        "#set text(size: 10.5pt, fill: ink)",
        "#set par(leading: 0.65em, spacing: 0.65em)",
        '#text(10pt, weight: "bold", fill: teal)[NashGamiX]',
        f"= {count} Nash {noun}",
        "#text(fill: teal, "
        + _literal(
            solution.solver.capitalize() + " solver   /   " + solution.mode.replace("_", " ")
        )
        + ")",
        "#v(4pt)",
    ]

    for k, eq in enumerate(solution.equilibria, 1):
        num_entries = sum(map(len, eq.probabilities))
        split = "true" if num_entries > 18 or len(str(eq)) > 1300 else "false"

        lines += [
            f"#block(width: 100%, breakable: {split})[",
            "#line(length: 100%, stroke: 0.6pt + teal)",
            f"== Equilibrium {k}",
        ]

        supports = []

        for i in range(len(eq.probabilities)):
            labels = ", ".join(map(_literal, eq.support_labels(i)))

            supports.append(f"$Q_{i + 1} = lr(\\{{ {labels} \\}})$")

        lines.append("*Support profile:* #h(4pt) " + ", ".join(supports) + "\n")

        # Build trusted math from the original labels. Never interpolate a
        # raw SymPy symbol (which can contain arbitrary label text) into Typst.
        symbols = {
            _sigma(i, label): _typeset_sigma(i, label)
            for i, row in enumerate(eq.probabilities, 1)
            for label, p in row.items()
            if isinstance(p, sp.Symbol)
        }

        render = partial(_math, symbols)

        for i in range(len(eq.probabilities)):
            entries = [
                f"${_typeset_sigma(i + 1, label)} = {render(p)}$" for label, p in eq._assignments(i)
            ]

            lines.append(", ".join(entries) + "\n")

        if eq.constraints is not sp.true:
            clauses = _constraints(eq.constraints, render, " and ")

            lines.append("*Constraints:* #h(4pt) $" + clauses + "$")

        lines.append("]")

    return "\n".join(lines)
