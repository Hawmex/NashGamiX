"""Read labelled finite games without evaluating game-file contents.

S is a tuple of nonempty sets, e.g. S = ({"T", "B"}, {"L", "R"}).
Pure strategy labels are double-quoted JSON strings in S and all payoff
table keys. Their declared order defines each axis, even for numeric labels.
Pure strategy profiles and tensor payoff vectors are ordered tuples.
"""

import json
import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from math import prod
from pathlib import Path
from typing import NamedTuple

import numpy as np


@dataclass(frozen=True)
class Game:
    """All three input formats expand to one exact payoff tensor."""

    kind: str
    strategy_sets: tuple[tuple[str, ...], ...]
    T: np.ndarray

    @property
    def applicable_solvers(self) -> tuple[str, ...]:
        if len(self.strategy_sets) != 2:
            return ("tensor",)

        if np.array_equal(self.T[0], -self.T[1]):
            return ("tensor", "bimatrix", "matrix")

        return ("tensor", "bimatrix")


class _Token(NamedTuple):
    text: str
    line: int
    assignment: bool = False

    @property
    def description(self):
        return repr(self.text) if self.text else "end of file"

    @property
    def quoted(self):
        return len(self.text) >= 2 and self.text[0] in ('"', "'")

    def error(self, detail):
        return ValueError(f"line {self.line}: {detail}")

    def label(self) -> str:
        """Decode a label before checking uniqueness or looking up its payoff axis."""

        if not self.text.startswith('"'):
            raise self.error(
                f"expected a double-quoted pure strategy label, found {self.text!r}. "
                'Use a string such as "T" or "11".'
            )

        try:
            label = json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise self.error(f"invalid JSON in pure strategy label: {exc.msg}") from exc

        if not label:
            raise self.error("empty pure strategy label")

        # JSON permits isolated surrogate escapes that UTF-8 cannot represent.
        if re.search(r"[\ud800-\udfff]", label):
            raise self.error("unpaired Unicode surrogate in pure strategy label")

        return label


# A quoted string is one token, so a '#' inside it remains part of the label.
_TOKEN = re.compile(r"""#.*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\+?[\w.-]+|\S""")
_PAYOFF = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_TABLES = {"matrix": "A", "bimatrix": "AB", "tensor": "T"}


def _tokens(text, *, comments):
    line = 1

    # Unicode paragraph separators may occur inside a JSON string.
    for line, source in enumerate(re.split(r"\r\n?|\n", text), 1):
        for match in _TOKEN.finditer(source):
            word = match.group()

            if word.startswith("#"):
                if not comments:
                    raise ValueError(f"line {line}: comments are not allowed in an argument")

                break

            if word in ('"', "'"):
                raise ValueError(f"line {line}: unterminated quoted string")

            assignment = word in {"S", "A", "B", "T"} and source[match.end() :].lstrip().startswith(
                "="
            )

            yield _Token(word, line, assignment)

    yield _Token("", line)


