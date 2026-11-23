"""Deterministic dimension intervals and independent-variable RSS stacks."""
from __future__ import annotations
from dataclasses import dataclass
from math import sqrt
from typing import Sequence


@dataclass(frozen=True)
class Interval:
    low: float
    high: float

    def __post_init__(self):
        if self.low > self.high:
            raise ValueError(f"Invalid interval [{self.low}, {self.high}]")

    @staticmethod
    def from_tolerance(nominal: float, minus: float, plus: float) -> "Interval":
        if minus < 0 or plus < 0:
            raise ValueError("Tolerance magnitudes cannot be negative")
        return Interval(nominal - minus, nominal + plus)

    @property
    def center(self) -> float:
        return (self.low + self.high) / 2

    @property
    def width(self) -> float:
        return self.high - self.low

    def __add__(self, other: "Interval") -> "Interval":
        return Interval(self.low + other.low, self.high + other.high)

    def __sub__(self, other: "Interval") -> "Interval":
        return Interval(self.low - other.high, self.high - other.low)

    def __mul__(self, coefficient: float) -> "Interval":
        return Interval(min(self.low * coefficient, self.high * coefficient),
                        max(self.low * coefficient, self.high * coefficient))


@dataclass(frozen=True)
class StackTerm:
    name: str
    nominal: float
    minus: float
    plus: float
    coefficient: float = 1.0

    @classmethod
    def from_dict(cls, d: dict) -> "StackTerm":
        return cls(name=str(d["name"]), nominal=float(d.get("nominal", 0)),
                   minus=float(d.get("minus", 0)), plus=float(d.get("plus", 0)),
                   coefficient=float(d.get("coefficient", 1)))

    @property
    def interval(self) -> Interval:
        return Interval.from_tolerance(self.nominal, self.minus, self.plus) * self.coefficient


def worst_case_stack(nominal_base: float, terms: Sequence[StackTerm]) -> Interval:
    out = Interval(nominal_base, nominal_base)
    for term in terms:
        out = out + term.interval
    return out


def rss_stack(nominal_base: float, terms: Sequence[StackTerm], *,
              tolerance_is: str = "three_sigma") -> dict:
    """RSS for independent, centered normal variables; asymmetry is not modeled.

    Under the three_sigma assumption, symmetric ±tolerance equals ±3 sigma.
    This is NOT a process capability or distribution-fit estimate.
    """
    if tolerance_is != "three_sigma":
        raise ValueError("Only three_sigma is supported")
    mean = nominal_base + sum(x.coefficient * x.nominal for x in terms)
    sigma_sq = sum((x.coefficient * max(x.minus, x.plus) / 3.0) ** 2 for x in terms)
    sigma = sqrt(sigma_sq)
    return {"mean": mean, "sigma": sigma, "lower_3sigma": mean - 3*sigma,
            "upper_3sigma": mean + 3*sigma,
            "assumption": "Independent centered normal variations, supplied bounds = +/-3 sigma; asymmetry approximated conservatively"}
