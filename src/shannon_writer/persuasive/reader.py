"""The simulated Reader of the persuasive flow (specification, Section 4.5, Table 6, RL-1, RL-2).

The Reader plays one persona, described by its soul document, and is asked four kinds of thing:

- ``thesis(thesis, promise)``: are you convinced that the benefit will be realized if the thesis
  is true? A ``ReaderVerdict``: yes, or no with reasons.
- ``truths(thesis, promise, truths_in_order)``: do these truths, in this order, prove the
  thesis? A ``ReaderVerdict``.
- ``question(thesis, promise, article_so_far)``: what is the first question that comes to mind?
  A ``ReaderQuestion``: one question, or none.
- ``verdict(thesis, promise, whole_text)``: are you convinced, and would you act? A
  ``ReaderVerdict``.

**What the Reader is shown.** Each request is a new conversation of exactly one user message.
The system prompt is fixed text from the prompt files (``reader.md`` and the file of the kind),
with nothing of the run in it. The user message is the soul document and the content Table 6
gives for the kind, each wrapped as marked material, and nothing else (RL-1): never the outline,
a truth outside a truths request, the benefits, another persona, an earlier question, a ruling
or an earlier answer. Nothing is carried from one request to the next (RL-2): the Reader keeps no
conversation, and its methods take no argument through which more could be passed.
``reader_prompt`` builds the prompt of a request, so a test can check the exact text.

**Validation and retries.** A reply that is not well formed (not JSON, a *no* without reasons,
more than one question, a question that is empty) is a failed request (PI-1). It is asked again,
exactly as it was first sent, at most ``retries`` times (``parameters.t_max``, PI-2). The repeat
is the same request in a new conversation: it does not show the Reader its refused reply, which
would be an earlier answer of its own (ADR 0024).

**The record.** Every request is written to the record as a ``reader_request`` entry before it
is sent, and its answer as a ``reader_answer`` entry that refers to it (RC-1). A failed attempt
that will be tried again writes a ``retry`` entry; a request that fails for good writes one
``fault`` entry and raises ``ReaderFault``. A failure of the model itself (a ``WriterError``,
after the client's own retries of rate limits and network errors) fails the request for good at
once. What the run does about a fault is the caller's decision (Table 11).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TypeVar

from shannon_writer.core.errors import Fault, WritingFault
from shannon_writer.models.writer import Writer
from shannon_writer.modes._prompting import BadReply, JsonRequest, ask_json, json_object, material
from shannon_writer.persuasive._prompts import load_prompt
from shannon_writer.persuasive.messages import (
    MessageError,
    ReaderQuestion,
    ReaderRequest,
    ReaderRequestKind,
    ReaderVerdict,
    TruthText,
)
from shannon_writer.persuasive.record import Actor, EntryKind, RecordWriter

__all__ = [
    "READER_PROMPT_FILES",
    "QUESTION_SCHEMA",
    "VERDICT_SCHEMA",
    "Reader",
    "ReaderFault",
    "ReaderReply",
    "read_question",
    "read_verdict",
    "reader_prompt",
    "reader_reply_value",
]

READER_PROMPT_FILES: dict[ReaderRequestKind, tuple[str, str]] = {
    kind: ("reader.md", f"reader-{kind.value}.md") for kind in ReaderRequestKind
}
"""The prompt files of each kind of request: the Reader's role, then the request's question and
the form of the reply. Their text, joined by a blank line, is the system prompt."""

VERDICT_SCHEMA: dict[str, Any] = json_object(
    {
        "verdict": {"type": "string", "enum": ["yes", "no"]},
        "reasons": {"type": "array", "items": {"type": "string"}},
    }
)
"""The reply to a thesis, truths or verdict request."""

QUESTION_SCHEMA: dict[str, Any] = json_object(
    {"has_question": {"type": "boolean"}, "question": {"type": "string"}}
)
"""The reply to a question request: ``has_question`` false and an empty ``question`` for none."""

_WHAT = {
    ReaderRequestKind.THESIS: "verdict on the thesis",
    ReaderRequestKind.TRUTHS: "verdict on the truths",
    ReaderRequestKind.QUESTION: "first question",
    ReaderRequestKind.VERDICT: "verdict on the whole text",
}

_TEXT_BLOCK = {
    ReaderRequestKind.QUESTION: "article_so_far",
    ReaderRequestKind.VERDICT: "whole_text",
}


class ReaderFault(Fault):
    """A request to the Reader failed after its retries (PI-2, Table 11).

    ``kind`` is the request's kind, ``attempts`` how many attempts were made, ``request_seq`` and
    ``fault_seq`` the record entries of the request and of the fault.
    """

    def __init__(
        self,
        message: str,
        *,
        kind: ReaderRequestKind,
        attempts: int,
        request_seq: int,
        fault_seq: int,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.attempts = attempts
        self.request_seq = request_seq
        self.fault_seq = fault_seq


A = TypeVar("A", ReaderVerdict, ReaderQuestion)


@dataclass(frozen=True)
class ReaderReply(Generic[A]):
    """The answer to one request, with the record entries it left.

    ``answer`` is a ``ReaderVerdict`` or a ``ReaderQuestion``. ``request_seq`` is the
    ``reader_request`` entry and ``answer_seq`` the ``reader_answer`` entry, for the entries that
    refer to them (a ``decision`` refers to the *no* it responds to, a ``ruling`` to the
    question). ``attempts`` counts the attempts made, 1 when the first reply was usable.
    """

    request: ReaderRequest
    answer: A
    request_seq: int
    answer_seq: int
    attempts: int = 1


# ====================================================================== the prompt


def reader_prompt(request: ReaderRequest, prompts_dir: str | Path | None = None) -> JsonRequest:
    """The prompt sent for ``request``: a fixed system prompt for its kind, and a user message
    that holds the soul document and the content of its kind (Table 6) as marked material, and
    nothing else (RL-1).

    A truth is shown as its statement and its source, if it has one; its identifier is the
    project's bookkeeping, not something a reader of the article would see.
    """
    kind = request.kind
    system = "\n\n".join(
        load_prompt(name, prompts_dir).strip() for name in READER_PROMPT_FILES[kind]
    )
    blocks = [
        material("soul_document", request.soul_document),
        material("thesis", request.thesis),
        material("promise", request.promise),
    ]
    if kind is ReaderRequestKind.TRUTHS:
        blocks.append(material("truths", [_shown(truth) for truth in request.truths]))
    elif kind in _TEXT_BLOCK:
        blocks.append(material(_TEXT_BLOCK[kind], request.text))
    schema = QUESTION_SCHEMA if kind is ReaderRequestKind.QUESTION else VERDICT_SCHEMA
    return JsonRequest(system=system, user="\n\n".join(blocks), schema=schema, what=_WHAT[kind])


def _shown(truth: TruthText) -> dict[str, str]:
    shown = {"statement": truth.statement}
    if truth.source is not None:
        shown["source"] = truth.source
    return shown


# ====================================================================== reading the reply


def read_verdict(value: Any) -> ReaderVerdict:
    """A ``ReaderVerdict`` from a reply, or ``BadReply`` saying why the reply is not well formed
    (PI-1): not an object, a verdict other than yes or no, a *no* without reasons, an empty
    reason."""
    if not isinstance(value, dict):
        raise BadReply("the reply must be a JSON object with verdict and reasons")
    try:
        return ReaderVerdict.from_dict(
            {"verdict": value.get("verdict"), "reasons": value.get("reasons", [])}
        )
    except MessageError as error:
        raise BadReply(str(error)) from None


def read_question(value: Any) -> ReaderQuestion:
    """A ``ReaderQuestion`` from a reply, or ``BadReply`` saying why the reply is not well formed
    (PI-1): not an object, a question promised but empty, a question given with
    ``has_question`` false, or more than one question."""
    if not isinstance(value, dict):
        raise BadReply("the reply must be a JSON object with has_question and question")
    has_question = value.get("has_question")
    question = value.get("question", "")
    if not isinstance(has_question, bool):
        raise BadReply("has_question must be true or false")
    if not isinstance(question, str):
        raise BadReply("question must be text")
    if not has_question:
        if question.strip():
            raise BadReply("has_question is false but a question was given")
        return ReaderQuestion(None)
    if not question.strip():
        raise BadReply("has_question is true but the question is empty")
    try:
        return ReaderQuestion(question.strip())
    except MessageError as error:
        raise BadReply(f"{error}; ask exactly one question") from None


def reader_reply_value(answer: ReaderVerdict | ReaderQuestion) -> dict[str, Any]:
    """The JSON a model would reply with to give ``answer``. Fakes use it to script answers."""
    if isinstance(answer, ReaderQuestion):
        return {"has_question": not answer.is_none, "question": answer.question or ""}
    return {"verdict": answer.verdict.value, "reasons": list(answer.reasons)}


# ====================================================================== the Reader


class _Unusable(Fault):
    """One attempt's reply was not well formed. Internal to the retry loop."""


