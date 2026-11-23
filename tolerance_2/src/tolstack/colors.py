"""Face color meanings; all stored colors are normalized RGB floats in [0,1]."""
from __future__ import annotations
from math import sqrt

PALETTE: dict[str, tuple[float, float, float]] = {
    "critical_wall": (0.86, 0.32, 0.32),
    "clearance": (0.90, 0.64, 0.23),
    "gland_floor": (0.23, 0.48, 0.87),
    "gland_wall": (0.25, 0.65, 0.43),
    "mating_seal": (0.63, 0.42, 0.85),
    "datum": (0.55, 0.60, 0.68),
    "neutral": (0.73, 0.76, 0.78),
}


def classify(rgb: tuple[float, float, float] | None,
             palette: dict[str, tuple[float, float, float]] | None = None,
             max_rgb_distance: float = 0.045) -> str:
    if rgb is None:
        return "uncolored"
    p = palette or PALETTE
    ordered = sorted((sqrt(sum((a-b)**2 for a,b in zip(rgb,v))),k) for k,v in p.items())
    return ordered[0][1] if ordered and ordered[0][0] <= max_rgb_distance else "unknown_color"
