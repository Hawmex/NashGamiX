"""PuLP 4 interface selection, solve statuses and the models in Section 3."""

from types import SimpleNamespace

import numpy as np
import pulp
import pytest

from nashgamix import backends, linear, read_example, verify_solution

LABELS = (("a", "b"), ("x", "y", "z"))
A = np.array([[-7.5, 2, 4], [3, 5, 6]])
B = np.array([[8, -2, -1], [1, 5, 2]])


def test_dynamic_solver_registry(monkeypatch):
    interfaces = [
        "COIN_CMD",
        "GLPK_CMD",
        "PYGLPK",
        "CPSAT",
        "GLOP",
        "CLARABEL",
        "HiGHS",
        "HiGHS_CMD",
        "CPLEX_CMD",
        "CPLEX_PY",
        "CUSTOM_SOLVER",
    ]

    monkeypatch.setattr(pulp, "listSolvers", lambda onlyAvailable: interfaces)

    monkeypatch.setattr(
        pulp,
        "getSolver",
        lambda name, **options: SimpleNamespace(name=name, available=lambda: True, **options),
    )

    lp = backends.available_backends()
    mip = backends.available_backends(mip=True)

    assert lp[0] == mip[0] == "cbc"
    assert set(lp) - set(mip) == {"glop", "clarabel"}
    assert "cpsat" not in lp
    assert "custom_solver" in mip
    assert len(lp) == len(interfaces) - 1

    for name in lp:
        solver = backends._backend(name, mip=False)

        assert not solver.mip and not solver.msg

    assert {backends._backend(name, mip=False).name for name in lp} == set(interfaces) - {"CPSAT"}
    assert backends._backend("highs", mip=True).name == "HiGHS"
    assert backends._backend("HiGHS_CMD", mip=True).name == "HiGHS_CMD"
    assert backends._backend("cplex", mip=True).name == "CPLEX_PY"

    with pytest.raises(ValueError, match="continuous"):
        backends._backend("CPSAT", mip=False)

    with pytest.raises(ValueError, match="MILP"):
        backends._backend("clarabel", mip=True)


def test_cbc_registration_and_unavailability(monkeypatch):
    assert "cbc" in backends.available_backends()
    assert "cbc" in backends.available_backends(mip=True)

    for name in ("cbc", "CBC", "COIN_CMD", "coin_cmd"):
        assert isinstance(backends._backend(name, mip=True), pulp.COIN_CMD)

    monkeypatch.setattr(pulp.COIN_CMD, "available", lambda _: False)

    assert "cbc" not in backends.available_backends()

    with pytest.raises(ValueError, match="unavailable"):
        backends._backend("cbc", mip=True)


@pytest.mark.parametrize("backend", backends.available_backends())
def test_installed_interfaces_on_morra(backend):
    game = read_example("morra")
    labels = game.strategy_sets
    payoffs = tuple(game.T)

    solutions = [
        linear.matrix_solver(labels, (payoffs[0],), backend=backend),
        linear.bimatrix_solver(
            labels,
            payoffs,
            mode="allowed_pure_strategies_profile",
            allowed=({"12", "21"},) * 2,
            backend=backend,
        ),
    ]

    if backend in backends.available_backends(mip=True):
        solutions.append(linear.bimatrix_solver(labels, payoffs, backend=backend))

    for solution in solutions:
        assert verify_solution(game, solution)["status"] == "passed"
        assert solution.equilibria[0].support_profile == ({"12", "21"},) * 2


@pytest.mark.parametrize("backend", backends.available_backends())
@pytest.mark.parametrize("extra, probability", [("11", 3 / 5), ("22", 4 / 7)])
def test_morra_unused_best_response(backend, extra, probability):
    game = read_example("morra")

    solution = linear.bimatrix_solver(
        game.strategy_sets,
        tuple(game.T),
        mode="allowed_pure_strategies_profile",
        allowed=({"12", "21", extra},) * 2,
        backend=backend,
    )

    (equilibrium,) = solution.equilibria

    assert equilibrium.support_profile == ({"12", "21"},) * 2

    for row in equilibrium.probabilities:
        assert row[extra] == 0
        assert row["12"] == pytest.approx(probability)

    assert verify_solution(game, solution)["status"] == "passed"


