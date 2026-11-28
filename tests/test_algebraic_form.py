"""
Tests for the algebraic form (matrix view and standard form).

The six worked examples come from the algebraic-representation plan; the
numbers match ``verify_examples.py``, which solved every example in both its
explicit and its converted form with SciPy.  No API key is needed.
"""

import json
from fractions import Fraction as F
from io import BytesIO

import numpy as np
import pulp
import pytest

from src.algebraic import (
    RawRow,
    VarSpec,
    check_conversion,
    from_pulp,
    from_rows,
    report,
    solve,
    to_canonical,
    to_standard,
)
from src.algebraic.export import form_from_dict, to_json, to_latex, to_npz_bytes
from src.algebraic.latex import algebraic_latex, matrix_form_latex, row_latex
from src.algebraic.numbers import fmt_number, latex_number, to_fraction
from src.solvers.solver_interface import default_pulp_solver


def _ints(matrix):
    return [[int(a) if a.denominator == 1 else a for a in row] for row in matrix]


def _solve_pulp(prob):
    prob.solve(default_pulp_solver(msg=0))
    assert pulp.LpStatus[prob.status] == "Optimal"
    return pulp.value(prob.objective)


def _assert_same_optimum(mf, expected, upper_bounds=("rows", "bounds")):
    """Stated, canonical and standard forms all reach the expected optimum."""
    assert solve(mf).objective == pytest.approx(expected)
    for mode in upper_bounds:
        for conv in (to_canonical(mf, mode), to_standard(mf, mode)):
            check = check_conversion(conv)
            assert check.agree, check.message
            assert check.converted_as_original == pytest.approx(expected)


# ---------------------------------------------------------------------------
#  Example models, written with PuLP the way ModelGenerator builds them
# ---------------------------------------------------------------------------


def furniture():
    prob = pulp.LpProblem("furniture", pulp.LpMaximize)
    xt = pulp.LpVariable("x_T", lowBound=0)
    xc = pulp.LpVariable("x_C", lowBound=0)
    prob += 50 * xt + 30 * xc
    prob += 3 * xt + 2 * xc <= 240, "labor"
    prob += xt + xc <= 100, "material"
    return prob


def every_rule():
    prob = pulp.LpProblem("every_rule", pulp.LpMaximize)
    x1 = pulp.LpVariable("x1", lowBound=0)
    x2 = pulp.LpVariable("x2", lowBound=None)
    x3 = pulp.LpVariable("x3", lowBound=1, upBound=5)
    prob += 2 * x1 - x2 + 3 * x3
    prob += x1 + x2 + x3 <= 10, "r1"
    prob += -x1 + x2 >= -2, "r2"
    prob += x1 + 2 * x3 == 8, "r3"
    return prob


SUPPLY = [100, 150, 200]
DEMAND = [80, 120, 90, 110]
COST = [[5, 8, 6, 7], [6, 7, 9, 5], [8, 6, 7, 9]]


def transportation_inequality():
    prob = pulp.LpProblem("transportation", pulp.LpMinimize)
    x = {
        (i, j): pulp.LpVariable(f"x_{i + 1}{j + 1}", lowBound=0)
        for i in range(3)
        for j in range(4)
    }
    prob += pulp.lpSum(COST[i][j] * x[i, j] for i in range(3) for j in range(4))
    for i in range(3):
        prob += pulp.lpSum(x[i, j] for j in range(4)) <= SUPPLY[i], f"supply_{i + 1}"
    for j in range(4):
        prob += pulp.lpSum(x[i, j] for i in range(3)) >= DEMAND[j], f"demand_{j + 1}"
    return prob


def transportation_balanced():
    """Equality form with a dummy store taking the 50 spare units."""
    demand = DEMAND + [sum(SUPPLY) - sum(DEMAND)]
    cost = [row + [0] for row in COST]
    prob = pulp.LpProblem("transportation_balanced", pulp.LpMinimize)
    x = {
        (i, j): pulp.LpVariable(f"x_{i + 1}{j + 1}", lowBound=0)
        for i in range(3)
        for j in range(5)
    }
    prob += pulp.lpSum(cost[i][j] * x[i, j] for i in range(3) for j in range(5))
    for i in range(3):
        prob += pulp.lpSum(x[i, j] for j in range(5)) == SUPPLY[i], f"supply_{i + 1}"
    for j in range(5):
        prob += pulp.lpSum(x[i, j] for i in range(3)) == demand[j], f"demand_{j + 1}"
    return prob


