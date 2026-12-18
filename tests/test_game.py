import json
from fractions import Fraction

import numpy as np
import pytest

from nashgamix.game import parse_game, read_game


def test_labels_comments_order_exact_payoffs_and_bom(tmp_path):
    source = tmp_path / "labels.game"

    source.write_text(
        r""""matrix" # '#' in a quoted label is literal
        S = (
            {"11", "a-b.1_2", "one, #two", "a'b", "\u03b1"},
            {"11",},
        )
        A = [
            ("α", "11"): +5, ("11", "11"): -0.10,
            ("one, #two", "11"): 1 / 3, ("a'b", "11"): .125,
            ("a-b.1_2",
              "11",): -3/4,
        ]""",
        encoding="utf-8-sig",
    )

    game = read_game(source)

    assert game.strategy_sets == (("11", "a-b.1_2", "one, #two", "a'b", "α"), ("11",))
    assert game.T.shape == (2, 5, 1)
    assert all(type(x) is Fraction for x in game.T.flat)

    assert game.T[0, :, 0].tolist() == [
        Fraction(-1, 10),
        Fraction(-3, 4),
        Fraction(1, 3),
        Fraction(1, 8),
        5,
    ]

    assert np.array_equal(game.T[0], -game.T[1])


@pytest.mark.parametrize(
    "kind, tables",
    [
        ("matrix", 'A = [("x","y"): 1/5]'),
        ("bimatrix", 'A = [("x","y"): 0.2]\nB = [("x","y"): -1/5]'),
        ("tensor", 'T = [("x","y"): (0.2, -0.20,)]'),
    ],
)
def test_zero_sum_conversions(kind, tables):
    game = parse_game(f'"{kind}"\nS = ({{"x"}}, {{"y"}})\n{tables}')

    assert game.kind == kind
    assert game.applicable_solvers == ("tensor", "bimatrix", "matrix")
    assert game.T.tolist() == [[[Fraction(1, 5)]], [[Fraction(-1, 5)]]]


def test_general_sum_tables_follow_the_order_in_S():
    game = parse_game(
        '"bimatrix"\nS=({"A","B"},{"A","B"})\n'
        'A=[("B","B"):1,("B","A"):2,("A","B"):3,("A","A"):4]\n'
        'B=[("A","A"):-4,("A","B"):-3,("B","A"):-2,("B","B"):-1.00000000000000001]'
    )

    assert game.applicable_solvers == ("tensor", "bimatrix")
    assert game.T[0].tolist() == [[4, 3], [2, 1]]
    assert game.T[1, 1, 1] == Fraction("-1.00000000000000001")


def test_tensor_axis_order():
    game = parse_game(
        '"tensor"\nS=({"x"}, {"1","2"}, {"y"})\nT=[("x","2","y"):(0,1,2), ("x","1","y"):(-1,-2,-3)]'
    )

    assert game.applicable_solvers == ("tensor",)
    assert game.T.shape == (3, 1, 2, 1)
    assert game.T[:, 0, 0, 0].tolist() == [-1, -2, -3]
    assert game.T[:, 0, 1, 0].tolist() == [0, 1, 2]


def test_set_order_and_quoted_delimiters():
    game = parse_game(
        """"tensor"
        S = (
            {"z",  # preserve this order
             "{a}", "b", },
            {"{a}"}, {"z",},
        )
        T = [
            ("b", "{a}", "z"): (3, 4, 5),
            ("{a}", "{a}", "z"): (2, 3, 4),
            ("z", "{a}", "z"): (1, 2, 3),
        ]"""
    )

    assert game.strategy_sets == (("z", "{a}", "b"), ("{a}",), ("z",))
    assert game.T[0, :, 0, 0].tolist() == [1, 2, 3]


@pytest.mark.parametrize("kind", ["matrix", "bimatrix", "tensor"])
def test_old_tuple_syntax_has_line_number_and_new_example(kind):
    with pytest.raises(ValueError) as exc:
        parse_game(f'"{kind}"\nS = (\n  ("T", "B"), ("L", "R")\n)')

    assert "line 3:" in str(exc.value)
    assert 'S = ({"T", "B"}, {"L", "R"})' in str(exc.value)


def test_numeric_strings_are_labels_not_axis_indices():
    game = parse_game(
        '"matrix"\nS = ({"3", "0", "01", "1/3", "1"}, {"0"})\n'
        'A = [("0","0"):0, ("1","0"):1, ("3","0"):3, '
        '("1/3","0"):1/3, ("01","0"):10]'
    )

    assert game.strategy_sets[0] == ("3", "0", "01", "1/3", "1")
    assert game.T[0, :, 0].tolist() == [3, 0, 10, Fraction(1, 3), 1]


@pytest.mark.parametrize(
    "label",
    [
        " leading and trailing spaces ",
        '#:,()[]{}+*&!?="\\',
        "بازی ۳",
        "中文 🎲",
        "line\nbreak\ttab",
        "left\u2028right",
    ],
)
def test_json_escapes_match_literal_unicode(label):
    literal = json.dumps(label, ensure_ascii=False)
    escaped = json.dumps(label, ensure_ascii=True)

    game = parse_game(
        f'"matrix"\nS = ({{{literal}}}, {{"y"}}) # comment\nA = [({escaped}, "y"): 1]'
    )

    assert game.strategy_sets == ((label,), ("y",))


@pytest.mark.parametrize("label", ["x", "11", "1/3", "'x'", "false"])
def test_bare_or_single_quoted_labels_are_invalid(label):
    with pytest.raises(ValueError, match=r"line 2: .*double-quoted"):
        parse_game(f'"matrix"\nS = ({{{label}}}, {{"y"}})')


