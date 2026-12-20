"""The registry of slash commands.

Every slash command the harness knows is listed here once, with a one-line description. A
command without a handler answers "Not built yet."; :meth:`CommandRegistry.attach` gives a
command its behaviour, or replaces the one it has. All the built-in commands have one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shannon_writer.tui.session import Session

NOT_BUILT = "Not built yet."

# A handler gets the Session and whatever followed the command name (stripped, maybe empty).
Handler = Callable[["Session", str], None]

# (name, one-line description). The order here is the order /help shows.
BUILTIN_COMMANDS: tuple[tuple[str, str], ...] = (
    ("help", "List the commands"),
    ("new", "Start a new piece in this project"),
    ("brief", "Show or edit the brief (brief.toml)"),
    ("plan", "Build the outline from the brief"),
    ("draft", "Write the initial draft from the outline"),
    ("edit", "Measure and reshuffle the draft until it is stable"),
    ("final", "Stitch and humanize the edited work into final.md"),
    ("run", "Plan, draft, edit and finalize in one go"),
    ("type", "Show or choose the writing type of the next run"),
    ("status", "Show the project, the models and the state of the run"),
    ("report", "Show the report of the last run (report.md)"),
    ("project", "Show the project's truths, benefits and personas"),
    ("config", "Show the settings and where each one came from"),
    ("model", "Show or change the writing and scoring models"),
    ("clear", "Clear the screen"),
    ("quit", "Leave the harness"),
)


@dataclass
class Command:
    name: str
    summary: str
    handler: Handler | None = None

    @property
    def built(self) -> bool:
        return self.handler is not None


class CommandRegistry:
    """An ordered set of :class:`Command`, looked up by name without the slash."""

    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}

    def add(self, name: str, summary: str, handler: Handler | None = None) -> Command:
        if name in self._commands:
            raise ValueError(f"/{name} is already registered")
        command = Command(name, summary, handler)
        self._commands[name] = command
        return command

    def attach(self, name: str, handler: Handler) -> None:
        """Give an existing command its behaviour (or replace the one it has)."""
        self[name].handler = handler

    def get(self, name: str) -> Command | None:
        return self._commands.get(name)

    def __getitem__(self, name: str) -> Command:
        try:
            return self._commands[name]
        except KeyError:
            raise KeyError(f"no command /{name}") from None

    def __contains__(self, name: object) -> bool:
        return name in self._commands

    def __iter__(self) -> Iterator[Command]:
        return iter(self._commands.values())

    def names(self) -> list[str]:
        return list(self._commands)


def default_registry() -> CommandRegistry:
    """The built-in commands with their handlers."""
    from shannon_writer.tui import builtins, settings_commands, type_commands, writing

    registry = CommandRegistry()
    for name, summary in BUILTIN_COMMANDS:
        registry.add(name, summary, builtins.HANDLERS.get(name))
    for handlers in (settings_commands.HANDLERS, writing.HANDLERS, type_commands.HANDLERS):
        for name, handler in handlers.items():
            registry.attach(name, handler)
    return registry
