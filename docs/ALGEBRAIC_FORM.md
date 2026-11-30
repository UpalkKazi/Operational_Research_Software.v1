# Algebraic form (phase 1: matrix view and standard form)

The **Algebraic form** tab shows a built model as matrices, in three forms, with
every conversion step. It is exact arithmetic on the model the app already
builds; there are no AI calls.

| Form | What it is |
|------|------------|
| As stated | `c`, `A`, `b`, one sense per row (`≤`, `≥`, `=`, two-sided), bounds `ℓ ≤ x ≤ u`, integer columns |
| Canonical | `max|min cᵀx + c₀, Ax ≤ b, x ≥ 0` (the objective keeps its sense) |
| Standard | `min cᵀx + c₀, Ax = b, x ≥ 0, b ≥ 0` |

Upper bounds can be turned into rows (textbook default) or kept as bounds on
the variables; the tab has a switch.

## Code

All of it is in `src/algebraic/`:

- `matrix_form.py`: `MatrixForm` (exact `Fraction` data, sparse rows) and its two builders:
  `from_pulp(prob)` reads the `pulp.LpProblem` from `ModelGenerator` or the MPS loader;
  `from_rows(variables, objective, rows)` takes rows as a person writes them (variables on
  both sides, repeated variables, constants on the left) and logs each tidying step.
- `conversions.py`: `to_canonical` and `to_standard`. Each returns a `Conversion` with the
  converted `MatrixForm`, the step log, the origin of every row, and a `VariableMap` that
  maps a solution of the converted model back to the original variables.
- `steps.py`: the `Step` record (rule, target, effect, LaTeX) and the rule titles.
- `reports.py`: size, sparsity, rank (exact for small models, pivoted QR for larger ones),
  dependent / redundant / inconsistent rows, empty and duplicate rows, two-sided pairs,
  bound conflicts, integer columns, and a block-density picture for large models.
- `latex.py`, `export.py`: LaTeX for each form and the step log; JSON (exact, fractions as
  `"p/q"`), NumPy `.npz` and a complete `.tex` document.
- `check.py`: solves a form with SciPy's HiGHS and checks that a converted form reaches the
  same optimum and that its solution maps back to a feasible original point.

The tab itself is `src/ui/algebraic_tab.py`. Its `render_algebraic_form(source, token)`
core is shared by both apps:

- **OR Studio** (`app.py`): *Model Playground → Matrix Form* shows the open model's
  working revision. The model is rebuilt as PuLP with `build_pulp_model(spec)` only when
  `spec.fingerprint()` changes, so unsolved Live Editor edits show up immediately.
- **Legacy app** (`legacy_app.py`): the *Algebraic form* tab reads the model in
  `st.session_state["model"]`, as before.

## Rules applied

max → min; free variable split `x = x⁺ − x⁻`; non-positive variable `x = −x'`; variable with
only an upper bound `x = u − x'`; shifted lower bound `x = x' + ℓ` (right sides and the
objective constant change); upper bound as a row or kept; two-sided row split; `≥` row
times −1 (canonical); equality split into two `≤` rows (canonical); negative right side
times −1 (standard); slack on `≤` rows and surplus on `≥` rows (standard).

## For the later phases

Later phases (indexed general forms, logical statements compiled to rows, AI-proposed
general forms) produce rows through `from_rows`, so the tidying, the conversions, the
reports and the exports apply to them unchanged. The phase 2 "regenerate and compare"
check can compare a regenerated `MatrixForm` with the one from `from_pulp` row by row.

## Limits

- In the legacy app, models built for a CVXPY solver are not read; the tab says so. OR
  Studio always has a `ModelSpec`, so every model it opens can be shown.
- PuLP has no two-sided rows, so they only arise from `from_rows`. An MPS `RANGES` entry
  reaches this code as two rows with the same left side, which the reports flag as a pair.
- Strict inequalities and nonlinear terms cannot reach this code: PuLP models are linear
  and use `≤`, `≥`, `=` only.