def fixed_charge(m_table=80, m_chair=100):
    prob = pulp.LpProblem("fixed_charge", pulp.LpMaximize)
    xt = pulp.LpVariable("x_T", lowBound=0)
    xc = pulp.LpVariable("x_C", lowBound=0)
    yt = pulp.LpVariable("y_T", cat=pulp.LpBinary)
    yc = pulp.LpVariable("y_C", cat=pulp.LpBinary)
    prob += 50 * xt + 30 * xc - 600 * yt - 300 * yc
    prob += 3 * xt + 2 * xc <= 240, "labor"
    prob += xt + xc <= 100, "material"
    prob += xt <= m_table * yt, "table_setup"
    prob += xc <= m_chair * yc, "chair_setup"
    prob += xt >= 20 * yt, "table_min_run"
    return prob


def project_selection():
    v = [20, 30, 25, 15, 10]
    w = [8, 12, 10, 6, 4]
    prob = pulp.LpProblem("projects", pulp.LpMaximize)
    y = [pulp.LpVariable(f"y{k + 1}", cat=pulp.LpBinary) for k in range(5)]
    prob += pulp.lpSum(v[k] * y[k] for k in range(5))
    prob += pulp.lpSum(w[k] * y[k] for k in range(5)) <= 25, "budget"
    prob += y[1] <= y[0], "2_needs_1"
    prob += y[2] + y[3] <= 1, "not_3_and_4"
    prob += y[0] + y[4] - 1 <= y[2], "1_and_5_imply_3"
    prob += y[0] + y[3] + y[4] >= 2, "two_of_1_4_5"
    return prob


def either_or(m1=6, m2=12):
    prob = pulp.LpProblem("either_or", pulp.LpMaximize)
    x1 = pulp.LpVariable("x1", lowBound=0, upBound=4)
    x2 = pulp.LpVariable("x2", lowBound=0, upBound=6)
    y = pulp.LpVariable("y", cat=pulp.LpBinary)
    prob += 3 * x1 + 5 * x2
    prob += 3 * x1 + 2 * x2 <= 18 + m1 * y, "setup_1"
    prob += x1 + 4 * x2 <= 16 + m2 * (1 - y), "setup_2"
    return prob


# ---------------------------------------------------------------------------
#  Example 1: furniture
# ---------------------------------------------------------------------------


def test_furniture_matrix_and_standard_form():
    mf = from_pulp(furniture())
    assert mf.variables == ["x_T", "x_C"]  # first appearance, not PuLP's name sort
    assert mf.sense == "max"
    assert mf.c == [50, 30]
    assert _ints(mf.dense()) == [[3, 2], [1, 1]]
    assert mf.b == [240, 100]
    assert mf.row_senses == ["<=", "<="]

    std = to_standard(mf)
    r = std.result
    assert r.sense == "min" and r.c == [-50, -30, 0, 0]
    # [A I]: one slack per row
    assert _ints(r.dense()) == [[3, 2, 1, 0], [1, 1, 0, 1]]
    assert r.b == [240, 100]
    assert r.col_roles == ["structural", "structural", "slack", "slack"]
    assert [s.rule for s in std.steps] == ["max_to_min", "slack", "slack"]

    check = check_conversion(std)
    assert check.agree
    assert check.converted_as_original == pytest.approx(4000)
    assert check.recovered == pytest.approx({"x_T": 80, "x_C": 0})
    assert check.converted.x[2:] == pytest.approx([0, 20])  # slacks s = (0, 20)
    assert _solve_pulp(furniture()) == pytest.approx(4000)
    _assert_same_optimum(mf, 4000)


# ---------------------------------------------------------------------------
#  Example 2: every conversion rule at once
# ---------------------------------------------------------------------------


