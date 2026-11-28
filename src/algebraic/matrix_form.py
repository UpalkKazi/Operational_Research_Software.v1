"""
Matrix form of a linear (or mixed-integer linear) model.

A :class:`MatrixForm` holds the data of

    min or max   cᵀx + c₀
    s.t.         row i:  aᵢᵀx  (≤ | ≥ | = | two-sided)  bᵢ
                 lⱼ ≤ xⱼ ≤ uⱼ,  some xⱼ integer

with every number exact (:class:`fractions.Fraction`) and ``A`` stored by
rows as sparse dicts ``{column: coefficient}``.  The same class holds the
model as stated, its canonical form and its standard form, so every view is
built, rendered and exported the same way.

Two builders produce one:

* :func:`from_pulp` reads the ``pulp.LpProblem`` that ``ModelGenerator`` and
  the MPS loader build.
* :func:`from_rows` takes rows written the way a person writes them
  (variables on both sides, the same variable twice, constants on the left)
  and tidies them, logging each tidying step.  Later phases (indexed forms,
  logical statements) produce rows through this entry point.
"""

import re
from copy import deepcopy
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

from .numbers import Number, fmt_number, to_fraction, to_optional_fraction
from .steps import Step

SENSES = ("<=", ">=", "=", "range")
VAR_TYPES = ("continuous", "integer", "binary")

SparseRow = Dict[int, Fraction]


# ---------------------------------------------------------------------------
#  Variable names in LaTeX
# ---------------------------------------------------------------------------

_TEXT_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "_": r"\_",
    "^": r"\^{}",
    "#": r"\#",
    "$": r"\$",
    "%": r"\%",
    "&": r"\&",
    "~": r"\~{}",
}


def latex_text(text: str) -> str:
    """Escape *text* for use inside ``\\text{...}``."""
    return "".join(_TEXT_ESCAPES.get(ch, ch) for ch in text)


def latex_name(name: str) -> str:
    """
    Turn a variable name into LaTeX: ``x1 -> x_{1}``, ``x_T -> x_{T}``,
    ``ship_(0,_1) -> \\mathrm{ship}_{0,1}``; anything else is set as text.
    """
    m = re.match(r"^([A-Za-z]+)(.*)$", name)
    if m:
        base, rest = m.group(1), m.group(2)
        rest = rest.replace("(", "").replace(")", "")
        rest = re.sub(r",_", ",", rest).strip("_").replace("_", ",")
        if re.fullmatch(r"[A-Za-z0-9,]*", rest):
            if len(base) > 1 and rest == "":
                return (
                    f"\\mathrm{{{base}}}" if len(base) <= 12 else latex_text_name(name)
                )
            base_tex = base if len(base) == 1 else f"\\mathrm{{{base}}}"
            return f"{base_tex}_{{{rest}}}" if rest else base_tex
    return latex_text_name(name)


def latex_text_name(name: str) -> str:
    return f"\\text{{{latex_text(name)}}}"


# ---------------------------------------------------------------------------
#  The matrix form
# ---------------------------------------------------------------------------


