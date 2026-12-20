"""Scripted stand-ins for the Reader and the Writer, for tests. They never touch the network.

Both are the real classes over a ``FakeWriter``, so a test that uses them goes through the same
prompts, checks, retries and record entries as a run with a real model::

    reader = FakeReader(
        [ReaderVerdict.no("I doubt it."), ReaderVerdict.yes(), ReaderQuestion("Why?"), BAD_REPLY],
        soul_document="A home cook.", record=record, retries=2,
    )
    reader.thesis(thesis, promise).answer            # ReaderVerdict.no("I doubt it.")
    reader.requests                                  # the ReaderRequest of every call, in order

    writer = FakeWriterRole([{"thesis": "..."}, BAD_REPLY, {"thesis": "..."}], record=record)
    writer.ask("proposal", "writer-propose.md", {"truths": truths}, schema, read)
    writer.asked                                     # (name, prompt_file, payload) of every call

A scripted item may be:

- for the Reader, a ``ReaderVerdict`` or ``ReaderQuestion``: the answer, sent as the JSON a
  model would reply with (``reader_reply_value``);
- any JSON value: the model's reply as it is (a dict, a list, a string of JSON);
- ``BAD_REPLY``: a reply that is not JSON, which is a failed attempt;
- an exception instance, such as a ``RateLimitError``: raised by the model;
- a callable taking the ``FakeCall`` and returning any of the above.

To script a fault, give ``retries + 1`` bad replies in a row. Asking for more replies than were
scripted raises ``FakeWriterExhausted``. The underlying ``FakeWriter`` is ``.model``; its
``calls`` hold the exact prompts sent.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, TypeVar

from shannon_writer.models.fake import FakeWriter
from shannon_writer.persuasive.messages import ReaderQuestion, ReaderRequest, ReaderVerdict
from shannon_writer.persuasive.reader import Reader, ReaderReply, reader_reply_value
from shannon_writer.persuasive.record import RecordWriter
from shannon_writer.persuasive.writer_role import WriterRole

__all__ = ["BAD_REPLY", "FakeReader", "FakeWriterRole"]

BAD_REPLY = "This reply is not JSON."
"""A scripted reply that is not JSON: an attempt that fails and is tried again."""

T = TypeVar("T")


def _as_reply(item: Any) -> Any:
    if isinstance(item, (ReaderVerdict, ReaderQuestion)):
        return reader_reply_value(item)
    if callable(item) and not isinstance(item, BaseException):
        return lambda call: _as_reply(item(call))
    return item


class FakeReader(Reader):
    """A ``Reader`` whose model gives scripted replies. See the module docstring.

    ``requests`` lists every request made, in order, whether or not it was answered.
    """

    def __init__(
        self,
        replies: Iterable[Any] = (),
        *,
        soul_document: str = "A reader who wants proof before acting.",
        record: RecordWriter,
        retries: int = 2,
        prompts_dir: str | Path | None = None,
    ) -> None:
        self.model = FakeWriter([_as_reply(item) for item in replies], model="fake-reader")
        super().__init__(self.model, soul_document, record, retries, prompts_dir=prompts_dir)
        self.requests: list[ReaderRequest] = []

    def add(self, *replies: Any) -> None:
        """Script more replies, after the ones already waiting."""
        self.model.add(*(_as_reply(item) for item in replies))

    def _send(self, request: ReaderRequest) -> ReaderReply[Any]:
        self.requests.append(request)
        return super()._send(request)


class FakeWriterRole(WriterRole):
    """A ``WriterRole`` whose model gives scripted replies. See the module docstring.

    ``asked`` lists the ``(name, prompt_file, payload)`` of every call, in order.
    """

    def __init__(
        self,
        replies: Iterable[Any] = (),
        *,
        record: RecordWriter,
        retries: int = 2,
        prompts_dir: str | Path | None = None,
    ) -> None:
        self.model = FakeWriter(list(replies), model="fake-writer")
        super().__init__(self.model, record, retries, prompts_dir=prompts_dir)
        self.asked: list[tuple[str, str, Mapping[str, Any]]] = []

    def add(self, *replies: Any) -> None:
        """Script more replies, after the ones already waiting."""
        self.model.add(*replies)

    def ask(
        self,
        name: str,
        prompt_file: str,
        payload: Mapping[str, Any],
        schema: Mapping[str, Any],
        read: Callable[[Any], T],
        *,
        max_tokens: int | None = None,
    ) -> T:
        self.asked.append((name, prompt_file, dict(payload)))
        return super().ask(name, prompt_file, payload, schema, read, max_tokens=max_tokens)
