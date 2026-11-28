"""
Solve a matrix form with SciPy's HiGHS interface and compare forms.

This is the honesty check from the plan: a converted model must reach the
same optimum as the model it came from, and its solution must map back to a
point that satisfies the original rows.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .conversions import Conversion
from .matrix_form import MatrixForm

_STATUS = {
    0: "optimal",
    1: "limit reached",
    2: "infeasible",
    3: "unbounded",
    4: "error",
}


@dataclass
class SolveResult:
    status: str
    objective: Optional[float] = None
    x: Optional[List[float]] = None
    message: str = ""


def solve(mf: MatrixForm, time_limit: Optional[float] = 30.0) -> SolveResult:
    """Solve *mf* (LP or MIP); the objective includes ``c0`` and the form's sense."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    sign = -1.0 if mf.sense == "max" else 1.0
    c = sign * np.array([float(v) for v in mf.c]) if mf.n else np.zeros(0)
    lb = np.array([-np.inf if v is None else float(v) for v in mf.lb])
    ub = np.array([np.inf if v is None else float(v) for v in mf.ub])
    if np.any(lb > ub):
        return SolveResult(
            "infeasible", message="a lower bound exceeds its upper bound"
        )
    constraints = []
    if mf.m:
        lo, hi = mf.row_limits()
        constraints.append(LinearConstraint(mf.to_scipy(), lo, hi))
    integrality = np.array([0 if t == "continuous" else 1 for t in mf.var_types])
    options = {"time_limit": time_limit} if time_limit else {}
    try:
        res = milp(
            c,
            constraints=constraints,
            integrality=integrality,
            bounds=Bounds(lb, ub),
            options=options,
        )
    except ValueError as exc:
        return SolveResult("error", message=str(exc))
    status = _STATUS.get(res.status, "error")
    if res.x is None or status not in ("optimal", "limit reached"):
        return SolveResult(status, message=res.message)
    value = sign * float(res.fun) + float(mf.c0)
    return SolveResult(status, value, [float(v) for v in res.x], res.message)


@dataclass
class EquivalenceCheck:
    original: SolveResult
    converted: SolveResult
    #: converted optimum expressed in the original objective's terms
    converted_as_original: Optional[float] = None
    recovered: Dict[str, float] = field(default_factory=dict)
    #: worst violation of an original row or bound by the recovered point
    max_violation: Optional[float] = None
    agree: bool = False
    message: str = ""


def check_conversion(
    conv: Conversion, time_limit: Optional[float] = 30.0, tol: float = 1e-6
) -> EquivalenceCheck:
    """Solve the source and the converted model; map the converted solution back."""
    original = solve(conv.source, time_limit)
    converted = solve(conv.result, time_limit)
    out = EquivalenceCheck(original=original, converted=converted)
    if converted.objective is not None:
        out.converted_as_original = conv.mapping.original_objective(converted.objective)
    if converted.x is not None:
        out.recovered = {
            k: float(v) for k, v in conv.mapping.recover(converted.x).items()
        }
        out.max_violation = max_violation(conv.source, out.recovered)

    if original.status != converted.status:
        out.message = f"status differs: {original.status} vs {converted.status}"
    elif original.objective is None:
        out.agree = True
        out.message = f"both {original.status}"
    else:
        scale = max(1.0, abs(original.objective))
        same = abs(original.objective - out.converted_as_original) <= tol * scale
        feasible = (
            out.max_violation is not None and out.max_violation <= tol * 10 * scale
        )
        out.agree = same and feasible
        out.message = (
            "same optimum, and the mapped-back point satisfies the original model"
            if out.agree
            else f"optimum {original.objective} vs {out.converted_as_original}, "
            f"worst violation {out.max_violation}"
        )
    return out


def max_violation(mf: MatrixForm, x: Dict[str, float]) -> float:
    vec = [float(x.get(v, 0.0)) for v in mf.variables]
    worst = 0.0
    lo, hi = mf.row_limits()
    for i, row in enumerate(mf.rows):
        val = sum(float(a) * vec[j] for j, a in row.items())
        worst = max(worst, lo[i] - val, val - hi[i])
    for j, v in enumerate(vec):
        if mf.lb[j] is not None:
            worst = max(worst, float(mf.lb[j]) - v)
        if mf.ub[j] is not None:
            worst = max(worst, v - float(mf.ub[j]))
    return worst
