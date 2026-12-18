import io
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest.mock import Mock

import pytest

from nashgamix.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
MORRA = str(EXAMPLES / "morra.game")
COORDINATION = str(EXAMPLES / "coordination.game")
THREE = str(EXAMPLES / "three-player.game")
MIDDLE = '({"12", "21"}, {"12", "21"})'
OUTER = '({"11", "22"}, {"11", "22"})'
SPECIFIC = [MORRA, "--solver", "tensor", "--mode", "specific_support_profile"]
BOUNDED = [MORRA, "--solver", "bimatrix", "--mode", "support_length_upper_bound"]


def test_module_entry_point_and_redirected_text():
    result = subprocess.run(
        [sys.executable, "-m", "nashgamix", COORDINATION, "--solver", "tensor"],
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONIOENCODING="cp1252"),
        capture_output=True,
        input="",
        encoding="utf-8",
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert "Found 7 Nash equilibria" in result.stdout
    assert "σ[1](1) = 6/11" in result.stdout


def test_morra_support_profile_to_text(tmp_path, capsys):
    dest = tmp_path / "answer.txt"

    assert main([*SPECIFIC, "--Q", MIDDLE, str(dest)]) == 0
    assert capsys.readouterr().out == ""

    text = dest.read_text(encoding="utf-8")

    assert "Found 1 Nash equilibrium" in text
    assert "σ[1](12)" in text and "σ[2](21)" in text
    assert "2/5" in text and "3/7" in text


def test_pdf_output(tmp_path):
    dest = tmp_path / "answer.pdf"

    assert main([THREE, str(dest), "--solver", "tensor", "--mode", "support_enumeration"]) == 0

    data = dest.read_bytes()

    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")


@pytest.mark.parametrize(
    "mode, options, count",
    [
        ("no_support_restriction", [], 1),
        ("support_length_upper_bound", ["--K", "(1, 1)"], 0),
        ("allowed_pure_strategies_profile", ["--allowed", MIDDLE], 1),
        ("excluded_pure_strategies_profile", ["--excluded", OUTER], 1),
    ],
)
def test_bimatrix_modes(mode, options, count, capsys):
    assert main([MORRA, "--solver", "bimatrix", "--mode", mode, "--backend", "cbc", *options]) == 0

    text = capsys.readouterr().out

    assert mode in text
    assert f"Found {count} Nash" in text

    if count:
        assert "σ[1](12)" in text


def test_matrix_solver_on_a_two_player_tensor(tmp_path, capsys):
    game = tmp_path / "zero.game"

    game.write_text('"tensor"\nS=({"x"},{"y"})\nT=[("x","y"):(3/5,-0.6)]', encoding="utf-8")

    assert main([str(game), "--solver", "matrix", "--mode", "maximin", "--backend", "cbc"]) == 0
    assert "σ[2](y) = 1.0000" in capsys.readouterr().out


def test_interactive_validation_and_defaults(monkeypatch, capsys):
    answers = [
        "bimatrix",
        "allowed_pure_strategies_profile",
        '{"oops"}',
        '{"12","21"}',
        '{"12","21"}',
        "",
    ]

    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(answers) + "\n"))

    assert main([MORRA]) == 0

    result = capsys.readouterr()

    assert "Unknown pure strategy" in result.err
    assert "Applicable solvers: tensor, bimatrix, matrix" in result.out
    assert "Available backends: cbc" in result.out
    assert "Found 1 Nash equilibrium" in result.out


def test_terminal_prompts_only_for_missing_parameters(monkeypatch, capsys):
    import questionary

    terminal = io.StringIO()

    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", terminal)

    checkboxes = Mock()
    checkboxes.return_value.ask.side_effect = [[], ["12", "21"], ["12", "21"]]

    monkeypatch.setattr(questionary, "checkbox", checkboxes)
    monkeypatch.setattr(questionary, "select", Mock(side_effect=AssertionError))

    assert main(SPECIFIC) == 0

    result = capsys.readouterr()

    assert "cannot be empty" in result.err
    assert "Found 1 Nash equilibrium" in result.out

    assert [call.args[0] for call in checkboxes.call_args_list] == [
        "Player 1, Q",
        "Player 1, Q",
        "Player 2, Q",
    ]