@dataclass
class MatrixForm:
    """Exact matrix data of a linear model (see module docstring)."""

    name: str
    sense: str  # "min" | "max"
    variables: List[str]
    c: List[Fraction]
    rows: List[SparseRow]
    row_names: List[str]
    row_senses: List[str]
    b: List[Fraction]
    lb: List[Optional[Fraction]]
    ub: List[Optional[Fraction]]
    var_types: List[str]
    c0: Fraction = Fraction(0)
    #: lower limit of each two-sided row (``None`` for one-sided rows); ``b``
    #: then holds the upper limit.
    b_low: List[Optional[Fraction]] = field(default_factory=list)
    var_latex: List[str] = field(default_factory=list)
    #: "structural", "slack" or "surplus" for every column
    col_roles: List[str] = field(default_factory=list)
    #: "stated", "canonical" or "standard"
    kind: str = "stated"
    notes: List[str] = field(default_factory=list)
    #: tidying steps taken while reading the model
    tidy_steps: List[Step] = field(default_factory=list)

    def __post_init__(self):
        if not self.b_low:
            self.b_low = [None] * len(self.rows)
        if not self.var_latex:
            self.var_latex = [latex_name(v) for v in self.variables]
        if not self.col_roles:
            self.col_roles = ["structural"] * len(self.variables)
        self.validate()

    # -- shape -------------------------------------------------------------
    @property
    def m(self) -> int:
        return len(self.rows)

    @property
    def n(self) -> int:
        return len(self.variables)

    @property
    def nnz(self) -> int:
        return sum(len(r) for r in self.rows)

    @property
    def density(self) -> float:
        cells = self.m * self.n
        return self.nnz / cells if cells else 0.0

    @property
    def integer_columns(self) -> List[int]:
        return [j for j, t in enumerate(self.var_types) if t in ("integer", "binary")]

    @property
    def integer_names(self) -> List[str]:
        return [self.variables[j] for j in self.integer_columns]

    @property
    def is_mip(self) -> bool:
        return bool(self.integer_columns)

    def validate(self) -> None:
        n, m = self.n, self.m
        if self.sense not in ("min", "max"):
            raise ValueError(f"sense must be 'min' or 'max', got {self.sense!r}")
        for label, seq, size in (
            ("c", self.c, n),
            ("lb", self.lb, n),
            ("ub", self.ub, n),
            ("var_types", self.var_types, n),
            ("var_latex", self.var_latex, n),
            ("col_roles", self.col_roles, n),
            ("row_names", self.row_names, m),
            ("row_senses", self.row_senses, m),
            ("b", self.b, m),
            ("b_low", self.b_low, m),
        ):
            if len(seq) != size:
                raise ValueError(f"{label} has length {len(seq)}, expected {size}")
        for s in self.row_senses:
            if s not in SENSES:
                raise ValueError(f"unknown row sense {s!r}")
        for i, s in enumerate(self.row_senses):
            if (s == "range") != (self.b_low[i] is not None):
                raise ValueError(
                    f"row {self.row_names[i]}: b_low must be set only on ranges"
                )

    def copy(self) -> "MatrixForm":
        return deepcopy(self)

    # -- dense / numeric views --------------------------------------------
    def dense(self) -> List[List[Fraction]]:
        """``A`` as a dense list of exact rows (only sensible for small models)."""
        out = [[Fraction(0)] * self.n for _ in range(self.m)]
        for i, row in enumerate(self.rows):
            for j, a in row.items():
                out[i][j] = a
        return out

    def coo(self) -> Tuple[List[int], List[int], List[Fraction]]:
        ri: List[int] = []
        ci: List[int] = []
        vals: List[Fraction] = []
        for i, row in enumerate(self.rows):
            for j in sorted(row):
                ri.append(i)
                ci.append(j)
                vals.append(row[j])
        return ri, ci, vals

    def to_scipy(self):
        """``A`` as a ``scipy.sparse.csr_matrix`` of floats."""
        from scipy.sparse import csr_matrix

        ri, ci, vals = self.coo()
        return csr_matrix(
            ([float(v) for v in vals], (ri, ci)), shape=(self.m, self.n), dtype=float
        )

    def to_numpy(self):
        """``A`` as a dense float ``numpy`` array."""
        return self.to_scipy().toarray()

    def row_limits(self) -> Tuple[List[float], List[float]]:
        """Float lower/upper limits of every row, for a solver."""
        inf = float("inf")
        lo: List[float] = []
        hi: List[float] = []
        for s, bi, bl in zip(self.row_senses, self.b, self.b_low):
            if s == "<=":
                lo.append(-inf)
                hi.append(float(bi))
            elif s == ">=":
                lo.append(float(bi))
                hi.append(inf)
            elif s == "=":
                lo.append(float(bi))
                hi.append(float(bi))
            else:
                lo.append(float(bl))
                hi.append(float(bi))
        return lo, hi

    def var_index(self, name: str) -> int:
        return self.variables.index(name)

    def row_index(self, name: str) -> int:
        return self.row_names.index(name)

    def row_dense(self, i: int) -> List[Fraction]:
        out = [Fraction(0)] * self.n
        for j, a in self.rows[i].items():
            out[j] = a
        return out

    def evaluate_row(self, i: int, x: Sequence[Number]) -> Fraction:
        return sum(
            (a * to_fraction(x[j]) for j, a in self.rows[i].items()), Fraction(0)
        )


