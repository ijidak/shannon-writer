"""The metric and the outline: what the Planner hands to the rest of the run.

Specification, Section 4.1. The *metric* says what counts as progress toward the reader's goal
and on what scale it is scored; it is fixed for the run (PL-2). The *outline* has one entry per
section, in order, starting with the opening (the section that starts at the title). The outline
carries the metric, as the Outline message of the specification's Table 4 does.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Self

from shannon_writer.core.brief import Brief
from shannon_writer.core.jsonio import JsonRecord, as_tuples


@dataclass(frozen=True)
class ScalePoint(JsonRecord):
    """One value of the metric's scale and what a sentence must do to earn it."""

    value: float
    meaning: str

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "meaning": self.meaning}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(value=data["value"], meaning=data["meaning"])


ILLUSTRATIVE_SCALE: tuple[ScalePoint, ...] = (
    ScalePoint(-1, "nothing new toward the goal"),
    ScalePoint(1, "sets up or supports a goal-relevant point"),
    ScalePoint(2, "one new goal-relevant fact, step or reason"),
    ScalePoint(3, "a key point of the outline"),
)
"""The illustrative utility scale of the specification's Section 2.2."""

UTILITY_SCALE: tuple[ScalePoint, ...] = (
    ScalePoint(-1, "nothing new toward the goal: off the subject, a repeat, or already known"),
    ScalePoint(0, "almost nothing new: a vague, generic or filler remark"),
    ScalePoint(1, "sets up or supports a goal-relevant point"),
    ScalePoint(2, "one new goal-relevant fact, step or reason"),
    ScalePoint(3, "a major new point toward the goal, such as a key point of the outline"),
)
"""The scale the Utility Scorer actually scores on (``shannon_writer.modes.measure``).

The scorer asks for a gain from 0 to 4 and subtracts 1 for the reader's attention, so a utility
is one of -1, 0, 1, 2, 3. It is the illustrative scale with a step at 0 added. The Planner records
it as the metric's scale, so ``UtilityScore.problems(metric)`` accepts every utility the scorer
gives. ADR 0010 records why.
"""


@dataclass(frozen=True)
class Metric(JsonRecord):
    """What counts as progress toward the reader's goal, and the scale it is scored on (PL-2).

    ``version`` identifies this exact metric. It stays fixed for the run, and every utility
    score in the run record was given under it.
    """

    statement: str
    scale: tuple[ScalePoint, ...]
    version: str

    def __post_init__(self) -> None:
        as_tuples(self, "scale")

    @property
    def values(self) -> tuple[float, ...]:
        """The values of the scale, lowest first."""
        return tuple(sorted(point.value for point in self.scale))

    def on_scale(self, utility: float) -> bool:
        """Say whether ``utility`` is one of the scale's values."""
        return any(utility == point.value for point in self.scale)

    def problems(self) -> list[str]:
        """Return one line per fault. A usable scale has a negative and a positive value."""
        found: list[str] = []
        if not self.statement.strip():
            found.append("the metric has no statement")
        if not self.version.strip():
            found.append("the metric has no version identifier")
        values = self.values
        if len(set(values)) != len(values):
            found.append("the metric's scale repeats a value")
        if not values or values[0] >= 0 or values[-1] <= 0:
            found.append("the metric's scale needs at least one negative and one positive value")
        return found

    def to_dict(self) -> dict[str, Any]:
        return {
            "statement": self.statement,
            "scale": [point.to_dict() for point in self.scale],
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            statement=data["statement"],
            scale=tuple(ScalePoint.from_dict(point) for point in data["scale"]),
            version=data["version"],
        )


@dataclass(frozen=True)
class KeyPoint(JsonRecord):
    """A key point of the outline: an identifier, a statement and a planned weight above zero.

    The identifier is what a utility score names when it says which key points a sentence
    conveys (ME-4), so it must be unique within the outline.
    """

    id: str
    statement: str
    weight: float

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "statement": self.statement, "weight": self.weight}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(id=data["id"], statement=data["statement"], weight=data["weight"])


