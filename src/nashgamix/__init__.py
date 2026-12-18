"""Nash equilibria of finite static games."""

from .backends import available_backends
from .examples import example_names, read_example
from .game import Game, parse_game, read_game
from .linear import bimatrix_solver, matrix_solver
from .results import Equilibrium, Solution
from .tensor import tensor_solver
from .verify import verify_solution

__all__ = [
    "Equilibrium",
    "Game",
    "Solution",
    "available_backends",
    "bimatrix_solver",
    "example_names",
    "matrix_solver",
    "parse_game",
    "read_example",
    "read_game",
    "tensor_solver",
    "verify_solution",
]