# ---------------------------------------------------------------------------
#  Builder 1: rows as a person writes them
# ---------------------------------------------------------------------------

Term = Union[Number, Tuple[Number, str]]


@dataclass
class VarSpec:
    """A variable for :func:`from_rows`; ``None`` bounds mean unbounded."""

    name: str
    lb: Optional[Number] = 0
    ub: Optional[Number] = None
    type: str = "continuous"


@dataclass
class RawRow:
    """
    One row as written: ``lhs  sense  rhs``.

    ``lhs`` and ``rhs`` are lists of terms; a term is a number (a constant)
    or a ``(coefficient, variable_name)`` pair.  For ``sense == "range"`` the
    row is ``low <= lhs <= rhs`` and ``low``/``rhs`` must be constants.
    """

    name: str
    lhs: Sequence[Term]
    sense: str
    rhs: Sequence[Term] = ()
    low: Optional[Number] = None


def _split_terms(
    terms: Iterable[Term],
) -> Tuple[List[Tuple[str, Fraction]], Fraction]:
    var_terms: List[Tuple[str, Fraction]] = []
    const = Fraction(0)
    for t in terms:
        if isinstance(t, tuple):
            coef, var = t
            var_terms.append((var, to_fraction(coef)))
        else:
            const += to_fraction(t)
    return var_terms, const


def _signed(coef: Fraction, var: str) -> str:
    if coef == 1:
        return var
    if coef == -1:
        return f"-{var}"
    return f"{fmt_number(coef)}·{var}"


def tidy_row(
    row: RawRow, var_pos: Dict[str, int]
) -> Tuple[SparseRow, str, Fraction, Optional[Fraction], List[Step]]:
    """
    Bring a row to the form ``aᵀx (sense) b`` with every variable once on the
    left and every constant on the right.  Returns the sparse row, its sense,
    ``b``, ``b_low`` and the tidying steps.
    """
    if row.sense not in SENSES:
        raise ValueError(f"row {row.name}: unknown sense {row.sense!r}")
    steps: List[Step] = []
    lhs_vars, lhs_const = _split_terms(row.lhs)
    rhs_vars, rhs_const = _split_terms(row.rhs)
    if row.sense == "range" and rhs_vars:
        raise ValueError(f"row {row.name}: a two-sided row needs constant limits")

    if rhs_vars:
        moved = ", ".join(_signed(c, v) for v, c in rhs_vars)
        steps.append(
            Step(
                "tidy_both_sides",
                f"row {row.name}",
                f"moved {moved} from the right side to the left, changing sign",
            )
        )
    for side, terms in (("left", lhs_vars), ("right", rhs_vars)):
        seen: Dict[str, List[Fraction]] = {}
        for v, c in terms:
            seen.setdefault(v, []).append(c)
        for v, coefs in seen.items():
            if len(coefs) > 1:
                total = sum(coefs, Fraction(0))
                listed = " and ".join(fmt_number(c) for c in coefs)
                steps.append(
                    Step(
                        "tidy_repeated",
                        f"row {row.name}",
                        f"{v} appears {len(coefs)} times on the {side} side; "
                        f"coefficients {listed} combined into {fmt_number(total)}",
                    )
                )

    coefs: Dict[str, Fraction] = {}
    for v, c in lhs_vars:
        coefs[v] = coefs.get(v, Fraction(0)) + c
    for v, c in rhs_vars:
        coefs[v] = coefs.get(v, Fraction(0)) - c

    if row.sense == "range":
        if row.low is None:
            raise ValueError(f"row {row.name}: a two-sided row needs 'low'")
        b = rhs_const - lhs_const
        b_low: Optional[Fraction] = to_fraction(row.low) - lhs_const
    else:
        b = rhs_const - lhs_const
        b_low = None
    if lhs_const != 0:
        if row.sense == "range":
            effect = (
                f"constant {fmt_number(lhs_const)} moved off the left side: limits become "
                f"{fmt_number(b_low)} and {fmt_number(b)}"
            )
        else:
            effect = (
                f"constant {fmt_number(lhs_const)} moved to the right side: "
                f"b = {fmt_number(rhs_const)} − ({fmt_number(lhs_const)}) = {fmt_number(b)}"
            )
        steps.append(Step("tidy_constant", f"row {row.name}", effect))

    sparse: SparseRow = {}
    for v, c in coefs.items():
        if v not in var_pos:
            raise ValueError(f"row {row.name}: unknown variable {v!r}")
        if c == 0:
            steps.append(
                Step(
                    "tidy_zero",
                    f"row {row.name}",
                    f"the coefficients of {v} add up to 0, so {v} drops out of the row",
                )
            )
            continue
        sparse[var_pos[v]] = c
    return sparse, row.sense, b, b_low, steps


