"""Where the Session sends what it has to show.

The Session never prints. It calls an :class:`Output`: plain lines, text streamed as it
arrives, tables, a progress line that updates in place, and clearing the screen.
:class:`RichOutput` draws these in the terminal with rich. :class:`RecordingOutput` keeps them
in a list so tests can read them back. :class:`PlainOutput` prints them as plain lines, for
``shannon run``, whose output may be piped to a file.

Text can be streamed two ways: ``stream(chunks)`` takes something to iterate over, and
``open_stream()`` returns a :class:`TextStream` to push pieces into, for text that arrives
through a callback (the Drafter's ``on_text``).
"""

from __future__ import annotations

import sys
import textwrap
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Protocol, TextIO

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

PLAIN_CELL_WIDTH = 60  # the widest a cell of a plain table gets before its text wraps


class ProgressLine(Protocol):
    def update(self, *, advance: float = 0, label: str | None = None) -> None: ...


class TextStream(Protocol):
    """Text being shown as it arrives. ``close`` ends it with a newline."""

    def write(self, piece: str) -> None: ...

    def close(self) -> str:
        """End the stream and return the whole text. Closing twice does nothing more."""


class Output(Protocol):
    def write(self, text: str = "", *, style: str | None = None) -> None:
        """Print one block of text followed by a newline."""

    def stream(self, chunks: Iterable[str]) -> str:
        """Print text piece by piece as it arrives, then a newline. Returns the whole text."""

    def open_stream(self) -> TextStream:
        """Start streamed text that the caller pushes in piece by piece, then closes."""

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
        stream = self.open_stream()
        try:
            for chunk in chunks:
                stream.write(chunk)
        finally:
            text = stream.close()
        return text

    def open_stream(self) -> TextStream:
        return _RichStream(self.console)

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


class _RichStream:
    def __init__(self, console: Console) -> None:
        self._console = console
        self._parts: list[str] = []
        self._closed = False

    def write(self, piece: str) -> None:
        self._parts.append(piece)
        self._console.print(piece, end="", markup=False, highlight=False, soft_wrap=True)
        self._console.file.flush()

    def close(self) -> str:
        if not self._closed:
            self._closed = True
            self._console.print()
        return "".join(self._parts)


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

    def open_stream(self) -> TextStream:
        return _RecordingStream(self)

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


class _RecordingStream:
    """Records one ``("stream", text)`` event when it is closed."""

    def __init__(self, output: RecordingOutput) -> None:
        self._output = output
        self._parts: list[str] = []
        self._closed = False

    def write(self, piece: str) -> None:
        self._parts.append(piece)

    def close(self) -> str:
        text = "".join(self._parts)
        if not self._closed:
            self._closed = True
            self._output.events.append(("stream", text))
        return text


class PlainOutput:
    """Prints everything as plain lines of text, with no colour and no redrawing.

    For ``shannon run``: the output can be read in a terminal or piped to a file. A table is
    printed as aligned columns, and a progress line as one line when it starts and one for each
    new label.
    """

    def __init__(self, file: TextIO | None = None) -> None:
        self._file = file

    @property
    def file(self) -> TextIO:
        return self._file if self._file is not None else sys.stdout

    def write(self, text: str = "", *, style: str | None = None) -> None:
        print(text, file=self.file, flush=True)

    def stream(self, chunks: Iterable[str]) -> str:
        stream = self.open_stream()
        try:
            for chunk in chunks:
                stream.write(chunk)
        finally:
            text = stream.close()
        return text

    def open_stream(self) -> TextStream:
        return _PlainStream(self)

    def table(
        self,
        columns: Sequence[str],
        rows: Iterable[Sequence[Any]],
        *,
        title: str | None = None,
    ) -> None:
        # A cell may hold several lines, and a long line is wrapped; each table row then
        # takes as many lines as its tallest cell.
        grid = [[_cell_lines(column) for column in columns]]
        grid += [[_cell_lines(cell) for cell in row] for row in rows]
        widths = [0] * len(columns)
        for row in grid:
            for index, cell in enumerate(row[: len(widths)]):
                widths[index] = max(widths[index], *(len(line) for line in cell))
        if title:
            self.write(title)
        for number, row in enumerate(grid):
            for depth in range(max(len(cell) for cell in row)):
                parts = [
                    (cell[depth] if depth < len(cell) else "").ljust(widths[index])
                    for index, cell in enumerate(row[: len(widths)])
                ]
                self.write("  " + "  ".join(parts).rstrip())
            if number == 0:
                self.write("  " + "  ".join("-" * width for width in widths))

    @contextmanager
    def progress(self, label: str, total: float | None = None) -> Iterator[ProgressLine]:
        self.write(f"{label}...")
        yield _PlainProgressLine(self)

    def clear(self) -> None:
        """Nothing to clear: the output is a plain stream of lines."""


def _cell_lines(value: Any) -> list[str]:
    """The lines of one table cell, with lines over ``PLAIN_CELL_WIDTH`` wrapped."""
    lines: list[str] = []
    for line in str(value).splitlines():
        wrapped = textwrap.wrap(line, PLAIN_CELL_WIDTH, subsequent_indent="  ")
        lines += wrapped or [""]
    return lines or [""]


class _PlainStream:
    def __init__(self, output: PlainOutput) -> None:
        self._output = output
        self._parts: list[str] = []
        self._closed = False

    def write(self, piece: str) -> None:
        self._parts.append(piece)
        file = self._output.file
        file.write(piece)
        file.flush()

    def close(self) -> str:
        text = "".join(self._parts)
        if not self._closed:
            self._closed = True
            if not text.endswith("\n"):
                self._output.file.write("\n")
            self._output.file.flush()
        return text


class _PlainProgressLine:
    def __init__(self, output: PlainOutput) -> None:
        self._output = output

    def update(self, *, advance: float = 0, label: str | None = None) -> None:
        if label is not None:
            self._output.write(f"{label}...")
