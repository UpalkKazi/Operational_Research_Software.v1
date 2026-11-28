"""
Export the forms to JSON (exact), NumPy (``.npz``, floats) and LaTeX.

JSON numbers are exact: an integer stays an integer and any other value is
the string ``"p/q"`` (``fractions.Fraction("p/q")`` reads it back).
Infinite bounds are ``null`` in JSON and ``±inf`` in NumPy.
"""

import io
import json
from typing import Dict, Optional

from .conversions import Conversion
from .latex import document_latex
from .matrix_form import MatrixForm
from .numbers import from_json_number, json_number
from .reports import report

FORMAT_ID = "or-assistant/algebraic-form"
FORMAT_VERSION = 1
#: NumPy export writes A densely up to this many cells, else as CSR arrays
DENSE_MAX_CELLS = 250_000


def form_to_dict(mf: MatrixForm) -> Dict:
    ri, ci, vals = mf.coo()
    return {
        "kind": mf.kind,
        "name": mf.name,
        "sense": mf.sense,
        "variables": list(mf.variables),
        "variable_latex": list(mf.var_latex),
        "variable_types": list(mf.var_types),
        "column_roles": list(mf.col_roles),
        "integer_columns": mf.integer_names,
        "c": [json_number(v) for v in mf.c],
        "c0": json_number(mf.c0),
        "A": {
            "shape": [mf.m, mf.n],
            "format": "coo",
            "row": ri,
            "col": ci,
            "val": [json_number(v) for v in vals],
        },
        "row_names": list(mf.row_names),
        "row_senses": list(mf.row_senses),
        "b": [json_number(v) for v in mf.b],
        "b_low": [json_number(v) for v in mf.b_low],
        "lb": [json_number(v) for v in mf.lb],
        "ub": [json_number(v) for v in mf.ub],
    }


def form_from_dict(data: Dict) -> MatrixForm:
    m, n = data["A"]["shape"]
    rows = [dict() for _ in range(m)]
    for i, j, v in zip(data["A"]["row"], data["A"]["col"], data["A"]["val"]):
        rows[i][j] = from_json_number(v)
    return MatrixForm(
        name=data["name"],
        sense=data["sense"],
        variables=list(data["variables"]),
        c=[from_json_number(v) for v in data["c"]],
        c0=from_json_number(data["c0"]),
        rows=rows,
        row_names=list(data["row_names"]),
        row_senses=list(data["row_senses"]),
        b=[from_json_number(v) for v in data["b"]],
        b_low=[from_json_number(v) for v in data["b_low"]],
        lb=[from_json_number(v) for v in data["lb"]],
        ub=[from_json_number(v) for v in data["ub"]],
        var_types=list(data["variable_types"]),
        var_latex=list(data["variable_latex"]),
        col_roles=list(data["column_roles"]),
        kind=data["kind"],
    )


def _conversion_dict(conv: Conversion) -> Dict:
    mp = conv.mapping
    return {
        "upper_bounds": conv.upper_bounds,
        "steps": [s.to_dict() for s in conv.steps],
        "row_origin": list(conv.row_origin),
        "mapping": {
            "objective_sign": mp.objective_sign,
            "variables": [
                {
                    "name": name,
                    "offset": json_number(mp.offset[j]),
                    "terms": [
                        [mp.columns[k], json_number(coef)] for k, coef in mp.terms[j]
                    ],
                    "text": mp.expression_text(j),
                }
                for j, name in enumerate(mp.original)
            ],
        },
    }


def to_json(
    stated: MatrixForm,
    canonical: Optional[Conversion] = None,
    standard: Optional[Conversion] = None,
    indent: int = 2,
) -> str:
    forms = {"stated": form_to_dict(stated)}
    conversions = {}
    for key, conv in (("canonical", canonical), ("standard", standard)):
        if conv is not None:
            forms[key] = form_to_dict(conv.result)
            conversions[key] = _conversion_dict(conv)
    reports = {"stated": report(stated).to_dict()}
    if standard is not None:
        reports["standard"] = report(standard.result).to_dict()
    payload = {
        "format": FORMAT_ID,
        "version": FORMAT_VERSION,
        "numbers": "exact: integers as numbers, other rationals as 'p/q' strings",
        "forms": forms,
        "tidy_steps": [s.to_dict() for s in stated.tidy_steps],
        "conversions": conversions,
        "reports": reports,
        "notes": list(stated.notes),
    }
    return json.dumps(payload, indent=indent, ensure_ascii=False)


def _numpy_arrays(prefix: str, mf: MatrixForm) -> Dict:
    import numpy as np

    inf = np.inf
    out = {
        f"{prefix}_c": np.array([float(v) for v in mf.c]),
        f"{prefix}_c0": np.array(float(mf.c0)),
        f"{prefix}_b": np.array([float(v) for v in mf.b]),
        f"{prefix}_b_low": np.array(
            [-inf if v is None else float(v) for v in mf.b_low]
        ),
        f"{prefix}_lb": np.array([-inf if v is None else float(v) for v in mf.lb]),
        f"{prefix}_ub": np.array([inf if v is None else float(v) for v in mf.ub]),
        f"{prefix}_integrality": np.array(
            [1 if t != "continuous" else 0 for t in mf.var_types], dtype=np.int8
        ),
        f"{prefix}_row_senses": np.array(mf.row_senses),
        f"{prefix}_variables": np.array(mf.variables),
        f"{prefix}_row_names": np.array(mf.row_names),
        f"{prefix}_sense": np.array(mf.sense),
    }
    if mf.m * mf.n <= DENSE_MAX_CELLS:
        out[f"{prefix}_A"] = mf.to_numpy()
    else:
        A = mf.to_scipy()
        out[f"{prefix}_A_data"] = A.data
        out[f"{prefix}_A_indices"] = A.indices
        out[f"{prefix}_A_indptr"] = A.indptr
        out[f"{prefix}_A_shape"] = np.array(A.shape)
    return out


def to_npz_bytes(
    stated: MatrixForm,
    canonical: Optional[Conversion] = None,
    standard: Optional[Conversion] = None,
) -> bytes:
    """
    One ``.npz`` file with arrays prefixed ``stated_``, ``canonical_`` and
    ``standard_``.  ``A`` is dense (``<prefix>_A``) for small models, else
    CSR parts (``<prefix>_A_data/_indices/_indptr/_shape``).
    """
    import numpy as np

    arrays = _numpy_arrays("stated", stated)
    for key, conv in (("canonical", canonical), ("standard", standard)):
        if conv is not None:
            arrays.update(_numpy_arrays(key, conv.result))
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    return buf.getvalue()


def to_latex(
    stated: MatrixForm,
    canonical: Optional[Conversion] = None,
    standard: Optional[Conversion] = None,
) -> str:
    return document_latex(stated, canonical, standard)