def from_rows(
    variables: Sequence[VarSpec],
    objective: Sequence[Term],
    rows: Sequence[RawRow],
    sense: str = "min",
    name: str = "model",
) -> MatrixForm:
    """Build a :class:`MatrixForm` from rows written the way a person writes them."""
    sense = _norm_sense(sense)
    names = [v.name for v in variables]
    if len(set(names)) != len(names):
        raise ValueError("variable names must be unique")
    var_pos = {v: j for j, v in enumerate(names)}

    steps: List[Step] = []
    obj_vars, c0 = _split_terms(objective)
    c = [Fraction(0)] * len(names)
    seen_obj: Dict[str, int] = {}
    for v, coef in obj_vars:
        if v not in var_pos:
            raise ValueError(f"objective: unknown variable {v!r}")
        c[var_pos[v]] += coef
        seen_obj[v] = seen_obj.get(v, 0) + 1
    for v, count in seen_obj.items():
        if count > 1:
            steps.append(
                Step(
                    "tidy_repeated",
                    "objective",
                    f"{v} appears {count} times; its coefficients are added into "
                    f"{fmt_number(c[var_pos[v]])}",
                )
            )

    sparse_rows: List[SparseRow] = []
    senses: List[str] = []
    b: List[Fraction] = []
    b_low: List[Optional[Fraction]] = []
    for r in rows:
        sparse, s, bi, bl, row_steps = tidy_row(r, var_pos)
        sparse_rows.append(sparse)
        senses.append(s)
        b.append(bi)
        b_low.append(bl)
        steps.extend(row_steps)

    types = []
    for v in variables:
        if v.type not in VAR_TYPES:
            raise ValueError(f"variable {v.name}: unknown type {v.type!r}")
        types.append(v.type)
    lb = [to_optional_fraction(v.lb) for v in variables]
    ub = [to_optional_fraction(v.ub) for v in variables]
    for j, t in enumerate(types):
        if t == "binary":
            lb[j], ub[j] = Fraction(0), Fraction(1)

    return MatrixForm(
        name=name,
        sense=sense,
        variables=names,
        c=c,
        c0=c0,
        rows=sparse_rows,
        row_names=[r.name for r in rows],
        row_senses=senses,
        b=b,
        b_low=b_low,
        lb=lb,
        ub=ub,
        var_types=types,
        tidy_steps=steps,
    )


