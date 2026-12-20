"""The content of a Project: truths, benefits and personas, as one snapshot that cannot change.

A Project (the specification's Definition 1, PJ-2) is a corpus prepared in advance. It is held
as sets, each of items of one kind. :class:`ProjectContent` is what ``load_project`` returns.
Every class here is frozen and holds tuples and read-only mappings, so a run that loads the
content once keeps the same snapshot however the files change afterwards (PJ-6).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9-]+$")
"""An identifier is letters, digits and hyphens."""

VERSION_LENGTH = 12


def is_identifier(text: str) -> bool:
    return IDENTIFIER_PATTERN.fullmatch(text) is not None


def freeze(value: Any) -> Any:
    """A deep copy of a TOML value that cannot be changed: tables become read-only mappings and
    lists become tuples."""
    if isinstance(value, Mapping):
        return MappingProxyType({str(k): freeze(v) for k, v in value.items()})
    if isinstance(value, list | tuple):
        return tuple(freeze(v) for v in value)
    return value


def thaw(value: Any) -> Any:
    """The opposite of :func:`freeze`: plain dicts and lists, for JSON."""
    if isinstance(value, Mapping):
        return {k: thaw(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [thaw(v) for v in value]
    return value


@dataclass(frozen=True)
class Problem:
    """Something wrong in a corpus file, with where it is."""

    file: str
    """The file, relative to the project folder (``truths.md``, ``personas/analyst.md``)."""
    message: str
    line: int | None = None

    def __str__(self) -> str:
        where = self.file if self.line is None else f"{self.file}:{self.line}"
        return f"{where}: {self.message}"


@dataclass(frozen=True)
class Truth:
    """A statement a human vouches for (IN-1)."""

    id: str
    statement: str
    source: str | None = None


@dataclass(frozen=True)
class Benefit:
    """Something a reader might want (IN-2)."""

    id: str
    statement: str


@dataclass(frozen=True)
class Persona:
    """A reader, described by a soul document (IN-3).

    The identifier is the file name without ``.md``, the name is the first ``#`` heading, and
    the soul document is the whole file. The program requires no structure inside it.
    """

    id: str
    name: str
    soul_document: str


@dataclass(frozen=True)
class Defaults:
    """The choices a project fixes for every run (PJ-5, IN-4). ``None`` leaves a choice open."""

    persona: str | None = None
    benefit: str | None = None
    starting_truth: str | None = None
    length: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "persona": self.persona,
            "benefit": self.benefit,
            "starting_truth": self.starting_truth,
            "length": self.length,
        }


@dataclass(frozen=True)
class ProjectContent:
    """Everything a run reads from a project, as it stood when it was loaded."""

    name: str = ""
    type: str | None = None
    """The default writing type, from ``project.toml``; ``None`` when it names none."""
    defaults: Defaults = field(default_factory=Defaults)
    persuasive: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    """The ``[persuasive]`` table: settings that override the defaults for runs of this project."""
    truths: tuple[Truth, ...] = ()
    benefits: tuple[Benefit, ...] = ()
    personas: tuple[Persona, ...] = ()
    problems: tuple[Problem, ...] = ()
    """What was wrong in the files when they were read (a repeated identifier, a bad value).
    Not part of the content: it is not in ``to_dict`` and does not change the version."""
    files_found: tuple[str, ...] = ()
    """Which corpus files exist, for messages. Not part of the content either."""
    root: Path | None = None
    """The folder it was loaded from. Not part of the content."""

    def to_dict(self) -> dict[str, Any]:
        """The whole snapshot as plain JSON values, for the run record (PJ-6)."""
        return {
            "name": self.name,
            "version": self.version,
            **self._content_dict(),
        }

    def _content_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "defaults": self.defaults.to_dict(),
            "persuasive": thaw(self.persuasive),
            "truths": [
                {"id": t.id, "statement": t.statement, "source": t.source} for t in self.truths
            ],
            "benefits": [{"id": b.id, "statement": b.statement} for b in self.benefits],
            "personas": [
                {"id": p.id, "name": p.name, "soul_document": p.soul_document}
                for p in self.personas
            ],
        }

    @property
    def version(self) -> str:
        """The first 12 hex characters of a SHA-256 over the content in a fixed order.

        The name, the type, the defaults, the persuasive settings and every item count. The
        notes in the files, the file layout and the problems found do not.
        """
        payload = {"name": self.name, **self._content_dict()}
        text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:VERSION_LENGTH]

    def truth(self, identifier: str) -> Truth | None:
        return next((t for t in self.truths if t.id == identifier), None)

    def benefit(self, identifier: str) -> Benefit | None:
        return next((b for b in self.benefits if b.id == identifier), None)

    def persona(self, identifier: str) -> Persona | None:
        return next((p for p in self.personas if p.id == identifier), None)