def test_only_certified_infeasibility_returns_empty(monkeypatch):
    status = pulp.LpSolveStatus
    stats = SimpleNamespace(status=status.Infeasible, has_solution=False, status_str="Infeasible")

    monkeypatch.setattr(pulp.LpProblem, "solve", lambda *_: stats)

    assert not backends.solve_model(pulp.LpProblem(), "cbc", restricted=True)

    with pytest.raises(RuntimeError, match="Infeasible"):
        backends.solve_model(pulp.LpProblem(), "cbc")

    stats.status = status.TimeLimit
    stats.status_str = "Time limit"

    with pytest.raises(RuntimeError, match="Time limit"):
        backends.solve_model(pulp.LpProblem(), "cbc", restricted=True)


def _row(model, name, sense, rhs, coefficients):
    constraint = model.get_constraint_by_name(name)

    assert constraint.sense == sense
    assert constraint.constant == -rhs
    assert {v.name: coefficient for v, coefficient in constraint.items()} == coefficients


def _continuous(variable, lower=-np.inf):
    assert variable.cat == pulp.LpContinuous
    assert variable.lowBound == lower and variable.upBound == np.inf


@pytest.mark.parametrize(
    "K, permitted",
    [
        (None, None),
        ((1, 2), None),
        (None, ({"a"}, {"x", "z"})),
    ],
)
def test_bimatrix_model_matches_section_3_2(K, permitted):
    model, sigma = linear._bimatrix_model(LABELS, (A, B.T), K, permitted)
    variables = model.variablesDict()

    assert model.sense == pulp.LpMinimize
    assert model.objective.constant == 0 and not list(model.objective.items())
    assert bool(model.isMIP()) == (permitted is None)
    assert len(model.constraints()) == 3 * sum(A.shape) + 2 + (2 if K else 0)

    for i, labels in enumerate(LABELS):
        M = (13.5, 10)[i]

        _continuous(variables[f"v_{i}"])
        _row(model, f"simplex_{i}", pulp.LpConstraintEQ, 1, {v.name: 1 for v in sigma[i]})

        for j, label in enumerate(labels):
            _continuous(sigma[i][j], 0)

            row = A[j, :] if i == 0 else B[:, j]
            gap = {f"v_{i}": 1, **{f"sigma_{1 - i}_{k}": -x for k, x in enumerate(row)}}
            link = {f"sigma_{i}_{j}": 1}
            indicator = f"z_{i}_{j}"

            _row(model, f"value_bound_{i}_{j}", pulp.LpConstraintGE, 0, gap)

            if permitted is None:
                assert variables[indicator].isBinary()

                gap[indicator] = M
                link[indicator] = -1
                fixed = 0
            else:
                assert indicator not in variables

                fixed = int(label in permitted[i])

            _row(model, f"indifference_{i}_{j}", pulp.LpConstraintLE, M * (1 - fixed), gap)
            _row(model, f"support_link_{i}_{j}", pulp.LpConstraintLE, fixed, link)

        if K:
            sizes = {f"z_{i}_{j}": 1 for j in range(len(labels))}

            _row(model, f"size_limit_{i}", pulp.LpConstraintLE, K[i], sizes)


def test_matrix_solver_builds_both_section_3_3_models(monkeypatch):
    models = []

    def record(model, name):
        models.append(model)

        return backends.solve_model(model, name)

    monkeypatch.setattr(linear, "solve_model", record)
    linear.matrix_solver(LABELS, (A,))

    for model, matrix in zip(models, (A, -A.T), strict=True):
        variables = model.variablesDict()

        assert model.sense == pulp.LpMaximize and not model.isMIP()
        assert {v.name: c for v, c in model.objective.items()} == {"v": 1}
        assert len(model.constraints()) == matrix.shape[1] + 1

        _continuous(variables["v"])

        for i in range(len(matrix)):
            _continuous(variables[f"sigma_{i}"], 0)

        for j, column in enumerate(matrix.T):
            coefficients = {"v": -1, **{f"sigma_{i}": x for i, x in enumerate(column)}}

            _row(model, f"value_bound_{j}", pulp.LpConstraintGE, 0, coefficients)

        simplex = {f"sigma_{i}": 1 for i in range(len(matrix))}

        _row(model, "simplex", pulp.LpConstraintEQ, 1, simplex)
