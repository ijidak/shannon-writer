"""The tunable parameters of a run: the specification's Table 2 with its illustrative defaults.

The field names are fixed. The settings file uses the same names, so ``Parameters.from_dict``
can read its ``parameters`` section directly.

One value is not in Table 2: ``eps_r``, the reorder margin, an addition recorded in ADR 0019.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, Self

from shannon_writer.core.jsonio import JsonRecord, as_tuples, reject_unknown_keys


@dataclass(frozen=True)
class Parameters(JsonRecord):
    """The values of Table 2. Every default is the specification's illustrative value."""

    eps_plan: float = 0.10
    """Largest allowed gap between a section's share of planned utility and of length (PL-5)."""
    rho_open: float = 0.20
    """Largest share of planned utility in the opening (PL-6)."""
    theta_lo: float = 0.5
    """Merge threshold, as a multiple of the median paragraph signal (RS-4)."""
    theta_hi: float = 2.0
    """Split threshold, as a multiple of the median paragraph signal (RS-3)."""
    delta_lo: float = 0.1
    """Lower end of the preferred band for a body paragraph's disjointedness."""
    delta_hi: float = 0.7
    """Upper end of the preferred band for a body paragraph's disjointedness."""
    windows: tuple[int, ...] = (3, 9)
    """Lengths of the n-sentence windows reported (the set W)."""
    eps_d: float = 0.02
    """Stability tolerance for mean disjointedness (LP-1)."""
    eps_gamma: float = 0.05
    """Stability tolerance for signal smoothness (LP-1)."""
    nu_max: int = 0
    """Noise sentences tolerated in a stable measurement (LP-1)."""
    k_max: int = 5
    """Largest number of reshuffles (LP-2)."""
    r_max: int = 2
    """Largest number of re-plans or redrafts."""
    t_max: int = 2
    """Largest number of retries of a failed request (IF-4)."""
    r_exact: int = 8
    """Largest section for which the best paragraph order is required (RS-1)."""
    eps_r: float = 0.3
    """Reorder margin: a section takes a new order only if its cost falls by more than this
    (RS-1). Not in Table 2 (ADR 0019); 0 gives the specification's rule exactly."""
    eps_f: float = 0.05
    """Tolerance of the final check (FD-4)."""

    def __post_init__(self) -> None:
        as_tuples(self, "windows")

    def problems(self) -> list[str]:
        """Return one line per value that is out of range; an empty list means all are usable."""
        found: list[str] = []
        for name in ("eps_plan", "eps_d", "eps_gamma", "eps_f", "eps_r"):
            if getattr(self, name) < 0:
                found.append(f"{name} must not be negative")
        if not 0 < self.rho_open <= 1:
            found.append("rho_open must be above 0 and at most 1")
        if not 0 < self.theta_lo < self.theta_hi:
            found.append("theta_lo must be above 0 and below theta_hi")
        if not 0 <= self.delta_lo <= self.delta_hi <= 1:
            found.append("delta_lo and delta_hi must satisfy 0 <= delta_lo <= delta_hi <= 1")
        if any(w < 1 for w in self.windows) or len(set(self.windows)) != len(self.windows):
            found.append("windows must be distinct whole numbers of at least 1")
        for name in ("nu_max", "k_max", "r_max", "t_max"):
            if getattr(self, name) < 0:
                found.append(f"{name} must not be negative")
        if self.r_exact < 1:
            found.append("r_exact must be at least 1")
        return found

    def to_dict(self) -> dict[str, Any]:
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        data["windows"] = list(self.windows)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build parameters from a mapping. Missing keys take the default; unknown keys raise."""
        reject_unknown_keys(data, tuple(f.name for f in fields(cls)), "parameters")
        return cls(**data)

    @classmethod
    def from_record(cls, data: Mapping[str, Any]) -> Self:
        """Build the parameters a run record was made with (its ``parameters.json``).

        As ``from_dict``, except that a record written before the reorder margin existed has no
        ``eps_r`` and was made without one, so its ``eps_r`` is 0, not the default (ADR 0019).
        """
        if "eps_r" not in data:
            data = {**data, "eps_r": 0.0}
        return cls.from_dict(data)
