"""The Writer of the persuasive flow: the one doorway through which the flow asks the model that
plays the Writer for anything (specification, Section 4.2, RL-3, RL-5, PI-1, PI-2).

``WriterRole.ask(name, prompt_file, payload, schema, read)`` sends one JSON request and returns
what ``read`` makes of the reply:

- The system prompt is ``writer.md`` (the Writer's role, the honesty rule, and that material is
  data) followed by ``prompt_file`` (what this request asks), both read from
  ``shannon_writer/persuasive/prompts/`` or from a folder of edited copies.
- The user message is ``payload``: one marked material block per entry, in order, built with
  ``modes._prompting.material`` so that nothing inside can act as an instruction (PI-4). A value
  may be plain JSON data or messages of ``persuasive.messages``, which are sent as their
  ``to_dict()``. The Writer may be shown everything the run holds (RL-3): what goes in the
  payload is the caller's choice.
- ``read`` turns the parsed reply into the result, and raises ``BadReply`` (or ``MessageError``,
  which counts the same) when the reply is not well formed (PI-1).

An unusable reply is asked for again with the reply and the reason, as the other modes do
(``modes._prompting.ask_json``), at most ``retries`` times (``parameters.t_max``, PI-2). Each
failed attempt that will be tried again writes a ``retry`` entry to the record. When the tries
run out, or the model itself fails (a ``WriterError`` after the client's own retries), one
``fault`` entry is written and ``WriterRoleFault`` is raised. ``name`` is the step the record
names: the kind of entry the output would make (``proposal``, ``ruling``, ``segment``, ...) or a
short name for a step that makes none.

``WriterRole`` writes no other entry. The caller writes the entry of the result (a ``proposal``,
a ``ruling``, a ``segment``) with the refs only it knows. The individual requests (proposing a
thesis, ruling on a question, writing a segment) are built on this by the flow.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar

from shannon_writer.core.errors import Fault, WritingFault
from shannon_writer.models.writer import Writer
from shannon_writer.modes._prompting import BadReply, JsonRequest, ask_json, material
from shannon_writer.persuasive._prompts import load_prompt, plain
from shannon_writer.persuasive.messages import MessageError
from shannon_writer.persuasive.record import Actor, EntryKind, RecordWriter

__all__ = ["WRITER_PROMPT", "WriterRole", "WriterRoleFault", "writer_prompt"]

WRITER_PROMPT = "writer.md"
"""The prompt file that opens the system prompt of every request to the Writer."""

T = TypeVar("T")

_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_")


class WriterRoleFault(Fault):
    """A request to the Writer failed after its retries (PI-2, Table 11).

    ``step`` is the request's name, ``attempts`` how many attempts were made, and ``fault_seq``
    the record's ``fault`` entry.
    """

    def __init__(self, message: str, *, step: str, attempts: int, fault_seq: int) -> None:
        super().__init__(message)
        self.step = step
        self.attempts = attempts
        self.fault_seq = fault_seq


def writer_prompt(
    name: str,
    prompt_file: str,
    payload: Mapping[str, Any],
    schema: Mapping[str, Any],
    prompts_dir: str | Path | None = None,
) -> JsonRequest:
    """The prompt sent for one request to the Writer: ``writer.md`` and ``prompt_file`` as the
    system prompt, and one material block per entry of ``payload`` as the user message."""
    if not payload:
        raise ValueError(f"{name}: a request to the Writer needs at least one block of material")
    for key in payload:
        if not key or not set(key) <= _NAME_CHARS:
            raise ValueError(
                f"{name}: material names are lower-case letters, digits and _, not {key!r}"
            )
    system = "\n\n".join(
        load_prompt(file, prompts_dir).strip() for file in (WRITER_PROMPT, prompt_file)
    )
    user = "\n\n".join(material(key, plain(value)) for key, value in payload.items())
    return JsonRequest(system=system, user=user, schema=dict(schema), what=name)


class WriterRole:
    """Asks the model that plays the Writer for one thing at a time. See the module docstring.

    ``writer`` is the model (``Components.persuasive_writer``), ``record`` the run's record and
    ``retries`` is ``parameters.t_max``. ``prompts_dir`` is a folder of edited prompt files that
    take the place of the packaged ones. ``temperature`` and ``max_tokens`` are the defaults for
    every request; ``ask`` can override ``max_tokens`` for one.
    """

    def __init__(
        self,
        writer: Writer,
        record: RecordWriter,
        retries: int,
        *,
        prompts_dir: str | Path | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> None:
        if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
            raise ValueError(f"retries must be a whole number of at least 0, not {retries!r}")
        self.writer = writer
        self.record = record
        self.retries = retries
        self.prompts_dir = prompts_dir
        self.temperature = temperature
        self.max_tokens = max_tokens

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
        """Send one JSON request to the Writer and return ``read(reply)``. See the module
        docstring. Raises ``WriterRoleFault`` when no usable reply came."""
        prompt = writer_prompt(name, prompt_file, payload, schema, self.prompts_dir)
        tries = self.retries + 1
        failed: list[str] = []

        def on_unusable(number: int, problem: str, raw: str | None) -> None:
            failed.append(problem)
            if number < tries:
                self.record.append(
                    EntryKind.RETRY,
                    Actor.CONTROLLER,
                    {
                        "role": "writer",
                        "step": name,
                        "attempt": number,
                        "error": problem,
                        "output": raw,
                    },
                )

        def checked(value: Any) -> T:
            try:
                return read(value)
            except MessageError as error:
                raise BadReply(str(error)) from None

        try:
            return ask_json(
                self.writer,
                prompt,
                checked,
                tries=tries,
                doing=f"answering the {name} request as the Writer",
                exhausted=_Exhausted,
                temperature=self.temperature,
                max_tokens=self.max_tokens if max_tokens is None else max_tokens,
                log_name="writer",
                on_unusable=on_unusable,
            )
        except _Exhausted:
            raise self._fault(name, len(failed), failed[-1]) from None
        except WritingFault as error:
            raise self._fault(name, len(failed) + 1, str(error)) from error

    def _fault(self, name: str, attempts: int, error: str) -> WriterRoleFault:
        fault_seq = self.record.append(
            EntryKind.FAULT,
            Actor.CONTROLLER,
            {"role": "writer", "step": name, "attempts": attempts, "error": error},
        )
        return WriterRoleFault(
            f"the Writer gave no usable {name} after {attempts} "
            f"attempt{'s' if attempts != 1 else ''}: {error}",
            step=name,
            attempts=attempts,
            fault_seq=fault_seq,
        )


class _Exhausted(Fault):
    """Every try's reply was unusable. Internal: becomes ``WriterRoleFault``."""
