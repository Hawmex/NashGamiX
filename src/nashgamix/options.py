"""Options shared by the command line, terminal menus and graphical editor."""

from math import prod

from .game import Game
from .linear import BIMATRIX_MODES, BIMATRIX_PARAMETERS, bimatrix_solver, matrix_solver
from .results import Solution
from .tensor import tensor_solver

MODES = {
    "tensor": ("support_enumeration", "specific_support_profile"),
    "bimatrix": BIMATRIX_MODES,
    "matrix": ("maximin",),
}

PARAMETER = {
    "specific_support_profile": "Q",
    **{mode: name for mode, name in BIMATRIX_PARAMETERS.items() if name is not None},
}


def support_count(game: Game) -> int:
    """Count all support profiles, including those that yield no equilibrium."""

    return prod(2 ** len(labels) - 1 for labels in game.strategy_sets)


def _label_set(name: str, values: list) -> set[str]:
    if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
        raise ValueError(f"{name} needs a set of string labels for each player")

    labels = set(values)

    if len(labels) != len(values):
        raise ValueError(f"--{name} contains a duplicate pure strategy label")

    return labels


def _parameter(name, values):
    if not isinstance(values, list):
        raise ValueError(f"{name} needs one entry per player")

    if name == "K":
        if any(type(value) is not int for value in values):
            raise ValueError("K needs integer support bounds")

        return tuple(values)

    return tuple(_label_set(name, row) for row in values)


def modes_for(game: Game, solver: str) -> tuple[str, ...]:
    if solver not in game.applicable_solvers:
        raise ValueError(
            f"{solver} does not apply. Choose from {', '.join(game.applicable_solvers)}"
        )

    return MODES[solver]


def solver_options(game: Game, solver: str, mode: str, supplied: dict) -> dict:
    """Translate parsed arguments into solver keyword arguments without evaluating expressions."""

    modes = modes_for(game, solver)

    if mode not in modes:
        raise ValueError(f"unknown mode for {solver}. Choose from {', '.join(modes)}")

    required = PARAMETER.get(mode)
    names = {"backend"} if solver != "tensor" else set()

    if required:
        names.add(required)

    if extra := supplied.keys() - names:
        raise ValueError(f"{mode} takes no --{', --'.join(sorted(extra))}")

    options = {} if solver == "matrix" else {"mode": mode}

    if required:
        if required not in supplied:
            raise ValueError(f"{mode} requires --{required}")

        options[required] = _parameter(required, supplied[required])

    if "backend" in supplied:
        options["backend"] = supplied["backend"]

    return options


def solve_game(game: Game, solver: str, options: dict) -> Solution:
    """Pass the payoff representation appropriate to the selected solver."""

    if solver == "tensor":
        return tensor_solver(game.strategy_sets, game.T, **options)

    if solver == "bimatrix":
        return bimatrix_solver(game.strategy_sets, tuple(game.T), **options)

    if solver == "matrix":
        return matrix_solver(game.strategy_sets, (game.T[0],), **options)

    raise ValueError(f"unknown solver {solver!r}")


def add_server_options(parser):
    parser.add_argument("--port", type=int, help="GUI port (default automatic)")

    parser.add_argument(
        "--no-browser", action="store_true", help="print the GUI URL without opening it"
    )
