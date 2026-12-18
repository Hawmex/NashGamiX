"""Bundled game files, available in both source and wheel installations."""

from pathlib import Path

from .game import Game, parse_game

_MODULE = Path(__file__).resolve().parent
_EXAMPLES = _MODULE / "data" if (_MODULE / "data").is_dir() else _MODULE.parents[1] / "examples"


def example_names() -> tuple[str, ...]:
    return (
        "morra",
        "three-player",
        "shapley",
        "coordination",
        "traveller",
        "cournot",
        "cournot-fine",
    )


def example_text(name: str) -> str:
    if name not in example_names():
        raise ValueError(f"Unknown example {name!r}. Choose from {', '.join(example_names())}.")

    return (_EXAMPLES / f"{name}.game").read_text(encoding="utf-8")


def read_example(name: str) -> Game:
    return parse_game(example_text(name))
