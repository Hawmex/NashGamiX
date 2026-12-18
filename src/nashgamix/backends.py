"""Discover PuLP 4 interfaces and distinguish infeasibility from solver errors."""

import pulp

# PuLP's solver guide distinguishes continuous LPs, MILPs and integer-only
# models. CP-SAT rounds continuous variables, which would change the game.
_LP_ONLY = {"GLOP", "CLARABEL"}
_INTEGER_ONLY = {"CPSAT"}
_ALIASES = {"COIN_CMD": "cbc", "PYGLPK": "glpk"}


def _alias(interface):
    family = interface.removesuffix("_CMD").removesuffix("_PY").removesuffix("_DLL")

    return _ALIASES.get(interface, family.lower())


def _interfaces(*, mip, installed):
    """Prefer a native interface for an alias while retaining every PuLP name."""

    names = set(pulp.listSolvers(onlyAvailable=installed)) - _INTEGER_ONLY

    if mip:
        names -= _LP_ONLY

    return sorted(names, key=lambda name: (name.endswith(("_CMD", "_DLL")), name.lower()))


def available_backends(*, mip=False) -> list[str]:
    """Return one selectable name per installed interface, with CBC first.

    Set mip=True when the support indicators are binary variables. The
    default also lists LP-only solvers for fixed indicators and matrix games.
    """

    choices = set()

    for interface in _interfaces(mip=mip, installed=True):
        alias = _alias(interface)

        choices.add(interface.lower() if alias in choices else alias)

    return sorted(choices, key=lambda name: (name != "cbc", name))


def _backend(name, *, mip):
    if not isinstance(name, str) or not name:
        raise ValueError("A backend name is required.")

    key = name.lower()

    if key.upper() in _INTEGER_ONLY:
        raise ValueError(f"{name} cannot model continuous mixed strategy probabilities.")

    if mip and key.upper() in _LP_ONLY:
        raise ValueError(f"{name} is LP-only. This mode requires a MILP backend.")

    interfaces = _interfaces(mip=mip, installed=False)
    candidates = [i for i in interfaces if key in (i.lower(), _alias(i))]

    if not candidates:
        raise ValueError(f"Unknown backend {name!r}.")

    # An exact PuLP name selects that interface even when another adapter
    # for the same solver is installed. A short alias may try either.
    if name in candidates:
        candidates = [name]

    for interface in candidates:
        options = {}

        if interface == "COIN_CMD" and mip:
            # CBC's symmetry pass can abort on Shapley's game. A zero
            # absolute gap also lets CBC certify a constant objective.
            options = {"options": ["orbitalBranching off"], "gapAbs": 0}
        elif interface == "GLPK_CMD":
            # Presolve can report an infeasible LP as undefined.
            options = {"options": ["--nopresol"]}
        elif interface == "CLARABEL":
            # Keep residuals from the interior-point iteration below the
            # probability threshold used to read off the support.
            options = {"tol_gap_abs": 1e-11, "tol_feas": 1e-11}

        # SCIP interprets mip=False as a request to relax integer variables.
        # LP models already contain only continuous variables.
        if interface not in {"SCIP_PY", "SCIP_CMD", "FSCIP_CMD"}:
            options["mip"] = mip

        solver = pulp.getSolver(interface, msg=False, **options)

        if solver.available():
            return solver

    raise ValueError(f"Backend {name!r} is unavailable on this machine.")


def solve_model(model, name, *, mip=False, restricted=False):
    """Return False only for a proven infeasible support restriction."""

    solver = _backend(name, mip=mip)

    try:
        stats = model.solve(solver)
    except (pulp.PulpSolverError, OSError) as exc:
        raise RuntimeError(f"Backend {name!r} failed: {exc}") from exc

    if stats.status == pulp.LpSolveStatus.Infeasible and restricted:
        return False

    if stats.status != pulp.LpSolveStatus.Optimal or not stats.has_solution:
        raise RuntimeError(
            f"Backend {name!r} returned {stats.status_str} without a certified optimum."
        )

    return True
