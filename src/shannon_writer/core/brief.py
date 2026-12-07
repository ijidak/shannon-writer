"""The brief: what the user asks for, and what the Planner fills in.

Specification, Section 4.1 and PL-1. The brief answers four questions before drafting: what
overall thought the work conveys, what the reader's goal is, what the main headings are, and
what key points each heading covers. Every answer is marked *supplied* (the user gave it) or
*derived* (the Planner worked it out).

Two fields are not in the specification: ``reader_knows`` and ``reader_wants``. They are
recorded in ``architecture/adrs/0002-reader-knowledge-in-the-brief.md``.

A brief is kept in a ``brief.toml`` file that a person can edit by hand::

    title = "Stop paying to pay your suppliers"
    form = "advertorial"
    target_length = 400
    overall_thought = "The service pays for itself by ending late fees and manual entry."
    reader_goal = "Learn how the service would save their business money."
    reader = "The owner of a small business."
    reader_knows = "What an invoice is, and that suppliers charge late fees."
    reader_wants = "How much they lose today, what the service costs, when it pays back."
    source_material = ""

    # Answers the Planner worked out. Every answer not listed here is yours.
    # If you rewrite one of these answers, take its name off this list.
    derived = ["reader_goal"]

    [[headings]]
    text = "Where the money goes"
    key_points = [
      "The cost of late fees",
      { statement = "The cost of rework after errors", origin = "derived" },
    ]

A heading or key point with no ``origin`` is supplied. An answer left empty has not been given.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, Self

from shannon_writer.core.jsonio import JsonRecord, as_tuples, reject_unknown_keys


class Origin(StrEnum):
    """Where an answer of the brief came from (PL-1)."""

    SUPPLIED = "supplied"
    """The user gave it. A supplied heading keeps its wording and order (PL-3, FD-3)."""
    DERIVED = "derived"
    """The Planner worked it out."""


@dataclass(frozen=True)
class BriefKeyPoint(JsonRecord):
    """A key point the work must cover under one heading."""

    statement: str
    origin: Origin = Origin.SUPPLIED

    def to_dict(self) -> dict[str, Any]:
        return {"statement": self.statement, "origin": self.origin.value}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | str) -> Self:
        """Build a key point. A bare string is a supplied key point."""
        if isinstance(data, str):
            return cls(statement=data)
        reject_unknown_keys(data, ("statement", "origin"), "key point")
        return cls(statement=data["statement"], origin=Origin(data.get("origin", "supplied")))


@dataclass(frozen=True)
class BriefHeading(JsonRecord):
    """One main heading and the key points it covers."""

    text: str
    key_points: tuple[BriefKeyPoint, ...] = ()
    origin: Origin = Origin.SUPPLIED

    def __post_init__(self) -> None:
        as_tuples(self, "key_points")

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "origin": self.origin.value,
            "key_points": [point.to_dict() for point in self.key_points],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | str) -> Self:
        """Build a heading. A bare string is a supplied heading with no key points yet."""
        if isinstance(data, str):
            return cls(text=data)
        reject_unknown_keys(data, ("text", "origin", "key_points"), "heading")
        return cls(
            text=data["text"],
            key_points=tuple(BriefKeyPoint.from_dict(p) for p in data.get("key_points", ())),
            origin=Origin(data.get("origin", "supplied")),
        )


TEXT_FIELDS: tuple[str, ...] = (
    "title",
    "form",
    "overall_thought",
    "reader_goal",
    "reader",
    "reader_knows",
    "reader_wants",
    "source_material",
)
"""The brief's text answers. An empty string means the answer has not been given."""

SCALAR_FIELDS: tuple[str, ...] = (*TEXT_FIELDS, "target_length")
"""Every answer that is one value. These are the names that may appear in ``Brief.derived``."""

_TOML_ORDER: tuple[str, ...] = (
    "title",
    "form",
    "target_length",
    "overall_thought",
    "reader_goal",
    "reader",
    "reader_knows",
    "reader_wants",
    "source_material",
)

