"""The record of a run: operations, pass records and the report (specification, Table 4).

An ``Operation`` is one change the Restructurer made. A ``PassRecord`` is one turn of the edit
loop: the structure it measured, everything the measurement found, and the operations applied.
A ``Report`` is what a run ends with: the outcome, the final measurement and every pass.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Self

from shannon_writer.core.jsonio import JsonRecord, as_tuples
from shannon_writer.core.measurement import Measurement, PairTable
from shannon_writer.core.structure import Structure, merged_id, split_ids


class OperationKind(StrEnum):
    """The four things a reshuffle can do to a structure (RS-1 to RS-4)."""

    MOVE = "move"
    REMOVE = "remove"
    SPLIT = "split"
    MERGE = "merge"


@dataclass(frozen=True)
class Operation(JsonRecord):
    """One change to a structure: its kind, the identifiers involved, and the scores behind it.

    Build one with ``Operation.move``, ``.remove``, ``.split`` or ``.merge``, which fix what
    ``ids`` means for each kind:

    ========  ==============================================  ==========================
    kind      ``ids``                                         also set
    ========  ==============================================  ==========================
    move      the body paragraph moved                        ``position``: where it ends
                                                              up among its section's body
                                                              paragraphs, counted from 0
    remove    the sentence removed                            nothing
    split     the paragraph divided, then the last sentence   ``created``: the two parts
              of its first part
    merge     the two paragraphs joined, in reading order     ``created``: the result
    ========  ==============================================  ==========================

    ``scores`` holds the numbers that justified the change, by name, for the report: for
    example ``{"cost_before": 3.0, "cost_after": 1.9}`` for a move. ``apply`` replays the
    operation on a structure, so a record can be checked without running a model.
    """

    kind: OperationKind
    ids: tuple[str, ...]
    scores: dict[str, float] = field(default_factory=dict)
    created: tuple[str, ...] = ()
    position: int | None = None

    def __post_init__(self) -> None:
        as_tuples(self, "ids", "created")

    @classmethod
    def move(cls, paragraph: str, position: int, scores: Mapping[str, float] | None = None) -> Self:
        """A body paragraph moved to ``position`` among its section's body paragraphs."""
        return cls(OperationKind.MOVE, (paragraph,), dict(scores or {}), position=position)

    @classmethod
    def remove(cls, sentence: str, scores: Mapping[str, float] | None = None) -> Self:
        """A noise sentence removed."""
        return cls(OperationKind.REMOVE, (sentence,), dict(scores or {}))

    @classmethod
    def split(cls, paragraph: str, after: str, scores: Mapping[str, float] | None = None) -> Self:
        """A paragraph divided at the boundary after the sentence ``after``."""
        return cls(
            OperationKind.SPLIT, (paragraph, after), dict(scores or {}), split_ids(paragraph)
        )

    @classmethod
    def merge(cls, first: str, second: str, scores: Mapping[str, float] | None = None) -> Self:
        """Two adjacent paragraphs joined; ``first`` comes before ``second``."""
        return cls(
            OperationKind.MERGE, (first, second), dict(scores or {}), (merged_id(first, second),)
        )

    def apply(self, structure: Structure) -> Structure:
        """Return the structure this operation produces from ``structure``."""
        if self.kind is OperationKind.MOVE:
            if self.position is None:
                raise ValueError("a move operation needs a position")
            return structure.move_paragraph(self.ids[0], self.position)
        if self.kind is OperationKind.REMOVE:
            return structure.remove_sentence(self.ids[0])
        if self.kind is OperationKind.SPLIT:
            return structure.split_paragraph(self.ids[0], after=self.ids[1])
        return structure.merge_paragraphs(self.ids[0], self.ids[1])

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "ids": list(self.ids),
            "scores": dict(self.scores),
            "created": list(self.created),
            "position": self.position,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            kind=OperationKind(data["kind"]),
            ids=tuple(data["ids"]),
            scores=dict(data.get("scores", {})),
            created=tuple(data.get("created", ())),
            position=data.get("position"),
        )


@dataclass(frozen=True)
class PassRecord(JsonRecord):
    """One pass of the edit loop.

    ``measurement`` holds the structure before the reshuffle, all its scores and every
    statistic. ``pair_table`` holds the extra scores the reorder step read; it is ``None`` for
    a pass that measured and did not reshuffle. ``operations`` are in the order they were
    applied, so applying them in turn to ``structure`` gives the next pass's structure.
    ``notes`` records anything else the pass did or declined to do, in plain words: a removal
    deferred under RS-2, a paragraph too short to divide, key points sent for redraft.
    """

    number: int
    """The pass number, counted from 1."""
    measurement: Measurement
    pair_table: PairTable | None = None
    operations: tuple[Operation, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        as_tuples(self, "operations", "notes")

    @property
    def structure(self) -> Structure:
        """The structure before the pass's reshuffle, with its scores."""
        return self.measurement.structure

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "measurement": self.measurement.to_dict(),
            "pair_table": None if self.pair_table is None else self.pair_table.to_dict(),
            "operations": [operation.to_dict() for operation in self.operations],
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        table = data.get("pair_table")
        return cls(
            number=data["number"],
            measurement=Measurement.from_dict(data["measurement"]),
            pair_table=None if table is None else PairTable.from_dict(table),
            operations=tuple(Operation.from_dict(o) for o in data.get("operations", ())),
            notes=tuple(data.get("notes", ())),
        )


class Outcome(StrEnum):
    """The one outcome every run ends with (GL-4, Section 8)."""

    CONVERGED = "converged"
    """The loop reached stability."""
    BOUNDED = "bounded"
    """The loop stopped at ``k_max`` reshuffles or on a repeated structure."""
    PARTIAL = "partial"
    """A fault stopped the loop early, or a key point was left missing (ADR 0016); a text was
    still delivered."""
    REJECTED = "rejected"
    """No text was produced."""


@dataclass(frozen=True)
class Report(JsonRecord):
    """What a run ends with (FD-5).

    ``final`` is the measurement of the final structure. It carries the final structure with
    its scores, the windowed signal for each window length, and the paragraphs outside the
    signal band and the disjointedness band. It is ``None`` only when the run was Rejected.
    ``notes`` says, in plain words, anything a reader of the report must know: why a run was
    Rejected or Partial, or that the stitched text was delivered because the final check failed
    (FD-4). ``counts`` holds whole-number totals by name, such as scoring requests and tokens.
    """

    outcome: Outcome
    final: Measurement | None = None
    passes: tuple[PassRecord, ...] = ()
    notes: tuple[str, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        as_tuples(self, "passes", "notes")

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "final": None if self.final is None else self.final.to_dict(),
            "passes": [record.to_dict() for record in self.passes],
            "notes": list(self.notes),
            "counts": dict(self.counts),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        final = data.get("final")
        return cls(
            outcome=Outcome(data["outcome"]),
            final=None if final is None else Measurement.from_dict(final),
            passes=tuple(PassRecord.from_dict(record) for record in data.get("passes", ())),
            notes=tuple(data.get("notes", ())),
            counts=dict(data.get("counts", {})),
        )
