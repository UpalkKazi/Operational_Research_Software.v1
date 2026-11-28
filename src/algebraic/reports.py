"""
Structural reports on a matrix form: size, sparsity, rank, dependent or
redundant rows, empty and duplicate rows, bounds that cannot hold, and the
integer columns that ``Ax = b`` cannot express by itself.

Nothing here solves the model, so a report is produced whether the instance
is feasible, infeasible or unbounded.
"""

from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from .matrix_form import MatrixForm, SparseRow
from .numbers import fmt_number

# Exact rank (Gaussian elimination in fractions) up to this many nonzeros;
# floating-point rank (pivoted QR) up to this many matrix cells; beyond that
# the rank is not computed.
EXACT_RANK_MAX_NNZ = 5_000
EXACT_RANK_MAX_DIM = 400
FLOAT_RANK_MAX_CELLS = 12_000_000


@dataclass
class RankInfo:
    rank: Optional[int]
    method: str  # "exact", "floating point" or "skipped"
    #: rows that are linear combinations of earlier rows (in row order)
    dependent_rows: List[str] = field(default_factory=list)
    #: of those, equality rows whose right side agrees (truly redundant)
    redundant_rows: List[str] = field(default_factory=list)
    #: equality rows whose left side depends on earlier rows but the right
    #: side does not agree: the system Ax = b has no solution
    inconsistent_rows: List[str] = field(default_factory=list)
    note: str = ""


@dataclass
class FormReport:
    kind: str
    rows: int
    columns: int
    nonzeros: int
    density: float
    rank: RankInfo
    row_senses: Dict[str, int]
    column_types: Dict[str, int]
    integer_columns: List[str]
    empty_rows: List[str]
    #: rows whose condition fails on its own (an empty row such as 0 ≥ 5)
    violated_empty_rows: List[str]
    duplicate_rows: List[List[str]]
    #: pairs of one-sided rows with the same left side that together read
    #: l ≤ aᵀx ≤ u
    two_sided_pairs: List[Tuple[str, str]]
    empty_columns: List[str]
    bound_conflicts: List[str]
    fixed_variables: List[str]
    free_variables: List[str]
    messages: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def _row_key(row: SparseRow) -> Tuple:
    return tuple(sorted(row.items()))


def _exact_rank(mf: MatrixForm) -> RankInfo:
    """Row-by-row elimination; a row that reduces to 0 depends on earlier rows."""
    pivots: Dict[int, Tuple[SparseRow, Fraction]] = {}  # pivot column -> (row, rhs)
    order: List[int] = []
    info = RankInfo(rank=0, method="exact")
    for i, row in enumerate(mf.rows):
        r = dict(row)
        rhs = mf.b[i]
        for p in order:
            if p in r:
                prow, prhs = pivots[p]
                f = r[p] / prow[p]
                for k, a in prow.items():
                    val = r.get(k, Fraction(0)) - f * a
                    if val == 0:
                        r.pop(k, None)
                    else:
                        r[k] = val
                rhs -= f * prhs
        if r:
            p = min(r)
            pivots[p] = (r, rhs)
            order.append(p)
            info.rank += 1
        else:
            name = mf.row_names[i]
            info.dependent_rows.append(name)
            if mf.row_senses[i] == "=":
                (info.redundant_rows if rhs == 0 else info.inconsistent_rows).append(
                    name
                )
    return info


def _float_rank(mf: MatrixForm) -> RankInfo:
    import numpy as np
    from scipy.linalg import qr

    A = mf.to_numpy()
    if A.size == 0:
        return RankInfo(rank=0, method="floating point")
    _, R, piv = qr(A.T, mode="economic", pivoting=True)
    diag = np.abs(np.diag(R))
    tol = (diag.max() if diag.size else 0.0) * max(A.shape) * np.finfo(float).eps
    rank = int((diag > tol).sum())
    dependent = sorted(int(i) for i in piv[rank:])
    names = [mf.row_names[i] for i in dependent]
    return RankInfo(
        rank=rank,
        method="floating point",
        dependent_rows=names,
        note=(
            "Rank from a pivoted QR factorization in floating point; the dependent rows "
            "named are one valid choice, not the only one."
        ),
    )


def rank_info(mf: MatrixForm) -> RankInfo:
    if mf.nnz <= EXACT_RANK_MAX_NNZ and min(mf.m, mf.n) <= EXACT_RANK_MAX_DIM:
        return _exact_rank(mf)
    if mf.m * mf.n <= FLOAT_RANK_MAX_CELLS:
        return _float_rank(mf)
    return RankInfo(
        rank=None,
        method="skipped",
        note=f"A is {mf.m} × {mf.n}; the rank is not computed at this size.",
    )


def _first(items, limit: int = 10) -> str:
    items = list(items)
    text = "; ".join(items[:limit])
    return text + ("; …" if len(items) > limit else ".")


