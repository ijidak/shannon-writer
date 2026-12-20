"""The record of a persuasive run: one JSON Lines file that only ever grows (RC-1 to RC-5).

Every turn of a run is written as it happens, one entry per line::

    {"seq": 1, "time": "2026-12-20T14:03:07.123456Z", "kind": "run_start",
     "actor": "controller", "data": {...}, "refs": []}

``seq`` starts at 1 and rises by one. ``time`` is UTC, in ISO 8601. ``kind`` is an
``EntryKind`` and ``actor`` an ``Actor``. ``data`` is the entry's content: for most kinds, a
message of ``persuasive.messages`` as its ``to_dict`` gives it. ``refs`` holds the sequence
numbers of the earlier entries this one refers to, such as the request an answer answers or the
segment a rewrite replaces. ``docs/run-record.md`` lists every kind with its actor and data.

``RecordWriter`` opens the file for appending only, flushes after every entry, and has no
method that changes or removes one (RC-2). It refuses a file that already has entries: a new run
needs a new record. ``read_record`` reads a record back, checks that the sequence has no break,
and reports a last line cut short by an interrupted run instead of failing on it (RC-5).
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Self

from shannon_writer.core.jsonio import JsonRecord

RECORD_FILE = "record.jsonl"
"""The suggested name of a run's record file, inside the run's folder."""

RECORD_MODE = 0o600
"""Permissions of a new record file: the owner only, since it holds the project's text (PI-6)."""


class RecordError(ValueError):
    """The record cannot be written or read as asked. The text says why."""


class EntryKind(StrEnum):
    """The kinds of record entry (specification, Table 10), in the order they first appear."""

    RUN_START = "run_start"
    SELECTION = "selection"
    DRAW = "draw"
    PROPOSAL = "proposal"
    DECISION = "decision"
    ORDERING = "ordering"
    READER_REQUEST = "reader_request"
    READER_ANSWER = "reader_answer"
    AGREEMENT = "agreement"
    OUTLINE_CHANGE = "outline_change"
    RULING = "ruling"
    SEGMENT = "segment"
    REWRITE = "rewrite"
    GAP = "gap"
    PAUSE = "pause"
    HANDOVER = "handover"
    REDRAFT = "redraft"
    EDIT_PASS = "edit_pass"
    FAULT = "fault"
    RETRY = "retry"
    RUN_END = "run_end"


class Actor(StrEnum):
    """Who an entry comes from."""

    WRITER = "writer"
    READER = "reader"
    CONTROLLER = "controller"
    HUMAN = "human"


_W, _R, _C, _H = Actor.WRITER, Actor.READER, Actor.CONTROLLER, Actor.HUMAN

ACTORS: Mapping[EntryKind, frozenset[Actor]] = {
    EntryKind.RUN_START: frozenset({_C}),
    EntryKind.SELECTION: frozenset({_W}),
    EntryKind.DRAW: frozenset({_C}),
    EntryKind.PROPOSAL: frozenset({_W}),
    EntryKind.DECISION: frozenset({_W}),
    EntryKind.ORDERING: frozenset({_W}),
    EntryKind.READER_REQUEST: frozenset({_C}),
    EntryKind.READER_ANSWER: frozenset({_R}),
    EntryKind.AGREEMENT: frozenset({_C}),
    EntryKind.OUTLINE_CHANGE: frozenset({_C}),
    EntryKind.RULING: frozenset({_W, _C}),
    EntryKind.SEGMENT: frozenset({_W}),
    EntryKind.REWRITE: frozenset({_W}),
    EntryKind.GAP: frozenset({_W, _C}),
    EntryKind.PAUSE: frozenset({_H, _C}),
    EntryKind.HANDOVER: frozenset({_C}),
    EntryKind.REDRAFT: frozenset({_W}),
    EntryKind.EDIT_PASS: frozenset({_C}),
    EntryKind.FAULT: frozenset({_C}),
    EntryKind.RETRY: frozenset({_C}),
    EntryKind.RUN_END: frozenset({_C}),
}
"""The actors that may write each kind of entry. ``RecordWriter.append`` refuses any other."""