def test_every_rule_standard_form_matrix():
    std = to_standard(from_pulp(every_rule()))
    r = std.result
    assert r.variables == ["x1", "x2+", "x2-", "x3'", "s1", "s2", "s3"]
    assert _ints(r.dense()) == [
        [1, 1, -1, 1, 1, 0, 0],
        [1, -1, 1, 0, 0, 1, 0],
        [1, 0, 0, 2, 0, 0, 0],
        [0, 0, 0, 1, 0, 0, 1],
    ]
    assert r.b == [9, 2, 6, 4]
    assert r.c == [-2, 1, -1, -3, 0, 0, 0]
    assert r.c0 == -3
    assert r.sense == "min"
    assert all(s == "=" for s in r.row_senses)
    assert all(lo == 0 for lo in r.lb) and all(u is None for u in r.ub)
    assert all(v >= 0 for v in r.b)


def test_every_rule_step_log_follows_the_plan():
    std = to_standard(from_pulp(every_rule()))
    rules = [s.rule for s in std.steps]
    assert rules == [
        "max_to_min",
        "free_split",
        "lower_shift",
        "upper_bound_row",
        "negative_rhs",
        "slack",
        "slack",
        "slack",
    ]
    by_rule = {s.rule: s for s in std.steps}
    assert by_rule["free_split"].target == "variable x2"
    assert "x2 = x2+ − x2-" in by_rule["free_split"].effect
    shift = by_rule["lower_shift"]
    assert "x3 = x3' + 1" in shift.effect
    assert "r1 (10 → 9)" in shift.effect and "r3 (8 → 6)" in shift.effect
    assert "constant −3" in shift.effect
    assert "x3' ≤ 4" in by_rule["upper_bound_row"].effect
    neg = by_rule["negative_rhs"]
    assert neg.target == "row r2" and "≥ flips to ≤" in neg.effect
    # the equality row gets no slack
    assert {s.target for s in std.steps if s.rule == "slack"} == {
        "row r1",
        "row r2",
        "row ub_x3'",
    }


def test_every_rule_optimum_and_mapping_back():
    mf = from_pulp(every_rule())
    std = to_standard(mf)
    # the standard-form optimum from the plan: x2- = 2, x3' = 3, slacks (8, 0, 1)
    y = [0, 0, 2, 3, 8, 0, 1]
    r = std.result
    assert [r.evaluate_row(i, y) for i in range(r.m)] == r.b
    min_value = sum(F(cj) * yj for cj, yj in zip(r.c, y)) + r.c0
    assert min_value == -14
    assert std.mapping.original_objective(min_value) == 14
    assert std.mapping.recover(y) == {"x1": 0, "x2": -2, "x3": 4}
    assert std.mapping.expression_text(1) == "x2 = x2+ − x2-"
    assert std.mapping.expression_text(2) == "x3 = x3' + 1"

    check = check_conversion(std)
    assert check.agree
    assert check.original.objective == pytest.approx(14)
    assert check.recovered == pytest.approx({"x1": 0, "x2": -2, "x3": 4})
    assert _solve_pulp(every_rule()) == pytest.approx(14)
    _assert_same_optimum(mf, 14)


def test_every_rule_canonical_form():
    can = to_canonical(from_pulp(every_rule()))
    r = can.result
    assert r.sense == "max" and r.c0 == 3  # canonical keeps the sense
    assert r.row_names == ["r1", "r2", "r3_le", "r3_ge", "ub_x3'"]
    assert _ints(r.dense()) == [
        [1, 1, -1, 1],
        [1, -1, 1, 0],
        [1, 0, 0, 2],
        [-1, 0, 0, -2],
        [0, 0, 0, 1],
    ]
    assert r.b == [9, 2, 6, -6, 4]
    assert all(s == "<=" for s in r.row_senses)
    assert "ge_flip" in [s.rule for s in can.steps]
    assert "equality_split" in [s.rule for s in can.steps]


def test_upper_bounds_kept_as_bounds():
    std = to_standard(from_pulp(every_rule()), upper_bounds="bounds")
    r = std.result
    assert r.m == 3 and r.variables == ["x1", "x2+", "x2-", "x3'", "s1", "s2"]
    assert r.ub[3] == 4 and r.ub[:3] == [None, None, None]
    assert "upper_bound_kept" in [s.rule for s in std.steps]
    assert check_conversion(std).agree


