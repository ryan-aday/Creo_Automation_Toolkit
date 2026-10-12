from __future__ import annotations

import math
from typing import Any

ALLOWED_TOP_LEVEL = {
    "template", "dimensions", "drawing", "assembly_context", "notes", "output"
}


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise ValueError("Plan must be a JSON object.")
    extra = set(plan) - ALLOWED_TOP_LEVEL
    if extra:
        raise ValueError(f"Unsupported top-level keys: {sorted(extra)}")

    template = plan.get("template")
    if not isinstance(template, str) or not template.lower().endswith((".prt", ".asm")):
        raise ValueError("template must name an existing Creo .prt or .asm working-copy file.")

    dimensions = plan.get("dimensions", {})
    if not isinstance(dimensions, dict):
        raise ValueError("dimensions must be an object mapping existing dimension names to values.")
    for name, value in dimensions.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Every dimension name must be a non-empty string.")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"Invalid numeric dimension {name}={value!r}")

    drawing = plan.get("drawing")
    if drawing is not None:
        if not isinstance(drawing, dict):
            raise ValueError("drawing must be an object.")
        if not isinstance(drawing.get("template"), str) or not drawing["template"].strip():
            raise ValueError("drawing.template is required when a drawing is requested.")
        for key in ("general_views", "projected_views"):
            if key in drawing and not isinstance(drawing[key], list):
                raise ValueError(f"drawing.{key} must be a list.")

    assembly = plan.get("assembly_context")
    if assembly is not None and not isinstance(assembly, dict):
        raise ValueError("assembly_context must be an object.")

    output = plan.get("output", {})
    if not isinstance(output, dict):
        raise ValueError("output must be an object.")

    return plan
