"""The limits of the persuasive flow: Table 3 of its specification, and Equation 1.

``PersuasiveParameters`` holds the eight limits of Table 3 that a project or a run may change.
(The ninth, the number of retries of a failed request T_max, is the existing ``parameters.t_max``
and is not repeated here.) Three places can give a value, and the nearest wins (PJ-5):

1. a value given when the run is started (``shannon run``);
2. the project's default, in the project's own files;
3. the settings (``persuasive.*`` in ``shannon config show``), which start from the built-in
   defaults of ``shannon_writer.config.defaults``.

``PersuasiveParameters.resolve`` takes the three in that order and gives the one set of values a
run uses. ``starting_outline_size`` is Equation 1.

This module reads no file and calls no model.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from fractions import Fraction
from typing import Any, Self

from shannon_writer.config import defaults as d
from shannon_writer.core.jsonio import JsonRecord, reject_unknown_keys

__all__ = ["LEVELS", "PersuasiveParameters", "starting_outline_size"]

LEVELS: tuple[str, ...] = ("run", "project", "settings")
"""The three places a value can come from, nearest first. ``resolve`` reports one of these for
each value."""

_WHOLE = (
    "max_starts",
    "max_rounds",
    "answers_per_question",
    "pause_every",
    "max_revisions",
    "length",
    "min_truths",
)


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class PersuasiveParameters(JsonRecord):
    """The limits of one persuasive run. The defaults are Table 3's."""

    max_starts: int = d.DEFAULT_PERSUASIVE["max_starts"]
    """N_s: the most attempts at an agreement, each from a different starting truth."""
    max_rounds: int = d.DEFAULT_PERSUASIVE["max_rounds"]
    """N_r: the most rounds in each negotiation of an attempt."""
    answers_per_question: int = d.DEFAULT_PERSUASIVE["answers_per_question"]
    """g: the most segments that may answer one question."""
    pause_every: int = d.DEFAULT_PERSUASIVE["pause_every"]
    """X_max: the number of accepted questions between pauses."""
    max_revisions: int = d.DEFAULT_PERSUASIVE["max_revisions"]
    """N_v: the most revision passes after the Reader says no to the draft."""
    length: int = d.DEFAULT_PERSUASIVE["length"]
    """n*: the requested length, in body segments."""
    accept_rate: float = d.DEFAULT_PERSUASIVE["accept_rate"]
    """The share of the Reader's questions expected to be accepted; sizes the starting outline."""
    min_truths: int = d.DEFAULT_PERSUASIVE["min_truths"]
    """n_min: the smallest starting outline, and the fewest truths a project may have."""

    # ------------------------------------------------------------------ checking

    def problems(self) -> list[str]:
        """One line per value that is out of range. An empty list means every value is usable."""
        found: list[str] = []
        for name in _WHOLE:
            value = getattr(self, name)
            if not _is_whole(value) or value < 1:
                found.append(f"{name} must be a whole number of 1 or more (got {value!r})")
        rate = self.accept_rate
        if not _is_number(rate) or not math.isfinite(rate) or not 0 <= rate < 1:
            found.append(
                f"accept_rate must be a number from 0 up to but not including 1 (got {rate!r})"
            )
        return found

    # ------------------------------------------------------------------ Equation 1

    def starting_outline_size(self, truths: int) -> int:
        """The number of truths the starting outline asks for, given ``truths`` in the project.

        Equation 1: ``min(m, max(min_truths, round(length * (1 - accept_rate) - accept_rate)))``,
        where ``m`` is ``truths``. Halves round up. With the defaults and eight or more truths
        it is 4. Raises ValueError when a value is out of range (see ``problems``).
        """
        problems = self.problems()
        if problems:
            raise ValueError("; ".join(problems))
        return starting_outline_size(
            truths,
            length=self.length,
            accept_rate=self.accept_rate,
            min_truths=self.min_truths,
        )

    # ------------------------------------------------------------------ the three levels

    @classmethod
    def resolve(
        cls,
        run: Mapping[str, Any] | None = None,
        project: Mapping[str, Any] | None = None,
        settings: Mapping[str, Any] | Any | None = None,
    ) -> Self:
        """The parameters of a run, from the three places that can set them (PJ-5).

        Each argument is a mapping from parameter name to value, or ``None`` for nothing set.
        ``settings`` may also be the ``persuasive`` section of a loaded ``Settings`` object. A
        value in ``run`` beats ``project``, which beats ``settings``; a name no level sets takes
        the built-in default. Raises ValueError for a name that is not a parameter, or a
        value out of range, and names the level that gave it.
        """
        return cls.resolve_with_sources(run, project, settings)[0]

    @classmethod
    def resolve_with_sources(
        cls,
        run: Mapping[str, Any] | None = None,
        project: Mapping[str, Any] | None = None,
        settings: Mapping[str, Any] | Any | None = None,
    ) -> tuple[Self, dict[str, str]]:
        """As ``resolve``, and also say where each value came from: ``run``, ``project``,
        ``settings`` or ``default`` (set by no level)."""
        layers = {
            "run": dict(run or {}),
            "project": dict(project or {}),
            "settings": _as_mapping(settings),
        }
        allowed = tuple(f.name for f in fields(cls))
        for level, values in layers.items():
            reject_unknown_keys(values, allowed, f"persuasive parameters from the {level}")
        chosen: dict[str, Any] = {}
        sources: dict[str, str] = {}
        for name in allowed:
            sources[name] = "default"
            for level in LEVELS:  # nearest first
                if name in layers[level]:
                    chosen[name] = layers[level][name]
                    sources[name] = level
                    break
        built = cls(**chosen)
        for name in allowed:
            single = [p for p in built.problems() if p.startswith(f"{name} ")]
            if single:
                where = sources[name]
                raise ValueError(
                    f"{single[0]} (from the {where})" if where != "default" else single[0]
                )
        return built, sources

    # ------------------------------------------------------------------ saving

    def to_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build the parameters from a mapping. A missing key takes the default; an unknown key
        raises ValueError."""
        reject_unknown_keys(data, tuple(f.name for f in fields(cls)), "persuasive parameters")
        return cls(**data)


def _as_mapping(source: Mapping[str, Any] | Any | None) -> dict[str, Any]:
    """``source`` as a dict of the parameters it holds, whether it is a mapping or the
    ``persuasive`` section of ``Settings`` (any dataclass whose fields are parameters)."""
    if source is None:
        return {}
    if isinstance(source, Mapping):
        return dict(source)
    return {f.name: getattr(source, f.name) for f in fields(source)}


def starting_outline_size(truths: int, *, length: int, accept_rate: float, min_truths: int) -> int:
    """Equation 1: how many truths the starting outline asks for.

    ``min(m, max(min_truths, round(length * (1 - accept_rate) - accept_rate)))`` where ``m`` is
    ``truths``, the number of truths the project has. In words: take the requested length,
    leave room for the answers the Reader's questions are expected to add, never go below the
    minimum, and never ask for more truths than the project has.

    The rounding is exact (the rate is read as the decimal it was written as) and halves round
    up, so 3.5 gives 4, as does 4.4, not Python's round-half-even.
    """
    if truths < 0:
        raise ValueError("a project cannot have a negative number of truths")
    rate = Fraction(str(accept_rate))
    proof_steps = length * (1 - rate) - rate
    rounded = math.floor(proof_steps + Fraction(1, 2))
    return min(truths, max(min_truths, rounded))