def utc_now() -> datetime:
    """The default clock: the current time in UTC."""
    return datetime.now(UTC)


def format_time(moment: datetime) -> str:
    """``moment`` in UTC as ISO 8601 with microseconds and a ``Z``. A naive time is refused."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise RecordError("the clock must give a time with a time zone, not a naive one")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class Entry(JsonRecord):
    """One line of the record (Table 9, last row; RC-3)."""

    seq: int
    time: str
    kind: EntryKind
    actor: Actor
    data: dict[str, Any] = field(default_factory=dict)
    refs: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "refs", tuple(self.refs))

    @property
    def moment(self) -> datetime:
        """``time`` as an aware ``datetime``."""
        return datetime.fromisoformat(self.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "time": self.time,
            "kind": self.kind.value,
            "actor": self.actor.value,
            "data": self.data,
            "refs": list(self.refs),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Rebuild an entry, checking each field's type. Raises ``RecordError``."""
        if not isinstance(data, Mapping):
            raise RecordError("an entry must be a JSON object")
        missing = [key for key in _ENTRY_KEYS if key not in data]
        if missing:
            raise RecordError(f"an entry is missing {', '.join(missing)}")
        seq, time, refs, content = data["seq"], data["time"], data["refs"], data["data"]
        if not _is_whole(seq) or seq < 1:
            raise RecordError(f"seq {seq!r} is not a whole number of at least 1")
        if not isinstance(time, str):
            raise RecordError(f"entry {seq}: time must be text")
        try:
            kind = EntryKind(data["kind"])
        except ValueError:
            raise RecordError(f"entry {seq}: unknown kind {data['kind']!r}") from None
        try:
            actor = Actor(data["actor"])
        except ValueError:
            raise RecordError(f"entry {seq}: unknown actor {data['actor']!r}") from None
        if not isinstance(content, Mapping):
            raise RecordError(f"entry {seq}: data must be a JSON object")
        if not isinstance(refs, list) or not all(_is_whole(r) for r in refs):
            raise RecordError(f"entry {seq}: refs must be a list of sequence numbers")
        _check_refs(seq, refs)
        return cls(seq, time, kind, actor, dict(content), tuple(refs))


_ENTRY_KEYS = ("seq", "time", "kind", "actor", "data", "refs")


def _is_whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_refs(seq: int, refs: Iterable[int]) -> None:
    for ref in refs:
        if not 1 <= ref < seq:
            raise RecordError(f"entry {seq}: refers to {ref}, which is not an earlier entry")


def _as_data(data: Mapping[str, Any] | JsonRecord) -> dict[str, Any]:
    if isinstance(data, JsonRecord):
        return data.to_dict()
    if isinstance(data, Mapping):
        return dict(data)
    raise RecordError(f"entry data must be a mapping or a message, got {type(data).__name__}")


