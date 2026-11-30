"""
Text and LaTeX rendering of matrix forms and step logs.

Numbers are exact: integers as integers, short terminating decimals as
decimals, everything else as a fraction (``\\frac{1}{3}``).
"""

from fractions import Fraction
from typing import List, Optional, Sequence

from .matrix_form import MatrixForm, SparseRow, latex_text
from .numbers import fmt_number, latex_number
from .steps import Step

#: largest model whose matrices are written out in full
FULL_MATRIX_MAX_ROWS = 30
FULL_MATRIX_MAX_COLS = 30

SENSE_TEXT = {"<=": "≤", ">=": "≥", "=": "="}
SENSE_TEX = {"<=": r"\le", ">=": r"\ge", "=": "="}


def is_small(mf: MatrixForm) -> bool:
    return mf.m <= FULL_MATRIX_MAX_ROWS and mf.n <= FULL_MATRIX_MAX_COLS


# ---------------------------------------------------------------------------
#  Expressions
# ---------------------------------------------------------------------------


def _expr(
    terms: Sequence, names: Sequence[str], num, times: str, minus: str, max_terms: int
) -> str:
    parts: List[str] = []
    shown = 0
    for j, coef in terms:
        if coef == 0:
            continue
        if shown == max_terms:
            parts.append(" + \\dots" if times == " " else " + …")
            break
        mag = abs(coef)
        body = names[j] if mag == 1 else f"{num(mag)}{times}{names[j]}"
        if not parts:
            parts.append(f"{minus}{body}" if coef < 0 else body)
        else:
            parts.append(f" {minus} {body}" if coef < 0 else f" + {body}")
        shown += 1
    return "".join(parts) if parts else "0"


def expr_text(row: SparseRow, names: Sequence[str], max_terms: int = 8) -> str:
    return _expr(sorted(row.items()), names, fmt_number, "", "−", max_terms)


def expr_latex(row: SparseRow, names: Sequence[str], max_terms: int = 12) -> str:
    return _expr(sorted(row.items()), names, latex_number, " ", "-", max_terms)


def row_text(mf: MatrixForm, i: int, max_terms: int = 8) -> str:
    lhs = expr_text(mf.rows[i], mf.variables, max_terms)
    s = mf.row_senses[i]
    if s == "range":
        return f"{fmt_number(mf.b_low[i])} ≤ {lhs} ≤ {fmt_number(mf.b[i])}"
    return f"{lhs} {SENSE_TEXT[s]} {fmt_number(mf.b[i])}"


def row_latex(mf: MatrixForm, i: int, max_terms: int = 12) -> str:
    lhs = expr_latex(mf.rows[i], mf.var_latex, max_terms)
    s = mf.row_senses[i]
    if s == "range":
        return f"{latex_number(mf.b_low[i])} \\le {lhs} \\le {latex_number(mf.b[i])}"
    return f"{lhs} {SENSE_TEX[s]} {latex_number(mf.b[i])}"


def _with_constant(body: str, c0: Fraction, num) -> str:
    if c0 == 0:
        return body
    if body == "0":
        return num(c0)
    return f"{body} - {num(-c0)}" if c0 < 0 else f"{body} + {num(c0)}"


def objective_text(mf: MatrixForm, max_terms: int = 8) -> str:
    body = expr_text(dict(enumerate(mf.c)), mf.variables, max_terms)
    return f"{mf.sense} {_with_constant(body, mf.c0, fmt_number).replace(' - ', ' − ')}"


def objective_latex(mf: MatrixForm, max_terms: int = 12) -> str:
    body = expr_latex(dict(enumerate(mf.c)), mf.var_latex, max_terms)
    return f"\\{mf.sense}\\ {_with_constant(body, mf.c0, latex_number)}"


