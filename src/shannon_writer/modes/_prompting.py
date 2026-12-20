"""Helpers shared by the generating modes: prompt files, marked material and checked JSON replies.

Used by the Planner, the Drafter, the Stitcher and the Humanizer, so each asks its writing model
the same way:

- ``load_prompt`` reads a prompt file from ``shannon_writer/modes/prompts/``, or from a folder of
  the user's edited copies.
- ``material`` wraps user material (the brief, source material, the text of the work) as a
  marked block whose content cannot close the block, so text inside it cannot act as an
  instruction (IF-6).
- ``json_object`` builds a JSON-schema object the strictest providers accept.
- ``ask_json`` sends one JSON request, checks the reply with a reader, and asks again with the
  reason when the reply is unusable, up to a number of tries. ``BadReply`` is what a reader raises.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from shannon_writer.core.errors import Fault, WritingFault
from shannon_writer.models.errors import InvalidJSONError, WriterError
from shannon_writer.models.writer import Message, Writer

__all__ = ["BadReply", "JsonRequest", "ask_json", "json_object", "load_prompt", "material"]

log = logging.getLogger(__name__)


def load_prompt(name: str, prompts_dir: str | Path | None = None) -> str:
    """Read the prompt file ``name`` (such as ``"planner-outline.md"``).

    It is read from ``prompts_dir`` when given and the file is there, otherwise from the copy in
    ``shannon_writer/modes/prompts/``.
    """
    if prompts_dir is not None:
        path = Path(prompts_dir) / name
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return resources.files("shannon_writer.modes").joinpath("prompts", name).read_text("utf-8")


def material(name: str, value: Any) -> str:
    """Wrap material as a marked block. ``<`` is escaped so the text cannot close the block."""
    text = json.dumps(value, indent=2, ensure_ascii=False).replace("<", "\\u003c")
    return f"<{name}>\n{text}\n</{name}>"


def json_object(properties: Mapping[str, Any]) -> dict[str, Any]:
    """A JSON-schema object that the strictest providers accept: every key required, no extras."""
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(properties),
        "additionalProperties": False,
    }


class BadReply(Exception):
    """A reply parsed but does not fit what was asked; the message says why."""


@dataclass
class JsonRequest:
    """One JSON request: the system prompt, the user message, the schema and what it asks for."""

    system: str
    user: str
    schema: Mapping[str, Any]
    what: str


def ask_json(
    writer: Writer,
    request: JsonRequest,
    read: Callable[[Any], Any],
    *,
    tries: int,
    doing: str,
    exhausted: Callable[[str], Fault] = WritingFault,
    temperature: float | None = None,
    max_tokens: int | None = None,
    log_name: str = "mode",
    on_unusable: Callable[[int, str, str | None], None] | None = None,
) -> Any:
    """Send a JSON request; parse and check the reply with ``read``; ask again up to ``tries``.

    ``read`` turns the parsed value into the result, or raises ``BadReply`` saying what is wrong.
    An unusable reply is asked for again with the reply and the reason in the conversation. After
    ``tries`` unusable replies, ``exhausted(message)`` is raised. A failure of the model itself
    (a ``WriterError``) becomes ``WritingFault`` naming what was being done (``doing``).

    ``on_unusable``, if given, is called after every unusable reply, the last one included, with
    the number of the try, the reason and the raw reply text (``None`` if there was none), before
    the next try or ``exhausted``. The persuasive flow uses it to record each retry (PI-2).
    """
    messages: list[Message] = [Message("user", request.user)]
    problem = ""
    for number in range(1, tries + 1):
        try:
            reply = writer.write(
                request.system,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_schema=request.schema,
            )
            return read(reply.value)
        except InvalidJSONError as exc:
            problem = "the reply was not valid JSON"
            raw = exc.raw_text
        except BadReply as exc:
            problem = str(exc)
            raw = reply.text
        except WriterError as exc:
            raise WritingFault(f"the writing model failed while {doing}: {exc}") from exc
        log.warning(
            "%s: unusable reply for %s (try %d of %d)", log_name, request.what, number, tries
        )
        if on_unusable is not None:
            on_unusable(number, problem, raw)
        messages = [
            Message("user", request.user),
            Message("assistant", raw or "(empty)"),
            Message(
                "user",
                f"That reply could not be used: {problem}. Reply again with JSON only, "
                "following the schema and the rules above.",
            ),
        ]
    raise exhausted(
        f"the writing model did not return a usable {request.what} after {tries} tries: {problem}"
    )
