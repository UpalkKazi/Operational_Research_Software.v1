"""Wrapper around the existing natural-language pipeline (classify → generate → solve → interpret).

No new AI features are added here; this only runs the existing agents in a
background job and reports provider availability truthfully.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

_PLACEHOLDERS = ("your_", "sk-xxx", "changeme", "<", "placeholder")


def _real_key(value: Optional[str]) -> bool:
    if not value or not value.strip():
        return False
    lowered = value.strip().lower()
    return not any(lowered.startswith(p) for p in _PLACEHOLDERS)


MAX_DESCRIPTION_CHARS = 20_000
_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?[.,;]?$")


def not_a_description(text: str) -> str:
    """Why *text* should not be sent to the AI as a problem description ('' when it is fine)."""
    tokens = text.split()
    numeric = sum(1 for t in tokens if _NUMBER.match(t))
    if len(tokens) >= 200 and numeric / len(tokens) > 0.8:
        return (f"This is mostly numbers ({numeric:,} of {len(tokens):,} words), so it reads as a data file, not a "
                "description, and was not sent to the AI. An AI model cannot build a model from a large table of "
                "numbers reliably. Upload the file under Load Problem → Upload (OR-Library capacitated warehouse files "
                "such as capc.txt are read directly, no AI), or write the model in AMPL-style syntax with a data section.")
    if len(text) > MAX_DESCRIPTION_CHARS:
        return (f"The text is {len(text):,} characters; descriptions over {MAX_DESCRIPTION_CHARS:,} characters are not "
                "sent to the AI. Shorten the description, or put the data in a file and the model in AMPL-style syntax.")
    return ""


def provider_status() -> Dict[str, Any]:
    if os.getenv("ORSTUDIO_OFFLINE", "").strip() in ("1", "true", "yes"):
        return {"configured": False, "provider": "", "model": "", "reason": "AI is turned off (ORSTUDIO_OFFLINE=1)."}
    provider = (os.getenv("AI_PROVIDER") or "").strip().lower()
    keys = {
        "anthropic": _real_key(os.getenv("ANTHROPIC_API_KEY")),
        "openai": _real_key(os.getenv("OPENAI_API_KEY")),
    }
    if provider in keys:
        configured = keys[provider]
        chosen = provider
    else:
        chosen = "anthropic" if keys["anthropic"] else ("openai" if keys["openai"] else "")
        configured = bool(chosen)
    model = (os.getenv(f"{chosen.upper()}_MODEL") or os.getenv("DEFAULT_MODEL") or "") if chosen else ""
    reason = "" if configured else (
        f"AI_PROVIDER is '{provider}' but no {provider.upper()}_API_KEY is set." if provider in keys
        else "No ANTHROPIC_API_KEY or OPENAI_API_KEY is set in the environment or .env file."
    )
    return {"configured": configured, "provider": chosen, "model": model, "reason": reason}


def run_natural_language(job, text: str, solver: str, time_limit: Optional[float],
                         options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Executed inside a background job. Raises with a step label on failure."""
    from src.agents.problem_classifier import ProblemClassifier
    from src.modeling.model_generator import ModelGenerator
    from src.modeling.pulp_convert import pulp_to_spec
    from src.solvers.backends import solve_spec

    steps = []
    job.set_progress("Step 1 of 4 · Classifying the problem")
    try:
        problem_data = ProblemClassifier().classify(text)
    except Exception as exc:
        raise RuntimeError(f"Classification failed: {exc}") from exc
    steps.append({"step": "Classify", "detail": f"{problem_data.get('problem_type', '?')} ({problem_data.get('confidence', 0):.0%} confidence)"})
    if problem_data.get("confidence", 0) < 0.15:
        raise RuntimeError(
            "The provider could not identify an optimization problem in this message. To ask about the model already "
            "loaded, phrase it as a question (e.g. \"Which constraints are binding?\") or pick the format "
            "\"Question about this problem\"; otherwise describe the whole problem."
        )

    job.set_progress("Step 2 of 4 · Building the model")
    try:
        model = ModelGenerator().generate(problem_data, solver_preference="pulp")
    except Exception as exc:
        raise RuntimeError(f"Model generation failed: {exc}") from exc
    if isinstance(model, dict):
        raise RuntimeError("The generated model is not linear (CVXPY model); it cannot be solved in the deterministic workspace.")
    spec = pulp_to_spec(model, name=problem_data.get("problem_type", "AI model").replace("_", " ").title())
    steps.append({"step": "Generate", "detail": f"{len(spec.variables)} variables, {len(spec.constraints)} constraints"})

    job.set_progress("Step 3 of 4 · Solving")
    result = solve_spec(spec, solver, time_limit, cancel=job.cancel_event, handle=job.handle, **(options or {}))
    steps.append({"step": "Solve", "detail": result["status"]})

    job.set_progress("Step 4 of 4 · Explaining the result")
    interpretation = None
    try:
        from src.interpreters.result_interpreter import ResultInterpreter

        legacy_solution = {
            "status": result["status"], "is_optimal": result["kind"] == "optimal",
            "objective_value": result["objective"], "variables": result["variables"],
            "solve_time": result.get("solve_time"), "solver_name": result.get("backend"),
        }
        interpretation = ResultInterpreter().interpret(legacy_solution, problem_data)
        steps.append({"step": "Interpret", "detail": "Provider explanation"})
    except Exception as exc:
        steps.append({"step": "Interpret", "detail": f"Provider explanation unavailable ({exc}); offline summary shown."})
    return {"problem_data": problem_data, "spec": spec, "result": result, "interpretation": interpretation, "steps": steps}