@pytest.mark.parametrize(
    "args, message",
    [
        ([COORDINATION, "--solver", "matrix"], "does not apply"),
        ([THREE, "--solver", "bimatrix"], "does not apply"),
        ([MORRA, "out.csv", "--solver", "matrix"], ".txt or .pdf"),
        ([MORRA, "--solver", "tensor", "--backend", "cbc"], "takes no --backend"),
        ([MORRA, "--solver", "tensor", "--mode", "maximin"], "unknown mode"),
        (SPECIFIC, "requires --Q"),
        ([MORRA, "--solver", "bimatrix", "--Q", MIDDLE], "takes no --Q"),
        ([*BOUNDED, "--K", "(true,1)"], "integer"),
        ([*BOUNDED, "--K", "(1.5, 2)"], "integer"),
        ([*BOUNDED, "--K", "(1,)"], "two integers"),
        ([*BOUNDED, "--K", "[1,2]"], "expected '('"),
        ([*SPECIFIC, "--Q", '[["11"],["11"]]'], "expected '('"),
        ([*SPECIFIC, "--Q", "({11},{11})"], "double-quoted"),
        ([*SPECIFIC, "--Q", "({'11'},{'11'})"], "double-quoted"),
        ([*SPECIFIC, "--Q", '({"11","11"},{})'], "duplicate"),
        ([*SPECIFIC, "--Q", '({"11"}, {"12"},'], "expected ')'"),
        ([*SPECIFIC, "--Q", '({"11"}, {"12",)'], "expected '}'"),
        ([*SPECIFIC, "--Q", '({"11"}, ["12"])'], "set in braces"),
        ([*SPECIFIC, "--Q", '({"11"}, {"12"}) + ()'], "unexpected"),
        ([*SPECIFIC, "--Q", '({"11"}, {"12"}) # tail'], "comments"),
        ([*SPECIFIC, "--Q", "oops"], "tuple"),
    ],
)
def test_command_errors(args, message, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO())

    with pytest.raises(SystemExit) as exc:
        main(args)

    assert exc.value.code == 2
    assert message in capsys.readouterr().err


def test_version_and_lists(capsys):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]

    with pytest.raises(SystemExit) as exc:
        main(["--version"])

    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"nashgamix {version}"
    assert main(["--list-backends"]) == 0
    assert "cbc" in capsys.readouterr().out.splitlines()
    assert main(["--list-examples", "--format", "json"]) == 0
    assert set(json.loads(capsys.readouterr().out)) == {p.stem for p in EXAMPLES.glob("*.game")}


@pytest.mark.parametrize("mip", [False, True])
def test_backend_list_preserves_json_array(mip, monkeypatch, capsys):
    discover = Mock(return_value=["cbc", "highs"])

    monkeypatch.setattr("nashgamix.cli.available_backends", discover)

    args = ["--list-backends", "--format", "json"]

    if mip:
        args.append("--mip")

    assert main(args) == 0

    discover.assert_called_once_with(mip=mip)

    assert json.loads(capsys.readouterr().out) == ["cbc", "highs"]


@pytest.mark.parametrize(
    "solver, mode, params, mip",
    [
        ("matrix", "maximin", [], False),
        ("bimatrix", "no_support_restriction", [], True),
        ("bimatrix", "support_length_upper_bound", ["--K", "(2, 2)"], True),
        ("bimatrix", "allowed_pure_strategies_profile", ["--allowed", MIDDLE], False),
        ("bimatrix", "excluded_pure_strategies_profile", ["--excluded", OUTER], False),
    ],
)
def test_terminal_backend_capabilities(solver, mode, params, mip, monkeypatch):
    discover = Mock(return_value=["cbc"])

    monkeypatch.setattr("nashgamix.cli.available_backends", discover)
    monkeypatch.setattr(sys, "stdin", io.StringIO(solver + "\n\n"))

    assert main([MORRA, "--mode", mode, *params]) == 0

    discover.assert_called_once_with(mip=mip)