def bounds_latex(mf: MatrixForm, max_items: int = 12) -> str:
    """Bounds as a short comma list, grouping plain ``x ≥ 0`` variables."""
    nonneg: List[str] = []
    other: List[str] = []
    for j in range(mf.n):
        lo, hi, name = mf.lb[j], mf.ub[j], mf.var_latex[j]
        if mf.var_types[j] == "binary" and lo == 0 and hi == 1:
            other.append(f"{name} \\in \\{{0,1\\}}")
        elif lo == 0 and hi is None:
            nonneg.append(name)
        elif lo is None and hi is None:
            other.append(f"{name}\\ \\text{{free}}")
        elif lo is None:
            other.append(f"{name} \\le {latex_number(hi)}")
        elif hi is None:
            other.append(f"{name} \\ge {latex_number(lo)}")
        else:
            other.append(f"{latex_number(lo)} \\le {name} \\le {latex_number(hi)}")
    parts: List[str] = []
    if nonneg:
        if len(nonneg) > max_items and len(nonneg) == mf.n:
            parts.append("\\text{all variables} \\ge 0")
        elif len(nonneg) > max_items:
            parts.append(f"\\text{{{len(nonneg)} more variables}} \\ge 0")
        else:
            parts.append(",\\ ".join(nonneg) + " \\ge 0")
    if len(other) > max_items:
        parts.extend(other[:max_items])
        parts.append(f"\\dots\\ (\\text{{{len(other) - max_items} more}})")
    else:
        parts.extend(other)
    ints = [mf.var_latex[j] for j in mf.integer_columns if mf.var_types[j] == "integer"]
    if ints:
        if len(ints) > max_items:
            parts.append(f"\\text{{{len(ints)} integer columns}}")
        else:
            parts.append(",\\ ".join(ints) + " \\in \\mathbb{Z}")
    return ",\\quad ".join(parts) if parts else ""


def algebraic_latex(mf: MatrixForm, max_rows: int = FULL_MATRIX_MAX_ROWS) -> str:
    """The model written out row by row, as an ``aligned`` block."""
    lines = [f"{objective_latex(mf)}"]
    lines[0] = (
        lines[0]
        .replace("\\min\\ ", "\\min\\ & ", 1)
        .replace("\\max\\ ", "\\max\\ & ", 1)
    )
    for i in range(min(mf.m, max_rows)):
        prefix = "\\text{s.t.}\\ & " if i == 0 else "& "
        lines.append(prefix + row_latex(mf, i))
    if mf.m > max_rows:
        lines.append(f"& \\dots\\ \\text{{({mf.m - max_rows} more rows)}}")
    bounds = bounds_latex(mf)
    if bounds:
        lines.append("& " + bounds)
    # a minus right after "&" would be set as a binary minus ("min − 50x")
    lines = [line.replace("& -", "& {-}", 1) for line in lines]
    return "\\begin{aligned}" + " \\\\ ".join(lines) + "\\end{aligned}"


# ---------------------------------------------------------------------------
#  Matrices
# ---------------------------------------------------------------------------


def _column_vector(values: Sequence, num=latex_number) -> str:
    return "\\begin{bmatrix}" + " \\\\ ".join(num(v) for v in values) + "\\end{bmatrix}"


def matrix_latex(mf: MatrixForm) -> str:
    """``A`` in full; slack/surplus columns are set off by a vertical rule."""
    dense = mf.dense()
    n_struct = sum(1 for r in mf.col_roles if r == "structural")
    split = 0 < n_struct < mf.n and all(
        r != "structural" for r in mf.col_roles[n_struct:]
    )
    if split:
        spec = "c" * n_struct + "|" + "c" * (mf.n - n_struct)
        head = f"\\left[\\begin{{array}}{{{spec}}}"
        tail = "\\end{array}\\right]"
    else:
        head, tail = "\\begin{bmatrix}", "\\end{bmatrix}"
    body = " \\\\ ".join(" & ".join(latex_number(a) for a in row) for row in dense)
    return head + body + tail


