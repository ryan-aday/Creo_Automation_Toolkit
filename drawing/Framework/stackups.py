"""Deterministic, first-order linear, one-dimensional tolerance chains."""
import math


def finite(x, name):
    if isinstance(x, bool) or not isinstance(x, (float, int)) or not math.isfinite(x):
        raise ValueError(f"{name} must be a finite number")
    return float(x)


def evaluate_chain(chain, known_parts=()):
    name = chain["name"]
    units = chain["units"].strip()
    if not units:
        raise ValueError("Specify common chain units.")
    terms = chain["terms"]
    if not terms:
        raise ValueError(f"{name}: at least one term required")
    ids = [t["id"] for t in terms]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{name}: repeated contributors must be combined or modeled explicitly, not counted as independent terms")
    nominal = finite(chain.get("offset", 0), "offset")
    rows, warnings = [], []
    known = set(x.casefold() for x in known_parts)
    for t in terms:
        if t["units"] != units:
            raise ValueError(f"{name}: explicit common units required (no automatic conversion)")
        v = finite(t["nominal"], "nominal")
        l = finite(t["lower_dev"], "lower_dev")
        u = finite(t["upper_dev"], "upper_dev")
        c = finite(t["coefficient"], "coefficient")
        if not l <= 0 <= u:
            raise ValueError(f"{t['id']}: require lower_dev <= 0 <= upper_dev")
        if c == 0:
            raise ValueError(f"{t['id']}: zero-sensitivity contributor should be removed from this chain")
        if not t.get("part") or not t.get("feature"):
            warnings.append(f"{t['id']}: part or feature reference missing.")
        elif t["part"].casefold() not in known:
            warnings.append(f"{t['id']}: contributor part is not present in the CAD snapshot.")
        a, b = sorted((c*l, c*u))
        nominal += c*v
        rows.append({**t, "signed_nominal": c*v, "signed_lower_dev": a, "signed_upper_dev": b})
    lower = math.fsum(t["signed_lower_dev"] for t in rows)
    upper = math.fsum(t["signed_upper_dev"] for t in rows)
    wc = [nominal + lower, nominal + upper]
    rss = None
    if chain.get("assume_independent_equal_coverage") is True:
        rss = [nominal-math.sqrt(math.fsum(t["signed_lower_dev"]**2 for t in rows)),
               nominal+math.sqrt(math.fsum(t["signed_upper_dev"]**2 for t in rows))]
        warnings.append("Directional RSS is a screening estimate under independent contributors and comparable coverage; not a yield or guaranteed limit.")
    else:
        warnings.append("RSS withheld: comparable statistical coverage and independence not asserted.")
    requirement = chain.get("required_interval")
    status, rss_screen = "not_specified", "not_evaluated"
    if requirement is not None:
        if not isinstance(requirement, list) or len(requirement) != 2:
            raise ValueError("required_interval must be [minimum, maximum]")
        a, b = (finite(x, "required_interval") for x in requirement)
        if a > b:
            raise ValueError("Reversed requirement interval")
        status = "within_interval" if a <= wc[0] and wc[1] <= b else "outside_interval"
        if rss:
            rss_screen = "within_interval" if a <= rss[0] and rss[1] <= b else "outside_interval"
    if not all(math.isfinite(v) for v in [nominal,*wc,*(rss or [])]):
        raise ValueError("Nonfinite stack result")
    if any(t.get("critical") is not False for t in rows):
        warnings.append("One or more contributors have critical/unknown status; retain associated drawing information until engineering review.")
    return {"name": name, "units": units, "nominal": nominal,
            "worst_case": wc, "rss_screening_interval": rss,
            "required_interval": requirement, "worst_case_comparison": status,
            "rss_comparison": rss_screen, "contributors": rows, "warnings": warnings,
            "method": "First-order signed linear chain; no nonlinear/GD&T tolerance-zone or correlation solving."}
