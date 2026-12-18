"""Terminal views and keyboard controls for NashGamiX."""

from math import prod
from pathlib import Path

import questionary
from rich.cells import cell_len
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .options import support_count
from .results import _constraints, _label, _number, _sigma

TEAL = "#14b8a6"
CYAN = "#22d3ee"

STYLE = questionary.Style(
    [
        ("qmark", f"fg:{TEAL} bold"),
        ("question", "bold"),
        ("pointer", f"fg:{CYAN} bold"),
        ("highlighted", f"fg:{CYAN} bold"),
        ("selected", f"fg:{TEAL} bold"),
        ("answer", f"fg:{TEAL}"),
        ("instruction", "fg:#8496a7"),
    ]
)

_INFO = {
    "tensor": ("Tensor", "Exact probabilities and constrained families for any number of players."),
    "bimatrix": ("Bimatrix", "Find one numerical equilibrium of a two-player game."),
    "matrix": ("Matrix", "Solve a two-player zero-sum game by linear programming."),
    "support_enumeration": (
        "Support enumeration",
        "Search all support profiles. Cost grows exponentially.",
    ),
    "specific_support_profile": (
        "Specific support profile",
        "Each selected pure strategy must have positive probability.",
    ),
    "no_support_restriction": (
        "No support restriction",
        "Find one equilibrium without limits on the supports.",
    ),
    "support_length_upper_bound": (
        "Support length upper bound",
        "Limit each support size. Choose 1 for both players to find a pure equilibrium.",
    ),
    "allowed_pure_strategies_profile": (
        "Allowed pure strategies profile",
        "Every selected pure strategy must be a best response. Its probability may be zero.",
    ),
    "excluded_pure_strategies_profile": (
        "Excluded pure strategies profile",
        "Selected pure strategies get zero probability. Every remaining pure strategy must be a best response.",
    ),
    "maximin": ("Maximin", "Compute an optimal mixed strategy for each player."),
    "cbc": ("CBC", "Default LP and MILP backend."),
    "highs": ("HiGHS", "Open-source LP and MILP backend."),
    "glpk": ("GLPK", "GNU Linear Programming Kit."),
    "cplex": ("CPLEX", "IBM CPLEX backend."),
    "three-player": ("Three-player game", "Explore pure equilibria and constrained families."),
    "morra": ("Two-finger Morra", "Try all three solvers on the same zero-sum game."),
    "coordination": (
        "Three-way coordination",
        "Compare all seven equilibria with one numerical solution.",
    ),
    "shapley": ("Shapley's game", "Find the full-support equilibrium."),
    "traveller": ("Traveller's dilemma", "Search for a pure equilibrium with support bounds."),
    "cournot": ("Cournot duopoly", "Explore discretized quantities and exact fractional payoffs."),
    "cournot-fine": (
        "Cournot duopoly · fine grid",
        "Use the bimatrix solver for one equilibrium. Tensor enumeration checks 1,046,529 support profiles.",
    ),
}


def _answer(question):
    value = question.ask()

    if value is None:
        raise KeyboardInterrupt

    return value


def choose(title, choices, default=None):
    options = []

    for key in choices:
        name, help_text = _INFO.get(key, (key, None))

        options.append(questionary.Choice(name, value=key, description=help_text))

    return _answer(
        questionary.select(
            title,
            choices=options,
            default=default,
            style=STYLE,
            qmark="?",
            pointer="→",
            instruction="↑ ↓ move · Enter select · Ctrl+C cancel",
        )
    )


def select_labels(title, labels):
    return set(
        _answer(
            questionary.checkbox(
                title,
                choices=list(labels),
                style=STYLE,
                qmark="?",
                instruction="↑ ↓ move · Space toggle · a all · Enter apply",
            )
        )
    )


def ask_path(title, default=""):
    value = _answer(questionary.path(title, default=default, style=STYLE))

    return Path(value.strip().strip('"')).expanduser()


def confirm_replace(path):
    return not path.exists() or _answer(
        questionary.confirm(f"Replace {path}?", default=False, style=STYLE)
    )


