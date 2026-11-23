"""Conservative static face-gland envelopes (not qualification criteria)."""
from __future__ import annotations
from dataclasses import asdict, dataclass
from math import pi
from .intervals import Interval


@dataclass(frozen=True)
class FaceGlandResult:
    cross_section_mm: tuple[float, float]
    height_mm: tuple[float, float]
    width_mm: tuple[float, float]
    squeeze_min_pct: float
    squeeze_nominal_pct: float
    squeeze_max_pct: float
    fill_min_pct: float
    fill_nominal_pct: float
    fill_max_pct: float
    squeeze_pass: bool
    fill_pass: bool
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate_face_gland(d: Interval, height: Interval, width: Interval,
                        *, squeeze_min_limit: float = 15., squeeze_max_limit: float = 30.,
                        fill_max_limit: float = 85.) -> FaceGlandResult:
    if min(d.low, height.low, width.low) <= 0:
        raise ValueError("All cross-sectional diameter, width, and height limits must be positive")
    if squeeze_min_limit > squeeze_max_limit:
        raise ValueError("Invalid squeeze limits")
    s_min = 100. * (1. - height.high / d.low)
    s_max = 100. * (1. - height.low / d.high)
    s_nom = 100. * (1. - height.center / d.center)
    f_min = 100. * pi*d.low**2 / (4. * height.high * width.high)
    f_max = 100. * pi*d.high**2 / (4. * height.low * width.low)
    f_nom = 100. * pi*d.center**2 / (4. * height.center * width.center)
    warn = []
    if s_min < 0:
        warn.append("Zero-contact possible: tolerance envelope gives negative squeeze")
    if s_max >= 100:
        warn.append("Geometrically impossible compression in worst case")
    if f_max >= 100:
        warn.append("Potential overfilled gland: worst-case cross-sectional fill >=100%")
    warn.append("2-D rectangular gland approximation: excludes stretch, swelling, thermal expansion, corner radii, extrusion, and compression-set effects")
    return FaceGlandResult((d.low,d.high),(height.low,height.high),(width.low,width.high),
                           s_min,s_nom,s_max, f_min,f_nom,f_max,
                           s_min>=squeeze_min_limit and s_max<=squeeze_max_limit,
                           f_max<=fill_max_limit,warn)