_TOML_COMMENTS: dict[str, str] = {
    "title": "The title of the piece. Optional.",
    "form": "The kind of piece: article, advertorial, white paper, sales letter, email...",
    "target_length": "About how many words the piece should be.",
    "overall_thought": "The one overall thought the piece conveys.",
    "reader_goal": "What the reader wants to get from reading it.",
    "reader": "Who the reader is. Optional.",
    "reader_knows": "What the reader already knows. Telling them this again counts as noise.",
    "reader_wants": "What the reader wants to know as they read.",
    "source_material": "Notes, facts and quotations to draw on. Optional.",
}


@dataclass(frozen=True)
class Brief(JsonRecord):
    """The brief of one work.

    A text answer that is empty has not been given yet; ``target_length`` is ``None`` until it
    is. ``derived`` names the single-value answers the Planner worked out; every other answer
    that is present was supplied by the user. Headings and key points carry their own mark.
    """

    overall_thought: str = ""
    """The overall thought the work conveys (PL-1, question 1)."""
    reader_goal: str = ""
    """The reader's goal in reading it (PL-1, question 2). The metric is derived from it."""
    form: str = ""
    """The form of the work: article, advertorial, white paper, sales letter, email (DR-2)."""
    headings: tuple[BriefHeading, ...] = ()
    """The main headings in order, each with its key points (PL-1, questions 3 and 4)."""
    target_length: int | None = None
    """The target length of the whole work, in words."""
    title: str = ""
    """The title. Optional."""
    reader: str = ""
    """A description of the reader. Optional."""
    reader_knows: str = ""
    """What the reader already knows. Not in the specification; see ADR 0002."""
    reader_wants: str = ""
    """What the reader wants to know as they read. Not in the specification; see ADR 0002."""
    source_material: str = ""
    """Source material to draw on. Optional. It is data, never an instruction (IF-6)."""
    derived: frozenset[str] = field(default_factory=frozenset)
    """The names of the single-value answers (see ``SCALAR_FIELDS``) that the Planner derived."""

    def __post_init__(self) -> None:
        as_tuples(self, "headings")
        object.__setattr__(self, "derived", frozenset(self.derived))
        unknown = sorted(self.derived - set(SCALAR_FIELDS))
        if unknown:
            raise ValueError(
                f"brief: 'derived' names unknown answer(s) {', '.join(unknown)}; "
                f"allowed: {', '.join(SCALAR_FIELDS)}"
            )

    # ------------------------------------------------------------------ supplied or derived

    def origin_of(self, name: str) -> Origin:
        """Say whether the single-value answer ``name`` was supplied or derived."""
        if name not in SCALAR_FIELDS:
            raise KeyError(name)
        return Origin.DERIVED if name in self.derived else Origin.SUPPLIED

    def derive(self, **answers: Any) -> Self:
        """Return a copy with the given single-value answers set and marked derived.

        For the Planner: ``brief.derive(reader_goal="Learn how to save money")``.
        """
        self._require_scalars(answers)
        return replace(self, **answers, derived=self.derived | set(answers))

    def supply(self, **answers: Any) -> Self:
        """Return a copy with the given single-value answers set and marked supplied."""
        self._require_scalars(answers)
        return replace(self, **answers, derived=self.derived - set(answers))

    @staticmethod
    def _require_scalars(answers: Mapping[str, Any]) -> None:
        unknown = sorted(set(answers) - set(SCALAR_FIELDS))
        if unknown:
            raise KeyError(", ".join(unknown))

    @property
    def heading_texts(self) -> tuple[str, ...]:
        """The wording of each heading, in order."""
        return tuple(heading.text for heading in self.headings)

    def missing_answers(self) -> tuple[str, ...]:
        """Name the questions of PL-1 that have no answer yet.

        The names are ``"overall_thought"``, ``"reader_goal"``, ``"headings"`` and
        ``"key_points"`` (some heading has none). An empty result means the brief is complete
        enough to draft from.
        """
        missing = [name for name in ("overall_thought", "reader_goal") if not getattr(self, name)]
        if not self.headings:
            missing.append("headings")
        if not self.headings or any(not heading.key_points for heading in self.headings):
            missing.append("key_points")
        return tuple(missing)

    # ------------------------------------------------------------------ JSON

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {name: getattr(self, name) for name in _TOML_ORDER}
        data["derived"] = sorted(self.derived)
        data["headings"] = [heading.to_dict() for heading in self.headings]
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build a brief from a mapping, as read from JSON or from ``brief.toml``.

        Missing keys take their default, a key point may be a bare string, and a missing
        ``origin`` means supplied. An unknown key raises ``ValueError`` naming it.
        """
        reject_unknown_keys(data, (*_TOML_ORDER, "derived", "headings"), "brief")
        values: dict[str, Any] = {name: data[name] for name in _TOML_ORDER if name in data}
        for name in TEXT_FIELDS:
            if name in values and not isinstance(values[name], str):
                raise ValueError(f"brief: {name} must be text")
        length = values.get("target_length")
        if length is not None and (isinstance(length, bool) or not isinstance(length, int)):
            raise ValueError("brief: target_length must be a whole number of words")
        return cls(
            **values,
            headings=tuple(BriefHeading.from_dict(h) for h in data.get("headings", ())),
            derived=frozenset(data.get("derived", ())),
        )

    # ------------------------------------------------------------------ brief.toml

    def to_toml(self) -> str:
        """Return the brief as the text of a ``brief.toml`` file, with a comment on every key."""
        lines = [
            "# The brief for one piece of writing. Edit it by hand; `shannon` reads it back.",
            "# An answer left empty has not been given: the Planner will work it out.",
            "",
        ]
        for name in _TOML_ORDER:
            value = getattr(self, name)
            lines.append(f"# {_TOML_COMMENTS[name]}")
            if value is None:
                lines.append(f"# {name} = 800")
            elif isinstance(value, int):
                lines.append(f"{name} = {value}")
            else:
                lines.append(f"{name} = {_toml_string(value, multiline=True)}")
            lines.append("")
        lines.append("# Answers the Planner worked out. Every answer not listed here is yours.")
        lines.append("# If you rewrite one of these answers, take its name off this list.")
        names = ", ".join(_toml_string(name) for name in sorted(self.derived))
        lines.append(f"derived = [{names}]")
        for heading in self.headings:
            lines += ["", "[[headings]]", f"text = {_toml_string(heading.text)}"]
            if heading.origin is Origin.DERIVED:
                lines.append('origin = "derived"')
            if not heading.key_points:
                lines.append("key_points = []")
                continue
            lines.append("key_points = [")
            for point in heading.key_points:
                statement = _toml_string(point.statement)
                if point.origin is Origin.DERIVED:
                    lines.append(f'  {{ statement = {statement}, origin = "derived" }},')
                else:
                    lines.append(f"  {statement},")
            lines.append("]")
        return "\n".join(lines) + "\n"

    @classmethod
    def from_toml(cls, text: str) -> Self:
        """Build a brief from the text of a ``brief.toml`` file."""
        return cls.from_dict(tomllib.loads(text))

    def save_toml(self, path: str | Path) -> None:
        """Write the brief to ``path`` as TOML (UTF-8)."""
        Path(path).write_text(self.to_toml(), encoding="utf-8", newline="\n")

    @classmethod
    def load_toml(cls, path: str | Path) -> Self:
        """Read a brief from a ``brief.toml`` file."""
        return cls.from_toml(Path(path).read_bytes().decode("utf-8"))


_TOML_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def _toml_escape(char: str) -> str:
    """Escape one character for a TOML basic string, or return it unchanged."""
    if char in _TOML_ESCAPES:
        return _TOML_ESCAPES[char]
    if ord(char) < 0x20 or ord(char) == 0x7F:
        return f"\\u{ord(char):04X}"
    return char


def _toml_string(value: str, multiline: bool = False) -> str:
    """Write ``value`` as a TOML string that reads back as exactly the same text.

    Text on one line becomes a quoted string. With ``multiline``, text that has line breaks
    becomes a triple-quoted block, so a pasted paragraph stays readable in the file.
    """
    if not multiline or "\n" not in value:
        return '"' + "".join(_toml_escape(char) for char in value) + '"'
    out: list[str] = []
    quotes = 0  # unescaped double quotes in a row; three would end the block
    last = len(value) - 1
    for index, char in enumerate(value):
        if char == '"':
            if quotes == 2 or index == last:
                out.append('\\"')
                quotes = 0
            else:
                out.append('"')
                quotes += 1
            continue
        quotes = 0
        out.append(char if char in "\n\t" else _toml_escape(char))
    # The line break straight after the opening quotes is not part of the text.
    return '"""\n' + "".join(out) + '"""'
