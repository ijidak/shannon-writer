"""The Session: the state of one harness session and everything it can do.

The screen (:mod:`shannon_writer.tui.app`) only reads lines, hands them to
:meth:`Session.handle` and shows what the Session sends to its :class:`Output`. Tests, and later
the non-interactive ``shannon run``, drive the same Session without a terminal.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from shannon_writer import __version__
from shannon_writer.tui.commands import NOT_BUILT, CommandRegistry, default_registry
from shannon_writer.tui.output import Output, RecordingOutput
from shannon_writer.tui.project import Project

NOT_SET = "not set"
HINT = "Describe what you want written, or type /help"
PLANNING_NOT_BUILT = "Planning isn't built yet."

# Gets the Session and the line the user typed (the whole line, which may span several lines).
TextHandler = Callable[["Session", str], None]


class RunState(Enum):
    """The states of a run, from the specification's Figure 3, plus Ready before one starts."""

    READY = "Ready"
    PLANNING = "Planning"
    DRAFTING = "Drafting"
    MEASURING = "Measuring"
    RESHUFFLING = "Reshuffling"
    FINALIZING = "Finalizing"
    DELIVERED = "Delivered"
    REJECTED = "Rejected"


@dataclass(frozen=True)
class ModelNames:
    """The names shown on the status line. The settings code supplies them; None is unset."""

    primary: str | None = None
    secondary: str | None = None
    scorer: str | None = None

    @property
    def primary_label(self) -> str:
        return self.primary or NOT_SET

    @property
    def secondary_label(self) -> str:
        return self.secondary or NOT_SET

    @property
    def scorer_label(self) -> str:
        return self.scorer or NOT_SET

    @property
    def writers_label(self) -> str:
        if self.secondary:
            return f"{self.primary_label} + {self.secondary}"
        return self.primary_label


def _planning_not_built(session: Session, text: str) -> None:
    session.output.write(PLANNING_NOT_BUILT)


class Session:
    """One harness session in one project folder."""

    def __init__(
        self,
        project: Project | str | Path,
        *,
        output: Output | None = None,
        models: ModelNames | None = None,
        registry: CommandRegistry | None = None,
        text_handler: TextHandler | None = None,
    ) -> None:
        self.project = project if isinstance(project, Project) else Project.at(project)
        self.output: Output = output if output is not None else RecordingOutput()
        self.models = models or ModelNames()
        self.registry = registry or default_registry()
        self.text_handler: TextHandler = text_handler or _planning_not_built
        self.state = RunState.READY
        self.finished = False
        # Set by cancel(); long-running work checks it and stops. Cleared before each input.
        self.cancel_requested = threading.Event()

    # What the screen shows -----------------------------------------------------------------

    def banner(self) -> list[str]:
        return [
            f"Shannon Writer {__version__}",
            f"Project: {self.project.root}",
            HINT,
        ]

    def status_line(self) -> str:
        m = self.models
        return (
            f"{self.project.name} | writers: {m.writers_label} | scorer: {m.scorer_label}"
            f" | {self.state.value}"
        )

    def command_summaries(self) -> list[tuple[str, str]]:
        """``("/name", description)`` for every command, for completion and /help."""
        return [(f"/{c.name}", c.summary) for c in self.registry]

    # What the screen calls -----------------------------------------------------------------

    def handle(self, line: str) -> None:
        """Act on one line of input: a slash command, or text for the text handler."""
        self.cancel_requested.clear()
        text = line.strip()
        if not text:
            return
        if text.startswith("/"):
            name, _, args = text[1:].partition(" ")
            self.run_command(name.strip().lower(), args.strip())
        else:
            self.text_handler(self, line)

    def run_command(self, name: str, args: str = "") -> None:
        command = self.registry.get(name)
        if command is None:
            self.output.write(f"Unknown command /{name}. Type /help for the list.")
        elif command.handler is None:
            self.output.write(NOT_BUILT)
        else:
            command.handler(self, args)

    def cancel(self) -> None:
        """Stop whatever is running. Called by the screen on Ctrl-C."""
        self.cancel_requested.set()
        self.output.write("Cancelled.")

    def set_state(self, state: RunState) -> None:
        self.state = state
