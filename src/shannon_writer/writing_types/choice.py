"""Which writing type a run has (WT-1, WT-3, PJ-5; ADR 0021).

In this order:

1. the type given when the run is started: ``shannon run --type NAME``, or ``/type NAME`` in the
   harness, which sets it for the session;
2. otherwise the ``type`` key of ``project.toml`` at the top of the project folder, if that file
   exists and has the key;
3. otherwise ``outlined``.

Only the ``type`` key of ``project.toml`` is read here. The rest of that file belongs to the
project corpus.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shannon_writer.writing_types.base import TypeChoiceError, TypeRegistry, WritingType

PROJECT_FILE = "project.toml"
DEFAULT_TYPE = "outlined"

NOT_VALID_TOML = "is not valid TOML"
"""What is said of a project.toml that does not parse, here and by ``projects.loader``."""
TYPE_NOT_A_STRING = "type must be a non-empty string"
"""What is said of a ``type`` key that is not a name, here and by ``projects.loader``."""


class TypeSource(StrEnum):
    """Where a run's type came from."""

    GIVEN = "given"
    """``--type`` or ``/type``."""
    PROJECT = "project"
    """The ``type`` key of ``project.toml``."""
    DEFAULT = "default"
    """Nothing chose one, so ``outlined``."""


@dataclass(frozen=True)
class TypeChoice:
    """The type a run will have, and where it came from."""

    type: WritingType
    source: TypeSource
    given_by: str = ""
    """What gave it, when ``source`` is ``GIVEN``: ``--type`` or ``/type``."""

    @property
    def name(self) -> str:
        return self.type.name

    def describe(self) -> str:
        """``outlined (the default)``, ``persuasive (from project.toml)``, ``x (chosen with
        --type)``."""
        if self.source is TypeSource.GIVEN:
            how = f"chosen with {self.given_by}" if self.given_by else "chosen for this run"
        elif self.source is TypeSource.PROJECT:
            how = f"from {PROJECT_FILE}"
        else:
            how = "the default"
        return f"{self.name} ({how})"


def project_default_type(root: str | Path) -> str | None:
    """The ``type`` key of ``project.toml`` in ``root``, or None when there is no such file or key.

    Raises :class:`TypeChoiceError` when the file is there but cannot be read, or the key is not
    a word: the person meant to choose a type, so guessing ``outlined`` would be wrong.
    """
    path = Path(root) / PROJECT_FILE
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as problem:
        raise TypeChoiceError(
            f"{path}: {NOT_VALID_TOML}: {problem}. The writing type cannot be read from it: fix "
            "it, or give the type with --type."
        ) from None
    except (OSError, UnicodeDecodeError) as problem:
        raise TypeChoiceError(
            f"{path}: cannot be read ({problem}). The writing type cannot be read from it: fix "
            "it, or give the type with --type."
        ) from None
    if "type" not in data:
        return None
    value = data["type"]
    if not isinstance(value, str) or not value.strip():
        raise TypeChoiceError(
            f'{path}: {TYPE_NOT_A_STRING}, such as type = "{DEFAULT_TYPE}". '
            "`shannon types` lists the types."
        )
    return value.strip()


def choose_type(
    registry: TypeRegistry,
    root: str | Path,
    given: str | None = None,
    given_by: str = "--type",
) -> TypeChoice:
    """The type of a run in the project folder ``root``. ``given`` is the type asked for, if any.

    Raises :class:`TypeChoiceError` (an :class:`UnknownTypeError` for a name that is not a type,
    listing the types).
    """
    if given is not None and given.strip():
        return TypeChoice(registry.get(given), TypeSource.GIVEN, given_by)
    named = project_default_type(root)
    if named is not None:
        where = str(Path(root) / PROJECT_FILE)
        return TypeChoice(registry.get(named, where=where), TypeSource.PROJECT)
    return TypeChoice(registry.get(DEFAULT_TYPE), TypeSource.DEFAULT)
