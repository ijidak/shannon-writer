"""What a writing type is, what its run function is given, and the registry that holds the types.

A writing type (the companion specification's Section 2.2, WT-1 to WT-7) decides how a draft
comes to exist. It has a name, a one-line description, a short statement of what it needs from a
project, and a run function. A run has exactly one type, fixed before the first request to any
model (WT-1).
"""

from __future__ import annotations

import argparse
import importlib
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from shannon_writer.config.settings import Settings
    from shannon_writer.core.record import Outcome
    from shannon_writer.tui.output import Output
    from shannon_writer.tui.project import Project
    from shannon_writer.tui.session import Session

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9-]*$")
"""A type's name: lower case letters, digits and hyphens, starting with a letter."""


class TypeChoiceError(ValueError):
    """The writing type could not be chosen. The message is a sentence for the user."""


class UnknownTypeError(TypeChoiceError):
    """A name that is not a registered writing type."""

    def __init__(self, name: str, known: Sequence[str], where: str = "") -> None:
        self.name = name
        self.known = tuple(known)
        if where:
            first = f"{where} names the writing type '{name}', which does not exist."
        else:
            first = f"There is no writing type called '{name}'."
        listed = ", ".join(self.known) if self.known else "none"
        super().__init__(
            f"{first} The types are: {listed}. `shannon types` says what each one needs."
        )


@dataclass(frozen=True)
class RunContext:
    """What a type's run function is given: the session the run belongs to, and its options.

    The session holds what the run command already has: the project's paths (``project``), the
    output (``output``) and the cancel event (``cancel``). ``settings()`` loads the settings when
    the type wants them (each call reads them fresh, as the harness does). ``options`` are the
    values given for this type when the run was started (``shannon run``'s options for this
    type, keyed by their argparse ``dest``); they are empty in the harness.

    A run function may do its work at once and return the outcome, or hand long work to
    :meth:`start_work` (another thread under ``shannon run`` and the screen, so that Ctrl-C is
    noticed) and return ``None``. It may also ask the person a question with
    ``session.ask``; that is how ``outlined`` asks for the outline's approval.
    """

    session: Session
    writing_type: WritingType
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def project(self) -> Project:
        return self.session.project

    @property
    def output(self) -> Output:
        return self.session.output

    @property
    def cancel(self) -> threading.Event:
        """Set when the person asks the run to stop (Ctrl-C). Check it between steps."""
        return self.session.cancel_requested

    def settings(self) -> Settings:
        """The settings for this project, with ``--review`` / ``--no-review`` applied.

        Raises ``SettingsError`` when they do not load.
        """
        from shannon_writer.config.settings import load_settings

        settings = load_settings(project_dir=self.project.root)
        if self.session.review is not None:
            settings = replace(
                settings, review=replace(settings.review, enabled=self.session.review)
            )
        return settings

    def finish(self, outcome: Outcome) -> None:
        """Record the outcome, so that ``shannon run`` exits with its code (0, 1 or 2)."""
        from shannon_writer.runner.report import exit_code

        self.session.writing.exit_code = exit_code(outcome)

    def start_work(self, work: Callable[[], Outcome | None]) -> None:
        """Run ``work`` as the session's long work; the outcome it returns is recorded."""

        def job() -> None:
            outcome = work()
            if outcome is not None:
                self.finish(outcome)

        self.session.start_work(job)


RunFunction = Callable[[RunContext], "Outcome | None"]
"""Runs one piece under a type. Returns the outcome, or ``None`` when the run goes on in the
session (in its long work, or waiting for an answer) and records its outcome itself."""


class OptionAdder:
    """Adds one type's own options to ``shannon run``, and remembers which they are."""

    def __init__(self, group: argparse._ArgumentGroup) -> None:
        self._group = group
        self.actions: list[argparse.Action] = []

    def add_argument(self, *flags: str, **kwargs: Any) -> argparse.Action:
        action = self._group.add_argument(*flags, **kwargs)
        self.actions.append(action)
        return action


@dataclass(frozen=True)
class WritingType:
    """One writing type.

    - ``name``: what ``--type`` and ``/type`` take, and what the record names.
    - ``description``: one line, for ``shannon types``.
    - ``requires``: a short statement of what it needs from a project (WT-7).
    - ``run``: its run function (see :class:`RunContext`).
    - ``add_options``: adds the type's own options to ``shannon run``, through an
      :class:`OptionAdder`. Their values reach ``run`` as ``context.options``.
    - ``check_inputs``: for ``shannon run``, a check of the type's own inputs made before the
      session is built (WT-4). Returns the sentence to print when one is missing, else None. In
      the harness the run function reports a missing input itself.
    - ``input_lines``: for ``shannon run``, lines that say which inputs the run uses, printed
      before it starts.
    """

    name: str
    description: str
    requires: str
    run: RunFunction
    add_options: Callable[[OptionAdder], None] | None = None
    check_inputs: Callable[[Project], str | None] | None = None
    input_lines: Callable[[Project], Sequence[str]] | None = None

    def __post_init__(self) -> None:
        if not NAME_PATTERN.match(self.name):
            raise ValueError(
                f"a writing type's name must be lower case letters, digits and hyphens: "
                f"{self.name!r}"
            )


class TypeRegistry:
    """The writing types, in the order they were added, looked up by name.

    ``builtin_modules`` are imported the first time the registry is used; each defines
    ``WRITING_TYPE``, which is added in that order. Importing them late keeps a type's code (and
    whatever it imports) out of the way until a type is needed.
    """

    def __init__(self, builtin_modules: Sequence[str] = ()) -> None:
        self._types: dict[str, WritingType] = {}
        self._builtin_modules = tuple(builtin_modules)
        self._loaded = not self._builtin_modules
        self._lock = threading.Lock()

    def _load_builtins(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            builtins: list[WritingType] = []
            for module_name in self._builtin_modules:
                module = importlib.import_module(module_name)
                builtins.append(module.WRITING_TYPE)
            added_first = self._types
            self._types = {}
            for wtype in builtins:
                self._types.setdefault(wtype.name, wtype)
            for name, wtype in added_first.items():
                self._types.setdefault(name, wtype)
            self._loaded = True

    def add(self, wtype: WritingType) -> WritingType:
        """Register ``wtype``. Raises ``ValueError`` if a type of that name is registered."""
        self._load_builtins()
        if wtype.name in self._types:
            raise ValueError(f"the writing type {wtype.name} is already registered")
        self._types[wtype.name] = wtype
        return wtype

    def remove(self, name: str) -> WritingType | None:
        """Take a type out (tests use it to clean up). Returns it, or None if it was not there."""
        self._load_builtins()
        return self._types.pop(name, None)

    def get(self, name: str, where: str = "") -> WritingType:
        """The type called ``name`` (case and surrounding space ignored).

        Raises :class:`UnknownTypeError`, which lists the types, when there is none. ``where``
        names what gave the name, such as ``project.toml``, for the message.
        """
        self._load_builtins()
        wtype = self._types.get(name.strip().lower())
        if wtype is None:
            raise UnknownTypeError(name, self.names(), where)
        return wtype

    def names(self) -> list[str]:
        self._load_builtins()
        return list(self._types)

    def __contains__(self, name: object) -> bool:
        self._load_builtins()
        return isinstance(name, str) and name.strip().lower() in self._types

    def __iter__(self) -> Iterator[WritingType]:
        self._load_builtins()
        return iter(list(self._types.values()))

    def __len__(self) -> int:
        self._load_builtins()
        return len(self._types)
