# NashGamiX in the terminal

Run `nashgamix` to open the main menu.

- **Open GUI** starts the local graphical editor. Ctrl+C stops the server
  and returns to the main menu.
- **Open a game** reads your game file.
- **Example games** opens **Examples**. Choose **Two-finger Morra** to try
  all three solvers.
- **Quit** closes the session.

Use ↑ and ↓ to move, Space to toggle one pure strategy, `a` to toggle all
and Enter to confirm. Ctrl+C cancels a terminal prompt.

After solving, choose **Verify equilibria**, **Save**, **Solve again** or
**Back to main menu**. The Save menu offers separate paths for the source
game and each result format.

## Load and check a game

~~~sh
nashgamix --version
nashgamix --list-examples
nashgamix --example morra --validate --save-game morra.game
nashgamix morra.game
~~~

A path or `--example NAME` starts one run. In a terminal, menus ask for the
remaining choices. `--validate` checks the file and lists applicable solvers.
Errors identify the line that needs attention.

Write each player's set in braces. Double-quote every pure strategy label
in both `S` and the payoff keys. Use parentheses for the ordered keys.

~~~text
"matrix"
S = ({"T", "B"}, {"L", "R"})
A = [
  ("T", "L"):  1, ("T", "R"): -1,
  ("B", "L"): -1, ("B", "R"):  1,
]
~~~

The [game file guide](README.md#game-files) includes all three formats.

## Script a run

~~~sh
nashgamix morra.game --solver matrix --backend cbc --verify --no-input
nashgamix --example three-player --format json --verify
nashgamix --example coordination --no-input --save-game input.game -o result.pdf
nashgamix --example cournot-fine --solver bimatrix --no-input --verify
nashgamix morra.game result.txt --solver tensor --no-input
~~~

`--no-input` disables prompts. If a mode is supplied, NashGamiX can infer the
solver. The defaults are the tensor solver, the first mode for the selected
solver and CBC for numerical solvers. For reproducible scripts, supply
`--no-input` or `--format` explicitly.

| Solver | Mode | Required option |
|---|---|---|
| Tensor | `support_enumeration` | None |
| Tensor | `specific_support_profile` | `--Q` |
| Bimatrix | `no_support_restriction` | None |
| Bimatrix | `support_length_upper_bound` | `--K` |
| Bimatrix | `allowed_pure_strategies_profile` | `--allowed` |
| Bimatrix | `excluded_pure_strategies_profile` | `--excluded` |
| Matrix | `maximin` | None |

Pass one tuple in player order. For `--Q`, `--allowed` and `--excluded`,
put each player's pure strategy labels in braces and double-quote every
label, including numeric labels. Use `{}` for an empty set. Each support
in `--Q` must be nonempty. For `--K`, supply one integer bound per player.
The examples use a POSIX shell or PowerShell 7.3+ with standard argument passing.

~~~sh
nashgamix --example morra --no-input --mode specific_support_profile --Q '({"12", "21"}, {"12", "21"})'
nashgamix --example coordination --no-input --mode support_length_upper_bound --K '(1, 2)'
nashgamix --example morra --no-input --mode allowed_pure_strategies_profile --allowed '({"12", "21"}, {"12", "21"})'
nashgamix --example morra --no-input --mode excluded_pure_strategies_profile --excluded '({"11", "22"}, {"11", "22"})'
~~~

For Windows PowerShell 5.1 or legacy argument passing, use
`--Q '({\"12\", \"21\"}, {\"12\", \"21\"})'`.
In Windows Command Prompt, use
`--Q "({\"12\", \"21\"}, {\"12\", \"21\"})"` or `--K "(1, 2)"`.

## Morra and indifference

To find any equilibrium, use `--solver bimatrix --no-input`. The solver
chooses which pure strategies may be played. With `--allowed` or
`--excluded`, **every allowed pure strategy must be a best response**.
An allowed pure strategy may still have probability zero.

In Morra, allowing all four forces incompatible equalities. Let `x` be the
opponent's total probability on `"11"` and `"12"`. Indifference between `"11"`
and `"12"` requires `2x = 3(1 - x)`, so `x = 3/5`. Indifference between
`"21"` and `"22"` requires `3x = 4(1 - x)`, so `x = 4/7`. The solver returns
an empty list. Allowing just `"12"` and `"21"` for both players is feasible.
Adding `"11"` to both allowed sets forces `σ[i](12) = 3/5` and
`σ[i](21) = 2/5`, with `σ[i](11) = 0`. Choosing `"22"` as the third
allowed pure strategy for both players gives `σ[i](12) = 4/7`,
`σ[i](21) = 3/7` and `σ[i](22) = 0`.

## Choose a numerical backend

~~~sh
nashgamix --list-backends
nashgamix --list-backends --mip --format json
~~~

The first command lists installed PuLP 4 interfaces for the matrix solver
and the two bimatrix modes with fixed allowed or excluded sets (LP).
The second lists interfaces that also support the unrestricted and
support-size modes (MILP). Terminal and graphical menus filter by mode.

Pass a listed name such as `--backend cbc` or an exact PuLP interface name
such as `--backend COIN_CMD`. The [PuLP solver guide](https://www.coin-or.org/pulp/guides/how_to_configure_solvers.html)
lists installation options. GLOP and Clarabel handle LPs only. CP-SAT
cannot represent continuous mixed strategy probabilities. The tensor solver
uses no numerical backend.

## Save and verify

- `--save-game PATH.game` copies the validated input. Supply a positional
  output path, `-o FILE` or `--output FILE` for the result. Command-line
  destinations replace existing files. The input file itself is protected.
- `.txt` writes UTF-8 text. `.pdf` compiles locally through Typst.
  `.json` and `--format json` disable prompts and produce JSON. Exact
  expressions are strings and decimal probabilities are numbers.
  `--format text` disables prompts and prints plain text. Omit the output
  path to write to standard output.
- `--verify` checks probabilities, the support profile, indifference and
  best responses. Scripted runs send verification to standard error so
  JSON stays readable. A partial result means some checks could not be
  established or there was no equilibrium to check.

Exit codes are 0 for success or partial verification, 1 for failed
verification, 2 for invalid input or a processing error and 130 for cancellation.

## Open the graphical editor

~~~sh
nashgamix --gui
nashgamix --gui --no-browser --port 8123
~~~

`--gui` (alias `--ui`) opens the editor locally. The second command prints
the address without opening the browser. Omit `--port` for a free port.
Press Ctrl+C to stop the server.