# ---------------------------------------------------------------------------
#  Example 3: transportation
# ---------------------------------------------------------------------------


def test_transportation_matrix_structure():
    mf = from_pulp(transportation_inequality())
    assert (mf.m, mf.n) == (7, 12)
    expected = np.vstack(
        [np.kron(np.eye(3), np.ones((1, 4))), np.kron(np.ones((1, 3)), np.eye(4))]
    )
    assert np.array_equal(mf.to_numpy(), expected)
    assert mf.row_senses == ["<="] * 3 + [">="] * 4
    # every column has exactly two 1s: one warehouse, one store
    assert (mf.to_numpy().sum(axis=0) == 2).all()
    assert report(mf).rank.rank == 6  # supply and demand blocks share one dependency
    std = to_standard(mf)
    assert (std.result.m, std.result.n) == (7, 19)
    assert [s.rule for s in std.steps].count("surplus") == 4
    _assert_same_optimum(mf, 2280)
    assert _solve_pulp(transportation_inequality()) == pytest.approx(2280)


def test_balanced_transportation_rank_and_redundant_row():
    mf = from_pulp(transportation_balanced())
    assert (mf.m, mf.n) == (8, 15)
    rep = report(mf)
    assert rep.rank.rank == 7
    assert rep.rank.method == "exact"
    assert rep.rank.redundant_rows == ["demand_5"]
    assert rep.rank.inconsistent_rows == []
    assert any("Redundant" in msg and "demand_5" in msg for msg in rep.messages)

    std = to_standard(mf)
    assert (std.result.m, std.result.n) == (8, 15)  # equalities need no slack
    assert report(std.result).rank.redundant_rows == ["demand_5"]
    check = check_conversion(std)
    assert check.agree and check.converted_as_original == pytest.approx(2280)
    assert check.recovered["x_35"] == pytest.approx(50)  # 50 units stay at warehouse 3


def test_transportation_from_model_generator_is_balanced_form():
    """The app's own transportation builder makes the 8 × 15 equality form."""
    from src.modeling.model_generator import ModelGenerator

    gen = ModelGenerator()
    gen.api_client = None
    prob = gen._generate_transportation_model(
        {
            "problem_type": "transportation",
            "objective": "minimize",
            "parameters": {"supply": SUPPLY, "demand": DEMAND, "costs": COST},
        }
    )
    mf = from_pulp(prob)
    assert (mf.m, mf.n) == (8, 15)
    rep = report(mf)
    assert rep.rank.rank == 7 and len(rep.rank.redundant_rows) == 1
    assert any("dummy" in note for note in mf.notes)
    assert solve(mf).objective == pytest.approx(2280)


def test_inconsistent_equalities_are_reported():
    prob = transportation_balanced()
    prob.constraints["demand_5"].constant = -60  # demand 60 instead of 50
    rep = report(from_pulp(prob))
    assert rep.rank.inconsistent_rows == ["demand_5"]
    assert any("Infeasible as stated" in m for m in rep.messages)


# ---------------------------------------------------------------------------
#  Examples 4-6: MIP models with the rows already written out
# ---------------------------------------------------------------------------


def test_fixed_charge_extraction():
    mf = from_pulp(fixed_charge())
    assert mf.variables == ["x_T", "x_C", "y_T", "y_C"]
    assert mf.c == [50, 30, -600, -300]
    assert mf.integer_names == ["y_T", "y_C"]
    assert mf.var_types == ["continuous", "continuous", "binary", "binary"]
    can = to_canonical(mf, upper_bounds="bounds").result
    assert _ints(can.dense()) == [
        [3, 2, 0, 0],
        [1, 1, 0, 0],
        [1, 0, -80, 0],
        [0, 1, 0, -100],
        [-1, 0, 20, 0],
    ]
    assert can.b == [240, 100, 0, 0, 0]
    assert can.integer_names == ["y_T", "y_C"]
    assert report(mf).integer_columns == ["y_T", "y_C"]
    assert _solve_pulp(fixed_charge()) == pytest.approx(3400)
    _assert_same_optimum(mf, 3400)
    # a lazy M gives the same optimum
    _assert_same_optimum(from_pulp(fixed_charge(1000, 1000)), 3400, ("bounds",))


