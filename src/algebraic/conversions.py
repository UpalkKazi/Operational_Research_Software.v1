"""
Conversions between the stated model, its canonical form and its standard form.

* **Canonical form** keeps the objective sense and writes every row as ``≤``:
  ``max|min cᵀx + c₀  s.t.  Ax ≤ b,  x ≥ 0``.
* **Standard form**: ``min cᵀx + c₀  s.t.  Ax = b,  x ≥ 0,  b ≥ 0``.

Both are built straight from the stated model (the standard form does not
pass through the canonical one, so an equality row stays one row).  Every
applied rule is logged as a :class:`~src.algebraic.steps.Step`, and a
:class:`VariableMap` maps a solution of the converted model back to the
original variables.

Upper bounds are either turned into rows (``x' ≤ u`` gets its own row and
slack; the textbook convention) or kept as bounds on the variable; textbooks
differ, so it is a setting: ``upper_bounds="rows" | "bounds"``.
"""

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Tuple, Union

from .latex import expr_latex, expr_text, latex_number
from .matrix_form import MatrixForm, SparseRow
from .numbers import Number, fmt_number, to_fraction
from .steps import Step

UPPER_BOUND_MODES = ("rows", "bounds")
_FLIP = {"<=": ">=", ">=": "<=", "=": "="}
_SENSE_TEXT = {"<=": "≤", ">=": "≥", "=": "="}
_SENSE_TEX = {"<=": "\\le", ">=": "\\ge", "=": "="}
_LIST_LIMIT = 5  # rows named in one step before "and N more"


@dataclass
class VariableMap:
    """
    ``x_j = offset_j + Σ coef · y_k`` for every original variable ``x_j``,
    where ``y`` are the columns of the converted model.  The original
    objective value is ``objective_sign × (converted objective value)``.
    """

    original: List[str]
    columns: List[str]
    offset: List[Fraction]
    terms: List[List[Tuple[int, Fraction]]]
    objective_sign: int = 1
    original_latex: List[str] = field(default_factory=list)
    column_latex: List[str] = field(default_factory=list)

    def recover(
        self, y: Union[Sequence[Number], Dict[str, Number]]
    ) -> Dict[str, Union[Fraction, float]]:
        """Values of the original variables from a converted-model solution."""
        if isinstance(y, dict):
            y = [y.get(name, 0) for name in self.columns]
        exact = all(isinstance(v, (int, Fraction)) for v in y)
        out: Dict[str, Union[Fraction, float]] = {}
        for j, name in enumerate(self.original):
            if exact:
                val = self.offset[j] + sum(
                    (coef * to_fraction(y[k]) for k, coef in self.terms[j]), Fraction(0)
                )
            else:
                val = float(self.offset[j]) + sum(
                    float(coef) * float(y[k]) for k, coef in self.terms[j]
                )
            out[name] = val
        return out

    def original_objective(self, converted_value: Number) -> Number:
        return self.objective_sign * converted_value

    def expression_text(self, j: int) -> str:
        row: SparseRow = {k: coef for k, coef in self.terms[j]}
        body = expr_text(row, self.columns, max_terms=4)
        off = self.offset[j]
        if off != 0:
            body = (
                f"{body} + {fmt_number(off)}"
                if off > 0
                else f"{body} − {fmt_number(-off)}"
            )
        return f"{self.original[j]} = {body}"

    def expression_latex(self, j: int) -> str:
        row: SparseRow = {k: coef for k, coef in self.terms[j]}
        body = expr_latex(row, self.column_latex, max_terms=4)
        off = self.offset[j]
        if off != 0:
            body = (
                f"{body} + {latex_number(off)}"
                if off > 0
                else f"{body} - {latex_number(-off)}"
            )
        return f"{self.original_latex[j]} = {body}"

    def is_identity(self, j: int) -> bool:
        return (
            self.offset[j] == 0 and len(self.terms[j]) == 1 and self.terms[j][0][1] == 1
        )


