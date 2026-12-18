"""Command-line and interactive access to the three NashGamiX solvers."""

import argparse
import json
import sys
import tomllib
from contextlib import nullcontext
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .backends import available_backends
from .examples import example_names, example_text
from .game import parse_game, parse_parameter
from .linear import MIP_MODES
from .options import (
    MODES,
    PARAMETER,
    add_server_options,
    modes_for,
    solve_game,
    solver_options,
)


def build_parser():
    try:
        release = version("nashgamix")
    except PackageNotFoundError:
        project = Path(__file__).resolve().parents[2] / "pyproject.toml"

        with project.open("rb") as source:
            release = tomllib.load(source)["project"]["version"]

    modes = "\n".join(
        f"  {solver:<9} {mode}" + (f"  --{PARAMETER[mode]}" if mode in PARAMETER else "")
        for solver, options in MODES.items()
        for mode in options
    )

    parser = argparse.ArgumentParser(
        prog="nashgamix",
        description="Find Nash equilibria of a finite game.",
        epilog=f"Modes by solver (default first)\n{modes}\n\n"
        "Try  nashgamix --example morra --solver matrix --verify --no-input\n"
        "     nashgamix --example coordination --save-game input.game -o result.pdf --no-input\n"
        "     nashgamix --gui",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )

    parser.add_argument("game", type=Path, nargs="?", help="UTF-8 game file")

    parser.add_argument(
        "output", type=Path, nargs="?", help=".txt or .pdf or .json (default stdout)"
    )

    parser.add_argument("--version", action="version", version=f"%(prog)s {release}")

    commands = parser.add_mutually_exclusive_group()

    commands.add_argument("--list-examples", action="store_true", help="list bundled games")

    commands.add_argument(
        "--list-backends", action="store_true", help="list available LP backends, CBC first"
    )

    parser.add_argument(
        "--mip", action="store_true", help="with --list-backends, show MILP backends only"
    )

    commands.add_argument("--validate", action="store_true", help="check the input without solving")
    commands.add_argument("--gui", "--ui", action="store_true", help="launch the local GUI")
    add_server_options(parser)

    parser.add_argument(
        "--example",
        metavar="NAME",
        choices=example_names(),
        help="use a bundled game from --list-examples",
    )

    parser.add_argument(
        "--no-input", action="store_true", help="never prompt (default solver tensor)"
    )

    parser.add_argument(
        "--verify", action="store_true", help="check returned equilibria and report on stderr"
    )

    parser.add_argument(
        "--save-game", type=Path, metavar="INPUT.game", help="save a separate copy of the input"
    )

    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        dest="destination",
        metavar="FILE",
        help="solution path (.txt, .pdf, .json)",
    )

    parser.add_argument(
        "--format", choices=("text", "json"), help="plain or JSON output without prompts"
    )

    parser.add_argument("--solver", choices=tuple(MODES))

    parser.add_argument(
        "--mode",
        metavar="MODE",
        choices=[m for values in MODES.values() for m in values],
        help="choose a mode listed below",
    )

    parser.add_argument("--backend", help="LP/MILP backend (default cbc)")
    parser.add_argument("--K", "--k", help="tuple of integer support bounds, e.g. (1, 2)")

    sets = 'a tuple of sets, e.g. ({"T"}, {"L", "R"})'

    parser.add_argument("--Q", "--q", help=f"support profile as {sets}")
    parser.add_argument("--allowed", help=f"allowed pure strategies as {sets}")
    parser.add_argument("--excluded", help=f"excluded pure strategies as {sets}")

    return parser


def _choose(title, choices, default=None):
    choices = tuple(choices)

    if not choices:
        raise ValueError(f"no choices available for {title}")

    default = default if default in choices else choices[0]

    if sys.stdin.isatty():
        from .tui import choose

        return choose(title, choices, default)

    print(f"{title}: {', '.join(choices)}")

    while True:
        value = input(f"Choose [{default}]: ").strip() or default

        if value in choices:
            return value

        print("Please choose one of the listed values.", file=sys.stderr)


def _argument(name, text):
    try:
        return parse_parameter(name, text)
    except ValueError as exc:
        example = "(1, 2)" if name == "K" else '({"T"}, {"L", "R"})'

        raise ValueError(f"--{name} {exc}. Use a tuple such as {example}") from exc


