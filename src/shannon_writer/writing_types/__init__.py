"""Writing types: which flow turns a run's inputs into a draft (companion specification, WT-1 to
WT-7; ADR 0021).

A run has exactly one type, chosen before anything else happens and recorded. ``outlined`` is
what the program has always done (a brief, an outline, one drafting request) and is the default.
Other types register themselves here.

::

    from shannon_writer.writing_types import REGISTRY, WritingType, register

    register(WritingType(name="mine", description="...", requires="...", run=my_run))
    REGISTRY.get("mine")            # raises UnknownTypeError, listing the types, for a bad name
    choose_type(REGISTRY, project_root, given=None)   # --type / /type, project.toml, outlined

A type's run function gets a :class:`RunContext` (the session, with the project's paths, the
output and the cancel event, the settings on demand, and the options given for the type) and
returns the outcome, or None when the run goes on in the session and records its outcome itself.

The types built into the program are listed in ``BUILTIN_TYPES``, as the modules that define
them; each module has a ``WRITING_TYPE``. They are imported the first time the registry is used.
"""

from __future__ import annotations

from shannon_writer.writing_types.base import (
    OptionAdder,
    RunContext,
    RunFunction,
    TypeChoiceError,
    TypeRegistry,
    UnknownTypeError,
    WritingType,
)
from shannon_writer.writing_types.choice import (
    DEFAULT_TYPE,
    NOT_VALID_TOML,
    PROJECT_FILE,
    TYPE_NOT_A_STRING,
    TypeChoice,
    TypeSource,
    choose_type,
    project_default_type,
)

__all__ = [
    "BUILTIN_TYPES",
    "DEFAULT_TYPE",
    "NOT_VALID_TOML",
    "PROJECT_FILE",
    "REGISTRY",
    "OptionAdder",
    "RunContext",
    "RunFunction",
    "TYPE_NOT_A_STRING",
    "TypeChoice",
    "TypeChoiceError",
    "TypeRegistry",
    "TypeSource",
    "UnknownTypeError",
    "WritingType",
    "choose_type",
    "project_default_type",
    "register",
]

BUILTIN_TYPES: tuple[str, ...] = (
    "shannon_writer.writing_types.outlined",
    "shannon_writer.writing_types.persuasive_pending",
)
"""The modules that define the built-in types, in the order ``shannon types`` lists them."""

REGISTRY = TypeRegistry(BUILTIN_TYPES)
"""Every writing type the program knows."""


def register(wtype: WritingType) -> WritingType:
    """Add a writing type to :data:`REGISTRY`. Raises ``ValueError`` for a name already taken."""
    return REGISTRY.add(wtype)