@dataclass
class Conversion:
    """A converted model with its step log and the map back."""

    source: MatrixForm
    result: MatrixForm
    steps: List[Step]
    mapping: VariableMap
    upper_bounds: str
    #: for each row of ``result``: where it came from, in words
    row_origin: List[str]


def _unique(base: str, used: set) -> str:
    name = base
    k = 2
    while name in used:
        name = f"{base}_{k}"
        k += 1
    used.add(name)
    return name


def _rows_list(changes: List[str], total: int) -> str:
    shown = ", ".join(changes[:_LIST_LIMIT])
    if total > _LIST_LIMIT:
        shown += f" and {total - _LIST_LIMIT} more"
    return shown


def _convert(mf: MatrixForm, target: str, upper_bounds: str) -> Conversion:
    if upper_bounds not in UPPER_BOUND_MODES:
        raise ValueError(f"upper_bounds must be one of {UPPER_BOUND_MODES}")
    steps: List[Step] = []

    # -- objective sense ---------------------------------------------------
    c = list(mf.c)
    c0 = mf.c0
    sense = mf.sense
    sign = 1
    if target == "standard" and sense == "max":
        sign = -1
        c = [-v for v in c]
        c0 = -c0
        sense = "min"
        steps.append(
            Step(
                "max_to_min",
                "objective",
                "maximizing cᵀx is the same as minimizing (−c)ᵀx: every objective "
                "coefficient changes sign, and the optimal value is negated back at the end",
                "\\max\\ c^\\top x = -\\min\\ (-c)^\\top x",
            )
        )

    # -- columns: make every variable ≥ 0 ------------------------------------
    col_rows: List[List[Tuple[int, Fraction]]] = [[] for _ in range(mf.n)]
    for i, row in enumerate(mf.rows):
        for j, a in row.items():
            col_rows[j].append((i, a))

    used = set(mf.variables)
    names: List[str] = []
    texs: List[str] = []
    new_c: List[Fraction] = []
    types: List[str] = []
    col_ub: List[Optional[Fraction]] = []
    subst: List[List[Tuple[int, Fraction]]] = []
    offset: List[Fraction] = []
    b = list(mf.b)
    b_low = list(mf.b_low)
    pending_ub: List[Tuple[int, Fraction, str]] = []  # (column, bound, why)

    def _new_col(name: str, tex: str, cost: Fraction, vtype: str) -> int:
        names.append(name)
        texs.append(tex)
        new_c.append(cost)
        types.append(vtype)
        col_ub.append(None)
        return len(names) - 1

    def _shift_rows(j: int, amount: Fraction) -> List[str]:
        changes = []
        for i, a in col_rows[j]:
            old = b[i]
            b[i] = b[i] - a * amount
            if b_low[i] is not None:
                b_low[i] = b_low[i] - a * amount
            changes.append(
                f"{mf.row_names[i]} ({fmt_number(old)} → {fmt_number(b[i])})"
            )
        return changes

    for j, v in enumerate(mf.variables):
        lo, hi, tex, vtype, cj = (
            mf.lb[j],
            mf.ub[j],
            mf.var_latex[j],
            mf.var_types[j],
            c[j],
        )
        bound: Optional[Fraction] = None
        if lo is not None and lo == 0:
            k = _new_col(v, tex, cj, vtype)
            subst.append([(k, Fraction(1))])
            offset.append(Fraction(0))
            bound = hi
        elif lo is not None:
            name = _unique(f"{v}'", used)
            k = _new_col(name, f"{tex}'", cj, vtype)
            subst.append([(k, Fraction(1))])
            offset.append(lo)
            changes = _shift_rows(j, lo)
            const = cj * lo
            c0 += const
            bound = None if hi is None else hi - lo
            where = (
                f"right sides change: {_rows_list(changes, len(changes))}"
                if changes
                else "no row contains it"
            )
            steps.append(
                Step(
                    "lower_shift",
                    f"variable {v}",
                    f"{v} ≥ {fmt_number(lo)}, so {v} = {name} + {fmt_number(lo)} with {name} ≥ 0; "
                    f"each row loses (coefficient × {fmt_number(lo)}) from its right side "
                    f"({where}); the objective gains the constant {fmt_number(const)}",
                    f"{tex} = {tex}' + {latex_number(lo)}",
                )
            )
            if vtype != "continuous" and lo.denominator != 1:
                types[k] = "continuous"
                steps.append(
                    Step(
                        "integer_note",
                        f"variable {v}",
                        f"the shift {fmt_number(lo)} is not a whole number, so {name} is not "
                        f"integer even though {v} is; integrality of {v} is lost in this form",
                    )
                )
        elif hi is not None:
            name = _unique(f"{v}'", used)
            k = _new_col(name, f"{tex}'", -cj, vtype)
            subst.append([(k, Fraction(-1))])
            offset.append(hi)
            if hi == 0:
                steps.append(
                    Step(
                        "nonpositive",
                        f"variable {v}",
                        f"{v} ≤ 0, so {v} = −{name} with {name} ≥ 0; the column of {v} "
                        "changes sign in every row and in the objective",
                        f"{tex} = -{tex}'",
                    )
                )
            else:
                changes = _shift_rows(j, hi)
                const = cj * hi
                c0 += const
                steps.append(
                    Step(
                        "upper_only",
                        f"variable {v}",
                        f"{v} ≤ {fmt_number(hi)} with no lower bound, so {v} = {fmt_number(hi)} "
                        f"− {name} with {name} ≥ 0; the column changes sign, right sides change "
                        f"({_rows_list(changes, len(changes)) or 'none'}) and the objective "
                        f"gains the constant {fmt_number(const)}",
                        f"{tex} = {latex_number(hi)} - {tex}'",
                    )
                )
            if vtype != "continuous" and hi.denominator != 1:
                types[k] = "continuous"
        else:
            pos_name = _unique(f"{v}+", used)
            neg_name = _unique(f"{v}-", used)
            kp = _new_col(pos_name, f"{tex}^{{+}}", cj, vtype)
            kn = _new_col(neg_name, f"{tex}^{{-}}", -cj, vtype)
            subst.append([(kp, Fraction(1)), (kn, Fraction(-1))])
            offset.append(Fraction(0))
            steps.append(
                Step(
                    "free_split",
                    f"variable {v}",
                    f"{v} has no bounds, so {v} = {pos_name} − {neg_name} with both ≥ 0; "
                    f"its column appears twice, the second time with every sign flipped",
                    f"{tex} = {tex}^{{+}} - {tex}^{{-}}",
                )
            )
        if bound is not None:
            k = subst[-1][0][0]
            why = ""
            if names[k] != v:
                why = (
                    f" ({v} ≤ {fmt_number(hi)} and {v} = {names[k]} + {fmt_number(lo)}, "
                    f"so {names[k]} ≤ {fmt_number(hi)} − {fmt_number(lo)})"
                )
            pending_ub.append((k, bound, why))

    # -- rows after the substitution ------------------------------------------
    rows: List[SparseRow] = []
    for row in mf.rows:
        new_row: SparseRow = {}
        for j, a in row.items():
            for k, s in subst[j]:
                val = new_row.get(k, Fraction(0)) + a * s
                if val == 0:
                    new_row.pop(k, None)
                else:
                    new_row[k] = val
        rows.append(new_row)
    row_names = list(mf.row_names)
    senses = list(mf.row_senses)
    origin = [f"row {r}" for r in mf.row_names]
    used_rows = set(row_names)

    # -- upper bounds ----------------------------------------------------------
    for k, bound, derived in pending_ub:
        col = names[k]
        if upper_bounds == "rows":
            rname = _unique(f"ub_{col}", used_rows)
            rows.append({k: Fraction(1)})
            row_names.append(rname)
            senses.append("<=")
            b.append(bound)
            b_low.append(None)
            origin.append(f"upper bound of {col}")
            steps.append(
                Step(
                    "upper_bound_row",
                    f"variable {col}",
                    f"{col} ≤ {fmt_number(bound)}{derived} becomes its own row {rname}",
                    f"{texs[k]} \\le {latex_number(bound)}",
                )
            )
        else:
            col_ub[k] = bound
            steps.append(
                Step(
                    "upper_bound_kept",
                    f"variable {col}",
                    f"{col} ≤ {fmt_number(bound)}{derived} is kept as a bound on the "
                    "variable, not a row",
                    f"0 \\le {texs[k]} \\le {latex_number(bound)}",
                )
            )

    # -- rows: senses and right sides ---------------------------------------------
    out_rows: List[SparseRow] = []
    out_names: List[str] = []
    out_senses: List[str] = []
    out_b: List[Fraction] = []
    out_origin: List[str] = []

    def _emit(row: SparseRow, name: str, s: str, rhs: Fraction, why: str) -> None:
        out_rows.append(row)
        out_names.append(name)
        out_senses.append(s)
        out_b.append(rhs)
        out_origin.append(why)

    def _neg(row: SparseRow) -> SparseRow:
        return {k: -a for k, a in row.items()}

    def _row_tex(row: SparseRow, s: str, rhs: Fraction) -> str:
        return f"{expr_latex(row, texs)} {_SENSE_TEX[s]} {latex_number(rhs)}"

    def _row_txt(row: SparseRow, s: str, rhs: Fraction) -> str:
        return f"{expr_text(row, names)} {_SENSE_TEXT[s]} {fmt_number(rhs)}"

    for i, row in enumerate(rows):
        name, s, rhs, why = row_names[i], senses[i], b[i], origin[i]
        pieces: List[Tuple[SparseRow, str, str, Fraction, str]] = []
        if s == "range":
            lo_name = _unique(f"{name}_lo", used_rows)
            up_name = _unique(f"{name}_up", used_rows)
            steps.append(
                Step(
                    "range_split",
                    f"row {name}",
                    f"{fmt_number(b_low[i])} ≤ aᵀx ≤ {fmt_number(rhs)} becomes two rows: "
                    f"{up_name} (aᵀx ≤ {fmt_number(rhs)}) and {lo_name} "
                    f"(aᵀx ≥ {fmt_number(b_low[i])})",
                )
            )
            pieces.append((dict(row), up_name, "<=", rhs, f"{why}, upper limit"))
            pieces.append((dict(row), lo_name, ">=", b_low[i], f"{why}, lower limit"))
        else:
            pieces.append((row, name, s, rhs, why))

        for prow, pname, ps, prhs, pwhy in pieces:
            if target == "canonical":
                if ps == "<=":
                    _emit(prow, pname, "<=", prhs, pwhy)
                elif ps == ">=":
                    nrow = _neg(prow)
                    steps.append(
                        Step(
                            "ge_flip",
                            f"row {pname}",
                            f"multiplied by −1, so ≥ becomes ≤: {_row_txt(nrow, '<=', -prhs)}",
                            _row_tex(nrow, "<=", -prhs),
                        )
                    )
                    _emit(nrow, pname, "<=", -prhs, f"{pwhy} × (−1)")
                else:
                    le_name = _unique(f"{pname}_le", used_rows)
                    ge_name = _unique(f"{pname}_ge", used_rows)
                    nrow = _neg(prow)
                    steps.append(
                        Step(
                            "equality_split",
                            f"row {pname}",
                            f"aᵀx = {fmt_number(prhs)} is the same as aᵀx ≤ {fmt_number(prhs)} "
                            f"and aᵀx ≥ {fmt_number(prhs)}; the second is multiplied by −1: "
                            f"rows {le_name} and {ge_name}",
                            _row_tex(prow, "<=", prhs)
                            + ",\\quad "
                            + _row_tex(nrow, "<=", -prhs),
                        )
                    )
                    _emit(prow, le_name, "<=", prhs, f"{pwhy}, ≤ half")
                    _emit(nrow, ge_name, "<=", -prhs, f"{pwhy}, ≥ half × (−1)")
            else:
                if prhs < 0:
                    nrow, ns, nrhs = _neg(prow), _FLIP[ps], -prhs
                    turn = (
                        ""
                        if ps == "="
                        else f" and {_SENSE_TEXT[ps]} flips to {_SENSE_TEXT[ns]}"
                    )
                    steps.append(
                        Step(
                            "negative_rhs",
                            f"row {pname}",
                            f"right side {fmt_number(prhs)} is negative; the row is multiplied "
                            f"by −1{turn}: {_row_txt(nrow, ns, nrhs)}",
                            _row_tex(nrow, ns, nrhs),
                        )
                    )
                    _emit(nrow, pname, ns, nrhs, f"{pwhy} × (−1)")
                else:
                    _emit(prow, pname, ps, prhs, pwhy)

    # -- slack and surplus columns (standard form) ------------------------------------
    n_struct = len(names)
    roles = ["structural"] * n_struct
    if target == "standard":
        k_slack = 0
        for i in range(len(out_rows)):
            s = out_senses[i]
            if s == "=":
                continue
            k_slack += 1
            sname = _unique(f"s{k_slack}", used)
            k = _new_col(sname, f"s_{{{k_slack}}}", Fraction(0), "continuous")
            coef = Fraction(1) if s == "<=" else Fraction(-1)
            out_rows[i] = dict(out_rows[i])
            out_rows[i][k] = coef
            roles.append("slack" if s == "<=" else "surplus")
            before = _SENSE_TEXT[s]
            out_senses[i] = "="
            if s == "<=":
                steps.append(
                    Step(
                        "slack",
                        f"row {out_names[i]}",
                        f"{before} row gets slack {sname} ≥ 0 added (the unused amount): "
                        f"{_row_txt(out_rows[i], '=', out_b[i])}",
                        _row_tex(out_rows[i], "=", out_b[i]),
                    )
                )
            else:
                steps.append(
                    Step(
                        "surplus",
                        f"row {out_names[i]}",
                        f"{before} row gets surplus {sname} ≥ 0 subtracted (the amount above "
                        f"the limit): {_row_txt(out_rows[i], '=', out_b[i])}",
                        _row_tex(out_rows[i], "=", out_b[i]),
                    )
                )

    n_total = len(names)
    result = MatrixForm(
        name=mf.name,
        sense=sense,
        variables=names,
        c=new_c,
        c0=c0,
        rows=out_rows,
        row_names=out_names,
        row_senses=out_senses,
        b=out_b,
        lb=[Fraction(0)] * n_total,
        ub=col_ub,
        var_types=types,
        var_latex=texs,
        col_roles=roles,
        kind=target,
        notes=list(mf.notes),
    )
    mapping = VariableMap(
        original=list(mf.variables),
        columns=list(names),
        offset=offset,
        terms=subst,
        objective_sign=sign,
        original_latex=list(mf.var_latex),
        column_latex=list(texs),
    )
    return Conversion(
        source=mf,
        result=result,
        steps=steps,
        mapping=mapping,
        upper_bounds=upper_bounds,
        row_origin=out_origin,
    )


def to_canonical(mf: MatrixForm, upper_bounds: str = "rows") -> Conversion:
    """``max|min cᵀx + c₀, Ax ≤ b, x ≥ 0`` (objective sense kept)."""
    return _convert(mf, "canonical", upper_bounds)


def to_standard(mf: MatrixForm, upper_bounds: str = "rows") -> Conversion:
    """``min cᵀx + c₀, Ax = b, x ≥ 0, b ≥ 0``."""
    return _convert(mf, "standard", upper_bounds)