def report(mf: MatrixForm) -> FormReport:
    senses: Dict[str, int] = {}
    for s in mf.row_senses:
        senses[s] = senses.get(s, 0) + 1
    types: Dict[str, int] = {}
    for t in mf.var_types:
        types[t] = types.get(t, 0) + 1

    empty, violated = [], []
    for i, row in enumerate(mf.rows):
        if row:
            continue
        name = mf.row_names[i]
        empty.append(name)
        s, bi, bl = mf.row_senses[i], mf.b[i], mf.b_low[i]
        holds = {
            "<=": 0 <= bi,
            ">=": 0 >= bi,
            "=": bi == 0,
            "range": bl is not None and bl <= 0 <= bi,
        }[s]
        if not holds:
            violated.append(name)

    by_key: Dict[Tuple, List[int]] = {}
    for i, row in enumerate(mf.rows):
        if row:
            by_key.setdefault(_row_key(row), []).append(i)
    duplicates: List[List[str]] = []
    pairs: List[Tuple[str, str]] = []
    for idx in by_key.values():
        if len(idx) < 2:
            continue
        exact: Dict[Tuple, List[str]] = {}
        for i in idx:
            exact.setdefault((mf.row_senses[i], mf.b[i], mf.b_low[i]), []).append(
                mf.row_names[i]
            )
        duplicates.extend(group for group in exact.values() if len(group) > 1)
        les = [i for i in idx if mf.row_senses[i] == "<="]
        ges = [i for i in idx if mf.row_senses[i] == ">="]
        for i_le, i_ge in zip(les, ges):
            pairs.append((mf.row_names[i_ge], mf.row_names[i_le]))

    used_cols = set()
    for row in mf.rows:
        used_cols.update(row)
    empty_cols = [mf.variables[j] for j in range(mf.n) if j not in used_cols]

    conflicts, fixed, free = [], [], []
    for j, v in enumerate(mf.variables):
        lo, hi = mf.lb[j], mf.ub[j]
        if lo is not None and hi is not None:
            if lo > hi:
                conflicts.append(
                    f"{v}: lower bound {fmt_number(lo)} > upper bound {fmt_number(hi)}"
                )
            elif lo == hi:
                fixed.append(v)
        if lo is None and hi is None:
            free.append(v)

    rank = rank_info(mf)
    messages: List[str] = []
    if rank.rank is not None and rank.rank < mf.m:
        msg = (
            f"A has rank {rank.rank} with {mf.m} rows: {mf.m - rank.rank} row(s) are linear "
            + (
                "combinations of earlier rows"
                if rank.method == "exact"
                else "combinations of the others, for example"
            )
        )
        if rank.dependent_rows:
            msg += " (" + ", ".join(rank.dependent_rows[:10])
            msg += ", …)" if len(rank.dependent_rows) > 10 else ")"
        if any(
            mf.row_senses[mf.row_index(r)] != "=" for r in rank.dependent_rows[:200]
        ):
            msg += "; for ≤ and ≥ rows this does not make them redundant"
        messages.append(msg + ".")
    if rank.redundant_rows:
        messages.append(
            "Redundant equality row(s), implied by the rows above them: "
            + ", ".join(rank.redundant_rows)
            + "."
        )
    if rank.inconsistent_rows:
        messages.append(
            "Infeasible as stated: the left side of "
            + ", ".join(rank.inconsistent_rows)
            + " is a combination of earlier equality rows but its right side does not match."
        )
    if violated:
        messages.append(
            "Infeasible as stated: empty row(s) that cannot hold: "
            + ", ".join(violated)
        )
    if conflicts:
        messages.append("Infeasible as stated: " + "; ".join(conflicts))
    if duplicates:
        messages.append(
            f"{len(duplicates)} group(s) of duplicate rows: "
            + _first(" = ".join(g) for g in duplicates)
        )
    if pairs:
        messages.append(
            f"{len(pairs)} pair(s) of rows that together form a two-sided row "
            "l ≤ aᵀx ≤ u: " + _first(f"{a} and {b}" for a, b in pairs)
        )
    if mf.integer_columns:
        messages.append(
            f"{len(mf.integer_columns)} integer column(s): Ax = b cannot say 'integer', so "
            "the list travels next to the matrix."
        )

    return FormReport(
        kind=mf.kind,
        rows=mf.m,
        columns=mf.n,
        nonzeros=mf.nnz,
        density=mf.density,
        rank=rank,
        row_senses=senses,
        column_types=types,
        integer_columns=mf.integer_names,
        empty_rows=empty,
        violated_empty_rows=violated,
        duplicate_rows=duplicates,
        two_sided_pairs=pairs,
        empty_columns=empty_cols,
        bound_conflicts=conflicts,
        fixed_variables=fixed,
        free_variables=free,
        messages=messages,
    )


def block_density(mf: MatrixForm, max_blocks: int = 120):
    """
    Nonzero count per block of ``A`` on a grid of at most
    ``max_blocks × max_blocks`` cells (a sparsity picture for any size).
    Returns ``(grid, row_step, col_step)``.
    """
    import numpy as np

    rs = max(1, -(-mf.m // max_blocks))
    cs = max(1, -(-mf.n // max_blocks))
    grid = np.zeros((max(1, -(-mf.m // rs)), max(1, -(-mf.n // cs))))
    for i, row in enumerate(mf.rows):
        gi = i // rs
        for j in row:
            grid[gi, j // cs] += 1
    return grid, rs, cs