class _Parser:
    def __init__(self, text, *, comments=True):
        self.tokens = _tokens(text, comments=comments)
        self.current = next(self.tokens)

    def take(self, expected=None):
        token = self.current

        if expected is not None and token.text != expected:
            raise token.error(f"expected {expected!r}, found {token.description}")

        if not token.text:
            raise token.error("unexpected end of file")

        self.current = next(self.tokens)

        return token

    def items(self, left, right):
        """Yield the first token of each item. Its reader consumes the item."""

        opening = self.take(left)
        after_item = False

        while self.current.text != right:
            token = self.current

            # At a boundary, report the unmatched opening delimiter. In
            # particular, a trailing comma need not precede another item.
            if not token.text or token.assignment or token.text in (")", "]", "}", ":"):
                raise token.error(
                    f"expected {right!r} to close {left!r} opened on line {opening.line}, "
                    f"found {token.description}"
                )

            if after_item:
                if token.text != ",":
                    raise token.error(f"expected ',' or {right!r}, found {token.description}")

                self.take(",")

                after_item = False
            else:
                if token.text == ",":
                    raise token.error(f"unexpected comma in {left!r} opened on line {opening.line}")

                yield token

                after_item = True

        self.take(right)

    def labels(self, *, strategy_set=False, allowed=None):
        # A player cannot repeat a label. A pure strategy profile can, since
        # different players may use the same label.
        if strategy_set and self.current.text != "{":
            raise self.current.error(
                "use braces around each player's pure strategy set in S, "
                'for example S = ({"T", "B"}, {"L", "R"})'
            )

        left, right = ("{", "}") if strategy_set else ("(", ")")
        labels = []
        seen = set()

        for token in self.items(left, right):
            label = self.take().label()

            if strategy_set and label in seen:
                raise token.error(f"duplicate pure strategy label {label!r}")

            if (
                allowed is not None
                and len(labels) < len(allowed)
                and label not in allowed[len(labels)]
            ):
                raise token.error(f"unknown pure strategy {label!r} for player {len(labels) + 1}")

            seen.add(label)
            labels.append(label)

        return tuple(labels)

    def payoff(self):
        if not self.current.text or self.current.text in (",", "]", ")"):
            raise self.current.error(f"expected a payoff, found {self.current.description}")

        number = self.take()

        if not _PAYOFF.fullmatch(number.text):
            raise number.error(f"invalid payoff {number.text!r}")

        if self.current.text != "/":
            return Fraction(number.text)

        self.take("/")

        denominator = self.take()

        if "." in number.text or not re.fullmatch(r"[+-]?[0-9]+", denominator.text):
            raise denominator.error("a rational payoff needs two integers")

        if int(denominator.text) == 0:
            raise denominator.error("zero denominator in payoff")

        return Fraction(int(number.text), int(denominator.text))

    def table(self, name, strategy_sets):
        table_token = self.take(name)

        self.take("=")

        entries = {}
        lines = {}
        players = len(strategy_sets)
        allowed = tuple(map(frozenset, strategy_sets))

        for token in self.items("[", "]"):
            key = self.labels(allowed=allowed)

            if len(key) != players:
                raise token.error(f"{name} needs {players} labels per pure strategy profile")

            if key in lines:
                raise token.error(
                    f"{name}: duplicate pure strategy profile {key} (first on line {lines[key]})"
                )

            lines[key] = token.line

            self.take(":")

            if name == "T":
                values = tuple(self.payoff() for _ in self.items("(", ")"))

                if len(values) != players:
                    raise token.error(f"T needs {players} payoffs per pure strategy profile")

                entries[key] = values
            else:
                entries[key] = self.payoff()

        missing = prod(map(len, strategy_sets)) - len(entries)

        if missing:
            first = next(key for key in product(*strategy_sets) if key not in entries)
            more = f" and {missing - 1} more" if missing > 1 else ""

            raise table_token.error(f"{name}: missing pure strategy profile {first}{more}")

        return entries

    def parse(self):
        header = self.take()
        kind = header.text[1:-1]

        if not header.quoted or kind not in _TABLES:
            raise header.error('expected "matrix", "bimatrix" or "tensor"')

        if self.current.text and self.current.line == header.line:
            raise header.error("the quoted game kind must be on its own line")

        start = self.take("S")

        self.take("=")

        labels = []

        for token in self.items("(", ")"):
            row = self.labels(strategy_set=True)

            if not row:
                raise token.error("each player needs at least one pure strategy")

            labels.append(row)

        if len(labels) < 2:
            raise start.error("a game needs at least two players")

        if kind != "tensor" and len(labels) != 2:
            raise start.error(f"a {kind} game needs exactly two players")

        tables = {name: self.table(name, labels) for name in _TABLES[kind]}

        if self.current.text:
            raise self.current.error(f"unexpected {self.current.text!r} after the payoff tables")

        # Allocate only after completeness checks. The table order is arbitrary.
        shape = (len(labels), *map(len, labels))

        if kind == "tensor":
            rows = [tables["T"][key] for key in product(*labels)]
            tensor = np.array(rows, dtype=object).T
        else:
            tensor = np.array(
                [[table[key] for key in product(*labels)] for table in tables.values()],
                dtype=object,
            )

            if kind == "matrix":
                tensor = np.vstack((tensor, -tensor))

        return Game(kind, tuple(labels), tensor.reshape(shape))


def parse_game(text: str) -> Game:
    """Parse game-file text, raising a line-numbered ValueError for invalid input."""

    return _Parser(text.removeprefix("\ufeff")).parse()


def parse_parameter(name: str, text: str) -> list:
    """Read CLI tuples into the same lists supplied by the editor's JSON interface."""

    reader = _Parser(text, comments=False)
    values = []

    for token in reader.items("(", ")"):
        if name == "K":
            if not re.fullmatch(r"[+-]?[0-9]+", token.text):
                raise token.error(f"expected an integer support bound, found {token.description}")

            values.append(int(reader.take().text))
        else:
            if token.text != "{":
                raise token.error(f"expected a set in braces, found {token.description}")

            values.append(list(reader.labels(strategy_set=True)))

    if reader.current.text:
        raise reader.current.error(f"unexpected {reader.current.description} after the tuple")

    return values


def read_game(path: str | Path) -> Game:
    """Read a UTF-8 game file."""

    return parse_game(Path(path).read_text(encoding="utf-8-sig"))
