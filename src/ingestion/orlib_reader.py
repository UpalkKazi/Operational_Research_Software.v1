"""OR-Library capacitated warehouse location files (cap41 … cap134, capa/capb/capc).

Layout (whitespace separated)::

    m n
    capacity_i  fixed_cost_i            # m lines; capa/b/c use the word "capacity"
    demand_j                            # n blocks of: demand, then m costs
    cost_1j cost_2j ... cost_mj         # cost of serving ALL of j's demand from i

The model is the standard single-commodity CFLP with fractional assignment::

    min  sum_i f_i y_i + sum_{i,j} c_ij x_ij
    s.t. sum_i x_ij = 1                    for all j        (assign)
         sum_j d_j x_ij <= cap_i y_i       for all i        (capacity)
         x_ij <= y_i                       for all i, j     (link)
         0 <= x_ij,  y_i binary

It is built directly as a ``ModelSpec`` — expanding it through the AMPL-style
parser takes minutes at 100 x 1000.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.modeling.model_spec import ConstraintSpec, LinearExpression, ModelSpec, ObjectiveSpec, VariableSpec

PLACEHOLDER = "capacity"
DEFAULT_CAPACITY = 5000.0
MIN_TOKENS = 8

_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")
_DIRECTIVE = re.compile(r"\bcapacit(?:y|ies)\b[^\n\d]{0,60}?(?:=|:|\bwith\b|\bto\b)\s*([\d][\d,]*\.?\d*)", re.I)

MODEL_TEXT = """set W;  # warehouses
set C;  # customers
param f{W};  param cap{W};  param d{C};  param c{W,C};
var y{W} binary;
var x{W,C} >= 0;
minimize cost: sum{i in W} f[i]*y[i] + sum{i in W, j in C} c[i,j]*x[i,j];
subject to assign{j in C}: sum{i in W} x[i,j] = 1;
subject to capacity{i in W}: sum{j in C} d[j]*x[i,j] <= cap[i]*y[i];
subject to link{i in W, j in C}: x[i,j] <= y[i];
"""

MODEL_LATEX = r"""\begin{aligned}
\min\quad & \sum_{i\in W} f_i\,y_i + \sum_{i\in W}\sum_{j\in C} c_{ij}\,x_{ij} \\
\text{s.t.}\quad & \sum_{i\in W} x_{ij} = 1 && \forall j\in C \quad\text{(assign)} \\
& \sum_{j\in C} d_j\,x_{ij} \le \mathrm{cap}_i\,y_i && \forall i\in W \quad\text{(capacity)} \\
& x_{ij} \le y_i && \forall (i,j)\in W\times C \quad\text{(link)} \\
& x_{ij} \ge 0,\quad y_i\in\{0,1\}
\end{aligned}"""


class OrlibError(ValueError):
    pass


@dataclass
class CapInstance:
    m: int
    n: int
    capacity: List[float]
    fixed: List[float]
    demand: List[float]
    cost: List[List[float]]  # cost[i][j]
    placeholders: int = 0
    capacity_value: Optional[float] = None
    ignored_lines: int = 0
    notes: List[str] = field(default_factory=list)


def _is_data_token(token: str) -> bool:
    return bool(_NUMBER.match(token)) or token.lower() == PLACEHOLDER


def _data_block(text: str) -> tuple:
    """Return (tokens, leading_text) for the trailing block of purely numeric lines."""
    lines = text.splitlines()
    start = len(lines)
    for index in range(len(lines) - 1, -1, -1):
        tokens = lines[index].split()
        if tokens and not all(_is_data_token(t) for t in tokens):
            break
        start = index
    tokens = [t for line in lines[start:] for t in line.split()]
    return tokens, "\n".join(lines[:start])


def _expected_tokens(m: int, n: int) -> int:
    return 2 + 2 * m + n * (1 + m)


def looks_like_cap(text: str) -> bool:
    tokens, _ = _data_block(text or "")
    if len(tokens) < MIN_TOKENS or not (tokens[0].isdigit() and tokens[1].isdigit()):
        return False
    m, n = int(tokens[0]), int(tokens[1])
    return m > 0 and n > 0 and len(tokens) == _expected_tokens(m, n)


def read_cap(text: str, capacity: Optional[float] = None) -> CapInstance:
    tokens, leading = _data_block(text or "")
    if len(tokens) < 2 or not (tokens[0].isdigit() and tokens[1].isdigit()):
        raise OrlibError("An OR-Library capacitated warehouse file starts with two integers: warehouses m and customers n.")
    m, n = int(tokens[0]), int(tokens[1])
    expected = _expected_tokens(m, n)
    if len(tokens) != expected:
        raise OrlibError(f"Expected {expected:,} numbers for m={m}, n={n} (2 + 2m + n(1+m)) but found {len(tokens):,}.")

    if capacity is None:
        found = _DIRECTIVE.search(leading)
        if found:
            capacity = float(found.group(1).replace(",", ""))

    p = 2
    caps: List[float] = []
    fixed: List[float] = []
    placeholders = 0
    for _ in range(m):
        raw = tokens[p]
        if raw.lower() == PLACEHOLDER:
            placeholders += 1
            caps.append(capacity if capacity is not None else DEFAULT_CAPACITY)
        else:
            caps.append(float(raw))
        fixed.append(_num(tokens[p + 1]))
        p += 2
    demand: List[float] = []
    cost = [[0.0] * n for _ in range(m)]
    for j in range(n):
        demand.append(_num(tokens[p]))
        p += 1
        for i in range(m):
            cost[i][j] = _num(tokens[p + i])
        p += m

    notes = [f"OR-Library capacitated warehouse location: {m} warehouses, {n} customers."]
    if placeholders:
        used = capacity if capacity is not None else DEFAULT_CAPACITY
        source = "as stated in your text" if capacity is not None else (
            "by default — put 'capacity = N' above the data to use another value")
        notes.append(f"Replaced {placeholders} 'capacity' placeholders with {used:g} {source}.")
    ignored = len([line for line in leading.splitlines() if line.strip()])
    if ignored:
        notes.append(f"Ignored {ignored} line(s) of text above the numeric data.")
    return CapInstance(m, n, caps, fixed, demand, cost, placeholders, capacity, ignored, notes)


def _num(token: str) -> float:
    if token.lower() == PLACEHOLDER:
        raise OrlibError("The word 'capacity' may only appear in a warehouse line, before its fixed cost.")
    return float(token)


def build_spec(inst: CapInstance, name: str = "Capacitated warehouse location") -> ModelSpec:
    W = range(1, inst.m + 1)
    C = range(1, inst.n + 1)
    y = {i: f"y[{i}]" for i in W}
    x = {(i, j): f"x[{i},{j}]" for i in W for j in C}

    variables = [VariableSpec(y[i], "binary", 0.0, 1.0, uid=f"vy{i}") for i in W]
    variables += [VariableSpec(x[i, j], "continuous", 0.0, None, uid=f"vx{i}_{j}") for i in W for j in C]

    objective: Dict[str, float] = {y[i]: inst.fixed[i - 1] for i in W}
    for i in W:
        row = inst.cost[i - 1]
        for j in C:
            objective[x[i, j]] = row[j - 1]

    constraints: List[ConstraintSpec] = []
    for j in C:
        constraints.append(ConstraintSpec(f"assign[{j}]", LinearExpression({x[i, j]: 1.0 for i in W}), "=", 1.0, uid=f"ca{j}"))
    for i in W:
        coeffs = {x[i, j]: inst.demand[j - 1] for j in C}
        coeffs[y[i]] = -inst.capacity[i - 1]
        constraints.append(ConstraintSpec(f"capacity[{i}]", LinearExpression(coeffs), "<=", 0.0, uid=f"cc{i}"))
    for i in W:
        for j in C:
            constraints.append(ConstraintSpec(f"link[{i},{j}]", LinearExpression({x[i, j]: 1.0, y[i]: -1.0}), "<=", 0.0,
                                              uid=f"cl{i}_{j}"))

    spec = ModelSpec(
        name=name,
        variables=variables,
        objective=ObjectiveSpec("minimize", LinearExpression(objective), "cost"),
        constraints=constraints,
        source_syntax="orlib",
        source_text=MODEL_TEXT,
        metadata={"orlib_format": "cap", "warehouses": str(inst.m), "customers": str(inst.n)},
    )
    return spec.validate()


def indexed_info(inst: CapInstance) -> Dict[str, Any]:
    """Sets/params/indexed-variable summary in the shape the AMPL preview expects."""
    W = list(range(1, inst.m + 1))
    C = list(range(1, inst.n + 1))
    return {
        "sets": {"W": W, "C": C},
        "params": {
            "f": {"index_sets": ["W"], "values": {(i,): inst.fixed[i - 1] for i in W}, "default": None},
            "cap": {"index_sets": ["W"], "values": {(i,): inst.capacity[i - 1] for i in W}, "default": None},
            "d": {"index_sets": ["C"], "values": {(j,): inst.demand[j - 1] for j in C}, "default": None},
        },
        "indexed": {
            "y": {"sets": ["W"], "count": inst.m, "domain": "binary"},
            "x": {"sets": ["W", "C"], "count": inst.m * inst.n, "domain": "continuous"},
        },
        "model": MODEL_TEXT,
        "latex": MODEL_LATEX,
        "families": [
            {"name": "assign", "over": "j ∈ C", "rows": inst.n},
            {"name": "capacity", "over": "i ∈ W", "rows": inst.m},
            {"name": "link", "over": "(i, j) ∈ W × C", "rows": inst.m * inst.n},
        ],
        "placeholders": inst.placeholders,
        "capacity": inst.capacity_value if inst.capacity_value is not None else (
            DEFAULT_CAPACITY if inst.placeholders else None),
    }
