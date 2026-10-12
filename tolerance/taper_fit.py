#!/usr/bin/env python3
"""Hollow tapered shaft / tapered bore: worst-case, RSS/MRSS, Monte Carlo.

The clearance model is a conical, rigid-body, small-tilt engineering approximation.
All diameter and length parameters are expressed in one user-selected unit.
Angle parameters are in DEGREES, expressed as HALF-ANGLES to the shaft axis.
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

NAMES = (
    "shaft_od", "shaft_id", "hole_entry_dia", "shaft_half_angle_deg",
    "hole_half_angle_deg", "engagement_length", "radial_offset",
    "axis_tilt_deg", "axial_advance",
)
ANG = math.pi / 180.0


@dataclass(frozen=True)
class Dimension:
    nominal: float
    lower: float = 0.0  # signed deviation from nominal, usually <= 0
    upper: float = 0.0  # signed deviation from nominal, usually >= 0

    @classmethod
    def parse(cls, data: dict[str, Any], name: str) -> "Dimension":
        try:
            out = cls(float(data["nominal"]), float(data.get("lower", 0.0)),
                      float(data.get("upper", 0.0)))
        except (KeyError, ValueError, TypeError) as ex:
            raise ValueError(f"Invalid dimension '{name}': {ex}") from ex
        if not all(map(math.isfinite, (out.nominal, out.lower, out.upper))):
            raise ValueError(f"'{name}' contains non-finite values")
        if not out.lower <= 0 <= out.upper:
            raise ValueError(f"'{name}' needs lower <= 0 <= upper deviations")
        return out

    @property
    def lo(self) -> float:
        return self.nominal + self.lower

    @property
    def hi(self) -> float:
        return self.nominal + self.upper

    @property
    def midpoint(self) -> float:
        return (self.lo + self.hi) / 2.0

    @property
    def half_range(self) -> float:
        return (self.hi - self.lo) / 2.0

    @property
    def sigma(self) -> float:
        # Statistical convention: tolerance interval interpreted as +/-3 sigma.
        return self.half_range / 3.0


def sample_config() -> dict[str, Any]:
    return {
        "description": "Illustrative dimensions only: replace with drawing values.",
        "unit": "mm",
        "parameters": {
            "shaft_od": {"nominal": 20.0, "lower": -0.02, "upper": 0.02},
            "shaft_id": {"nominal": 8.0, "lower": -0.05, "upper": 0.05},
            "hole_entry_dia": {"nominal": 20.2, "lower": -0.02, "upper": 0.02},
            "shaft_half_angle_deg": {"nominal": 2.0, "lower": -0.03, "upper": 0.03},
            "hole_half_angle_deg": {"nominal": 2.05, "lower": -0.03, "upper": 0.03},
            "engagement_length": {"nominal": 12.0, "lower": -0.10, "upper": 0.10},
            "radial_offset": {"nominal": 0.01, "lower": -0.01, "upper": 0.01},
            "axis_tilt_deg": {"nominal": 0.03, "lower": -0.02, "upper": 0.02},
            "axial_advance": {"nominal": 0.0, "lower": -0.05, "upper": 0.05},
        },
        "requirements": {
            "min_local_clearance": 0.04,
            "max_local_clearance": 0.35,
            "min_wall_thickness": 3.0
        },
        "mrss_factor": 1.5,
        "monte_carlo_samples": 30000,
        "seed": 42,
        "profile_stations": 101,
    }


def read_config(data: dict[str, Any]) -> tuple[dict[str, Dimension], dict[str, Any]]:
    if not isinstance(data.get("parameters"), dict):
        raise ValueError("Config must contain a 'parameters' object")
    params = {k: Dimension.parse(data["parameters"][k], k) for k in NAMES}
    for key in ("shaft_od", "shaft_id", "hole_entry_dia", "engagement_length"):
        if params[key].lo <= 0:
            raise ValueError(f"'{key}' must be strictly positive at its lower limit")
    for key in ("shaft_half_angle_deg", "hole_half_angle_deg", "axis_tilt_deg", "radial_offset"):
        if params[key].lo < 0:
            raise ValueError(f"'{key}' must be nonnegative over its tolerance band")
    for key in ("shaft_half_angle_deg", "hole_half_angle_deg"):
        if params[key].hi >= 45:
            raise ValueError("Half taper angles must be below 45 degrees")
    if params["axis_tilt_deg"].hi > 2:
        raise ValueError("Tilt is limited to <= 2 degrees for the small-angle approximation")
    if params["shaft_id"].hi >= params["shaft_od"].lo:
        raise ValueError("The hollow shaft's inner diameter may equal/exceed entry outer diameter")
    req = data.get("requirements", {})
    if not isinstance(req, dict):
        raise ValueError("'requirements' must be an object")
    for k in ("min_local_clearance", "max_local_clearance", "min_wall_thickness"):
        if k not in req or not math.isfinite(float(req[k])):
            raise ValueError(f"Missing/invalid requirement: '{k}'")
    if req["min_local_clearance"] > req["max_local_clearance"]:
        raise ValueError("Minimum allowed clearance exceeds maximum")
    if req["min_wall_thickness"] < 0:
        raise ValueError("Minimum wall thickness must be >= 0")
    fac = float(data.get("mrss_factor", 1.5))
    if fac < 1 or not math.isfinite(fac):
        raise ValueError("mrss_factor must be finite and >= 1")
    for key in ("monte_carlo_samples", "profile_stations"):
        if int(data.get(key, 100)) < (2 if key == "profile_stations" else 1):
            raise ValueError(f"'{key}' is too small")
    return params, data


def _d(parameters: dict[str, np.ndarray | float], key: str):
    return parameters[key]


def geometry(p: dict[str, Any], q: Any) -> dict[str, Any]:
    """Compute clearances at fractional depth q (0=entrance; 1=engagement end).

    e(z)=radial_offset + z*tan(axis_tilt) represents a conservative alignment
    bound; bore/shaft circles are compared in cross-sections normal to datum axis.
    """
    z = q * _d(p, "engagement_length")
    ts = np.tan(_d(p, "shaft_half_angle_deg") * ANG)
    th = np.tan(_d(p, "hole_half_angle_deg") * ANG)
    tt = np.tan(_d(p, "axis_tilt_deg") * ANG)
    dshaft = _d(p, "shaft_od") - 2.0 * (z - _d(p, "axial_advance")) * ts
    dhole = _d(p, "hole_entry_dia") - 2.0 * z * th
    e = _d(p, "radial_offset") + z * tt
    clearance = dhole - dshaft
    return {
        "z": z, "shaft_diameter": dshaft, "hole_diameter": dhole,
        "diametric_clearance": clearance, "radial_offset_envelope": e,
        "min_local_diametric_clearance": clearance - 2.0 * e,
        "max_local_diametric_clearance": clearance + 2.0 * e,
        "wall_thickness": (dshaft - _d(p, "shaft_id")) / 2.0,
    }


def param_values(dims: dict[str, Dimension], variant: str) -> dict[str, float]:
    return {k: float(getattr(v, variant)) for k, v in dims.items()}


def grid_corners(dims: dict[str, Dimension]) -> dict[str, np.ndarray]:
    coords = itertools.product(*[(v.lo, v.hi) for v in dims.values()])
    values = np.asarray(list(coords), dtype=float)
    return {k: values[:, i] for i, k in enumerate(dims.keys())}


def gradient_local(p: dict[str, float], q: float, sign: float = -1.) -> dict[str, float]:
    """First-order derivatives of local diametric clearance wrt input dimensions.

    sign=-1: minimum local clearance; sign=+1: maximum local clearance.
    q is a FIXED fractional position, so engagement-length uncertainty is included.
    """
    a = p["shaft_half_angle_deg"] * ANG
    b = p["hole_half_angle_deg"] * ANG
    t = p["axis_tilt_deg"] * ANG
    L = p["engagement_length"]
    advance = p["axial_advance"]
    return {
        "shaft_od": -1., "shaft_id": 0., "hole_entry_dia": 1.,
        "shaft_half_angle_deg": 2. * (q * L - advance) * ANG / math.cos(a)**2,
        "hole_half_angle_deg": -2. * q * L * ANG / math.cos(b)**2,
        "engagement_length": q * (2. * math.tan(a) - 2. * math.tan(b)
                                  + sign * 2. * math.tan(t)),
        "radial_offset": 2. * sign,
        "axis_tilt_deg": sign * 2. * q * L * ANG / math.cos(t)**2,
        "axial_advance": -2. * math.tan(a),
    }


def rss_metrics(dims: dict[str, Dimension], p: dict[str, float], q: float,
                sign: float, mrss_factor: float) -> dict[str, Any]:
    gradient = gradient_local(p, q, sign=sign)
    contrib = {k: gradient[k] * dims[k].half_range for k in NAMES}
    variance = sum(val**2 for val in contrib.values())
    rss3 = math.sqrt(variance)
    mean_geometry = geometry(p, q)
    metric = ("min_local_diametric_clearance" if sign < 0
              else "max_local_diametric_clearance")
    return {
        "center": float(mean_geometry[metric]),
        "rss_3sigma_half_width": rss3,
        "mrss_half_width": mrss_factor * rss3,
        "sigma": rss3 / 3.,
        "contributors": {k: {"signed_effect_3sigma": float(contrib[k]),
                             "variance_share_pct": 100. * contrib[k]**2 / variance
                             if variance else 0.} for k in NAMES},
    }


def sample_bounded_normal(rng: np.random.Generator, d: Dimension, n: int) -> np.ndarray:
    """Independent midpoint-centered normal, rejection truncated to drawing limits.

    Tolerance half-range = 3 sigma; repeated rare tail draws keep samples in spec.
    """
    if d.sigma == 0:
        return np.full(n, d.midpoint)
    out = rng.normal(d.midpoint, d.sigma, n)
    invalid = (out < d.lo) | (out > d.hi)
    while np.any(invalid):
        out[invalid] = rng.normal(d.midpoint, d.sigma, int(np.sum(invalid)))
        invalid = (out < d.lo) | (out > d.hi)
    return out


def monte_carlo(dims: dict[str, Dimension], n: int, seed: int,
                requirements: dict[str, float]) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    rng = np.random.default_rng(seed)
    p = {k: sample_bounded_normal(rng, d, n) for k, d in dims.items()}
    entry, end = geometry(p, 0.), geometry(p, 1.)
    min_g = np.minimum(entry["min_local_diametric_clearance"],
                       end["min_local_diametric_clearance"])
    max_g = np.maximum(entry["max_local_diametric_clearance"],
                       end["max_local_diametric_clearance"])
    # A shaft with nonnegative outward-to-inward taper has its thinnest wall at z=L.
    min_wall = np.minimum(entry["wall_thickness"], end["wall_thickness"])
    # Shaft and hole inner diameter must stay positive at both axial endpoints.
    valid_geom = ((entry["shaft_diameter"] > p["shaft_id"]) &
                  (end["shaft_diameter"] > p["shaft_id"]) &
                  (entry["hole_diameter"] > 0) & (end["hole_diameter"] > 0))
    pass_mc = ((min_g >= requirements["min_local_clearance"]) &
               (max_g <= requirements["max_local_clearance"]) &
               (min_wall >= requirements["min_wall_thickness"]) & valid_geom)
    metrics = {"minimum_local_clearance": min_g,
               "maximum_local_clearance": max_g, "minimum_wall_thickness": min_wall}
    failures = int(np.sum(~pass_mc))
    # Two-sided 95% Wilson interval on binomial failure probability.
    z95 = 1.959963984540054
    reject_frac = failures / n
    wden = 1 + z95*z95/n
    wmid = (reject_frac + z95*z95/(2*n))/wden
    whalf = z95 * math.sqrt(reject_frac*(1-reject_frac)/n +
                            z95*z95/(4*n*n))/wden
    out = {"samples": n, "seed": seed,
           "pass_count": int(np.sum(pass_mc)),
           "fail_count": failures,
           "reject_fraction_95pct_wilson_interval":
               [max(0., wmid-whalf), min(1., wmid+whalf)],
           "estimated_yield_pct": 100. * float(np.mean(pass_mc)),
           "estimated_reject_ppm": 1e6 * float(1. - np.mean(pass_mc)),
           "invalid_geometry_count": int(np.sum(~valid_geom)), "metrics": {}}
    for name, values in metrics.items():
        out["metrics"][name] = {
            "mean": float(np.mean(values)), "std": float(np.std(values, ddof=1)) if n > 1 else 0.,
            "min_sampled": float(np.min(values)), "max_sampled": float(np.max(values)),
            "p0_135": float(np.percentile(values, 0.135)),
            "p50": float(np.percentile(values, 50)),
            "p99_865": float(np.percentile(values, 99.865)),
        }
    return out, {**metrics, "passed": pass_mc}


def _float_results(g: dict[str, Any]) -> dict[str, float]:
    return {k: float(v) for k, v in g.items()}


def run_analysis(config: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, float]], dict[str, np.ndarray]]:
    dims, cfg = read_config(config)
    req = {k: float(v) for k, v in cfg["requirements"].items()}
    fac = float(cfg.get("mrss_factor", 1.5))
    npoints = int(cfg.get("profile_stations", 101))
    n = int(cfg.get("monte_carlo_samples", 30000))
    seed = int(cfg.get("seed", 42))
    pnom = param_values(dims, "nominal")
    pmid = param_values(dims, "midpoint")
    cor = grid_corners(dims)
    qs = np.linspace(0., 1., npoints)
    profile = []
    for q in qs:
        gn = geometry(pnom, float(q))
        wc = geometry(cor, float(q))
        min_rss = rss_metrics(dims, pmid, float(q), -1., fac)
        max_rss = rss_metrics(dims, pmid, float(q), 1., fac)
        profile.append({
            "fraction": float(q), "z_nominal": float(gn["z"]),
            "shaft_od_nominal": float(gn["shaft_diameter"]),
            "hole_dia_nominal": float(gn["hole_diameter"]),
            "diametric_clearance_nominal": float(gn["diametric_clearance"]),
            "min_local_nominal": float(gn["min_local_diametric_clearance"]),
            "max_local_nominal": float(gn["max_local_diametric_clearance"]),
            "wall_nominal": float(gn["wall_thickness"]),
            "min_local_worst_case": float(np.min(wc["min_local_diametric_clearance"])),
            "max_local_worst_case": float(np.max(wc["max_local_diametric_clearance"])),
            "min_wall_worst_case": float(np.min(wc["wall_thickness"])),
            "min_local_rss_center": min_rss["center"],
            "min_local_rss_low": min_rss["center"] - min_rss["rss_3sigma_half_width"],
            "min_local_rss_high": min_rss["center"] + min_rss["rss_3sigma_half_width"],
            "min_local_mrss_low": min_rss["center"] - min_rss["mrss_half_width"],
            "min_local_mrss_high": min_rss["center"] + min_rss["mrss_half_width"],
            "max_local_rss_center": max_rss["center"],
            "max_local_rss_low": max_rss["center"] - max_rss["rss_3sigma_half_width"],
            "max_local_rss_high": max_rss["center"] + max_rss["rss_3sigma_half_width"],
            "max_local_mrss_low": max_rss["center"] - max_rss["mrss_half_width"],
            "max_local_mrss_high": max_rss["center"] + max_rss["mrss_half_width"],
        })
    # Exact extrema lie at one of the engagement endpoints for the adopted model.
    start_nom, stop_nom = geometry(pnom, 0.), geometry(pnom, 1.)
    start_wc, stop_wc = geometry(cor, 0.), geometry(cor, 1.)
    worst_min = float(min(np.min(start_wc["min_local_diametric_clearance"]),
                          np.min(stop_wc["min_local_diametric_clearance"])))
    worst_max = float(max(np.max(start_wc["max_local_diametric_clearance"]),
                          np.max(stop_wc["max_local_diametric_clearance"])))
    worst_wall = float(min(np.min(start_wc["wall_thickness"]),
                           np.min(stop_wc["wall_thickness"])))
    min_hole_d = float(min(np.min(start_wc["hole_diameter"]),
                           np.min(stop_wc["hole_diameter"])))
    if min_hole_d <= 0:
        raise ValueError("Worst-case hole diameter becomes non-positive; check dimensions")
    nominal_min = float(min(start_nom["min_local_diametric_clearance"],
                            stop_nom["min_local_diametric_clearance"]))
    nominal_max = float(max(start_nom["max_local_diametric_clearance"],
                            stop_nom["max_local_diametric_clearance"]))
    nominal_wall = float(min(start_nom["wall_thickness"], stop_nom["wall_thickness"]))
    slope_center = 2. * (math.tan(pnom["shaft_half_angle_deg"] * ANG) -
                          math.tan(pnom["hole_half_angle_deg"] * ANG))
    intercept_center = float(start_nom["diametric_clearance"])
    root = -intercept_center / slope_center if abs(slope_center) > 1e-12 else None
    mc, sample_values = monte_carlo(dims, n, seed, req)
    index_critical = int(np.argmin([r["min_local_rss_center"] for r in profile]))
    crit = profile[index_critical]
    crit_rss = rss_metrics(dims, pmid, crit["fraction"], -1., fac)
    contributors = sorted(crit_rss["contributors"].items(),
                          key=lambda x: x[1]["variance_share_pct"], reverse=True)
    verdict = (worst_min >= req["min_local_clearance"] and
               worst_max <= req["max_local_clearance"] and
               worst_wall >= req["min_wall_thickness"] and
               worst_wall > 0)
    out = {
        "unit": str(cfg.get("unit", "mm")),
        "angle_convention": "half angle measured from central axis (degrees)",
        "required_limits": req,
        "nominal": {
            "minimum_local_clearance": nominal_min,
            "maximum_local_clearance": nominal_max,
            "minimum_wall_thickness": nominal_wall,
            "diametric_clearance_entrance": intercept_center,
            "diametric_clearance_end": float(stop_nom["diametric_clearance"]),
            "shaft_diameter_end": float(stop_nom["shaft_diameter"]),
            "hole_diameter_end": float(stop_nom["hole_diameter"]),
            "taper_diameter_change_per_length_shaft": 2 * math.tan(pnom["shaft_half_angle_deg"]*ANG),
            "taper_diameter_change_per_length_hole": 2 * math.tan(pnom["hole_half_angle_deg"]*ANG),
            "centered_clearance_zero_crossing_z": root,
            "zero_crossing_within_engagement": bool(root is not None and 0 <= root <= pnom["engagement_length"]),
            "taper_half_angle_mismatch_deg": pnom["hole_half_angle_deg"] - pnom["shaft_half_angle_deg"],
        },
        "worst_case": {
            "minimum_local_clearance": worst_min,
            "maximum_local_clearance": worst_max,
            "minimum_wall_thickness": worst_wall,
            "passes_all_requirements": bool(verdict),
            "margin_min_clearance": worst_min - req["min_local_clearance"],
            "margin_max_clearance": req["max_local_clearance"] - worst_max,
            "margin_min_wall": worst_wall - req["min_wall_thickness"],
        },
        "rss_mrss": {
            "definition": "RSS first-order 3sigma with tolerance half-ranges assumed +/-3sigma; MRSS=factor*RSS",
            "factor_mrss": fac,
            "critical_fraction_by_statistical_center": crit["fraction"],
            "critical_z_nominal": crit["z_nominal"],
            "critical_local_clearance": crit_rss,
            "sensitivity_ranking": [{"parameter": k, **v} for k, v in contributors],
            "note": "Stationwise linearized RSS/MRSS are not rigorous envelopes of the minimum-across-depth statistic.",
        },
        "monte_carlo": mc,
        "input_dimensions": {k: {"nominal": v.nominal, "lower_dev": v.lower,
                                 "upper_dev": v.upper, "lower_limit": v.lo,
                                 "upper_limit": v.hi, "stat_midpoint": v.midpoint,
                                 "assumed_sigma": v.sigma} for k, v in dims.items()},
        "model_limitations": [
            "Ideal circular rigid cones; no elastic contact, friction, roughness, or press-fit stress",
            "Signed radial offset and tilt directions are unknown: envelope assumes they reinforce",
            "Small-angle projected cross sections approximate noncoaxial geometry (tilt <=2 degrees)",
            "No roundness, cylindricity, true position, runout, MMC bonus, or covariance model",
            "Shaft must physically extend far enough to cover the engagement after axial advance",
            "Process midpoint treated as statistical mean; tolerances treated as +/-3sigma truncated normals",
        ],
    }
    return out, profile, sample_values


def save_report(output: Path, result: dict[str, Any], profile: list[dict[str, float]],
                samples: dict[str, np.ndarray], charts: bool) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (output / "clearance_profile.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(profile[0]))
        writer.writeheader()
        writer.writerows(profile)
    with (output / "monte_carlo_samples.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["minimum_local_clearance", "maximum_local_clearance",
                         "minimum_wall_thickness", "passed"])
        for vals in zip(samples["minimum_local_clearance"],
                        samples["maximum_local_clearance"],
                        samples["minimum_wall_thickness"], samples["passed"]):
            writer.writerow([float(vals[0]), float(vals[1]), float(vals[2]), int(vals[3])])
    if charts:
        try:
            import matplotlib.pyplot as plt
        except ImportError as ex:
            raise RuntimeError("Charts require matplotlib (pip install matplotlib)") from ex
        x = np.asarray([row["z_nominal"] for row in profile]); unit = result["unit"]
        fig, ax = plt.subplots(figsize=(10, 5.5))
        for name, label in [
            ("min_local_nominal", "Nominal minimum local clearance"),
            ("min_local_worst_case", "Worst-case minimum local clearance"),
            ("min_local_rss_center", "Process-center minimum local clearance"),
        ]:
            ax.plot(x, [row[name] for row in profile], label=label)
        ax.fill_between(x, [row["min_local_rss_low"] for row in profile],
                        [row["min_local_rss_high"] for row in profile],
                        alpha=0.20, label="RSS process center ±3σ (linearized)")
        ax.plot(x, [row["min_local_mrss_low"] for row in profile], "--", label="MRSS lower estimate")
        ax.axhline(result["required_limits"]["min_local_clearance"], color="black", lw=1,
                   label="Required minimum local clearance")
        ax.set(xlabel=f"Engagement depth ({unit})", ylabel=f"Diametric clearance ({unit})",
               title="Tapered shaft/bore fit: clearance vs engagement")
        ax.grid(alpha=0.3); ax.legend(fontsize=8)
        fig.tight_layout(); fig.savefig(output / "clearance_profile.png", dpi=180); plt.close(fig)
        fig, ax = plt.subplots(figsize=(9, 5))
        ax.hist(samples["minimum_local_clearance"], bins=70)
        ax.axvline(result["required_limits"]["min_local_clearance"], color="black", lw=1.5,
                   label="Minimum clearance requirement")
        ax.set(xlabel=f"Minimum local diametric clearance ({unit})",
               ylabel="Simulated assemblies", title="Monte Carlo: minimum clearance")
        ax.legend(); fig.tight_layout()
        fig.savefig(output / "minimum_clearance_histogram.png", dpi=180)
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init-config", metavar="FILE", type=Path,
                        help="Write editable example JSON configuration and exit")
    parser.add_argument("--config", type=Path, help="Input JSON (defaults to built-in example)")
    parser.add_argument("--output-dir", type=Path, default=Path("taper_fit_results"))
    parser.add_argument("--samples", type=int, help="Override Monte Carlo sample count")
    parser.add_argument("--seed", type=int, help="Override random seed")
    parser.add_argument("--no-plots", action="store_true", help="Omit matplotlib PNG plots")
    args = parser.parse_args()
    if args.init_config:
        args.init_config.parent.mkdir(parents=True, exist_ok=True)
        args.init_config.write_text(json.dumps(sample_config(), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote editable configuration: {args.init_config}")
        return
    config = json.loads(args.config.read_text(encoding="utf-8")) if args.config else sample_config()
    if args.samples is not None: config["monte_carlo_samples"] = args.samples
    if args.seed is not None: config["seed"] = args.seed
    result, profile, samples = run_analysis(config)
    save_report(args.output_dir, result, profile, samples, charts=not args.no_plots)
    wc, mc = result["worst_case"], result["monte_carlo"]
    unit = result["unit"]
    print("HOLLOW TAPERED SHAFT / TAPERED HOLE FIT")
    print("Angles are half angles; negative clearance indicates interference.")
    print(f"Worst-case min local diametric clearance : {wc['minimum_local_clearance']:.6f} {unit}")
    print(f"Worst-case max local diametric clearance : {wc['maximum_local_clearance']:.6f} {unit}")
    print(f"Worst-case minimum shaft wall thickness : {wc['minimum_wall_thickness']:.6f} {unit}")
    print(f"Worst-case spec compliance              : {'PASS' if wc['passes_all_requirements'] else 'FAIL'}")
    crit = result["rss_mrss"]["critical_local_clearance"]
    print(f"RSS ±3σ at center-critical depth         : ±{crit['rss_3sigma_half_width']:.6f} {unit}")
    print(f"MRSS ± at same depth                    : ±{crit['mrss_half_width']:.6f} {unit}")
    print(f"Monte Carlo estimated conforming yield  : {mc['estimated_yield_pct']:.3f}% ({mc['samples']:,} trials)")
    print(f"Results written to: {args.output_dir.resolve()}")


if __name__ == "__main__":
    main()
