"""
Algebraic representation of explicit models (phase 1: matrix view).

From the ``pulp.LpProblem`` the system builds, extract the matrix form
(``c``, ``A``, ``b``, row senses, bounds, integer columns), convert it to
canonical (``Ax ≤ b``) and standard (``Ax = b, x ≥ 0, b ≥ 0``) form with a
step log, report structure (rank, redundant rows, …) and export to JSON,
NumPy and LaTeX.  Pure exact arithmetic; no AI calls.
"""

from .check import check_conversion, solve
from .conversions import Conversion, VariableMap, to_canonical, to_standard
from .matrix_form import MatrixForm, RawRow, VarSpec, from_pulp, from_rows
from .reports import report
from .steps import Step

__all__ = [
    "Conversion",
    "MatrixForm",
    "RawRow",
    "Step",
    "VarSpec",
    "VariableMap",
    "check_conversion",
    "from_pulp",
    "from_rows",
    "report",
    "solve",
    "to_canonical",
    "to_standard",
]