class RecordWriter:
    """Writes a run's record, one entry at a time, to a file it only ever appends to.

    ``RecordWriter(path, clock)`` creates the file (and its folder) if it is missing. It refuses
    a file that already holds anything: starting a new run on a used record is an error, and
    resuming a run is not supported. ``clock`` returns the current time as an aware
    ``datetime``; tests pass a fixed one. Use it as a context manager, or call ``close``.

    There is no method to change, remove or reorder an entry (RC-2). A rewritten segment is a
    new entry whose ``refs`` name the entry it replaces.
    """

    def __init__(self, path: str | Path, clock: Callable[[], datetime] = utc_now) -> None:
        self.path = Path(path)
        self._clock = clock
        self._lock = threading.Lock()
        self._seq = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Append only: O_APPEND puts every write at the end, and there is no O_TRUNC.
        descriptor = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, RECORD_MODE)
        try:
            if os.fstat(descriptor).st_size > 0:
                raise RecordError(
                    f"{self.path} already has entries; a new run needs a new record file"
                )
            self._file = os.fdopen(descriptor, "ab")
        except BaseException:
            os.close(descriptor)
            raise

    @property
    def last_seq(self) -> int:
        """The sequence number of the last entry written, or 0 before the first."""
        return self._seq

    @property
    def closed(self) -> bool:
        return self._file.closed

    def append(
        self,
        kind: EntryKind | str,
        actor: Actor | str,
        data: Mapping[str, Any] | JsonRecord,
        refs: Iterable[int] = (),
    ) -> int:
        """Write one entry at the end of the record and flush it. Returns its sequence number.

        ``data`` is a mapping of JSON-ready values, or a message (anything with ``to_dict``).
        ``refs`` must name earlier entries. Nothing is written if any check fails.
        """
        try:
            kind = EntryKind(kind)
        except ValueError:
            raise RecordError(f"unknown entry kind {kind!r}") from None
        try:
            actor = Actor(actor)
        except ValueError:
            raise RecordError(f"unknown actor {actor!r}") from None
        if actor not in ACTORS[kind]:
            allowed = ", ".join(sorted(a.value for a in ACTORS[kind]))
            raise RecordError(f"a {kind.value} entry comes from {allowed}, not {actor.value}")
        content = _as_data(data)
        refs = tuple(refs)
        if not all(_is_whole(r) for r in refs):
            raise RecordError("refs must be sequence numbers")
        with self._lock:
            if self._file.closed:
                raise RecordError(f"{self.path} is closed")
            seq = self._seq + 1
            _check_refs(seq, refs)
            entry = Entry(seq, format_time(self._clock()), kind, actor, content, refs)
            try:
                line = json.dumps(entry.to_dict(), ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError) as error:
                raise RecordError(f"{kind.value} entry: data is not JSON: {error}") from None
            try:
                self._file.write(line.encode("utf-8") + b"\n")
                self._file.flush()
            except OSError:
                # A line may be half written; appending after it would corrupt the record.
                self._file.close()
                raise
            self._seq = seq
            return seq

    def close(self) -> None:
        """Close the file. The entries written stay as they are."""
        with self._lock:
            self._file.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@dataclass(frozen=True)
class RecordContents:
    """What ``read_record`` found: the whole entries in order, and the text of a last line that
    was cut short, if there was one (``None`` otherwise)."""

    entries: tuple[Entry, ...]
    cut_short: str | None = None

    @property
    def complete(self) -> bool:
        """True when the file ended at the end of an entry."""
        return self.cut_short is None

    @property
    def last_seq(self) -> int:
        return self.entries[-1].seq if self.entries else 0

    def of_kind(self, *kinds: EntryKind | str) -> tuple[Entry, ...]:
        """The entries of the given kinds, in order."""
        wanted = {EntryKind(kind) for kind in kinds}
        return tuple(entry for entry in self.entries if entry.kind in wanted)

    def entry(self, seq: int) -> Entry:
        """The entry with sequence number ``seq``."""
        if not 1 <= seq <= len(self.entries):
            raise KeyError(seq)
        return self.entries[seq - 1]


def read_record(path: str | Path) -> RecordContents:
    """Read a record back and check it.

    Every line must be one entry, and the sequence numbers must run 1, 2, 3, ... with no break;
    otherwise ``RecordError`` names the line. A last line with no line ending is what a run
    interrupted mid-write leaves: it is left out of the entries and its text is returned in
    ``cut_short``. An empty or missing file is an error only if it is missing.
    """
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise RecordError(f"{path}: no such record") from None
    lines = raw.split(b"\n")
    tail = lines.pop()  # b"" when the file ends with a line ending
    cut_short = tail.decode("utf-8", errors="replace") if tail else None
    entries: list[Entry] = []
    for number, line in enumerate(lines, start=1):
        where = f"{path}, line {number}"
        try:
            data = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RecordError(f"{where}: not a JSON entry ({error})") from None
        try:
            entry = Entry.from_dict(data)
        except RecordError as error:
            raise RecordError(f"{where}: {error}") from None
        if entry.seq != number:
            raise RecordError(f"{where}: sequence breaks: expected {number}, found {entry.seq}")
        entries.append(entry)
    return RecordContents(tuple(entries), cut_short)
