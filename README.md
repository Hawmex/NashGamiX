# NashGamiX

Find Nash equilibria of finite static games in Python, a terminal or a local browser.
From this directory, install with **Python 3.12 or later** and try two-finger Morra.

~~~sh
python -m pip install .
nashgamix --example morra --solver tensor --verify --no-input
~~~

Run `nashgamix` for the keyboard menu. Choose **Example games** for the built-in
games or **Open GUI** for the graphical editor. Use `nashgamix --gui` to open it directly.
See the [command guide](CLI.md) for all modes, scripted runs and output options.

## Which solver should I use?

| Solver | Applicable games | Result |
|---|---|---|
| Tensor | Any game with at least two players | Exact points or families with constraints on free probabilities |
| Bimatrix | Two players | One numerical equilibrium if the requested restrictions are feasible |
| Matrix | Two players with opposite payoffs | One numerical equilibrium from the two maximin LPs |

The input format determines which payoff tables to read. A two-player zero-sum game
admits all three solvers in any format. The numerical solvers use PuLP 4 with CBC
by default. The installation includes CBC through `pulp[cbc]`.

## Python API

~~~python
from nashgamix import (
    available_backends,
    bimatrix_solver,
    matrix_solver,
    read_example,
    tensor_solver,
    verify_solution,
)

game = read_example("morra")
S, T = game.strategy_sets, game.T

solution = tensor_solver(S, T)
eq = solution.equilibria[0]

print(solution)
print(eq.support_profile, eq.probabilities[0]["21"])
print(eq.parameters, eq.constraints)
print(verify_solution(game, solution)["status"])

print(bimatrix_solver(S, tuple(T), mode="support_length_upper_bound", K=(2, 2)))
print(matrix_solver(S, (T[0],), backend="cbc"))
print(available_backends(mip=True))
~~~

Use `read_game(path)` for a file or `parse_game(text)` for a string. To construct
a game directly, pass ordered tuples of distinct string labels per player. Each
label's position determines its payoff index. The tensor shape is
`(n, len(S[0]), …, len(S[n-1]))`. The bimatrix solver takes `(A, B)` and the
matrix solver takes `(A,)`, with player 2 receiving `-A`.

### Reading a result

A `Solution` contains `solver`, `mode` and `equilibria`. Infeasible restrictions
give an empty list. Each `Equilibrium` records the support profile, all probabilities
including zeros, free parameters and their constraints. Python indices start at zero.
Printed indices start at one, so `eq.probabilities[0]["21"]` is `σ[1](21)`.

In Morra both players mix over `"12"` and `"21"`. The tensor solver reports one
family. For each player `i` the probability `σ[i](21)` can independently range
from `2/5` to `3/7` inclusive. The other positive probability is
`σ[i](12) = 1 - σ[i](21)`. Text output shows each free probability in the
constraints and omits self-assignments. Different numerical backends can
select different points in the family.

| Solver | Mode | Python argument in player order |
|---|---|---|
| Tensor | `support_enumeration` (default) | None |
| Tensor | `specific_support_profile` | `Q=({"12", "21"}, {"12", "21"})` |
| Bimatrix | `no_support_restriction` (default) | None |
| Bimatrix | `support_length_upper_bound` | `K=(2, 2)` |
| Bimatrix | `allowed_pure_strategies_profile` | `allowed=({"12", "21"}, {"12", "21"})` |
| Bimatrix | `excluded_pure_strategies_profile` | `excluded=({"11", "22"}, {"11", "22"})` |
| Matrix | `maximin` | None |