def test_project_selection_extraction():
    mf = from_pulp(project_selection())
    assert mf.variables == ["y1", "y2", "y3", "y4", "y5"]
    can = to_canonical(mf, upper_bounds="bounds").result
    assert _ints(can.dense()) == [
        [8, 12, 10, 6, 4],
        [-1, 1, 0, 0, 0],
        [0, 0, 1, 1, 0],
        [1, 0, -1, 0, 1],
        [-1, 0, 0, -1, -1],
    ]
    assert can.b == [25, 0, 1, 1, -2]
    assert mf.integer_names == ["y1", "y2", "y3", "y4", "y5"]
    assert _solve_pulp(project_selection()) == pytest.approx(55)
    _assert_same_optimum(mf, 55)
    picked = solve(mf).x
    assert [round(v) for v in picked] == [1, 0, 1, 0, 1]


def test_either_or_extraction():
    mf = from_pulp(either_or())
    assert mf.variables == ["x1", "x2", "y"]
    assert _ints(mf.dense()) == [[3, 2, -6], [1, 4, 12]]
    assert mf.b == [18, 28]
    assert mf.ub == [4, 6, 1]
    assert mf.integer_names == ["y"]
    std = to_standard(mf)
    # three upper-bound rows join the two setup rows
    assert std.result.m == 5 and std.result.integer_names == ["y"]
    assert _solve_pulp(either_or()) == pytest.approx(36)
    _assert_same_optimum(mf, 36)
    assert solve(mf).x[:2] == pytest.approx([2, 6])


# ---------------------------------------------------------------------------
#  Tidying, other rules and edge cases
# ---------------------------------------------------------------------------


def test_tidy_rows_written_by_hand():
    """ "If 1 and 5 are both chosen, 3 must be": y1 + y5 − 1 ≤ y3."""
    mf = from_rows(
        [VarSpec(f"y{k}", type="binary") for k in range(1, 6)],
        objective=[(20, "y1"), (30, "y2"), (25, "y3"), (15, "y4"), (10, "y5")],
        rows=[
            RawRow("together", [(1, "y1"), (1, "y5"), -1], "<=", [(1, "y3")]),
            RawRow("twice", [(1, "y1"), (2, "y1"), 4], ">=", [(1, "y2"), 1]),
            RawRow("cancel", [(1, "y4"), (1, "y2")], "<=", [(1, "y4"), 3]),
        ],
        sense="max",
    )
    assert _ints(mf.dense()) == [[1, 0, -1, 0, 1], [3, -1, 0, 0, 0], [0, 1, 0, 0, 0]]
    assert mf.b == [1, -3, 3]
    rules = [s.rule for s in mf.tidy_steps]
    assert rules.count("tidy_both_sides") == 3
    assert "tidy_repeated" in rules
    assert rules.count("tidy_constant") == 2
    assert "tidy_zero" in rules
    const = next(s for s in mf.tidy_steps if s.rule == "tidy_constant")
    assert const.target == "row together" and "b = 0 − (−1) = 1" in const.effect


def test_two_sided_row_nonpositive_and_upper_only_variables():
    mf = from_rows(
        [
            VarSpec("x", lb=0),
            VarSpec("y", lb=None, ub=0),
            VarSpec("z", lb=None, ub=3),
        ],
        objective=[(1, "x"), (-2, "y"), (1, "z")],
        rows=[
            RawRow("band", [(1, "x"), (1, "y"), (1, "z")], "range", [8], low=2),
            RawRow("cap", [(1, "x"), (-1, "y")], "<=", [10]),
        ],
        sense="max",
    )
    std = to_standard(mf)
    rules = [s.rule for s in std.steps]
    assert "nonpositive" in rules and "upper_only" in rules and "range_split" in rules
    r = std.result
    assert r.variables[:3] == ["x", "y'", "z'"]
    assert r.row_names == ["band_up", "band_lo", "cap"]
    assert std.mapping.expression_text(1) == "y = −y'"
    assert std.mapping.expression_text(2) == "z = −z' + 3"
    check = check_conversion(std)
    assert check.agree, check.message
    can = check_conversion(to_canonical(mf))
    assert can.agree, can.message
    assert check.original.objective == pytest.approx(can.original.objective)
    rep = report(mf)
    assert rep.row_senses == {"range": 1, "<=": 1}