def matrix_form_latex(mf: MatrixForm) -> str:
    """The compact statement plus ``c``, ``A``, ``b`` written out (small models)."""
    sense = "\\max" if mf.sense == "max" else "\\min"
    const = ""
    if mf.c0 != 0:
        const = (
            f" - {latex_number(-mf.c0)}" if mf.c0 < 0 else f" + {latex_number(mf.c0)}"
        )
    if mf.kind == "standard":
        bnd = "0 \\le x \\le u" if any(u is not None for u in mf.ub) else "x \\ge 0"
        head = f"{sense}\\ c^\\top x{const},\\quad Ax = b,\\quad {bnd}"
    elif mf.kind == "canonical":
        bnd = "0 \\le x \\le u" if any(u is not None for u in mf.ub) else "x \\ge 0"
        head = f"{sense}\\ c^\\top x{const},\\quad Ax \\le b,\\quad {bnd}"
    else:
        head = f"{sense}\\ c^\\top x{const},\\quad Ax \\;\\textsf{{sense}}\\; b,\\quad \\ell \\le x \\le u"
    if mf.integer_columns:
        head += ",\\quad x_j \\in \\mathbb{Z}\\ (j \\in I)"
    if not is_small(mf):
        return head
    parts = [
        f"x = {_column_vector(mf.var_latex, num=str)}",
        f"c = {_column_vector(mf.c)}",
        f"A = {matrix_latex(mf)}",
    ]
    if mf.kind == "stated":
        senses = []
        for s in mf.row_senses:
            senses.append("\\text{range}" if s == "range" else SENSE_TEX[s])
        parts.append(f"\\textsf{{sense}} = {_column_vector(senses, num=str)}")
    parts.append(f"b = {_column_vector(mf.b)}")
    if any(v is not None for v in mf.b_low):
        parts.append(
            "b^{\\text{low}} = "
            + _column_vector(
                mf.b_low, num=lambda v: "\\cdot" if v is None else latex_number(v)
            )
        )
    if mf.kind == "stated" or any(u is not None for u in mf.ub):

        neg_inf, pos_inf = "-\\infty", "\\infty"
        if mf.kind == "stated":
            low = _column_vector(
                mf.lb, num=lambda v: neg_inf if v is None else latex_number(v)
            )
            parts.append(f"\\ell = {low}")
        up = _column_vector(
            mf.ub, num=lambda v: pos_inf if v is None else latex_number(v)
        )
        parts.append(f"u = {up}")
    return head + " \\\\[6pt] " + "\\quad ".join(parts)


# ---------------------------------------------------------------------------
#  Step log
# ---------------------------------------------------------------------------


def step_markdown(step: Step) -> str:
    """One step for Streamlit markdown (inline math between ``$``)."""
    text = f"**{step.title}** · {step.target}: {step.effect}"
    if step.latex:
        text += f"  \n$\\quad {step.latex}$"
    return text


def steps_latex(steps: Sequence[Step]) -> str:
    if not steps:
        return "No steps were needed.\n"
    items = []
    for s in steps:
        line = f"\\item \\textbf{{{latex_text(s.title)}}} ({latex_text(s.target)}): "
        line += latex_text(s.effect)
        if s.latex:
            line += f" \\[ {s.latex} \\]"
        items.append(line)
    return "\\begin{enumerate}\n" + "\n".join(items) + "\n\\end{enumerate}\n"


def form_latex_section(title: str, mf: MatrixForm) -> str:
    out = [f"\\subsection*{{{latex_text(title)}}}"]
    out.append(f"\\[ {algebraic_latex(mf)} \\]")
    small = is_small(mf)
    out.append(
        f"\\[ {matrix_form_latex(mf)} \\]"
        if small
        else f"\\[ {matrix_form_latex(mf)} \\]\n"
        f"$A$ is {mf.m} $\\times$ {mf.n} with {mf.nnz} nonzeros; "
        "it is too large to print here (see the JSON or NumPy export).\n"
    )
    if mf.integer_columns:
        names = ", ".join(latex_text(v) for v in mf.integer_names[:50])
        more = (
            ""
            if len(mf.integer_columns) <= 50
            else f" and {len(mf.integer_columns) - 50} more"
        )
        out.append(f"Integer columns $I$: {names}{more}.\n")
    return "\n".join(out)


def document_latex(
    stated: MatrixForm,
    canonical=None,
    standard=None,
    title: Optional[str] = None,
) -> str:
    """A complete ``.tex`` document with the three forms and both step logs."""
    title = title or f"Algebraic form of {stated.name}"
    parts = [
        "\\documentclass{article}",
        "\\usepackage{amsmath,amssymb}",
        "\\usepackage[margin=2cm]{geometry}",
        "\\begin{document}",
        f"\\section*{{{latex_text(title)}}}",
        form_latex_section("As stated", stated),
    ]
    if stated.tidy_steps:
        parts.append("\\paragraph{Tidying.}")
        parts.append(steps_latex(stated.tidy_steps))
    for label, conv in (("Canonical form", canonical), ("Standard form", standard)):
        if conv is None:
            continue
        parts.append(form_latex_section(label, conv.result))
        parts.append(
            f"\\paragraph{{Steps from the stated model to the {label.lower()}.}}"
        )
        parts.append(steps_latex(conv.steps))
    parts.append("\\end{document}")
    return "\n".join(parts) + "\n"