`Q` specifies the exact supports. `K` bounds their sizes. In either of the
last two bimatrix modes every allowed pure strategy must be a best response,
even at zero probability. [Why allowing all four fails in Morra](CLI.md#morra-and-indifference).

Use `str(solution)`, `solution.to_json()`, `solution.to_typst()` or
`solution.write_pdf("result.pdf")`. JSON preserves exact expressions as strings
and decimal probabilities as numbers.

## Graphical editor

1. Open a UTF-8 file, drop it on the editor, choose **Examples** or click **New**.
2. Edit **Source** or inspect **Payoffs**. Click a line error to locate it.
3. Choose a solver and mode, fill in any restrictions and click **Solve game**
   (Ctrl+Enter). Inspect **Preview**, **Text** and **Checks**.
4. Save the game with Ctrl+S or save its result as text or PDF with Ctrl+Shift+S.
   A browser with a native save dialog lets you choose the destination. Other
   browsers use their download settings.

Keep the terminal open. Ctrl+C stops the loopback server. The editor accepts
1 MiB per request, enumerates up to 10,000 support profiles and allows 60 seconds
per calculation. Use the CLI or Python API for larger jobs. PDF export uses the
chosen preview from the eight latest results held in memory.

## Game files

Use UTF-8 and put the quoted game kind on its own line. In `S`, enclose each
player's nonempty set in braces. **Double-quote every pure strategy label in
both `S` and the payoff keys**, including numeric strings such as `"11"`.
Labels use JSON string escaping. They must be unique within a player's set.
Different players can share labels.

Each table must list every pure strategy profile exactly once. Use parentheses
for ordered keys and for tensor payoff tuples. Payoffs are unquoted integers,
decimals or fractions such as `3/4`. The parser stores them as `Fraction` values.
Lists can span lines and take trailing commas. Outside a string, `#` begins a comment.

### [Three-player game](examples/three-player.game)

~~~
"tensor"
S = ({"T", "B"}, {"L", "R"}, {"I", "II"})
T = [
  ("T", "L", "I"): (0, 0, 2),  ("T", "L", "II"): (1, 1, 0),
  ("T", "R", "I"): (0, 3, 0),  ("T", "R", "II"): (0, 0, 0),
  ("B", "L", "I"): (3, 0, 0),  ("B", "L", "II"): (0, 0, 0),
  ("B", "R", "I"): (0, 0, 0),  ("B", "R", "II"): (0, 0, 3),
]
~~~

### [Three-way coordination](examples/coordination.game)

~~~
"bimatrix"
S = ({"1", "2", "3"}, {"1", "2", "3"})
A = [
  ("1", "1"): 1,  ("1", "2"): 0,  ("1", "3"): 0,
  ("2", "1"): 0,  ("2", "2"): 2,  ("2", "3"): 0,
  ("3", "1"): 0,  ("3", "2"): 0,  ("3", "3"): 3,
]
B = [
  ("1", "1"): 1,  ("1", "2"): 0,  ("1", "3"): 0,
  ("2", "1"): 0,  ("2", "2"): 2,  ("2", "3"): 0,
  ("3", "1"): 0,  ("3", "2"): 0,  ("3", "3"): 3,
]
~~~

### [Two-finger Morra](examples/morra.game)

~~~
"matrix"
# Two-finger Morra
S = ({"11", "12", "21", "22"}, {"11", "12", "21", "22"})

A = [
  ("11", "11"):  0,    ("11", "12"):  2,
  ("11", "21"): -3,    ("11", "22"):  0,
  ("12", "11"): -2,    ("12", "12"):  0,
  ("12", "21"):  0,    ("12", "22"):  3,
  ("21", "11"):  3,    ("21", "12"):  0,
  ("21", "21"):  0,    ("21", "22"): -4,
  ("22", "11"):  0,    ("22", "12"): -3,
  ("22", "21"):  4,    ("22", "22"):  0,
]
~~~

The [examples directory](examples) also contains Shapley's game, the traveller's
dilemma and two Cournot grids. For the finer grid, try
`nashgamix --example cournot-fine --solver bimatrix --no-input`.
Full tensor enumeration would examine 1,046,529 support profiles.

## Verification and limits

`verify_solution(game, solution)` independently checks probabilities, the support
profile, indifference and best responses. It reports `passed`, `partial` or `failed`.
A passing result covers the returned equilibria. Completeness for nonlinear systems
depends on SymPy. Each feasible symbolic solution of a support profile counts
once, even when two families touch. A symbolic calculation that cannot be certified
may raise `NotImplementedError`.

Numerical solvers use floating-point coefficients in the original payoff units.
If distinct payoffs round to the same float, use the tensor solver with integers
or `Fraction` inputs.

~~~sh
python -m pip install ".[test]"
python -m pytest -q -W error
ruff check src tests
ruff format --check src tests
python tests/compare_sympy.py --repeats 3
~~~

The tests compare against the original reference results in `tests/outputs`.
In the full project, run `python ../paper/scripts/run-appendix-a.py` from this
directory with the package installed and the environment active. This regenerates
the game files, CLI invocations and outputs for Appendix A. Compile `paper/main.typ`
with Typst to include them in the paper. Its template imports external packages.
Individual solution PDFs are self-contained.

## Building a release

See the [release guide](RELEASING.md) to test and publish the Python distributions
on PyPI and build the standalone Windows executable for GitHub Releases.

## Author and license

Hamed Araab · [hamed.araab.02@gmail.com](mailto:hamed.araab.02@gmail.com)

The NashGamiX package is licensed under
[Creative Commons Attribution-NonCommercial 4.0 International](https://creativecommons.org/licenses/by-nc/4.0/).
See [LICENSE](LICENSE) for the full text.