def _norm_sense(sense: str) -> str:
    s = str(sense).strip().lower()
    if s in ("min", "minimize", "minimise"):
        return "min"
    if s in ("max", "maximize", "maximise"):
        return "max"
    raise ValueError(f"unknown objective sense {sense!r}")


# ---------------------------------------------------------------------------
#  Builder 2: a PuLP model
# ---------------------------------------------------------------------------


def from_pulp(prob, variable_order: Optional[Sequence[str]] = None) -> MatrixForm:
    """
    Read a ``pulp.LpProblem`` into a :class:`MatrixForm`.

    Columns follow *variable_order* when given (the MPS column order, say),
    then the order in which variables first appear in the objective and the
    rows.  PuLP's own ``variables()`` sorts by name, which would put ``x_C``
    before ``x_T``; first appearance keeps the model as it was written.
    """
    import pulp

    by_name: Dict[str, object] = {}

    def _add(var) -> None:
        if var.name not in by_name:
            by_name[var.name] = var

    if variable_order:
        lookup = {v.name: v for v in prob.variables()}
        for vname in variable_order:
            if vname in lookup:
                _add(lookup[vname])
    objective = prob.objective
    if objective is not None:
        for var in objective.keys():
            _add(var)
    for con in prob.constraints.values():
        for var in con.keys():
            _add(var)
    for var in prob.variables():
        _add(var)

    names = list(by_name)
    pos = {v: j for j, v in enumerate(names)}

    c = [Fraction(0)] * len(names)
    c0 = Fraction(0)
    if objective is not None:
        for var, coef in objective.items():
            c[pos[var.name]] += to_fraction(coef)
        c0 = to_fraction(objective.constant or 0)

    steps: List[Step] = []
    rows: List[SparseRow] = []
    row_names: List[str] = []
    senses: List[str] = []
    b: List[Fraction] = []
    sense_map = {
        pulp.LpConstraintLE: "<=",
        pulp.LpConstraintGE: ">=",
        pulp.LpConstraintEQ: "=",
    }
    for cname, con in prob.constraints.items():
        row: SparseRow = {}
        for var, coef in con.items():
            a = to_fraction(coef)
            if a == 0:
                steps.append(
                    Step(
                        "tidy_zero",
                        f"row {cname}",
                        f"{var.name} has coefficient 0 and is dropped from the row",
                    )
                )
                continue
            row[pos[var.name]] = a
        rows.append(row)
        row_names.append(cname)
        senses.append(sense_map[con.sense])
        b.append(-to_fraction(con.constant or 0))

    if rows:
        steps.insert(
            0,
            Step(
                "tidy_read",
                f"{len(rows)} rows",
                "PuLP already gathers every variable on the left side with one coefficient "
                "and keeps the constant there too, so each right side is b = −(that constant)",
            ),
        )

    lb: List[Optional[Fraction]] = []
    ub: List[Optional[Fraction]] = []
    types: List[str] = []
    for vname in names:
        var = by_name[vname]
        lo = to_optional_fraction(var.lowBound)
        hi = to_optional_fraction(var.upBound)
        if var.cat == pulp.LpInteger:
            vtype = "binary" if lo == 0 and hi == 1 else "integer"
        else:
            vtype = "continuous"
        lb.append(lo)
        ub.append(hi)
        types.append(vtype)

    notes = list(getattr(prob, "_or_notes", []) or [])
    sense = "max" if prob.sense == pulp.LpMaximize else "min"
    return MatrixForm(
        name=prob.name or "model",
        sense=sense,
        variables=names,
        c=c,
        c0=c0,
        rows=rows,
        row_names=row_names,
        row_senses=senses,
        b=b,
        lb=lb,
        ub=ub,
        var_types=types,
        notes=notes,
        tidy_steps=steps,
    )
