"""The messages of the persuasive flow (specification, Table 9), as checked data types.

Every message that passes between the Writer, the Reader and the Controller is one of the frozen
dataclasses below. Each saves to plain JSON data with ``to_dict`` and loads back unchanged with
``from_dict``, like the shared types of ``shannon_writer.core`` (``core.jsonio.JsonRecord``).

A message refuses to be built when it is not well formed in a way that needs no knowledge of the
run: the first half of PI-1. Building one directly or with ``from_dict`` raises ``MessageError``,
which says what is wrong. Checks that need the state of the run (that a truth, part, question or
segment exists; that an ordering is a permutation of the selection; that an Accept adds at most
``g`` parts; that a Planned part is still planned) belong to the Controller.

Identifiers are strings. Truths, benefits and personas keep the identifiers their project gives
them. Parts and questions get theirs from the Controller (``docs/run-record.md`` says how). The
title and the conclusion are written as segments of the reserved parts ``TITLE`` and
``CONCLUSION``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self, TypeVar

from shannon_writer.core.jsonio import JsonRecord

TITLE = "title"
"""The reserved part identifier of the title, segment ``a_0``."""
CONCLUSION = "conclusion"
"""The reserved part identifier of the conclusion, written after the loop (EN-2)."""
RESERVED_PARTS = (TITLE, CONCLUSION)


_E = TypeVar("_E", bound=StrEnum)


class MessageError(ValueError):
    """A message is not well formed (PI-1). The text says which message and what is wrong."""


# ---------------------------------------------------------------------------------------------
# Enumerations


class ReaderRequestKind(StrEnum):
    """The four kinds of request to the Reader (Table 6)."""

    THESIS = "thesis"
    """Given the thesis and the promise: are you convinced the benefit will be realized?"""
    TRUTHS = "truths"
    """Given the thesis, the promise and the selected truths in order: do they prove the thesis?"""
    QUESTION = "question"
    """Given the thesis, the promise and the article so far: the first question that comes to
    mind."""
    VERDICT = "verdict"
    """Given the thesis, the promise and the whole text: are you convinced, and would you act?"""


class Verdict(StrEnum):
    """The Reader's answer to a thesis, truths or verdict request."""

    YES = "yes"
    NO = "no"


class NegotiationCase(StrEnum):
    """The three cases of NG-4 the Writer decides between after a *no* to the thesis."""

    REVISE = "a"
    """(a) Truths in the project can address the reasons: change the selection, rewrite the
    thesis."""
    REWORD = "b"
    """(b) The thesis is sound: change the supporting truths or the wording."""
    ABANDON = "c"
    """(c) No truth can address the reasons: the start is abandoned."""


class RulingKind(StrEnum):
    """The seven rulings on a Reader's question (Table 7), in the order they are tested."""

    NONE = "none"
    STRENGTHEN = "strengthen"
    REPEAT = "repeat"
    REJECT = "reject"
    PLANNED = "planned"
    ACCEPT = "accept"
    GAP = "gap"


class PartOrigin(StrEnum):
    """Where a part of the outline came from: the purpose of the segment written from it."""

    PROOF = "proof"
    """A proof step, from the negotiated truths."""
    ANSWER = "answer"
    """An answer, created for a Reader's question by an Accept."""


class RewriteCause(StrEnum):
    """Why a segment was rewritten in place."""

    STRENGTHEN = "strengthen"
    """A Strengthen ruling (RU-3)."""
    REVISION = "revision"
    """A revision pass after a draft verdict of *no* (EN-5)."""


class PauseChoice(StrEnum):
    """The human's three choices at the pause (WL-10)."""

    CONTINUE = "continue"
    WRAP_UP = "wrap_up"
    STOP = "stop"


# ---------------------------------------------------------------------------------------------
# Checking helpers. Each raises MessageError naming the message and the field.