@dataclass(frozen=True)
class OutlineSection(JsonRecord):
    """One section of the outline.

    ``heading`` is the section's anchor: the title for the opening (the first entry), a heading
    for every other. ``thought_part`` is the part of the overall thought the section establishes
    (PL-6). ``key_points`` are in the order they should be made (PL-7). ``length_budget`` is in
    words.
    """

    heading: str
    thought_part: str
    key_points: tuple[KeyPoint, ...]
    length_budget: int

    def __post_init__(self) -> None:
        as_tuples(self, "key_points")

    @property
    def planned_utility(self) -> float:
        """The section's planned utility: the sum of its key points' weights."""
        return sum(point.weight for point in self.key_points)

    def to_dict(self) -> dict[str, Any]:
        return {
            "heading": self.heading,
            "thought_part": self.thought_part,
            "key_points": [point.to_dict() for point in self.key_points],
            "length_budget": self.length_budget,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            heading=data["heading"],
            thought_part=data["thought_part"],
            key_points=tuple(KeyPoint.from_dict(point) for point in data["key_points"]),
            length_budget=data["length_budget"],
        )


@dataclass(frozen=True)
class Outline(JsonRecord):
    """The metric plus one entry per section, in order, starting with the opening.

    ``sections[0]`` is the opening and its ``heading`` is the title. ``sections[j]`` for
    ``j >= 1`` is the section under the j-th heading. A paragraph's ``section`` number in a
    ``Structure`` is an index into ``sections``.
    """

    metric: Metric
    sections: tuple[OutlineSection, ...]

    def __post_init__(self) -> None:
        as_tuples(self, "sections")

    @property
    def title(self) -> str:
        """The title: the anchor of the opening."""
        return self.sections[0].heading

    @property
    def headings(self) -> tuple[str, ...]:
        """The headings in order, without the title."""
        return tuple(section.heading for section in self.sections[1:])

    @property
    def key_points(self) -> tuple[KeyPoint, ...]:
        """Every key point, in outline order."""
        return tuple(point for section in self.sections for point in section.key_points)

    def section_of(self, key_point_id: str) -> int:
        """Return the index of the section that holds a key point. Raises ``KeyError``."""
        for index, section in enumerate(self.sections):
            if any(point.id == key_point_id for point in section.key_points):
                return index
        raise KeyError(key_point_id)

    @property
    def total_planned_utility(self) -> float:
        """The sum of every key point's weight."""
        return sum(section.planned_utility for section in self.sections)

    @property
    def total_length(self) -> int:
        """The sum of the sections' length budgets, in words."""
        return sum(section.length_budget for section in self.sections)

    def utility_shares(self) -> tuple[float, ...]:
        """Each section's share of the planned utility, in order (the first term of PL-5)."""
        total = self.total_planned_utility
        return tuple(section.planned_utility / total if total else 0.0 for section in self.sections)

    def length_shares(self) -> tuple[float, ...]:
        """Each section's share of the length, in order (the second term of PL-5)."""
        total = self.total_length
        return tuple(section.length_budget / total if total else 0.0 for section in self.sections)

    def problems(self) -> list[str]:
        """Return one line per fault in the outline's shape (PL-4).

        This checks that the outline is well formed: it has sections, every key point has a
        unique identifier and a weight above zero, and every section has a length budget. The
        evenness of the plan (PL-5) and the opening's share (PL-6) depend on parameters and are
        checked by the Planner and the Controller from ``utility_shares`` and ``length_shares``.
        """
        found = self.metric.problems()
        if not self.sections:
            found.append("the outline has no sections")
        seen: set[str] = set()
        for index, section in enumerate(self.sections):
            name = f"section {index} ({section.heading!r})"
            if not section.heading.strip():
                found.append(f"section {index} has no heading")
            if section.length_budget <= 0:
                found.append(f"{name} has no length budget")
            for point in section.key_points:
                if point.id in seen:
                    found.append(f"key point {point.id} appears more than once")
                seen.add(point.id)
                if point.weight <= 0:
                    found.append(f"key point {point.id} in {name} needs a weight above zero")
        return found

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric.to_dict(),
            "sections": [section.to_dict() for section in self.sections],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            metric=Metric.from_dict(data["metric"]),
            sections=tuple(OutlineSection.from_dict(section) for section in data["sections"]),
        )


@dataclass(frozen=True)
class Plan(JsonRecord):
    """What the Planner returns: the completed brief and the outline built from it."""

    brief: Brief
    outline: Outline

    def to_dict(self) -> dict[str, Any]:
        return {"brief": self.brief.to_dict(), "outline": self.outline.to_dict()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            brief=Brief.from_dict(data["brief"]), outline=Outline.from_dict(data["outline"])
        )
