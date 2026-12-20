"""The Session: the state of one harness session and everything it can do.

The screen (:mod:`shannon_writer.tui.app`) only reads lines, hands them to
:meth:`Session.handle` and shows what the Session sends to its :class:`Output`. Tests and the
non-interactive ``shannon run`` drive the same Session without a terminal.

Two things a handler can do besides writing to the Output:

- **Ask a follow-up question** with :meth:`Session.ask`. Nothing blocks: the question is shown
  and remembered, and the next line of input that is not a slash command goes to the question's
  handler instead of the text handler. An empty line is an answer too (it skips a question of
  the interview). A test answers by calling ``handle`` again.
- **Do long work** with :meth:`Session.start_work`. With ``threaded=True`` (the screen and
  ``shannon run``) the work runs in another thread, so the thread that reads input stays free
  to notice Ctrl-C; it waits with :meth:`Session.wait`. Without it the work runs at once, in
  the caller's thread, which is what tests want.

A third thing is for long work that has to ask in the middle of its work, as the pause of a
persuasive run does: :meth:`Session.ask_and_wait`. The work, in its own thread, shows the
question with ``ask`` and waits; the thread that reads input hands the next line to it, even
though work is running (the screen reads that line instead of waiting). Ctrl-C at such a
question cancels the question only, and the work goes on without an answer.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from shannon_writer import __version__
from shannon_writer.models.errors import redact
from shannon_writer.tui.commands import NOT_BUILT, CommandRegistry, default_registry
from shannon_writer.tui.output import Output, RecordingOutput
from shannon_writer.tui.project import Project

if TYPE_CHECKING:
    from shannon_writer.tui.writing import Writing
    from shannon_writer.writing_types import TypeChoice

NOT_SET = "not set"
HINT = "Describe what you want written, or type /help"
BUSY = "Still working. Press Ctrl-C to stop it."
STOPPING = "Stopping after the current step. What was done so far is kept."
PROMPT = "> "
QUESTION_PROMPT = "? "
WAIT_STEP = 0.1  # seconds between looks, while work waits for an answer

# Gets the Session and the line the user typed (the whole line, which may span several lines).
TextHandler = Callable[["Session", str], None]
# Gets the Session and the answer to a question, as typed (it may be empty).
AnswerHandler = Callable[["Session", str], None]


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


@dataclass(frozen=True)
class Question:
    """A follow-up question waiting for its answer."""

    prompt: str
    on_answer: AnswerHandler
    waiter: _Waiter | None = None
    """Set when long work is waiting for the answer (``ask_and_wait``): the answer is then taken
    while the work runs, and Ctrl-C cancels the question."""


class _Waiter:
    """Where long work waits for the answer to its question."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.answer: str | None = None

    def give(self, answer: str | None) -> None:
        self.answer = answer
        self.done.set()


def _describe_piece(session: Session, text: str) -> None:
    session.writing.describe(text)


