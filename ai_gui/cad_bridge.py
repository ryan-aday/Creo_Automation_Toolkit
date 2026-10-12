from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from plan_schema import validate_plan


def connect_creo(host: str | None = None, port: int | None = None):
    import creopyson

    client = creopyson.Client(
        host=host or os.getenv("CREOSON_HOST", "localhost"),
        port=int(port or os.getenv("CREOSON_PORT", "9056")),
    )
    client.connect()
    version = os.getenv("CREO_MAJOR_VERSION")
    if version:
        client.creo_set_creo_version(int(version))
    return client


def inspect_model(model: str, host: str | None = None, port: int | None = None) -> dict[str, Any]:
    c = connect_creo(host, port)
    c.file_open(model, display=True, activate=True)
    data: dict[str, Any] = {
        "model": model,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "dimensions": c.dimension_list(file_=model),
        "features": c.feature_list(file_=model),
        "bounding_box": c.geometry_bound_box(file_=model),
    }
    if model.lower().endswith(".asm"):
        try:
            data["bom_paths"] = c.bom_get_paths(file_=model)
        except Exception as exc:
            data["bom_paths_error"] = str(exc)
    return data


def validate_against_live_model(plan: dict[str, Any], host: str | None = None,
                                port: int | None = None) -> dict[str, Any]:
    plan = validate_plan(plan)
    c = connect_creo(host, port)
    model = plan["template"]
    c.file_open(model, display=True, activate=True)
    dimension_rows = c.dimension_list(file_=model)
    available = {str(d.get("name")) for d in dimension_rows if d.get("name") is not None}
    requested = set(plan.get("dimensions", {}))
    missing = sorted(requested - available)
    return {
        "ok": not missing,
        "model": model,
        "requested_dimensions": sorted(requested),
        "missing_dimensions": missing,
        "available_dimension_count": len(available),
    }


def execute_plan(plan: dict[str, Any], host: str | None = None, port: int | None = None,
                 save: bool = True) -> dict[str, Any]:
    """Execute allowlisted Creopyson operations only. No AI-generated code is executed."""
    plan = validate_plan(plan)
    c = connect_creo(host, port)
    model = plan["template"]
    c.file_open(model, display=True, activate=True)

    before_rows = c.dimension_list(file_=model)
    available = {str(d.get("name")) for d in before_rows if d.get("name") is not None}
    missing = set(plan.get("dimensions", {})) - available
    if missing:
        raise ValueError(f"Refusing execution. Dimensions not present in {model}: {sorted(missing)}")

    applied: dict[str, float] = {}
    for name, value in plan.get("dimensions", {}).items():
        c.dimension_set(name, float(value), file_=model)
        applied[name] = float(value)

    c.file_regenerate(file_=model)
    try:
        open_errors = c.file_open_errors(file_=model)
    except TypeError:
        open_errors = c.file_open_errors()
    if open_errors:
        raise RuntimeError(f"Creo reported model errors after regeneration: {open_errors}")

    observed_rows = c.dimension_list(file_=model)
    observed = {str(d.get("name")): d.get("value") for d in observed_rows if d.get("name") is not None}
    mismatches = {}
    for name, value in applied.items():
        actual = observed.get(name)
        try:
            good = actual is not None and math.isclose(float(actual), value, rel_tol=1e-7, abs_tol=1e-6)
        except (TypeError, ValueError):
            good = False
        if not good:
            mismatches[name] = {"requested": value, "observed": actual}
    if mismatches:
        raise RuntimeError(f"Dimension verification failed: {mismatches}")

    if save and plan.get("output", {}).get("save", True):
        c.file_save(file_=model)

    drawing_result = None
    drawing = plan.get("drawing")
    if drawing:
        drawing_result = c.drawing_create(
            template=drawing["template"], model=model, drawing=drawing.get("name"),
            scale=drawing.get("scale"), display=True, activate=True,
        )
        for view in drawing.get("general_views", []):
            c.drawing_create_gen_view(
                model_view=view["model_view"], point=view["point"], drawing=drawing_result,
                view=view.get("name"), sheet=view.get("sheet"), model=view.get("model"),
                scale=view.get("scale"), display_data=view.get("display_data"),
                exploded=view.get("exploded"),
            )
        for view in drawing.get("projected_views", []):
            c.drawing_create_proj_view(
                parent_view=view["parent_view"], point=view["point"], drawing=drawing_result,
                view=view.get("name"), sheet=view.get("sheet"),
                display_data=view.get("display_data"), exploded=view.get("exploded"),
            )
        c.drawing_regenerate(drawing=drawing_result)
        if save and plan.get("output", {}).get("save", True):
            c.file_save(file_=drawing_result)

    return {
        "ok": True,
        "model": model,
        "dimensions_applied": applied,
        "drawing": drawing_result,
        "saved": bool(save and plan.get("output", {}).get("save", True)),
        "warning": "Review regeneration, geometry, annotations, tolerances, GD&T and manufacturing intent in Creo before release.",
    }


def save_json(path: str | Path, data: Any) -> None:
    Path(path).write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