def _ask_player(name, player, labels):
    title = f"Player {player}, {name}"

    if name == "K":
        return int(_choose(title, map(str, range(1, len(labels) + 1))))

    while True:
        if sys.stdin.isatty():
            from .tui import select_labels

            selected = select_labels(title, labels)
        else:
            choices = ", ".join(json.dumps(label, ensure_ascii=False) for label in labels)

            print(f"{title}, pure strategies: {{{choices}}}")

            try:
                rows = _argument(name, "(" + input("Set in braces: ") + ")")

                if len(rows) != 1:
                    raise ValueError("Enter one set of pure strategies for this player.")

                selected = set(rows[0])
            except ValueError as exc:
                print(exc, file=sys.stderr)

                continue

        if not selected.issubset(labels):
            print("Unknown pure strategy.", file=sys.stderr)
        elif name == "Q" and not selected:
            print("A support cannot be empty.", file=sys.stderr)
        else:
            return list(selected)


def _solve(game, args, terminal=None):
    interactive = not args.no_input and (
        sys.stdin.isatty() or (args.solver is None and not args.example)
    )

    solver = args.solver

    if solver is None:
        if interactive:
            solver = _choose("Applicable solvers", game.applicable_solvers)
        else:
            solver = next((s for s, modes in MODES.items() if args.mode in modes), "tensor")

    modes = modes_for(game, solver)
    mode = args.mode or (_choose("Modes", modes) if interactive and len(modes) > 1 else modes[0])
    required = PARAMETER.get(mode)

    fields = {
        name: _argument(name, text)
        for name in PARAMETER.values()
        if (text := getattr(args, name)) is not None
    }

    if args.backend is not None:
        fields["backend"] = args.backend

    if interactive and mode in modes and required and required not in fields:
        if terminal:
            terminal.guidance(mode)

        fields[required] = [
            _ask_player(required, player, labels)
            for player, labels in enumerate(game.strategy_sets, 1)
        ]

    options = solver_options(game, solver, mode, fields)

    if interactive and solver != "tensor" and args.backend is None:
        names = available_backends(mip=mode in MIP_MODES)
        options["backend"] = _choose("Available backends", names, "cbc")

    wait = (
        terminal.console.status(f"Solving with {solver}…", spinner_style="cyan")
        if terminal
        else nullcontext()
    )

    with wait:
        return solve_game(game, solver, options)


def _read_input(source, example):
    """Keep the original bytes for --save-game and the terminal's Save menu."""

    data = source.read_bytes() if source else example_text(example).encode()

    return parse_game(data.decode("utf-8-sig")), data


def _check_path(path, source, extensions):
    if path.suffix.lower() not in extensions:
        raise ValueError(f"output must end in {' or '.join(extensions)}")

    if source and path.exists() and path.samefile(source):
        raise ValueError("output would overwrite the input game")


def _write(solution, output):
    suffix = output.suffix.lower()

    if suffix == ".pdf":
        solution.write_pdf(output)
    else:
        text = solution.to_json() if suffix == ".json" else str(solution)

        output.write_text(text + "\n", encoding="utf-8")


def _verify(game, solution, terminal=None):
    from .verify import verify_solution

    report = verify_solution(game, solution)

    if terminal:
        terminal.verification(report)
    else:
        print(f"Verification: {report['status']}", file=sys.stderr)

        for check in report["checks"]:
            if check["status"] != "passed":
                print(f"{check['name']}: {check['detail']}", file=sys.stderr)

    return int(report["status"] == "failed")


def _session(args, terminal):
    """Keep the original input available for another run or a separate save."""

    from .tui import ask_path, choose, confirm_replace

    selection = "Open"

    while True:
        try:
            if selection == "Open":
                key = terminal.home()

                if key == "Quit":
                    return 0

                if key == "Open GUI":
                    from .web import serve

                    serve()

                    continue

                if key == "Example games":
                    key = choose("Examples", [*example_names(), "Back to main menu"])

                    if key == "Back to main menu":
                        continue

                source = ask_path("Game file") if key == "Open a game" else None
                game, data = _read_input(source, key)
                name = source.name if source else key

            terminal.overview(game, name)

            solution = _solve(game, args, terminal)

            terminal.results(solution)
        except (ValueError, RuntimeError, OSError) as exc:
            terminal.notice(str(exc), error=True)

            selection = "Open"

            continue

        while True:
            selection = choose(
                "Next", ["Verify equilibria", "Save", "Solve again", "Back to main menu", "Quit"]
            )

            if selection == "Quit":
                return 0

            if selection == "Back to main menu":
                selection = "Open"

                break

            if selection == "Solve again":
                break

            try:
                if selection == "Verify equilibria":
                    _verify(game, solution, terminal)

                    continue

                kind = choose(
                    "Save", ["Text .txt", "PDF .pdf", "JSON .json", "Input game .game", "Back"]
                )

                if kind == "Back":
                    continue

                ext = kind.split()[-1]
                stem = Path(name).stem + ("-copy" if ext == ".game" else "-solution")
                path = ask_path("Save as", stem + ext)

                _check_path(path, source, (ext,))

                if confirm_replace(path):
                    if ext == ".game":
                        path.write_bytes(data)
                    else:
                        _write(solution, path)

                    terminal.notice(f"Saved {path.resolve()}")
            except (ValueError, OSError, RuntimeError) as exc:
                terminal.notice(str(exc), error=True)