class Session:
    """One harness session in one project folder.

    - ``threaded``: run long work in another thread (see the module docstring).
    - ``assume_yes``: approve the outline, and the answers the Planner worked out, without
      asking (``shannon run --yes``).
    - ``interactive``: whether the user can type slash commands, so that a message may suggest
      one. ``shannon run`` passes False.
    - ``components_factory``: ``(settings, cache_path) -> Components``. The default builds the
      real components from the settings; tests pass one built on the fake clients.
    - ``editor``: ``(path) -> bool``, opens a file for the user to edit and says whether it did.
      The default uses ``$VISUAL`` or ``$EDITOR``.
    - ``type_choice``: the writing type, fixed for the session (``shannon run`` passes the one
      it chose). None: ``/run`` works it out (``/type``, project.toml, else ``outlined``).
    - ``type_options``: the options given for that type (``shannon run``'s options of the type).
    - ``read_line``: reads one line the person types outside the screen (``shannon run`` passes
      the one it reads its answers with). A type whose run asks a question in the middle of its
      long work, such as the pause of ``shannon run --type persuasive --attended``, reads the
      answer with it. ``None`` in the harness.
    """

    def __init__(
        self,
        project: Project | str | Path,
        *,
        output: Output | None = None,
        models: ModelNames | None = None,
        registry: CommandRegistry | None = None,
        text_handler: TextHandler | None = None,
        threaded: bool = False,
        assume_yes: bool = False,
        interactive: bool = True,
        components_factory: Callable[[Any, Path], Any] | None = None,
        editor: Callable[[Path], bool] | None = None,
        review: bool | None = None,
        type_choice: TypeChoice | None = None,
        type_options: Mapping[str, Any] | None = None,
        read_line: Callable[[], str] | None = None,
    ) -> None:
        from shannon_writer.tui.writing import Writing  # it imports this module

        self.project = project if isinstance(project, Project) else Project.at(project)
        self.output: Output = output if output is not None else RecordingOutput()
        self.models = models or ModelNames()
        self.registry = registry or default_registry()
        self.text_handler: TextHandler = text_handler or _describe_piece
        self.threaded = threaded
        self.assume_yes = assume_yes
        self.interactive = interactive
        self.components_factory = components_factory
        self.editor = editor
        self.review = review
        """``True`` or ``False`` overrides ``review.enabled`` (``shannon run --review`` and
        ``--no-review``); ``None`` keeps the setting."""
        self.type_choice = type_choice
        """The writing type set for the session (ADR 0021); ``/type NAME`` sets it."""
        self.type_options: dict[str, Any] = dict(type_options or {})
        self.read_line = read_line
        self.state = RunState.READY
        self.stage: str | None = None
        """What the status line shows in place of ``state`` while a run of a type that has
        stages of its own goes on (the persuasive type's, Figure 2); ``None`` otherwise."""
        self.finished = False
        # Set by cancel(); long-running work checks it and stops. Cleared before each input.
        self.cancel_requested = threading.Event()
        self.question: Question | None = None
        self._worker: threading.Thread | None = None
        self.writing: Writing = Writing(self)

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
            f" | {self.state_label}"
        )

    @property
    def state_label(self) -> str:
        """The state of the run as the status line and ``/status`` show it."""
        return self.stage if self.stage is not None else self.state.value

    def command_summaries(self) -> list[tuple[str, str]]:
        """``("/name", description)`` for every command, for completion and /help."""
        return [(f"/{c.name}", c.summary) for c in self.registry]

    # What the screen calls -----------------------------------------------------------------

    @property
    def prompt_label(self) -> str:
        """What the screen shows before the input: different while a question is waiting."""
        return QUESTION_PROMPT if self.question is not None else PROMPT

    def handle(self, line: str) -> None:
        """Act on one line of input.

        A slash command runs. Anything else answers the question that is waiting, if there is
        one (an empty line too), and otherwise goes to the text handler. While work is running
        in another thread, input is refused with a line saying so.
        """
        if self.busy:
            self._handle_while_busy(line)
            return
        self.cancel_requested.clear()
        text = line.strip()
        question = self.question
        if text.startswith("/"):
            name, _, args = text[1:].partition(" ")
            self.run_command(name.strip().lower(), args.strip())
            if self.question is question and question is not None and not self.finished:
                self.output.write(question.prompt)  # it is still waiting for its answer
        elif question is not None:
            self.question = None
            question.on_answer(self, line)
        elif text:
            self.text_handler(self, line)

    def _handle_while_busy(self, line: str) -> None:
        """Work is running. A line is refused, unless the work is waiting for an answer to its
        question (``ask_and_wait``): then it is the answer, and a slash command shows the
        question again."""
        question = self.question
        if question is None or question.waiter is None:
            self.output.write(BUSY)
        elif line.strip().startswith("/"):
            self.output.write(question.prompt)
        else:
            self.question = None
            question.on_answer(self, line)

    def run_command(self, name: str, args: str = "") -> None:
        command = self.registry.get(name)
        if command is None:
            self.output.write(f"Unknown command /{name}. Type /help for the list.")
        elif command.handler is None:
            self.output.write(NOT_BUILT)
        else:
            command.handler(self, args)

    def cancel(self) -> None:
        """Stop whatever is running. Called by the screen on Ctrl-C.

        Work in another thread stops between steps (it checks ``cancel_requested``), and what
        it has written stays in place.
        """
        if self.cancel_question():  # the work was waiting for an answer: cancel that, not the run
            return
        first = not self.cancel_requested.is_set()
        self.cancel_requested.set()
        if not self.busy:
            self.output.write("Cancelled.")
        elif first:
            self.output.write(STOPPING)

    def set_state(self, state: RunState) -> None:
        self.state = state

    def set_stage(self, stage: str | None) -> None:
        """Show ``stage`` on the status line in place of the state; ``None`` goes back to it."""
        self.stage = stage

    # Follow-up questions ---------------------------------------------------------------------

    def ask(self, prompt: str, on_answer: AnswerHandler) -> None:
        """Show ``prompt`` and give the next line of input to ``on_answer(session, text)``.

        It does not wait. One question can be waiting at a time; asking replaces it.
        """
        self.question = Question(prompt, on_answer)
        self.output.write(prompt)

    def ask_and_wait(self, prompt: str) -> str | None:
        """Called by long work: ``ask`` ``prompt`` and wait for the answer.

        Returns the line the person typed, or ``None`` when the question was cancelled (Ctrl-C
        at it, or the session closed) so that there is no answer. Without a thread of its own
        for the work (``threaded=False``) nobody could answer, so it returns ``None`` at once.
        """
        if not self.threaded:
            return None
        waiter = _Waiter()
        self.question = Question(prompt, lambda _session, text: waiter.give(text), waiter)
        self.output.write(prompt)
        while not waiter.done.wait(WAIT_STEP):
            if self.finished:
                self.cancel_question()
        return waiter.answer

    def cancel_question(self) -> bool:
        """Cancel the question long work is waiting on, so that it goes on with no answer.
        Returns whether there was one."""
        question = self.question
        if question is None or question.waiter is None:
            return False
        self.question = None
        question.waiter.give(None)
        return True

    # Long work -------------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """Whether work started with ``start_work`` is still running in another thread."""
        worker = self._worker
        return worker is not None and worker.is_alive()

    def start_work(self, work: Callable[[], None]) -> None:
        """Run ``work``: in another thread when the session is threaded, otherwise right now."""
        if not self.threaded:
            work()
            return
        self._worker = threading.Thread(
            target=self._guarded, args=(work,), name="shannon-work", daemon=True
        )
        self._worker.start()

    def _guarded(self, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception as error:  # a bug: say so, instead of a thread dying without a word
            self.state = RunState.READY
            self.stage = None
            self.cancel_question()
            self.output.write(
                f"Something went wrong and the work stopped ({type(error).__name__}: "
                f"{redact(str(error))}). What was written so far is kept."
            )

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for work in another thread. Returns whether it has finished."""
        worker = self._worker
        if worker is not None:
            worker.join(timeout)
        return not self.busy

    def close(self) -> None:
        """Release what the session holds (the model clients). Safe to call more than once."""
        self.cancel_question()
        self.writing.close()
