"""The interactive screen: what you get when you type ``shannon``.

prompt_toolkit reads the input (history on the up arrow, multi-line paste, completion of slash
commands, a status line at the bottom) and rich draws the output. All the logic is in the
:class:`~shannon_writer.tui.session.Session`; this module only moves lines in and out.

Long work (planning, drafting, the edit loop, the final draft) runs in another thread. While it
runs the screen does not read input: it shows what the work writes, and waits. Ctrl-C then asks
the work to stop after its current step, and what was done so far is kept. The one exception is
a question the work itself is waiting on (the pause of a persuasive run): the screen then reads
the answer, and Ctrl-C at it cancels the question and nothing else.

Ctrl-C clears a line that has text in it and cancels a command that is running. Pressed twice on
an empty prompt, it exits, as do /quit and Ctrl-D.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.history import FileHistory, History, InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent

from shannon_writer.tui.output import Output, RichOutput
from shannon_writer.tui.project import Project
from shannon_writer.tui.session import Session

EXIT_HINT = "Press Ctrl-C again to exit."
WAIT_STEP = 0.1  # seconds between looks at whether the work has finished


class _Interrupted:
    """What the prompt returns when Ctrl-C is pressed on an empty line."""


INTERRUPTED = _Interrupted()


class SlashCommandCompleter(Completer):
    """Completes ``/name`` at the start of the input, showing each command's description."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_completions(
        self, document: Document, complete_event: CompleteEvent
    ) -> Iterable[Completion]:
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text or "\n" in text:
            return
        for name, summary in self.session.command_summaries():
            if name.startswith(text):
                yield Completion(name, start_position=-len(text), display_meta=summary)


class ProjectHistory(FileHistory):
    """Input history in ``.shannon/history``, creating the folder only when something is typed."""

    def store_string(self, string: str) -> None:
        Path(self.filename).parent.mkdir(parents=True, exist_ok=True)
        super().store_string(string)


def _key_bindings() -> KeyBindings:
    kb = KeyBindings()

    @kb.add("c-c")
    def _(event: KeyPressEvent) -> None:
        buffer = event.app.current_buffer
        if buffer.text:
            buffer.reset()
        else:
            event.app.exit(result=INTERRUPTED)

    return kb


class Harness:
    """The read-act-print loop around a Session."""

    def __init__(
        self,
        session: Session,
        *,
        history: History | None = None,
        **prompt_options: Any,
    ) -> None:
        self.session = session
        self.prompt = PromptSession(
            message=lambda: session.prompt_label,
            history=history if history is not None else InMemoryHistory(),
            completer=SlashCommandCompleter(session),
            complete_while_typing=True,
            bottom_toolbar=session.status_line,
            key_bindings=_key_bindings(),
            enable_history_search=False,
            **prompt_options,
        )

    def run(self) -> int:
        out = self.session.output
        for line in self.session.banner():
            out.write(line)
        armed = False  # Ctrl-C was pressed once on an empty prompt
        while not self.session.finished:
            try:
                line = self.prompt.prompt()
            except EOFError:  # Ctrl-D
                break
            except KeyboardInterrupt:  # in case a terminal delivers Ctrl-C as a signal
                line = INTERRUPTED
            if line is INTERRUPTED:
                if armed:
                    break
                armed = True
                out.write(EXIT_HINT)
                continue
            armed = False
            try:
                self.session.handle(line)
            except KeyboardInterrupt:
                self.session.cancel()
            self._wait_for_work()
        self.session.close()
        return 0

    def _wait_for_work(self) -> None:
        """Wait while work runs in another thread. Ctrl-C asks it to stop after its step. When
        the work asks a question and waits for the answer, read the answer here."""
        session = self.session
        while session.busy:
            question = session.question
            if question is not None and question.waiter is not None:
                self._read_answer()
                continue
            try:
                session.wait(WAIT_STEP)
            except KeyboardInterrupt:
                session.cancel()

    def _read_answer(self) -> None:
        """Read one line for the question the work is waiting on. Ctrl-C, Ctrl-D or a closed
        input cancel the question, and the work goes on without an answer."""
        try:
            line = self.prompt.prompt()
        except (EOFError, KeyboardInterrupt):
            line = INTERRUPTED
        if line is INTERRUPTED:
            self.session.cancel_question()
        else:
            self.session.handle(line)


def load_models(session: Session) -> None:
    """Fill the status line's model names from the settings. A problem is shown, not raised."""
    from shannon_writer.tui.settings_commands import refresh_models

    refresh_models(session)


def is_interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def start(
    folder: str | Path | None = None,
    *,
    print_help: Callable[[], None] | None = None,
    output: Output | None = None,
) -> int:
    """Open the harness in ``folder`` (default: the current folder). Returns the exit code.

    When the terminal is not interactive (input or output is piped), prints the help instead.
    """
    if not is_interactive():
        if print_help is not None:
            print_help()
        return 0
    project = Project.at(folder or Path.cwd())
    session = Session(project, output=output or RichOutput(), threaded=True)
    load_models(session)
    return Harness(session, history=ProjectHistory(str(project.history_path))).run()