def test_two_sided_pair_and_duplicate_rows_are_reported():
    prob = pulp.LpProblem("pairs", pulp.LpMinimize)
    x = pulp.LpVariable("x", lowBound=0)
    y = pulp.LpVariable("y", lowBound=0)
    prob += x + y
    prob += x + y >= 2, "low"
    prob += x + y <= 8, "high"
    prob += 2 * x <= 5, "a"
    prob += 2 * x <= 5, "a_again"
    rep = report(from_pulp(prob))
    assert rep.two_sided_pairs == [("low", "high")]
    assert rep.duplicate_rows == [["a", "a_again"]]


def test_empty_rows_and_bound_conflicts_still_give_a_representation():
    mf = from_rows(
        [VarSpec("x", lb=5, ub=2), VarSpec("y")],
        objective=[(1, "x"), (1, "y")],
        rows=[RawRow("never", [(1, "y"), (-1, "y")], ">=", [1])],
    )
    rep = report(mf)
    assert rep.empty_rows == ["never"] and rep.violated_empty_rows == ["never"]
    assert rep.bound_conflicts
    std = to_standard(mf)
    assert std.result.m >= 1
    assert check_conversion(std).original.status == "infeasible"


def test_infeasible_and_unbounded_models_still_convert():
    prob = pulp.LpProblem("infeasible", pulp.LpMinimize)
    x = pulp.LpVariable("x", lowBound=0)
    prob += x
    prob += x >= 5, "at_least"
    prob += x <= 3, "at_most"
    std = to_standard(from_pulp(prob))
    assert (std.result.m, std.result.n) == (2, 3)
    check = check_conversion(std)
    assert check.original.status == check.converted.status == "infeasible"
    assert check.agree

    prob = pulp.LpProblem("unbounded", pulp.LpMaximize)
    x = pulp.LpVariable("x", lowBound=0)
    y = pulp.LpVariable("y", lowBound=0)
    prob += x + y
    prob += x - y <= 1, "only"
    std = to_standard(from_pulp(prob))
    check = check_conversion(std)
    assert check.original.status == "unbounded"
    assert check.converted.status == "unbounded"


def test_integer_free_variable_splits_into_integer_columns():
    prob = pulp.LpProblem("int_free", pulp.LpMinimize)
    n = pulp.LpVariable("n", lowBound=None, cat=pulp.LpInteger)
    prob += n
    prob += 2 * n >= -7, "floor"
    std = to_standard(from_pulp(prob))
    assert std.result.integer_names == ["n+", "n-"]
    check = check_conversion(std)
    assert check.agree and check.recovered["n"] == pytest.approx(-3)


def test_objective_constant_survives():
    prob = pulp.LpProblem("const", pulp.LpMinimize)
    x = pulp.LpVariable("x", lowBound=2)
    prob += 3 * x + 10
    prob += x <= 7, "cap"
    mf = from_pulp(prob)
    assert mf.c0 == 10
    std = to_standard(mf)
    assert std.result.c0 == 16
    assert check_conversion(std).converted_as_original == pytest.approx(16)


# ---------------------------------------------------------------------------
#  Exact numbers, LaTeX and exports
# ---------------------------------------------------------------------------


def test_fractions_stay_fractions():
    assert to_fraction(1 / 3) == F(1, 3)
    assert to_fraction(0.1) == F(1, 10)
    assert to_fraction(0.333333) == F(333333, 1000000)
    assert fmt_number(F(1, 3)) == "1/3"
    assert fmt_number(F(1, 4)) == "0.25"
    assert latex_number(F(-7, 6)) == "-\\frac{7}{6}"

    prob = pulp.LpProblem("thirds", pulp.LpMaximize)
    x = pulp.LpVariable("x", lowBound=0)
    y = pulp.LpVariable("y", lowBound=0)
    prob += x + y
    prob += (1 / 3) * x + y <= 2, "mix"
    mf = from_pulp(prob)
    assert mf.rows[0][0] == F(1, 3)
    assert "\\frac{1}{3} x" in row_latex(mf, 0)
    assert "0.333" not in algebraic_latex(mf)
    data = json.loads(to_json(mf))
    assert data["forms"]["stated"]["A"]["val"] == ["1/3", 1]