class Reader:
    """The simulated Reader of one persona. See the module docstring.

    ``writer`` is the model that plays the Reader (``Components.reader``). ``soul_document`` is
    the persona's soul document, carried by every request. ``record`` is the run's record.
    ``retries`` is ``parameters.t_max``: the most times a failed request is asked again.
    ``prompts_dir`` is a folder of edited prompt files that take the place of the packaged ones.
    ``temperature`` and ``max_tokens`` are passed to the model with every request.
    """

    def __init__(
        self,
        writer: Writer,
        soul_document: str,
        record: RecordWriter,
        retries: int,
        *,
        prompts_dir: str | Path | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> None:
        if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
            raise ValueError(f"retries must be a whole number of at least 0, not {retries!r}")
        if not isinstance(soul_document, str) or not soul_document.strip():
            raise ValueError("the Reader needs a soul document that is not empty")
        self.writer = writer
        self.soul_document = soul_document
        self.record = record
        self.retries = retries
        self.prompts_dir = prompts_dir
        self.temperature = temperature
        self.max_tokens = max_tokens

    # ------------------------------------------------------------------ the four requests

    def thesis(self, thesis: str, promise: str) -> ReaderReply[ReaderVerdict]:
        """Are you convinced that the benefit will be realized if the thesis is true? (NG-3)"""
        return self._send(ReaderRequest.thesis_request(self.soul_document, thesis, promise))

    def truths(
        self, thesis: str, promise: str, truths_in_order: Sequence[Any]
    ) -> ReaderReply[ReaderVerdict]:
        """Do these truths, in this order, prove the thesis? (NG-5)

        ``truths_in_order`` holds ``TruthText`` objects, or anything with ``id``, ``statement``
        and ``source``, such as the project's ``Truth``.
        """
        truths = [_truth_text(truth) for truth in truths_in_order]
        return self._send(ReaderRequest.truths_request(self.soul_document, thesis, promise, truths))

    def question(
        self, thesis: str, promise: str, article_so_far: str
    ) -> ReaderReply[ReaderQuestion]:
        """What is the first question that comes to mind, after the article so far? (WL-2)"""
        return self._send(
            ReaderRequest.question_request(self.soul_document, thesis, promise, article_so_far)
        )

    def verdict(self, thesis: str, promise: str, whole_text: str) -> ReaderReply[ReaderVerdict]:
        """Are you convinced, and would you act? (EN-4, HO-6)"""
        return self._send(
            ReaderRequest.verdict_request(self.soul_document, thesis, promise, whole_text)
        )

    # ------------------------------------------------------------------ one request

    def _send(self, request: ReaderRequest) -> ReaderReply[Any]:
        kind = request.kind
        prompt = reader_prompt(request, self.prompts_dir)
        read = read_question if kind is ReaderRequestKind.QUESTION else read_verdict
        request_seq = self.record.append(EntryKind.READER_REQUEST, Actor.CONTROLLER, request)
        tries = self.retries + 1
        last: dict[str, Any] = {}

        def remember(_number: int, problem: str, raw: str | None) -> None:
            last["error"], last["output"] = problem, raw

        for attempt in range(1, tries + 1):
            try:
                answer = ask_json(
                    self.writer,
                    prompt,
                    read,
                    tries=1,
                    doing=f"answering a {kind.value} request as the Reader",
                    exhausted=_Unusable,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    log_name=f"reader, attempt {attempt} of {tries}",
                    on_unusable=remember,
                )
            except _Unusable:
                if attempt < tries:
                    self.record.append(
                        EntryKind.RETRY,
                        Actor.CONTROLLER,
                        {
                            "role": "reader",
                            "step": kind.value,
                            "attempt": attempt,
                            "error": last["error"],
                            "output": last["output"],
                        },
                        refs=[request_seq],
                    )
                    continue
                raise self._fault(request_seq, kind, attempt, last["error"]) from None
            except WritingFault as error:
                raise self._fault(request_seq, kind, attempt, str(error)) from error
            answer_seq = self.record.append(
                EntryKind.READER_ANSWER, Actor.READER, answer, refs=[request_seq]
            )
            return ReaderReply(request, answer, request_seq, answer_seq, attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def _fault(
        self, request_seq: int, kind: ReaderRequestKind, attempts: int, error: str
    ) -> ReaderFault:
        fault_seq = self.record.append(
            EntryKind.FAULT,
            Actor.CONTROLLER,
            {"role": "reader", "step": kind.value, "attempts": attempts, "error": error},
            refs=[request_seq],
        )
        return ReaderFault(
            f"the Reader gave no usable answer to a {kind.value} request after {attempts} "
            f"attempt{'s' if attempts != 1 else ''}: {error}",
            kind=kind,
            attempts=attempts,
            request_seq=request_seq,
            fault_seq=fault_seq,
        )


def _truth_text(truth: Any) -> TruthText:
    if isinstance(truth, TruthText):
        return truth
    try:
        return TruthText(truth.id, truth.statement, getattr(truth, "source", None))
    except AttributeError:
        raise TypeError(
            f"a truth must have id, statement and source, not {type(truth).__name__}"
        ) from None
