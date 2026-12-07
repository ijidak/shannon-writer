"""``FakeWriter``: a Writer that returns scripted replies, for tests. It never touches the network.

    writer = FakeWriter(["First reply.", {"score": 3}, RateLimitError("slow down")])
    writer.write("system", "hello").text          # "First reply."
    writer.write_json("system", "rate it", schema) # {"score": 3}
    writer.write("system", "again")               # raises RateLimitError
    writer.calls[0].messages                      # what was asked

A scripted reply may be:

- a string: the reply text;
- a dict, list, number or bool: a JSON value, sent as its JSON text;
- an exception instance: raised by that call;
- a ``FakeReply``: text with chosen token counts and finish reason;
- a callable taking the ``FakeCall`` and returning any of the above.

Replies are used in order. Asking for more than were scripted raises ``FakeWriterExhausted``,
unless a ``default`` reply was given. A JSON request whose scripted reply is not valid JSON raises
``InvalidJSONError``, as a real Writer would. FakeWriter is safe to use from several threads; with
threads, the order in which they take replies is the order in which their calls arrive.
"""

from __future__ import annotations

import json
import re
import threading
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .writer import (
    Message,
    MessagesLike,
    Writer,
    WriterReply,
    WriterStream,
    normalize_messages,
    parse_json_reply,
)

__all__ = ["FakeCall", "FakeReply", "FakeWriter", "FakeWriterExhausted"]


class FakeWriterExhausted(AssertionError):
    """A FakeWriter was asked for more replies than were scripted."""


@dataclass(frozen=True)
class FakeReply:
    """A scripted reply with explicit token counts."""

    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = "stop"


@dataclass(frozen=True)
class FakeCall:
    """One call made to a FakeWriter."""

    system: str
    messages: tuple[Message, ...]
    temperature: float | None
    max_tokens: int | None
    json_schema: Mapping[str, Any] | None
    stream: bool

    @property
    def last_user_message(self) -> str:
        for message in reversed(self.messages):
            if message.role == "user":
                return message.content
        return ""


def _count_words(text: str) -> int:
    return len(text.split())


class FakeWriter(Writer):
    """A scripted Writer. See the module docstring."""

    def __init__(
        self,
        replies: Iterable[Any] = (),
        *,
        default: Any = None,
        provider: str = "fake",
        model: str = "fake-model",
    ):
        self.provider = provider
        self.model = model
        self._replies: deque[Any] = deque(replies)
        self._default = default
        self._lock = threading.Lock()
        self.calls: list[FakeCall] = []

    def add(self, *replies: Any) -> None:
        """Script more replies, after the ones already waiting."""
        with self._lock:
            self._replies.extend(replies)

    @property
    def remaining(self) -> int:
        """How many scripted replies have not been used."""
        with self._lock:
            return len(self._replies)

    def _next(self, call: FakeCall) -> FakeReply:
        with self._lock:
            self.calls.append(call)
            if self._replies:
                item = self._replies.popleft()
            elif self._default is not None:
                item = self._default
            else:
                raise FakeWriterExhausted(
                    f"FakeWriter has no scripted reply left for call {len(self.calls)}"
                )
        if callable(item) and not isinstance(item, BaseException):
            item = item(call)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, FakeReply):
            reply = item
        elif isinstance(item, str):
            reply = FakeReply(item)
        else:
            reply = FakeReply(json.dumps(item))
        if reply.input_tokens is None or reply.output_tokens is None:
            prompt_words = _count_words(call.system) + sum(
                _count_words(m.content) for m in call.messages
            )
            reply = FakeReply(
                reply.text,
                reply.input_tokens if reply.input_tokens is not None else prompt_words,
                reply.output_tokens
                if reply.output_tokens is not None
                else _count_words(reply.text),
                reply.finish_reason,
            )
        return reply

    def _call(self, system, messages, temperature, max_tokens, json_schema, stream) -> FakeCall:
        return FakeCall(
            system=system,
            messages=tuple(normalize_messages(messages)),
            temperature=temperature,
            max_tokens=max_tokens,
            json_schema=json_schema,
            stream=stream,
        )

    def _to_reply(self, scripted: FakeReply, json_schema: Mapping[str, Any] | None) -> WriterReply:
        reply = WriterReply(
            text=scripted.text,
            input_tokens=scripted.input_tokens,
            output_tokens=scripted.output_tokens,
            model=self.model,
            provider=self.provider,
            finish_reason=scripted.finish_reason,
        )
        if json_schema is not None:
            reply.value = parse_json_reply(reply.text, provider=self.provider)
        return reply

    def write(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterReply:
        call = self._call(system, messages, temperature, max_tokens, json_schema, False)
        return self._to_reply(self._next(call), json_schema)

    def stream(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterStream:
        call = self._call(system, messages, temperature, max_tokens, json_schema, True)
        holder: dict[str, FakeReply] = {}

        def pieces():
            holder["reply"] = scripted = self._next(call)
            # Word by word, keeping the spaces, so the pieces join back to the exact text.
            yield from re.findall(r"\s*\S+\s*|\s+", scripted.text)

        def finish(_text: str) -> WriterReply:
            return self._to_reply(holder["reply"], json_schema)

        return WriterStream(pieces(), finish)


#: A responder: a callable that builds a reply from the call. Exported for type hints in tests.
Responder = Callable[[FakeCall], Any]