def test_validation_never_solves_and_can_export_game(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("nashgamix.cli._solve", Mock(side_effect=AssertionError))

    path = tmp_path / "input.game"

    assert (
        main(["--example", "morra", "--validate", "--format", "json", "--save-game", str(path)])
        == 0
    )

    report = json.loads(capsys.readouterr().out)

    assert report["valid"] and report["players"] == 2
    assert report["applicable_solvers"] == ["tensor", "bimatrix", "matrix"]
    assert path.read_text(encoding="utf-8") == Path(MORRA).read_text(encoding="utf-8")

    path.write_text('"matrix"\nS=({"x"},{"y"})\nA=[]', encoding="utf-8")

    with pytest.raises(SystemExit) as exc:
        main([str(path), "--validate"])

    assert exc.value.code == 2
    assert "line 3" in capsys.readouterr().err


def test_json_and_verification_have_independent_streams(capsys):
    assert main(["--example", "morra", "--verify", "--format", "json"]) == 0

    streams = capsys.readouterr()

    assert "Verification: passed" in streams.err

    result = json.loads(streams.out)

    assert result["solver"] == "tensor"
    assert "3/7" in result["equilibria"][0]["constraints"]


@pytest.mark.parametrize("status, code", [("failed", 1), ("partial", 0)])
def test_verification_exit_code(status, code, monkeypatch, capsys):
    report = {
        "status": status,
        "checks": [{"name": "Probabilities", "status": status, "detail": "detail"}],
    }

    monkeypatch.setattr("nashgamix.verify.verify_solution", Mock(return_value=report))

    assert main([MORRA, "--solver", "matrix", "--verify", "--no-input"]) == code
    assert "Probabilities: detail" in capsys.readouterr().err


def test_separate_input_copy_and_output_paths(tmp_path, capsys):
    copy = tmp_path / "input.game"
    output = tmp_path / "result.json"

    assert main([MORRA, "--solver", "matrix", "--save-game", str(copy), "-o", str(output)]) == 0
    assert capsys.readouterr().out == ""
    assert copy.read_bytes() == Path(MORRA).read_bytes()

    result = json.loads(output.read_text(encoding="utf-8"))

    assert result["solver"] == "matrix"
    assert result["mode"] == "maximin"
    assert isinstance(result["equilibria"][0]["probabilities"][0]["12"], float)
    assert main(["--example", "morra", str(output), "--solver", "matrix"]) == 0
    assert json.loads(output.read_text(encoding="utf-8")) == result


@pytest.mark.parametrize("flag", ["--gui", "--ui"])
def test_gui_dispatch_only(flag, monkeypatch):
    serve = Mock()

    monkeypatch.setattr("nashgamix.web.serve", serve)

    assert main([flag, "--no-browser", "--port", "8123"]) == 0

    serve.assert_called_once_with(open_browser=False, port=8123)


@pytest.mark.parametrize(
    "args",
    [
        ["--gui", "--port", "65536"],
        ["--mip"],
        ["--port", "8080"],
        ["--no-input"],
        [MORRA, "--example", "morra"],
        [MORRA, "--validate", "--verify"],
        [MORRA, "--save-game", MORRA],
        [MORRA, "--output", "results.txt", "--format", "json"],
        [MORRA, "--output", "results.txt", "duplicate.pdf"],
    ],
)
def test_invalid_options(args):
    with pytest.raises(SystemExit) as exc:
        main(args)

    assert exc.value.code == 2


def test_terminal_session_save_verify_and_quit(monkeypatch, tmp_path, capsys):
    import questionary

    terminal = io.StringIO()

    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", terminal)

    select = Mock()

    select.return_value.ask.side_effect = [
        "Example games",
        "morra",
        "tensor",
        "support_enumeration",
        "Verify equilibria",
        "Save",
        "Input game .game",
        "Save",
        "JSON .json",
        "Back to main menu",
        "Quit",
    ]

    monkeypatch.setattr(questionary, "select", select)

    game, solution = tmp_path / "copy.game", tmp_path / "solution.json"
    paths = Mock()
    paths.return_value.ask.side_effect = [str(game), str(solution)]

    monkeypatch.setattr(questionary, "path", paths)

    assert main([]) == 0

    text = capsys.readouterr().out

    assert "1 family" in text and "Constraints" in text and "Verification" in text
    assert game.read_text(encoding="utf-8") == Path(MORRA).read_text(encoding="utf-8")
    assert json.loads(solution.read_text(encoding="utf-8"))["solver"] == "tensor"

    prompts = select.call_args_list

    assert prompts[0].args[0] == prompts[-1].args[0] == "Main menu"

    assert [choice.title for choice in prompts[0].kwargs["choices"]] == [
        "Open GUI",
        "Open a game",
        "Example games",
        "Quit",
    ]

    assert prompts[1].args[0] == "Examples"

    assert [choice.value for choice in prompts[2].kwargs["choices"]] == [
        "tensor",
        "bimatrix",
        "matrix",
    ]

    assert "Back to main menu" in [choice.title for choice in prompts[-2].kwargs["choices"]]


def test_menu_gui_examples_back_and_open_game(monkeypatch, capsys):
    import questionary

    terminal = io.StringIO()

    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", terminal)

    select = Mock()

    select.return_value.ask.side_effect = [
        "Open GUI",
        "Example games",
        "Back to main menu",
        "Open a game",
        "matrix",
        "cbc",
        "Quit",
    ]

    monkeypatch.setattr(questionary, "select", select)

    path = Mock()
    path.return_value.ask.return_value = MORRA

    monkeypatch.setattr(questionary, "path", path)

    serve = Mock()

    monkeypatch.setattr("nashgamix.web.serve", serve)

    assert main([]) == 0

    serve.assert_called_once_with()

    text = capsys.readouterr().out

    assert "Maximin" in text
    assert "Representation" not in text
    assert "Find one numerical equilibrium" not in text


def test_argument_strings_remain_data(tmp_path, capsys):
    label = 'A "name",\\ #({})'
    quoted = json.dumps(label)
    path = tmp_path / "input.game"

    path.write_text(f'"matrix"\nS=({{{quoted}}}, {{"y"}})\nA=[({quoted}, "y"):1]', encoding="utf-8")

    support = f'({{{quoted},}}, {{"y"}},)'

    assert (
        main([str(path), "--mode", "specific_support_profile", "--Q", support, "--format", "json"])
        == 0
    )

    result = json.loads(capsys.readouterr().out)

    assert result["equilibria"][0]["support_profile"] == [[label], ["y"]]


def test_cli_arguments_cannot_evaluate_python(monkeypatch):
    probe = Mock(return_value=1)

    monkeypatch.setattr("builtins.input", probe)

    with pytest.raises(SystemExit) as exc:
        main([*BOUNDED, "--K", "(input(), 1)", "--no-input"])

    assert exc.value.code == 2

    probe.assert_not_called()


def test_terminal_cancellation_or_no_input(monkeypatch, capsys):
    import questionary

    terminal = io.StringIO()

    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", terminal)

    select = Mock()
    select.return_value.ask.return_value = None

    monkeypatch.setattr(questionary, "select", select)

    assert main([]) == 130
    assert main(["--example", "morra", "--no-input", "--solver", "matrix"]) == 0
    assert select.call_count == 1
    assert "Found 1 Nash equilibrium" in capsys.readouterr().out


def test_real_keyboard_controls():
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from nashgamix.tui import choose, select_labels

    with (
        create_pipe_input() as keyboard,
        create_app_session(input=keyboard, output=DummyOutput()),
    ):
        keyboard.send_text("\r")

        assert choose("Solver", ("tensor", "bimatrix"), "bimatrix") == "bimatrix"

        keyboard.send_text(" \r")

        assert select_labels("Player 1, Q", ("A", "B")) == {"A"}