def test_latex_output():
    mf = from_pulp(every_rule())
    can, std = to_canonical(mf), to_standard(mf)
    alg = algebraic_latex(mf)
    assert "x_{2}\\ \\text{free}" in alg and "1 \\le x_{3} \\le 5" in alg
    tex = matrix_form_latex(std.result)
    assert "\\begin{array}{cccc|ccc}" in tex  # [A' | slacks]
    assert "x_{2}^{+}" in tex and "x_{3}'" in tex
    doc = to_latex(mf, can, std)
    assert doc.startswith("\\documentclass")
    assert doc.count("\\item") == len(can.steps) + len(std.steps) + len(mf.tidy_steps)
    assert "\\end{document}" in doc


def test_json_round_trip_and_npz():
    mf = from_pulp(fixed_charge())
    can, std = to_canonical(mf), to_standard(mf)
    data = json.loads(to_json(mf, can, std))
    assert set(data["forms"]) == {"stated", "canonical", "standard"}
    back = form_from_dict(data["forms"]["standard"])
    assert back.dense() == std.result.dense()
    assert back.b == std.result.b and back.c0 == std.result.c0
    assert data["forms"]["stated"]["integer_columns"] == ["y_T", "y_C"]
    assert data["conversions"]["standard"]["mapping"]["objective_sign"] == -1

    arrays = np.load(BytesIO(to_npz_bytes(mf, can, std)))
    assert arrays["stated_A"].shape == (5, 4)
    assert np.array_equal(arrays["standard_A"], std.result.to_numpy())
    assert list(arrays["stated_integrality"]) == [0, 0, 1, 1]
    assert np.isinf(arrays["stated_ub"][0])


# ---------------------------------------------------------------------------
#  The MPS path
# ---------------------------------------------------------------------------


def test_mps_path_gives_the_same_matrix(tmp_path, monkeypatch):
    from src.ingestion.file_parser import FileParser
    from src.modeling.model_generator import ModelGenerator

    monkeypatch.chdir(tmp_path)
    path = tmp_path / "every_rule.mps"
    every_rule().writeMPS(str(path))
    parsed = FileParser().parse(str(path), filename="every_rule.mps")
    gen = ModelGenerator()
    gen.api_client = None
    model, _ = gen.generate_from_mps(parsed)
    mf = from_pulp(model, variable_order=parsed["variables"])
    assert mf.variables == ["x1", "x2", "x3"]
    assert mf.lb == [0, None, 1] and mf.ub == [None, None, 5]
    std = to_standard(mf)
    assert std.result.b == [9, 2, 6, 4]
    assert check_conversion(std).converted_as_original == pytest.approx(14)


def test_large_model_reports_without_full_matrix():
    from src.algebraic.latex import is_small
    from src.algebraic.reports import block_density

    rng = np.random.default_rng(0)
    prob = pulp.LpProblem("big", pulp.LpMinimize)
    xs = [pulp.LpVariable(f"x{j}", lowBound=0, upBound=10) for j in range(300)]
    prob += pulp.lpSum(xs)
    for i in range(200):
        cols = rng.choice(300, size=5, replace=False)
        prob += pulp.lpSum(xs[j] for j in cols) >= 1, f"cover_{i}"
    mf = from_pulp(prob)
    assert not is_small(mf)
    rep = report(mf)
    assert rep.nonzeros == 1000 and rep.rank.rank is not None
    grid, rs, cs = block_density(mf, max_blocks=50)
    assert grid.sum() == 1000 and grid.shape[0] <= 50 and grid.shape[1] <= 50
    tex = matrix_form_latex(to_standard(mf).result)
    assert "bmatrix" not in tex  # only the compact statement
