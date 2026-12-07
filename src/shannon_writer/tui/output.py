"""Where the Session sends what it has to show.

The Session never prints. It calls an :class:`Output`: plain lines, text streamed as it
arrives, tables, a progress line that updates in place, and clearing the screen.
:class:`RichOutput` draws these in the terminal with rich. :class:`RecordingOutput` keeps them
in a list so tests (and a non-interactive run) can read them back.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Protocol

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table


class ProgressLine(Protocol):
    def update(self, *, advance: float = 0, label: str | None = None) -> None: ...


class Output(Protocol):
    def write(self, text: str = "", *, style: str | None = None) -> None:
        """Print one block of text followed by a newline."""

    def stream(self, chunks: Iterable[str]) -> str:
        """Print text piece by piece as it arrives, then a newline. Returns the whole text."""

    def table(
        self,
        columns: Sequence[str],
        rows: Iterable[Sequence[Any]],
        *,
        title: str | None = None,
    ) -> None:
        """Print a table."""

    def progress(self, label: str, total: float | None = None) -> Any:
        """A context manager yielding a :class:`ProgressLine` that redraws in place."""

    def clear(self) -> None:
        """Clear the screen."""


class RichOutput:
    """Draws the Session's output in a terminal with rich."""

    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console(highlight=False)

    def write(self, text: str = "", *, style: str | None = None) -> None:
        self.console.print(text, style=style, markup=False, highlight=False)

    def stream(self, chunks: Iterable[str]) -> str:
        parts: list[str] = []
        try:
            for chunk in chunks:
                parts.append(chunk)
                self.console.print(chunk, end="", markup=False, highlight=False, soft_wrap=True)
                self.console.file.flush()
        finally:
            self.console.print()
        return "".join(parts)

    def table(
        self,
        columns: Sequence[str],
        rows: Iterable[Sequence[Any]],
        *,
        title: str | None = None,
    ) -> None:
        table = Table(title=title, title_justify="left", show_edge=False, pad_edge=False)
        for column in columns:
            table.add_column(column)
        for row in rows:
            table.add_row(*(str(cell) for cell in row))
        self.console.print(table)

    @contextmanager
    def progress(self, label: str, total: float | None = None) -> Iterator[ProgressLine]:
        columns = [SpinnerColumn(), TextColumn("{task.description}")]
        if total is not None:
            columns += [BarColumn(), MofNCompleteColumn()]
        with Progress(*columns, console=self.console, transient=True) as bar:
            task = bar.add_task(label, total=total)
            yield _RichProgressLine(bar, task)

    def clear(self) -> None:
        self.console.clear()


class _RichProgressLine:
    def __init__(self, bar: Progress, task: Any) -> None:
        self._bar = bar
        self._task = task

    def update(self, *, advance: float = 0, label: str | None = None) -> None:
        if label is None:
            self._bar.update(self._task, advance=advance)
        else:
            self._bar.update(self._task, advance=advance, description=label)


class RecordingOutput:
    """Keeps every event in :attr:`events` instead of drawing it.

    Events are tuples: ``("write", text)``, ``("stream", text)``,
    ``("table", title, columns, rows)``, ``("progress", label, total)``,
    ``("progress-update", advance, label)``, ``("progress-end", label)`` and ``("clear",)``.
    """

    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []

    def write(self, text: str = "", *, style: str | None = None) -> None:
        self.events.append(("write", text))

    def stream(self, chunks: Iterable[str]) -> str:
        text = "".join(chunks)
        self.events.append(("stream", text))
        return text

    def table(
        self,
        columns: Sequence[str],
        rows: Iterable[Sequence[Any]],
        *,
        title: str | None = None,
    ) -> None:
        self.events.append(
            ("table", title, list(columns), [[str(cell) for cell in row] for row in rows])
        )

    @contextmanager
    def progress(self, label: str, total: float | None = None) -> Iterator[ProgressLine]:
        self.events.append(("progress", label, total))
        try:
            yield _RecordingProgressLine(self)
        finally:
            self.events.append(("progress-end", label))

    def clear(self) -> None:
        self.events.append(("clear",))

    @property
    def text(self) -> str:
        """Everything written or streamed, one event per line."""
        return "\n".join(e[1] for e in self.events if e[0] in ("write", "stream"))

    def tables(self) -> list[tuple[Any, ...]]:
        return [e for e in self.events if e[0] == "table"]


class _RecordingProgressLine:
    def __init__(self, output: RecordingOutput) -> None:
        self._output = output

    def update(self, *, advance: float = 0, label: str | None = None) -> None:
        self._output.events.append(("progress-update", advance, label))
