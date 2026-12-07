"""The Writer interface: the one doorway through which the program asks a language model to write.

A Writer takes a system prompt and a list of messages and returns text, either whole
(``write``) or piece by piece (``stream``). Every call may set a temperature and a limit on output
tokens, and may ask for a JSON reply that follows a JSON schema; the reply then carries the parsed
value. Calls are ordinary blocking calls, and one Writer may be used from several threads at once.

The planner, drafter, stitcher, humanizer and the scoring model all use this interface and do not
care which provider is behind it. Build one with ``shannon_writer.models.build_writer``; in tests,
use ``shannon_writer.models.FakeWriter``.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from .errors import InvalidJSONError

__all__ = [
    "JsonMode",
    "Message",
    "MessagesLike",
    "Writer",
    "WriterReply",
    "WriterStream",
    "normalize_messages",
    "parse_json_reply",
    "schema_instruction",
]

Role = Literal["user", "assistant"]

#: How a JSON reply is asked for. ``native`` uses the provider's structured-output feature,
#: ``prompt`` puts the schema in the system prompt, ``both`` does both.
JsonMode = Literal["native", "prompt", "both"]


@dataclass(frozen=True)
class Message:
    """One turn of the conversation. ``role`` is ``"user"`` or ``"assistant"``."""

    role: Role
    content: str

    def __post_init__(self) -> None:
        if self.role not in ("user", "assistant"):
            raise ValueError(f"message role must be 'user' or 'assistant', not {self.role!r}")
        if not isinstance(self.content, str):
            raise TypeError("message content must be a string")


#: What ``messages`` may be: one string (a single user message), or a sequence of ``Message``
#: objects or ``{"role": ..., "content": ...}`` mappings.
MessagesLike = str | Sequence[Message | Mapping[str, str]]


def normalize_messages(messages: MessagesLike) -> list[Message]:
    """Turn the accepted forms of ``messages`` into a list of ``Message``."""
    if isinstance(messages, str):
        return [Message("user", messages)]
    result: list[Message] = []
    for item in messages:
        if isinstance(item, Message):
            result.append(item)
        else:
            result.append(Message(item["role"], item["content"]))  # type: ignore[arg-type]
    if not result:
        raise ValueError("at least one message is required")
    return result


@dataclass
class WriterReply:
    """The result of one call.

    ``text`` is the reply. ``value`` is the parsed JSON when a schema was given, else ``None``.
    ``input_tokens`` and ``output_tokens`` are the provider's counts (``None`` if it reported none;
    output includes any thinking tokens the provider bills). ``finish_reason`` is the provider's
    own stop reason, such as ``"stop"``, ``"end_turn"``, ``"length"`` or ``"MAX_TOKENS"``.
    """

    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str = ""
    provider: str = ""
    finish_reason: str | None = None
    value: Any = None


class WriterStream:
    """A reply that arrives piece by piece.

    Iterate over it to get the text pieces as they arrive. When the iteration ends, ``reply``
    holds the whole ``WriterReply`` (full text, token counts and, for a JSON request, the parsed
    value). A stream can be iterated once. ``read()`` consumes what is left and returns the reply.
    """

    def __init__(self, pieces: Iterator[str], finish: Callable[[str], WriterReply]):
        self._pieces = pieces
        self._finish = finish
        self._parts: list[str] = []
        self._reply: WriterReply | None = None
        self._started = False

    def __iter__(self) -> Iterator[str]:
        if self._started:
            raise RuntimeError("a WriterStream can be iterated only once")
        self._started = True
        return self._run()

    def _run(self) -> Iterator[str]:
        for piece in self._pieces:
            if piece:
                self._parts.append(piece)
                yield piece
        self._reply = self._finish("".join(self._parts))

    def read(self) -> WriterReply:
        """Consume the rest of the stream and return the whole reply."""
        if not self._started:
            for _ in self:
                pass
        if self._reply is None:
            raise RuntimeError("the stream has not finished")
        return self._reply

    @property
    def reply(self) -> WriterReply | None:
        """The whole reply once the stream has finished, else ``None``."""
        return self._reply


class Writer(ABC):
    """A language model that writes. See the module docstring."""

    #: The provider's name, such as ``"openrouter"``.
    provider: str = ""
    #: The model name exactly as the provider knows it.
    model: str = ""

    @abstractmethod
    def write(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterReply:
        """Ask for a whole reply.

        With ``json_schema``, the model is asked for JSON that follows the schema, the reply is
        parsed, and the parsed value is in ``WriterReply.value``; ``InvalidJSONError`` is raised if
        it does not parse. The schema is passed to the provider as given, so for the strictest
        providers every object in it should list ``required`` and set
        ``"additionalProperties": false``.
        """

    @abstractmethod
    def stream(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterStream:
        """Ask for a reply that arrives piece by piece. See ``WriterStream``."""

    def write_json(
        self,
        system: str,
        messages: MessagesLike,
        schema: Mapping[str, Any],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Any:
        """Ask for a JSON reply that follows ``schema`` and return the parsed value."""
        return self.write(
            system, messages, temperature=temperature, max_tokens=max_tokens, json_schema=schema
        ).value

    def close(self) -> None:  # noqa: B027 - optional hook, deliberately not abstract
        """Release network resources. Safe to call more than once."""

    def __enter__(self) -> Writer:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(provider={self.provider!r}, model={self.model!r})"


def schema_instruction(schema: Mapping[str, Any]) -> str:
    """The text added to the system prompt when the schema goes in the instructions."""
    return (
        "Reply with a single JSON value that follows the JSON schema below. Write nothing "
        "before or after the JSON, and do not wrap it in code fences.\n\nJSON schema:\n"
        + json.dumps(schema, indent=2, sort_keys=False)
    )


def add_schema_to_system(system: str, schema: Mapping[str, Any]) -> str:
    """Return ``system`` with the schema instruction appended."""
    instruction = schema_instruction(schema)
    return f"{system.rstrip()}\n\n{instruction}" if system.strip() else instruction


_FENCE = re.compile(r"^```[A-Za-z0-9_-]*\s*\n?(.*?)\n?```$", re.DOTALL)


def parse_json_reply(text: str, *, provider: str | None = None) -> Any:
    """Parse a JSON reply, tolerating surrounding whitespace and one pair of code fences.

    Raises ``InvalidJSONError`` (with the text on ``raw_text``) if it is not valid JSON.
    """
    stripped = text.strip()
    match = _FENCE.match(stripped)
    if match:
        stripped = match.group(1).strip()
    if not stripped:
        raise InvalidJSONError("the reply is empty, not JSON", raw_text=text, provider=provider)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise InvalidJSONError(
            f"the reply is not valid JSON ({exc.msg} at line {exc.lineno} column {exc.colno})",
            raw_text=text,
            provider=provider,
        ) from None