def _probabilities(eq, player, width):
    """Keep adjacent probabilities on the same line when they fit."""

    row = Text()
    used = 0

    for label, p in eq._assignments(player):
        item = f"{_sigma(player + 1, label)} = {_number(p)}"
        length = cell_len(item)

        if used and used + 4 + length > width:
            row.append("\n")

            used = 0

        if used:
            row.append("    ")

            used += 4

        row.append(item, "" if label in eq.support_profile[player] else "dim")

        used += length

    return row


class Terminal:
    def __init__(self, console=None):
        self.console = console or Console(highlight=False, markup=False)

    def home(self):
        self.console.print(
            Panel(
                Text.assemble(
                    ("NashGamiX", f"bold {CYAN}"),
                    "   /   Finite games\n",
                    ("Choose a game, solve it and check the equilibrium conditions.", "dim"),
                ),
                border_style=TEAL,
                padding=(0, 2),
            )
        )

        return choose("Main menu", ["Open GUI", "Open a game", "Example games", "Quit"])

    def overview(self, game, name):
        sizes = tuple(map(len, game.strategy_sets))
        summary = Table.grid(padding=(0, 2), expand=False)

        summary.add_column(style=CYAN)
        summary.add_column()
        summary.add_row("Game", Text(name, style="bold"))
        summary.add_row("Size", f"{len(sizes)} players  ·  {' × '.join(map(str, sizes))}")

        for i, labels in enumerate(game.strategy_sets, 1):
            preview = "  ·  ".join(map(_label, labels[:10]))

            if len(labels) > 10:
                preview += f"  …  {len(labels) - 10} more"

            summary.add_row(f"Player {i}", Text(preview))

        summary.add_row(
            "Search space",
            f"{prod(sizes):,} pure strategy profiles  ·  {support_count(game):,} support profiles",
        )

        self.console.print(
            Panel(
                summary, border_style=TEAL, title="NashGamiX  /  Game overview", title_align="left"
            )
        )

    def guidance(self, mode):
        self.console.print(Text(_INFO[mode][1], style=CYAN))

    def results(self, solution):
        count = len(solution.equilibria)
        noun = "equilibrium" if count == 1 else "equilibria"

        self.console.rule(f"{_INFO[solution.solver][0]}  /  {_INFO[solution.mode][0]}", style=TEAL)

        if not count:
            self.console.print(
                Panel(
                    "No equilibrium was found for this choice. Try a different support profile "
                    "or run the solver without restrictions.",
                    title="Empty result",
                    border_style="yellow",
                )
            )

            return

        families = sum(bool(eq.parameters) for eq in solution.equilibria)
        points = count - families
        point_text = f"{points} point" + ("" if points == 1 else "s")
        family_text = f"{families} " + ("family" if families == 1 else "families")

        self.console.print(
            Text.assemble(
                (f"Found {count} Nash {noun}", f"bold {CYAN}"),
                (f"   ·   {point_text}   ·   {family_text}", "dim"),
            )
        )

        for index, eq in enumerate(solution.equilibria, 1):
            kind = "Family" if eq.parameters else "Point"

            grid = Table(
                title=f"{index:02}   {kind}",
                title_justify="left",
                title_style=f"bold {TEAL}",
                box=None,
                padding=(0, 1),
                show_edge=False,
                header_style="dim",
            )

            grid.add_column("Player", style=CYAN)
            grid.add_column("Support", max_width=18)
            grid.add_column("Mixed strategy", ratio=2)

            for i in range(len(eq.probabilities)):
                labels = eq.support_labels(i)
                probabilities = _probabilities(eq, i, max(16, self.console.width - 30))

                grid.add_row(str(i + 1), Text(", ".join(map(_label, labels))), probabilities)

            self.console.print(grid)

            if eq.parameters:
                self.console.print(
                    Text.assemble(("Constraints   ", f"bold {TEAL}"), _constraints(eq.constraints))
                )

            self.console.print()

    def verification(self, report):
        colors = {"passed": TEAL, "partial": "yellow", "failed": "red"}
        table = Table.grid(padding=(0, 2))

        for check in report["checks"]:
            status = check["status"]

            table.add_row(
                Text(status.upper(), style=colors[status]),
                Text(check["name"]),
                Text(check["detail"]),
            )

        status = report["status"]

        self.console.print(
            Panel(table, title=f"Verification  /  {status}", border_style=colors[status])
        )

    def notice(self, message, *, error=False):
        self.console.print(Text(message, style="yellow" if error else TEAL))