@pytest.mark.parametrize(
    "kind, tables, line",
    [
        ("matrix", 'A = [("x", y): 1]', 3),
        ("bimatrix", 'A = [("x","y"):1]\nB = [("x", 1): 2]', 4),
        ("tensor", "T = [(\n'x', \"y\"): (1, 2)]", 4),
    ],
)
def test_all_payoff_keys_require_double_quoted_strings(kind, tables, line):
    with pytest.raises(ValueError, match=rf"line {line}: .*double-quoted"):
        parse_game(f'"{kind}"\nS = ({{"x"}}, {{"y"}})\n{tables}')


@pytest.mark.parametrize(
    "source, line, message",
    [
        ("", 1, "end of file"),
        ("matrix", 1, "expected"),
        ('"unknown"', 1, "expected"),
        ('"matrix" S = ({"x"},{"y"})', 1, "own line"),
        ('"matrix"\nS={{"x"},{"y"}}', 2, "expected '('"),
        ('"matrix"\nS=({"x"},\n("y"))', 3, "braces"),
        ('"matrix"\nS=(["x"],{"y"})', 2, "braces"),
        ('"matrix"\nS=({"x"),{"y"})', 2, "expected '}'"),
        ('"matrix"\nS=({"x"} {"y"})', 2, "expected ','"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[{"x","y"}:1]', 3, "expected '('"),
        ('"tensor"\nS=({"x"},{"y"})\nT=[("x","y"):{1,2}]', 3, "expected '('"),
        ('"matrix"\nS=({"x"},{})', 2, "at least one"),
        ('"tensor"\nS=({"a"})', 2, "at least two"),
        ('"matrix"\nS=({"a"},{"b"},{"c"})', 2, "exactly two"),
        ('"bimatrix"\nS=({"a"},{"b"},{"c"})', 2, "exactly two"),
        ('"matrix"\nS=({"x",\n"\\u0078"},{"y"})', 3, "duplicate"),
        ('"matrix"\nS=({""},{"y"})', 2, "empty"),
        ('"matrix"\nS=({bad label},{"y"})', 2, "expected"),
        ('"matrix"\nS=({@},{"y"})', 2, "label"),
        ('"matrix"\nS=({"bad\n},{"y"})', 2, "unterminated"),
        ('"matrix"\nS=({"\\q"},{"y"})', 2, "invalid JSON"),
        ('"matrix"\nS=({"\\u123"},{"y"})', 2, "invalid JSON"),
        ('"matrix"\nS=({"\\ud800"},{"y"})', 2, "surrogate"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","\\x"):1]', 3, "invalid JSON"),
        ('"matrix"\nS=({"x"},{"y"})\nB=[]', 3, "expected 'A'"),
        ('"bimatrix"\nS=({"x"},{"y"})\nA=[("x","y"):1]', 3, "expected 'B'"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[]', 3, "missing"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):1,\n("\\u0078","y"):2]', 4, "first on line 3"),
        ('"bimatrix"\nS=({"x"},{"y"})\nA=[("x","y"):1]\nB=[]', 4, "missing"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[\n("y","x"):1]', 4, "unknown"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x",\n"z"):1]', 4, "player 2"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x"):1]', 3, "2 labels"),
        ('"tensor"\nS=({"x"},{"y"})\nT=[("x","y"):(1,2,3)]', 3, "2 payoffs"),
        ('"tensor"\nS=({"x"},{"y"})\nT=[("x","y"):1]', 3, "expected"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"): 1]\nB=[]', 4, "unexpected"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y") 1]', 3, "expected"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):\n3/0]', 4, "denominator"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):\n0.1/2]', 4, "integers"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):\n+-1]', 4, "payoff"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):\nNAN]', 4, "payoff"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):"1"]', 3, "payoff"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):]', 3, "expected a payoff"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):1,,]', 3, "unexpected comma"),
        ('"matrix"\nS=({"x"},{"y"})\nA=[("x","y"):1', 3, "end of file"),
    ],
)
def test_bad_input(source, line, message):
    with pytest.raises(ValueError) as exc:
        parse_game(source)

    assert f"line {line}:" in str(exc.value)
    assert message in str(exc.value)


@pytest.mark.parametrize("comma", ["", ","])
@pytest.mark.parametrize(
    "source, closing, opening_line",
    [
        ('"matrix"\nS=({"x"', "}", 2),
        ('"matrix"\nS=({"x"},{"y"}', ")", 2),
        ('"matrix"\nS=({"x"},{"y"})\nA=[\n ("x","y"):1', "]", 3),
        ('"matrix"\nS=({"x"},{"y"})\nA=[\n ("x","y"', ")", 4),
        ('"tensor"\nS=({"x"},{"y"})\nT=[("x","y"):\n (1, 2', ")", 4),
    ],
)
def test_missing_closer_names_the_unclosed_sequence(source, closing, opening_line, comma):
    with pytest.raises(ValueError) as caught:
        parse_game(source + comma + " # unfinished\n")

    message = str(caught.value)

    assert f"expected {closing!r}" in message
    assert f"opened on line {opening_line}" in message
    assert "end of file" in message


@pytest.mark.parametrize("trailing_comma", ["", ","])
def test_missing_bracket_before_the_next_table(trailing_comma):
    source = '"bimatrix"\nS=({"x"},{"y"})\nA = [("x","y"): 1'

    with pytest.raises(ValueError) as caught:
        parse_game(source + trailing_comma + '\nB = [("x","y"): 2]')

    assert "line 4: expected ']'" in str(caught.value)
    assert "opened on line 3" in str(caught.value)