def _need_text(what: str, name: str, value: object) -> None:
    if not isinstance(value, str):
        raise MessageError(f"{what}: {name} must be text, got {type(value).__name__}")
    if not value.strip():
        raise MessageError(f"{what}: {name} is empty")


def _optional_text(what: str, name: str, value: object) -> None:
    if value is not None:
        _need_text(what, name, value)


def _need_ids(what: str, name: str, values: tuple[Any, ...]) -> None:
    if not values:
        raise MessageError(f"{what}: {name} is empty")
    for value in values:
        _need_text(what, f"an identifier in {name}", value)
    repeated = sorted({v for v in values if values.count(v) > 1})
    if repeated:
        raise MessageError(f"{what}: {name} names {', '.join(repeated)} more than once")


def _enum(what: str, name: str, enum: type[_E], value: object) -> _E:
    if isinstance(value, enum):
        return value
    try:
        return enum(value)
    except ValueError:
        allowed = ", ".join(member.value for member in enum)
        raise MessageError(f"{what}: {name} {value!r} is not one of: {allowed}") from None


def _tuple(what: str, name: str, value: object) -> tuple[Any, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise MessageError(f"{what}: {name} must be a list")
    return tuple(value)


def _mapping(what: str, value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise MessageError(f"{what}: expected an object, got {type(value).__name__}")
    return value


def _get(what: str, data: Mapping[str, Any], key: str) -> Any:
    if key not in data:
        raise MessageError(f"{what}: missing {key!r}")
    return data[key]


def _set(record: object, name: str, value: Any) -> None:
    object.__setattr__(record, name, value)


def _freeze_list(record: object, what: str, name: str) -> tuple[Any, ...]:
    value = _tuple(what, name, getattr(record, name))
    _set(record, name, value)
    return value


# ---------------------------------------------------------------------------------------------
# Pieces that several messages carry


@dataclass(frozen=True)
class TruthText(JsonRecord):
    """A truth as it is shown to a model: its identifier, its statement, and its source if any.

    The field names are those of a project's truths, so a truth of the project converts with
    ``TruthText(t.id, t.statement, t.source)``.
    """

    id: str
    statement: str
    source: str | None = None

    def __post_init__(self) -> None:
        _need_text("truth", "id", self.id)
        _need_text(f"truth {self.id}", "statement", self.statement)
        _optional_text(f"truth {self.id}", "source", self.source)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "statement": self.statement, "source": self.source}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _mapping("truth", data)
        return cls(
            id=_get("truth", data, "id"),
            statement=_get("truth", data, "statement"),
            source=data.get("source"),
        )


@dataclass(frozen=True)
class NewPart(JsonRecord):
    """One answer part an Accept ruling asks for: the truths it will rest on, and a heading if
    it has one (WL-7). The Controller gives it an identifier when it adds it to the outline."""

    truths: tuple[str, ...]
    heading: str | None = None

    def __post_init__(self) -> None:
        truths = _freeze_list(self, "new part", "truths")
        _need_ids("new part", "truths", truths)
        _optional_text("new part", "heading", self.heading)

    def to_dict(self) -> dict[str, Any]:
        return {"truths": list(self.truths), "heading": self.heading}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _mapping("new part", data)
        return cls(truths=_get("new part", data, "truths"), heading=data.get("heading"))


@dataclass(frozen=True)
class Part(JsonRecord):
    """One part of the outline: an instruction to write one segment from named truths.

    ``origin`` is its purpose: a proof step, or an answer to the question ``question`` (a
    question identifier). Whether it is planned or written follows from the pointer, which the
    record keeps beside the outline (``docs/run-record.md``).
    """

    id: str
    origin: PartOrigin
    truths: tuple[str, ...]
    question: str | None = None
    heading: str | None = None

    def __post_init__(self) -> None:
        _need_text("part", "id", self.id)
        what = f"part {self.id}"
        if self.id in RESERVED_PARTS:
            raise MessageError(f"{what}: {self.id!r} is reserved for the {self.id}")
        _set(self, "origin", _enum(what, "origin", PartOrigin, self.origin))
        _need_ids(what, "truths", _freeze_list(self, what, "truths"))
        if self.origin is PartOrigin.ANSWER:
            _need_text(
                what, "question (an answer part names the question it answers)", self.question
            )
        elif self.question is not None:
            raise MessageError(f"{what}: a proof step answers no question")
        _optional_text(what, "heading", self.heading)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "origin": self.origin.value,
            "truths": list(self.truths),
            "question": self.question,
            "heading": self.heading,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _mapping("part", data)
        return cls(
            id=_get("part", data, "id"),
            origin=_get("part", data, "origin"),
            truths=_get("part", data, "truths"),
            question=data.get("question"),
            heading=data.get("heading"),
        )


@dataclass(frozen=True)
class EditingKeyPoint(JsonRecord):
    """One key point of the editing brief: the purpose of one body segment (Table 8)."""

    part: str
    statement: str
    weight: float = 1.0

    def __post_init__(self) -> None:
        _need_text("key point", "part", self.part)
        _need_text(f"key point {self.part}", "statement", self.statement)
        if isinstance(self.weight, bool) or not isinstance(self.weight, (int, float)):
            raise MessageError(f"key point {self.part}: weight must be a number")
        if not self.weight > 0:
            raise MessageError(f"key point {self.part}: weight must be above 0")
        _set(self, "weight", float(self.weight))

    def to_dict(self) -> dict[str, Any]:
        return {"part": self.part, "statement": self.statement, "weight": self.weight}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _mapping("key point", data)
        return cls(
            part=_get("key point", data, "part"),
            statement=_get("key point", data, "statement"),
            weight=data.get("weight", 1.0),
        )


# ---------------------------------------------------------------------------------------------
# The Reader


@dataclass(frozen=True)
class ReaderRequest(JsonRecord):
    """A request to the Reader: its kind, the soul document, and the content of its kind in
    Table 6, and nothing else (RL-1).

    ``truths`` is set for a truths request only, in proving order. ``text`` is set for a
    question request (the article so far, ``A_k``) and a verdict request (the whole text) only.
    Build one with ``ReaderRequest.thesis``, ``.truths_request``, ``.question`` or ``.verdict``.
    """

    kind: ReaderRequestKind
    soul_document: str
    thesis: str
    promise: str
    truths: tuple[TruthText, ...] = ()
    text: str | None = None

    def __post_init__(self) -> None:
        what = "reader request"
        kind = _enum(what, "kind", ReaderRequestKind, self.kind)
        _set(self, "kind", kind)
        what = f"{kind.value} request"
        _need_text(what, "soul document", self.soul_document)
        _need_text(what, "thesis", self.thesis)
        _need_text(what, "promise", self.promise)
        truths = _freeze_list(self, what, "truths")
        for truth in truths:
            if not isinstance(truth, TruthText):
                raise MessageError(f"{what}: truths must be TruthText")
        if kind is ReaderRequestKind.TRUTHS:
            _need_ids(what, "truths", tuple(t.id for t in truths))
        elif truths:
            raise MessageError(f"{what}: only a truths request carries truths (RL-1)")
        if kind in (ReaderRequestKind.QUESTION, ReaderRequestKind.VERDICT):
            _need_text(what, "text", self.text)
        elif self.text is not None:
            raise MessageError(f"{what}: only a question or verdict request carries a text (RL-1)")

    @classmethod
    def thesis_request(cls, soul_document: str, thesis: str, promise: str) -> Self:
        """Are you convinced that the benefit will be realized if the thesis is true? (NG-3)"""
        return cls(ReaderRequestKind.THESIS, soul_document, thesis, promise)

    @classmethod
    def truths_request(
        cls, soul_document: str, thesis: str, promise: str, truths: Sequence[TruthText]
    ) -> Self:
        """Do these truths, in this order, prove the thesis? (NG-5)"""
        return cls(ReaderRequestKind.TRUTHS, soul_document, thesis, promise, tuple(truths))

    @classmethod
    def question_request(cls, soul_document: str, thesis: str, promise: str, text: str) -> Self:
        """What is the first question that comes to mind, after the article so far? (WL-2)"""
        return cls(ReaderRequestKind.QUESTION, soul_document, thesis, promise, text=text)

    @classmethod
    def verdict_request(cls, soul_document: str, thesis: str, promise: str, text: str) -> Self:
        """Are you convinced, and would you act? (EN-4, HO-6)"""
        return cls(ReaderRequestKind.VERDICT, soul_document, thesis, promise, text=text)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "soul_document": self.soul_document,
            "thesis": self.thesis,
            "promise": self.promise,
            "truths": [truth.to_dict() for truth in self.truths],
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "reader request"
        data = _mapping(what, data)
        return cls(
            kind=_get(what, data, "kind"),
            soul_document=_get(what, data, "soul_document"),
            thesis=_get(what, data, "thesis"),
            promise=_get(what, data, "promise"),
            truths=tuple(
                TruthText.from_dict(t) for t in _tuple(what, "truths", data.get("truths", ()))
            ),
            text=data.get("text"),
        )


@dataclass(frozen=True)
class ReaderVerdict(JsonRecord):
    """The Reader's *yes* or *no* to a thesis, truths or verdict request. A *no* must come with
    at least one reason (NG-3, EN-4). A *yes* may carry reasons too."""

    verdict: Verdict
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        what = "reader verdict"
        _set(self, "verdict", _enum(what, "verdict", Verdict, self.verdict))
        reasons = _freeze_list(self, what, "reasons")
        for reason in reasons:
            _need_text(what, "a reason", reason)
        if self.verdict is Verdict.NO and not reasons:
            raise MessageError(f"{what}: a verdict of no needs at least one reason")

    @property
    def is_yes(self) -> bool:
        return self.verdict is Verdict.YES

    @classmethod
    def yes(cls, *reasons: str) -> Self:
        return cls(Verdict.YES, reasons)

    @classmethod
    def no(cls, *reasons: str) -> Self:
        return cls(Verdict.NO, reasons)

    def to_dict(self) -> dict[str, Any]:
        return {"verdict": self.verdict.value, "reasons": list(self.reasons)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "reader verdict"
        data = _mapping(what, data)
        return cls(verdict=_get(what, data, "verdict"), reasons=data.get("reasons", ()))


# A question mark that ends a sentence: followed by the end of the text or by white space.
_QUESTION_END = re.compile(r"\?+(?=\s|$)")


@dataclass(frozen=True)
class ReaderQuestion(JsonRecord):
    """The Reader's answer to a question request: one question, or ``None`` for *none*.

    A text that asks more than one question is refused. It is counted by the question marks
    that end a sentence (followed by white space or the end of the text), so "Will it rust? Can
    I fix it?" is two questions and 'Does "why bother?" apply?' is one. ``from_dict`` also
    refuses a list of more than one question.
    """

    question: str | None = None

    def __post_init__(self) -> None:
        what = "reader question"
        if self.question is None:
            return
        _need_text(what, "question (use null for none)", self.question)
        if len(_QUESTION_END.findall(self.question.strip())) > 1:
            raise MessageError(f"{what}: holds more than one question: {self.question!r}")

    @property
    def is_none(self) -> bool:
        return self.question is None

    def to_dict(self) -> dict[str, Any]:
        return {"question": self.question}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "reader question"
        data = _mapping(what, data)
        question = _get(what, data, "question")
        if isinstance(question, Sequence) and not isinstance(question, str):
            if len(question) > 1:
                raise MessageError(f"{what}: holds more than one question")
            question = question[0] if question else None
        return cls(question=question)


def reader_answer_from_dict(data: Mapping[str, Any]) -> ReaderVerdict | ReaderQuestion:
    """Rebuild a Reader's answer from a ``reader_answer`` entry's data: a verdict if it has a
    ``verdict`` key, else a question."""
    data = _mapping("reader answer", data)
    if "verdict" in data:
        return ReaderVerdict.from_dict(data)
    return ReaderQuestion.from_dict(data)


# ---------------------------------------------------------------------------------------------
# The Writer, during setup and negotiation


@dataclass(frozen=True)
class Selection(JsonRecord):
    """The benefit and persona of the run, and the promise (Section 5.2, IN-4).

    ``benefit_reason`` and ``persona_reason`` are the Writer's reasons for a choice it made;
    ``None`` means the value was fixed for the run (by the project's defaults or when the run
    was started). ``promise`` is the benefit as worded to the persona.
    """

    benefit: str
    persona: str
    promise: str
    benefit_reason: str | None = None
    persona_reason: str | None = None

    def __post_init__(self) -> None:
        what = "selection"
        _need_text(what, "benefit", self.benefit)
        _need_text(what, "persona", self.persona)
        _need_text(what, "promise", self.promise)
        _optional_text(what, "benefit reason", self.benefit_reason)
        _optional_text(what, "persona reason", self.persona_reason)

    def to_dict(self) -> dict[str, Any]:
        return {
            "benefit": self.benefit,
            "persona": self.persona,
            "promise": self.promise,
            "benefit_reason": self.benefit_reason,
            "persona_reason": self.persona_reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "selection"
        data = _mapping(what, data)
        return cls(
            benefit=_get(what, data, "benefit"),
            persona=_get(what, data, "persona"),
            promise=_get(what, data, "promise"),
            benefit_reason=data.get("benefit_reason"),
            persona_reason=data.get("persona_reason"),
        )


@dataclass(frozen=True)
class Proposal(JsonRecord):
    """The Writer's proposal for one start: the starting truth, the selected truths ``S`` (which
    contain it) and the thesis (NG-2)."""

    starting_truth: str
    truths: tuple[str, ...]
    thesis: str

    def __post_init__(self) -> None:
        what = "proposal"
        _need_text(what, "starting truth", self.starting_truth)
        _need_ids(what, "truths", _freeze_list(self, what, "truths"))
        if self.starting_truth not in self.truths:
            raise MessageError(
                f"{what}: the truths do not contain the starting truth {self.starting_truth}"
            )
        _need_text(what, "thesis", self.thesis)

    def to_dict(self) -> dict[str, Any]:
        return {
            "starting_truth": self.starting_truth,
            "truths": list(self.truths),
            "thesis": self.thesis,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "proposal"
        data = _mapping(what, data)
        return cls(
            starting_truth=_get(what, data, "starting_truth"),
            truths=_get(what, data, "truths"),
            thesis=_get(what, data, "thesis"),
        )


@dataclass(frozen=True)
class NegotiationDecision(JsonRecord):
    """The Writer's decision after a *no* to the thesis (NG-4): the case, the reason, and for
    cases (a) and (b) the revised truths and thesis. Case (c) abandons the start and carries
    neither."""

    case: NegotiationCase
    reason: str
    truths: tuple[str, ...] = ()
    thesis: str | None = None

    def __post_init__(self) -> None:
        what = "negotiation decision"
        case = _enum(what, "case", NegotiationCase, self.case)
        _set(self, "case", case)
        _need_text(what, "reason", self.reason)
        truths = _freeze_list(self, what, "truths")
        if case is NegotiationCase.ABANDON:
            if truths or self.thesis is not None:
                raise MessageError(f"{what}: case (c) abandons the start and revises nothing")
        else:
            _need_ids(what, f"truths (case ({case.value}) revises them)", truths)
            _need_text(what, f"thesis (case ({case.value}) restates it)", self.thesis)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case": self.case.value,
            "reason": self.reason,
            "truths": list(self.truths),
            "thesis": self.thesis,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "negotiation decision"
        data = _mapping(what, data)
        return cls(
            case=_get(what, data, "case"),
            reason=_get(what, data, "reason"),
            truths=data.get("truths", ()),
            thesis=data.get("thesis"),
        )


@dataclass(frozen=True)
class Ordering(JsonRecord):
    """The selected truths in proving order (NG-5). Whether it is a permutation of ``S`` is the
    Controller's check, since it needs ``S``. After a *no* to the truths the Writer may also add
    or replace truths, and the new list is sent as a new ordering."""

    truths: tuple[str, ...]

    def __post_init__(self) -> None:
        _need_ids("ordering", "truths", _freeze_list(self, "ordering", "truths"))

    def to_dict(self) -> dict[str, Any]:
        return {"truths": list(self.truths)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _mapping("ordering", data)
        return cls(truths=_get("ordering", data, "truths"))


# ---------------------------------------------------------------------------------------------
# The Writer, during the writing loop and the ending


@dataclass(frozen=True)
class Ruling(JsonRecord):
    """A ruling on a Reader's question (Table 7, RU-1 to RU-7).

    ``question`` is the identifier of the question ruled on, and ``None`` only for the ruling
    *none*, which the Controller records when the Reader had no question (``Ruling.none()``).
    What each kind needs, and nothing else:

    ==========  ======================================================
    kind        also set
    ==========  ======================================================
    strengthen  ``earlier``: the identifier of the question it repeats
    repeat      ``earlier``: the identifier of the question it repeats
    planned     ``part``: the identifier of the planned part to move
    accept      ``new_parts``: one or more, each with its truths
    others      nothing
    ==========  ======================================================

    Every ruling has a reason, ``none`` included.
    """

    kind: RulingKind
    reason: str
    question: str | None = None
    earlier: str | None = None
    part: str | None = None
    new_parts: tuple[NewPart, ...] = ()

    def __post_init__(self) -> None:
        what = "ruling"
        kind = _enum(what, "kind", RulingKind, self.kind)
        _set(self, "kind", kind)
        what = f"{kind.value} ruling"
        _need_text(what, "reason", self.reason)
        new_parts = _freeze_list(self, what, "new_parts")
        for part in new_parts:
            if not isinstance(part, NewPart):
                raise MessageError(f"{what}: new parts must be NewPart")
        if kind is RulingKind.NONE:
            if self.question is not None:
                raise MessageError(f"{what}: none is for a consultation with no question")
        else:
            _need_text(what, "question", self.question)

        needs_earlier = kind in (RulingKind.STRENGTHEN, RulingKind.REPEAT)
        if needs_earlier:
            _need_text(what, "earlier (the question it repeats)", self.earlier)
            if self.earlier == self.question:
                raise MessageError(f"{what}: a question cannot repeat itself")
        elif self.earlier is not None:
            raise MessageError(f"{what}: only strengthen and repeat name an earlier question")

        if kind is RulingKind.PLANNED:
            _need_text(what, "part (the planned part to move)", self.part)
            if self.part in RESERVED_PARTS:
                raise MessageError(f"{what}: the {self.part} is not a planned part")
        elif self.part is not None:
            raise MessageError(f"{what}: only planned names a part to move")

        if kind is RulingKind.ACCEPT:
            if not new_parts:
                raise MessageError(f"{what}: accept needs at least one new part")
        elif new_parts:
            raise MessageError(f"{what}: only accept adds new parts")

    @classmethod
    def none(cls, reason: str = "The Reader had no question.") -> Self:
        """The ruling the Controller records when the Reader had no question."""
        return cls(RulingKind.NONE, reason)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "question": self.question,
            "reason": self.reason,
            "earlier": self.earlier,
            "part": self.part,
            "new_parts": [part.to_dict() for part in self.new_parts],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "ruling"
        data = _mapping(what, data)
        return cls(
            kind=_get(what, data, "kind"),
            reason=_get(what, data, "reason"),
            question=data.get("question"),
            earlier=data.get("earlier"),
            part=data.get("part"),
            new_parts=tuple(
                NewPart.from_dict(p) for p in _tuple(what, "new_parts", data.get("new_parts", ()))
            ),
        )


@dataclass(frozen=True)
class Segment(JsonRecord):
    """One segment written from one part: its text, its heading if the part has one, and
    ``truths``, the set beta it rests on (WL-3 to WL-7).

    ``part`` is the part's identifier, or ``TITLE`` or ``CONCLUSION``. The title makes no factual
    claim (WL-1), so it rests on no truths and has no heading. Every other segment rests on at
    least one truth.
    """

    part: str
    text: str
    truths: tuple[str, ...] = ()
    heading: str | None = None

    def __post_init__(self) -> None:
        _need_text("segment", "part", self.part)
        what = f"segment {self.part}"
        _need_text(what, "text", self.text)
        truths = _freeze_list(self, what, "truths")
        _optional_text(what, "heading", self.heading)
        if self.part == TITLE:
            if truths:
                raise MessageError(
                    f"{what}: the title makes no factual claim, so rests on no truth"
                )
            if self.heading is not None:
                raise MessageError(f"{what}: the title has no heading")
        else:
            _need_ids(what, "truths", truths)

    @property
    def is_title(self) -> bool:
        return self.part == TITLE

    @property
    def is_conclusion(self) -> bool:
        return self.part == CONCLUSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "part": self.part,
            "heading": self.heading,
            "text": self.text,
            "truths": list(self.truths),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "segment"
        data = _mapping(what, data)
        return cls(
            part=_get(what, data, "part"),
            text=_get(what, data, "text"),
            truths=data.get("truths", ()),
            heading=data.get("heading"),
        )


@dataclass(frozen=True)
class Rewrite(JsonRecord):
    """A segment rewritten in place: which part's segment, the new text, the new beta and the
    cause (RU-3, EN-5). The title is never rewritten (EN-5), and Strengthen rewrites an answer,
    never the conclusion. The record entry of a rewrite refers to the entry it replaces."""

    part: str
    text: str
    truths: tuple[str, ...]
    cause: RewriteCause
    heading: str | None = None

    def __post_init__(self) -> None:
        _need_text("rewrite", "part", self.part)
        what = f"rewrite of {self.part}"
        cause = _enum(what, "cause", RewriteCause, self.cause)
        _set(self, "cause", cause)
        if self.part == TITLE:
            raise MessageError(f"{what}: the title is never rewritten")
        if cause is RewriteCause.STRENGTHEN and self.part == CONCLUSION:
            raise MessageError(f"{what}: strengthen rewrites an answer, not the conclusion")
        _need_text(what, "text", self.text)
        _need_ids(what, "truths", _freeze_list(self, what, "truths"))
        _optional_text(what, "heading", self.heading)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part": self.part,
            "cause": self.cause.value,
            "heading": self.heading,
            "text": self.text,
            "truths": list(self.truths),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "rewrite"
        data = _mapping(what, data)
        return cls(
            part=_get(what, data, "part"),
            text=_get(what, data, "text"),
            truths=_get(what, data, "truths"),
            cause=_get(what, data, "cause"),
            heading=data.get("heading"),
        )


@dataclass(frozen=True)
class Pause(JsonRecord):
    """The pause (WL-10): the number of accepted questions ``x``, whether the run is attended,
    and the human's choice, or ``None`` when there was none. An unattended run has no human to
    choose. ``outcome`` is what the run does: the choice, or *wrap up* when there was none."""

    x: int
    attended: bool
    choice: PauseChoice | None = None

    def __post_init__(self) -> None:
        what = "pause"
        if isinstance(self.x, bool) or not isinstance(self.x, int) or self.x < 1:
            raise MessageError(f"{what}: x must be a whole number of at least 1")
        if not isinstance(self.attended, bool):
            raise MessageError(f"{what}: attended must be true or false")
        if self.choice is not None:
            _set(self, "choice", _enum(what, "choice", PauseChoice, self.choice))
            if not self.attended:
                raise MessageError(f"{what}: an unattended run has no human to choose")

    @property
    def outcome(self) -> PauseChoice:
        return self.choice if self.choice is not None else PauseChoice.WRAP_UP

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": self.x,
            "attended": self.attended,
            "choice": None if self.choice is None else self.choice.value,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "pause"
        data = _mapping(what, data)
        return cls(
            x=_get(what, data, "x"),
            attended=_get(what, data, "attended"),
            choice=data.get("choice"),
        )


@dataclass(frozen=True)
class EditingBrief(JsonRecord):
    """The editing brief the flow hands over with its draft (Table 8, WT-5, HO-1).

    ``overall_thought`` is the thesis; ``reader_goal`` is to obtain the benefit; ``reader`` is
    the soul document; ``sections`` are the draft's headings in order, empty when it has none
    (one section anchored by the title, HO-3); ``key_points`` are one per body segment, the
    statement of its purpose; ``fixed_last`` is the part whose paragraph Editing must keep last
    (HO-4), or ``None`` for a draft handed over with no conclusion because a fault cut it short
    (Table 11); ``truths`` are the source material, as data.
    """

    overall_thought: str
    reader_goal: str
    reader: str
    title: str
    key_points: tuple[EditingKeyPoint, ...]
    truths: tuple[TruthText, ...]
    sections: tuple[str, ...] = ()
    form: str = "Persuasive article"
    fixed_last: str | None = CONCLUSION

    def __post_init__(self) -> None:
        what = "editing brief"
        for name in ("overall_thought", "reader_goal", "reader", "title", "form"):
            _need_text(what, name.replace("_", " "), getattr(self, name))
        _optional_text(what, "fixed last", self.fixed_last)
        key_points = _freeze_list(self, what, "key_points")
        if not key_points:
            raise MessageError(f"{what}: key points is empty")
        for point in key_points:
            if not isinstance(point, EditingKeyPoint):
                raise MessageError(f"{what}: key points must be EditingKeyPoint")
        _need_ids(what, "key points", tuple(p.part for p in key_points))
        truths = _freeze_list(self, what, "truths")
        for truth in truths:
            if not isinstance(truth, TruthText):
                raise MessageError(f"{what}: truths must be TruthText")
        _need_ids(what, "truths", tuple(t.id for t in truths))
        for heading in _freeze_list(self, what, "sections"):
            _need_text(what, "a section heading", heading)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_thought": self.overall_thought,
            "reader_goal": self.reader_goal,
            "form": self.form,
            "reader": self.reader,
            "title": self.title,
            "sections": list(self.sections),
            "key_points": [point.to_dict() for point in self.key_points],
            "fixed_last": self.fixed_last,
            "truths": [truth.to_dict() for truth in self.truths],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        what = "editing brief"
        data = _mapping(what, data)
        return cls(
            overall_thought=_get(what, data, "overall_thought"),
            reader_goal=_get(what, data, "reader_goal"),
            reader=_get(what, data, "reader"),
            title=_get(what, data, "title"),
            key_points=tuple(
                EditingKeyPoint.from_dict(p)
                for p in _tuple(what, "key_points", _get(what, data, "key_points"))
            ),
            truths=tuple(
                TruthText.from_dict(t) for t in _tuple(what, "truths", _get(what, data, "truths"))
            ),
            sections=data.get("sections", ()),
            form=data.get("form", "Persuasive article"),
            fixed_last=data.get("fixed_last", CONCLUSION),
        )


MESSAGE_TYPES: tuple[type[JsonRecord], ...] = (
    ReaderRequest,
    ReaderVerdict,
    ReaderQuestion,
    Selection,
    Proposal,
    NegotiationDecision,
    Ordering,
    Ruling,
    Segment,
    Rewrite,
    Pause,
    EditingBrief,
)
"""The messages of Table 9, in its order. The record entry, the last row, is
``persuasive.record.Entry``."""
