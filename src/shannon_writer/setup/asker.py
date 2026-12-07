"""How the setup wizard talks to a person.

The wizard only needs three things: show a line, ask for a line of text (optionally offering a
list to complete from), and ask for a secret without echoing it. ``ConsoleAsker`` does this in a
terminal (prompt_toolkit, so a long list such as OpenRouter's models filters as you type);
``ScriptedAsker`` answers from a list, for tests.
"""

from __future__ import annotations

import getpass
import sys
from collections.abc import Iterable, Sequence
from typing import Protocol


class SetupCancelled(Exception):
    """The person pressed Ctrl-C or Ctrl-D, or ran out of scripted answers."""


class Asker(Protocol):
    def say(self, text: str = "") -> None:
        """Show one line (or block) of text."""

    def ask(self, prompt: str, *, completions: Sequence[str] | None = None) -> str:
        """Ask for one line of text. ``completions`` are offered as the person types."""

    def ask_secret(self, prompt: str) -> str:
        """Ask for one line of text without showing what is typed."""


class ConsoleAsker:
    """Asks in the terminal. Without a terminal (input piped in), reads plain lines."""

    def __init__(self) -> None:
        self.interactive = sys.stdin.isatty() and sys.stdout.isatty()

    def say(self, text: str = "") -> None:
        print(text, flush=True)

    def ask(self, prompt: str, *, completions: Sequence[str] | None = None) -> str:
        try:
            if self.interactive:
                from prompt_toolkit import prompt as toolkit_prompt
                from prompt_toolkit.completion import FuzzyWordCompleter

                completer = FuzzyWordCompleter(list(completions)) if completions else None
                return toolkit_prompt(
                    prompt, completer=completer, complete_while_typing=bool(completer)
                )
            return input(prompt)
        except (EOFError, KeyboardInterrupt):
            raise SetupCancelled() from None

    def ask_secret(self, prompt: str) -> str:
        try:
            if self.interactive:
                return getpass.getpass(prompt)
            print(prompt, end="", flush=True)
            line = sys.stdin.readline()
            if not line:
                raise EOFError
            print()
            return line.rstrip("\r\n")
        except (EOFError, KeyboardInterrupt):
            raise SetupCancelled() from None


class ScriptedAsker:
    """Answers from a list, in order, and records the conversation. For tests.

    ``transcript`` holds what was shown and asked, as ``("say", text)``, ``("ask", prompt)`` and
    ``("secret", prompt)``. Running out of answers raises ``SetupCancelled``, so a test that
    forgets a question fails clearly instead of hanging.
    """

    def __init__(self, answers: Iterable[str] = ()) -> None:
        self.answers = list(answers)
        self.transcript: list[tuple[str, str]] = []
        self.completions: list[Sequence[str] | None] = []

    def say(self, text: str = "") -> None:
        self.transcript.append(("say", text))

    def _next(self, kind: str, prompt: str) -> str:
        self.transcript.append((kind, prompt))
        if not self.answers:
            raise SetupCancelled(f"no scripted answer for: {prompt}")
        return self.answers.pop(0)

    def ask(self, prompt: str, *, completions: Sequence[str] | None = None) -> str:
        self.completions.append(completions)
        return self._next("ask", prompt)

    def ask_secret(self, prompt: str) -> str:
        return self._next("secret", prompt)

    @property
    def text(self) -> str:
        """Everything shown and asked, one entry per line, for assertions."""
        return "\n".join(text for _, text in self.transcript)