def _paths(args):
    """Resolve the positional form GAME [OUTPUT] or --example NAME [OUTPUT]."""

    source, output = args.game, args.output

    if args.example:
        if args.output or (args.game and args.game.suffix.lower() not in (".pdf", ".json", ".txt")):
            raise ValueError("choose either a game file or --example")

        source, output = None, args.game

    if args.destination and output:
        raise ValueError("specify only one output path")

    output = args.destination or output

    if output:
        _check_path(
            output, source, (".txt", ".json") if args.validate else (".txt", ".pdf", ".json")
        )

        if args.format and output.suffix.lower() != {"json": ".json", "text": ".txt"}[args.format]:
            raise ValueError("--format conflicts with the output extension")

    if args.save_game:
        _check_path(args.save_game, source, (".game",))

        if (
            output
            and args.save_game.exists()
            and output.exists()
            and output.samefile(args.save_game)
        ):
            raise ValueError("the input copy and solution need separate paths")

    return source, output


def _summary(game, as_json):
    if as_json:
        return json.dumps(
            {
                "valid": True,
                "kind": game.kind,
                "players": len(game.strategy_sets),
                "strategy_sets": game.strategy_sets,
                "applicable_solvers": game.applicable_solvers,
            },
            ensure_ascii=False,
        )

    return (
        f"Valid {game.kind} game · {len(game.strategy_sets)} players\n"
        f"Applicable solvers: {', '.join(game.applicable_solvers)}"
    )


def _single_run(args, terminal):
    source, output = _paths(args)
    game, data = _read_input(source, args.example)
    as_json = args.format == "json" or (output and output.suffix.lower() == ".json")

    if as_json or args.format:
        args.no_input = True
        terminal = None

    if not sys.stdout.isatty():
        terminal = None

    if terminal and not args.validate:
        terminal.overview(game, args.example or source.name)

    solution = None if args.validate else _solve(game, args, terminal)

    if args.save_game:
        args.save_game.write_bytes(data)

    if args.validate:
        text = _summary(game, as_json)

        if output:
            output.write_text(text + "\n", encoding="utf-8")
        else:
            print(text)

        return 0

    if output:
        _write(solution, output)

        if terminal:
            terminal.notice(f"Saved {output.resolve()}")
    elif terminal:
        terminal.results(solution)
    else:
        print(solution.to_json() if as_json else solution)

    return _verify(game, solution, terminal) if args.verify else 0


def _dispatch(args):
    solving = args.verify or any(
        getattr(args, key) is not None for key in ("solver", "mode", "backend", *PARAMETER.values())
    )

    has_game_options = solving or args.game or args.example or args.destination or args.save_game

    if args.mip and not args.list_backends:
        raise ValueError("--mip requires --list-backends")

    if args.gui:
        if args.port is not None and not 0 <= args.port <= 65535:
            raise ValueError("--port must be between 0 and 65535")

        if has_game_options or args.format:
            raise ValueError("--gui is a separate command. Choose a game in the GUI")

        from .web import serve

        serve(open_browser=not args.no_browser, port=args.port or 0)

        return 0

    if args.port is not None or args.no_browser:
        raise ValueError("--port and --no-browser require --gui")

    if args.list_examples or args.list_backends:
        if has_game_options:
            raise ValueError("list commands do not take a game, solver or output path")

        values = example_names() if args.list_examples else available_backends(mip=args.mip)

        if args.list_backends and sys.stdout.isatty() and not args.format:
            print(
                "MILP backends"
                if args.mip
                else "LP backends   ·   use --list-backends --mip for MILP"
            )

        print(
            json.dumps(values)
            if args.format == "json"
            else "\n".join(values) or "No backend available"
        )

        return 0

    if args.validate and solving:
        raise ValueError("--validate checks the game only. Remove solver and verification options")

    terminal = None

    if sys.stdin.isatty() and not args.no_input and not args.format:
        from .tui import Terminal

        terminal = Terminal()

    if not args.game and not args.example:
        if terminal and not (has_game_options or args.validate):
            return _session(args, terminal)

        raise ValueError("provide a game file or --example NAME")

    return _single_run(args, terminal)


def main(argv=None):
    """Run the CLI, returning the process exit code."""

    # Windows pipes can default to a code page without Greek letters.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = build_parser()
    args = parser.parse_intermixed_args(argv)

    try:
        return _dispatch(args)
    except KeyboardInterrupt:
        return 130
    except EOFError:
        parser.error("input ended during a prompt. Supply --solver and the remaining options")
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
