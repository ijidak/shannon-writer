"""The hand-over: the persuasive draft goes through the edit loop and the final draft that the
program already has (specification, Section 5.6, Algorithm 4 lines 8 and 9, Table 8; WT-5,
HO-1 to HO-5, HO-7, RC-6).

The drafting flow ends with a draft in the run state: a title, body segments, and a conclusion.
``hand_over`` hands that draft to Editing and Final draft, in full and unchanged (HO-2):

1. ``editing_plan(state)`` builds the editing brief of Table 8 and, from the same values, the
   ``Brief``, the ``Outline`` and the ``Plan`` the Controller reads. The overall thought is the
   thesis, the reader's goal is the benefit (with its metric from ``modes.planner.metric_for``),
   the form is "Persuasive article", the reader is the soul document, there is one section per
   heading in the draft (one section under the title when there is none, HO-3), one key point
   per body segment (the statement of its purpose, weight 1), and the truths are the source
   material, as data.
2. The run state is handed over (``RunState.hand_over``) and a ``handover`` entry, holding the
   editing brief, is written to the record.
3. A ``Controller`` whose ``run.json`` says ``"type": "persuasive"`` runs the edit loop and the
   final draft on the draft as ``render_article`` writes it, with the plan above. The Planner and
   the first drafting request are never called. The conclusion is the paragraph fixed in last
   place (HO-4). PL-5 and PL-6 are checks on the Planner, so no outline check is given.
4. If the edit loop asks for a missing key point to be redrafted, ``PersuasiveDrafter`` has the
   Writer of this flow write it, from the truths and under the honesty rule, and writes a
   ``redraft`` entry with the truths the new text rests on (HO-5).
5. One ``edit_pass`` entry is written for each pass of the edit loop, as the pass ends.
6. ``trace`` works out which truths each final paragraph rests on (HO-7) and which answers no
   longer directly follow the segment that raised their question (RC-6).

The Controller's own record (``run.json``, ``passes/``, ``final.json``, ``report.json``) is
written to the same run folder as the persuasive record, and is the one ``shannon check`` reads.
ADR 0029 records the decisions this module makes.

A Controller that asks the Planner for a plan, or the Drafter for a whole draft, has rejected
what the hand-over gave it. That is a bug in the hand-over, not something to recover from:
``HandoverError`` is raised and passes out of the Controller.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from shannon_writer.core.brief import Brief, BriefHeading, BriefKeyPoint
from shannon_writer.core.controller import (
    RUN_FILE,
    Controller,
    Progress,
    ProgressKind,
    RunRecord,
    RunResult,
)
from shannon_writer.core.errors import HeadingFault
from shannon_writer.core.interfaces import Segmenter
from shannon_writer.core.jsonio import JsonRecord
from shannon_writer.core.outline import KeyPoint, Outline, OutlineSection, Plan
from shannon_writer.core.record import Outcome, PassRecord
from shannon_writer.core.structure import Structure
from shannon_writer.modes._prompting import BadReply, json_object
from shannon_writer.modes.planner import metric_for
from shannon_writer.persuasive.messages import (
    CONCLUSION,
    TITLE,
    EditingBrief,
    EditingKeyPoint,
    PartOrigin,
    TruthText,
)
from shannon_writer.persuasive.record import Actor, EntryKind, RecordWriter
from shannon_writer.persuasive.state import RunState, WrittenSegment, render_article
from shannon_writer.persuasive.writer_role import WriterRole
from shannon_writer.projects.model import ProjectContent

if TYPE_CHECKING:
    from shannon_writer.core.controller import Finalizer
    from shannon_writer.core.interfaces import Measurer
    from shannon_writer.core.parameters import Parameters

__all__ = [
    "FORM",
    "PERSUASIVE_TYPE",
    "REDRAFT_PROMPT",
    "REDRAFT_SCHEMA",
    "DisplacedAnswer",
    "EditingPlan",
    "HandoverError",
    "HandoverResult",
    "HandedOverPlanner",
    "ParagraphTruths",
    "PersuasiveController",
    "PersuasiveDrafter",
    "Redraft",
    "Tracing",
    "editing_controller",
    "editing_plan",
    "hand_over",
    "purpose_statement",
    "trace",
]

PERSUASIVE_TYPE = "persuasive"
"""The writing type ``run.json`` records for the edit loop of a persuasive run."""

FORM = "Persuasive article"
"""The form of the work, in the editing brief and the ``Brief`` (Table 8)."""

REDRAFT_PROMPT = "handover-redraft.md"
"""The prompt file of the request that redrafts a missing key point (HO-5)."""

REDRAFT_SCHEMA: dict[str, Any] = json_object(
    {"text": {"type": "string"}, "truths": {"type": "array", "items": {"type": "string"}}}
)
"""The JSON the Writer returns for a redraft: the new text and the truths it rests on."""

LEVEL_FINAL = "final"
"""The truths are given for each paragraph of the final text."""
LEVEL_EDITED = "edited"
"""The truths are given for each paragraph of the edited structure the final text was made
from, because the final text's paragraphs do not match it one to one."""

_HEADING_LINE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")


class HandoverError(RuntimeError):
    """A bug in the hand-over: the Controller rejected the plan or the draft it was handed and
    asked the Planner or the Drafter for another, or the draft it segmented does not match the
    run state. It is never a fault of a model, so it is not a ``Fault`` and is not caught."""


# ====================================================================== the editing brief


@dataclass(frozen=True)
class EditingPlan:
    """Everything the hand-over gives Editing, built from the run state by ``editing_plan``.

    ``editing_brief`` is Table 8, as the ``handover`` entry records it. ``plan`` is the same
    values as the ``Brief`` and ``Outline`` the Controller reads. ``draft`` is the article as
    ``render_article`` writes it. ``segments`` are the body segments and the conclusion in
    reading order, one per body paragraph of the draft. ``fix_last`` says whether the draft ends
    with a conclusion that Editing must keep last (HO-4).
    """

    editing_brief: EditingBrief
    plan: Plan
    draft: str
    segments: tuple[WrittenSegment, ...]
    fix_last: bool


def purpose_statement(state: RunState, segment: WrittenSegment) -> str:
    """The statement of a body segment's purpose (WL-6), as its key point (Table 8).

    An answer states the question it answers; a proof step states the truths of its part. A
    proof step that a Planned ruling moved up for a question states both.
    """
    project = state.project
    pieces: list[str] = []
    for identifier in segment.answers:
        question = state.question(identifier)
        if question is not None:
            pieces.append(f"Answer the reader's question: {question.text.strip()}")
    if segment.origin is PartOrigin.PROOF:
        part = state.part(segment.part)
        truths = part.truths if part is not None else segment.truths
        statements = [
            truth.statement.strip()
            for truth in (project.truth(identifier) for identifier in truths)
            if truth is not None
        ]
        pieces.append("Prove to the reader: " + " ".join(statements))
    if not pieces:  # an answer part whose question is gone cannot happen; be plain anyway
        pieces.append(f"Carry the part {segment.part} of the outline.")
    return " ".join(pieces)


def _words(text: str) -> int:
    return len(text.split())


def _source_material(project: ProjectContent) -> str:
    lines = []
    for truth in project.truths:
        line = f"{truth.id}: {truth.statement.strip()}"
        if truth.source:
            line += f" (source: {truth.source.strip()})"
        lines.append(line)
    return "\n".join(lines)


def editing_plan(state: RunState, project: ProjectContent | None = None) -> EditingPlan:
    """Build the editing brief of Table 8, and the ``Plan`` the Controller reads, from the state.

    ``project`` defaults to the state's own snapshot (PJ-6); if given, it must be that snapshot.
    Raises ``ValueError`` when the state has no selection, thesis, title or body segment: there
    is then no draft to hand over (HO-1).
    """
    if project is None:
        project = state.project
    elif project.to_dict() != state.project.to_dict():
        raise ValueError("the project given is not the one the run state was started with")
    selection, thesis, title = state.selection, state.thesis, state.title
    if selection is None or thesis is None or title is None or not state.body:
        raise ValueError(
            "HO-1: there is no draft to hand over: the run needs a selection, an agreed thesis, "
            "a title and at least one body segment"
        )
    benefit = project.benefit(selection.benefit)
    persona = project.persona(selection.persona)
    if benefit is None or persona is None:
        raise ValueError("the selection names a benefit or persona the project does not have")

    segments = tuple(state.body) + ((state.conclusion,) if state.conclusion is not None else ())
    key_points = {s.part: purpose_statement(state, s) for s in state.body}

    # One section under the title, then one per heading, each with the segments under it.
    grouped: list[tuple[str | None, list[WrittenSegment]]] = [(None, [])]
    for segment in segments:
        if segment.heading is not None:
            grouped.append((segment.heading.strip(), []))
        grouped[-1][1].append(segment)

    sections: list[OutlineSection] = []
    headings: list[BriefHeading] = []
    for heading, members in grouped:
        points = tuple(
            KeyPoint(s.part, key_points[s.part], 1.0) for s in members if s.part in key_points
        )
        if heading is None:
            thought = thesis
        else:
            thought = " ".join(p.statement for p in points) or thesis
            headings.append(
                BriefHeading(heading, tuple(BriefKeyPoint(p.statement) for p in points))
            )
        sections.append(
            OutlineSection(
                heading=title.strip() if heading is None else heading,
                thought_part=thought,
                key_points=points,
                length_budget=max(1, sum(_words(s.text) for s in members)),
            )
        )

    goal = f"To obtain this benefit: {benefit.statement.strip()}"
    brief = Brief(
        overall_thought=thesis,
        reader_goal=goal,
        form=FORM,
        headings=tuple(headings),
        target_length=sum(_words(s.text) for s in segments),
        title=title.strip(),
        reader=persona.soul_document,
        source_material=_source_material(project),
    )
    outline = Outline(metric_for(brief), tuple(sections))
    editing_brief = EditingBrief(
        overall_thought=thesis,
        reader_goal=goal,
        reader=persona.soul_document,
        title=title.strip(),
        key_points=tuple(
            EditingKeyPoint(part, statement, 1.0) for part, statement in key_points.items()
        ),
        truths=tuple(TruthText(t.id, t.statement, t.source) for t in project.truths),
        sections=tuple(heading for heading, _ in grouped[1:] if heading is not None),
        form=FORM,
        fixed_last=CONCLUSION if state.conclusion is not None else None,
    )
    return EditingPlan(
        editing_brief=editing_brief,
        plan=Plan(brief, outline),
        draft=render_article(state),
        segments=segments,
        fix_last=state.conclusion is not None,
    )


# ====================================================================== the Controller's parts


class PersuasiveController(Controller):
    """The Controller of the base specification, recording ``"type": "persuasive"``."""

    writing_type = PERSUASIVE_TYPE


class HandedOverPlanner:
    """The Planner of a persuasive run's edit loop. The plan is handed over, so it is never
    asked for one; if it is, the Controller rejected the plan, and that is a bug."""

    def plan(self, brief: Brief, feedback: Sequence[str] = ()) -> Plan:
        raise HandoverError(
            "the edit loop rejected the plan the hand-over gave it: " + "; ".join(feedback)
        )


@dataclass(frozen=True)
class Redraft(JsonRecord):
    """A missing key point redrafted by the Writer (HO-5): the data of a ``redraft`` entry.

    ``key_points`` are the parts whose purpose the text conveys, ``section`` and ``heading``
    say where it goes, ``text`` is the new text and ``truths`` the truths it rests on (WL-5).
    """

    key_points: tuple[str, ...]
    section: int
    heading: str
    text: str
    truths: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "key_points": list(self.key_points),
            "section": self.section,
            "heading": self.heading,
            "text": self.text,
            "truths": list(self.truths),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            key_points=tuple(data["key_points"]),
            section=data["section"],
            heading=data["heading"],
            text=data["text"],
            truths=tuple(data["truths"]),
        )


class PersuasiveDrafter:
    """The Drafter of a persuasive run's edit loop (HO-5).

    ``redraft`` asks the Writer of this flow, through ``WriterRole``, for text that conveys the
    missing key points, and writes a ``redraft`` entry with the truths it rests on. ``draft`` is
    never called: the draft is handed over, and a Controller that asks for another has rejected
    it, which is a bug (``HandoverError``).

    ``outline`` is the outline the hand-over built, to name the section of a redraft. ``calls``
    holds one item per call of ``redraft``, in order: the ``Redraft`` and its entry's
    sequence number, or ``None`` when the Writer gave no usable reply.
    """

    def __init__(
        self,
        state: RunState,
        writer: WriterRole,
        record: RecordWriter,
        handover_seq: int,
        outline: Outline,
    ) -> None:
        self.state = state
        self.writer = writer
        self.record = record
        self.handover_seq = handover_seq
        self.outline = outline
        self.calls: list[tuple[Redraft, int] | None] = []

    def draft(self, outline: Outline, brief: Brief, feedback: Sequence[str] = ()) -> str:
        raise HandoverError(
            "the edit loop rejected the draft the hand-over gave it: " + "; ".join(feedback)
        )

    def redraft(
        self,
        key_points: Sequence[KeyPoint],
        section: OutlineSection,
        surrounding_text: str,
        brief: Brief,
    ) -> str:
        state = self.state
        assert state.thesis is not None and state.promise is not None
        persona = state.project.persona(state.selection.persona) if state.selection else None
        truths = {truth.id for truth in state.project.truths}
        points = []
        for point in key_points:
            segment = state.segment(point.id)
            points.append(
                {
                    "part": point.id,
                    "purpose": point.statement,
                    "rested_on": [] if segment is None else list(segment.truths),
                }
            )
        payload = {
            "thesis": state.thesis,
            "promise": state.promise,
            "soul_document": "" if persona is None else persona.soul_document,
            "truths": [TruthText(t.id, t.statement, t.source) for t in state.project.truths],
            "key_points": points,
            "section": surrounding_text,
        }
        index = len(self.calls)
        self.calls.append(None)
        number = self._section_number(section)

        def read(value: Any) -> Redraft:
            if not isinstance(value, Mapping):
                raise BadReply("the reply must be an object with 'text' and 'truths'")
            text, named = value.get("text"), value.get("truths")
            if not isinstance(text, str) or not text.strip():
                raise BadReply("'text' must be the new text, and it is empty")
            if any(_HEADING_LINE.match(line) for line in text.splitlines()):
                raise BadReply(
                    "the text has a heading line; the new text goes under the section's own "
                    "heading and has none"
                )
            if not isinstance(named, list) or not named:
                raise BadReply("'truths' must list at least one truth the text rests on (WL-5)")
            if not all(isinstance(t, str) for t in named):
                raise BadReply("'truths' must be truth identifiers")
            unknown = [t for t in named if t not in truths]
            if unknown:
                raise BadReply(
                    f"'truths' names {', '.join(unknown)}, which "
                    f"{'is' if len(unknown) == 1 else 'are'} not among the truths"
                )
            return Redraft(
                key_points=tuple(point.id for point in key_points),
                section=number,
                heading=section.heading,
                text=text.strip(),
                truths=tuple(dict.fromkeys(named)),
            )

        made = self.writer.ask(
            EntryKind.REDRAFT.value, REDRAFT_PROMPT, payload, REDRAFT_SCHEMA, read
        )
        seq = self.record.append(EntryKind.REDRAFT, Actor.WRITER, made, refs=[self.handover_seq])
        self.calls[index] = (made, seq)
        return made.text

    def _section_number(self, section: OutlineSection) -> int:
        """The index of ``section`` in the handed-over outline (the first equal entry, since two
        headings may have the same words)."""
        for number, entry in enumerate(self.outline.sections):
            if entry == section:
                return number
        raise HandoverError(
            f"the edit loop asked for a redraft in a section ({section.heading!r}) "
            "that is not in the outline the hand-over gave it"
        )


def editing_controller(components: Any, drafter: Any) -> PersuasiveController:
    """The Controller for a persuasive run's edit loop and final draft.

    ``components`` is a ``runner.assemble.Components`` (anything with ``measurer``,
    ``finalizer``, ``segmenter``, ``parameters`` and ``usage_counts``). It is wired as
    ``Components.controller()`` wires the outlined run's Controller (``scoring_retries=0``,
    ``usage=``), except that the Planner is ``HandedOverPlanner``, the Drafter is ``drafter``
    and there is no outline check: PL-5 and PL-6 are requirements on the Planner and do not
    apply to the hand-over (Section 5.6, ADR 0029).
    """
    measurer: Measurer = components.measurer
    finalizer: Finalizer = components.finalizer
    parameters: Parameters = components.parameters
    usage = getattr(components, "usage_counts", None)
    return PersuasiveController(
        planner=HandedOverPlanner(),
        drafter=drafter,
        measurer=measurer,
        finalizer=finalizer,
        segmenter=components.segmenter,
        parameters=parameters,
        outline_check=None,
        scoring_retries=0,  # ModelMeasurer already retries each request (ADR 0012)
        usage=usage,
    )


# ====================================================================== tracing (HO-7, RC-6)


@dataclass(frozen=True)
class ParagraphTruths:
    """One body paragraph of the final text (or of the edited structure, see ``Tracing.level``)
    and the truths it rests on (HO-7).

    ``number`` counts the body paragraphs from 1. ``paragraph`` is its identifier in the edited
    structure, ``heading`` the heading of its section (``None`` under the title). ``sources``
    are the segments its sentences came from, by part (``conclusion`` for the conclusion), and
    the redrafts (``redraft-1``, ...), in reading order. ``truths`` is the union of their truths,
    in the project's order.
    """

    number: int
    paragraph: str
    heading: str | None
    sources: tuple[str, ...]
    truths: tuple[str, ...]
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "paragraph": self.paragraph,
            "heading": self.heading,
            "sources": list(self.sources),
            "truths": list(self.truths),
            "text": self.text,
        }


@dataclass(frozen=True)
class DisplacedAnswer:
    """An answer segment that, after Editing, no longer directly follows the segment that raised
    its question (RC-6).

    ``raised_by`` is the part whose segment the question was asked after (``title`` when it was
    asked after the title). ``now_after`` is what the answer now directly follows: a part, a
    redraft, ``title``, or ``None`` when the answer was removed whole. ``why`` says it in words.
    """

    part: str
    question: str
    question_text: str
    raised_by: str
    now_after: str | None
    why: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "part": self.part,
            "question": self.question,
            "question_text": self.question_text,
            "raised_by": self.raised_by,
            "now_after": self.now_after,
            "why": self.why,
        }


@dataclass(frozen=True)
class Tracing:
    """What ``trace`` worked out after the edit loop and the final draft.

    ``level`` is ``"final"`` when the final text's paragraphs match the edited structure's one
    to one, so ``paragraphs`` are the final text's; ``"edited"`` when they do not, so they are
    the edited structure's; ``None`` when no text was delivered. ``conclusion_removed`` is true
    when the edit loop removed every sentence of the conclusion as noise (ADR 0029).
    """

    level: str | None
    paragraphs: tuple[ParagraphTruths, ...] = ()
    displaced: tuple[DisplacedAnswer, ...] = ()
    conclusion_removed: bool = False
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "paragraphs": [p.to_dict() for p in self.paragraphs],
            "displaced": [d.to_dict() for d in self.displaced],
            "conclusion_removed": self.conclusion_removed,
            "notes": list(self.notes),
        }


def _redraft_name(number: int) -> str:
    return f"redraft-{number}"


def _sources(
    plan: EditingPlan, record: RunRecord, redrafts: Sequence[tuple[Redraft, int] | None]
) -> tuple[dict[str, str], dict[str, tuple[str, ...]]]:
    """Which source (segment or redraft) each sentence of the edit loop came from, and the
    truths of each source. Raises ``HandoverError`` when the draft the Controller segmented
    does not have one body paragraph per segment, with the segment's text."""
    first = record.passes[0].structure
    body = first.body_paragraphs
    if len(body) != len(plan.segments):
        raise HandoverError(
            f"the draft was segmented into {len(body)} body paragraph(s), but the hand-over has "
            f"{len(plan.segments)} segment(s); a segment must be exactly one paragraph"
        )
    of_sentence: dict[str, str] = {}
    truths: dict[str, tuple[str, ...]] = {}
    for paragraph, segment in zip(body, plan.segments, strict=True):
        texts = [sentence.text for sentence in first.sentences_of(paragraph)]
        if " ".join(texts).split() != segment.text.split():
            raise HandoverError(
                f"body paragraph {paragraph.id} of the segmented draft is not the text of "
                f"segment {segment.part}"
            )
        for sentence in first.sentences_of(paragraph):
            of_sentence[sentence.id] = segment.part
        truths[segment.part] = segment.truths

    entries = record.journal.get("redrafts") or []
    if len(entries) != len(redrafts):
        raise HandoverError(
            f"run.json lists {len(entries)} redraft(s), but the Drafter was asked for "
            f"{len(redrafts)}"
        )
    made = 0
    for entry, call in zip(entries, redrafts, strict=True):
        if call is None:
            continue
        made += 1
        name = _redraft_name(made)
        truths[name] = call[0].truths
        for paragraph in entry.get("paragraphs") or ():
            for sentence in paragraph.get("sentences") or ():
                of_sentence[sentence["id"]] = name
    return of_sentence, truths


def _source(of_sentence: Mapping[str, str], sentence: str) -> str:
    try:
        return of_sentence[sentence]
    except KeyError:
        raise HandoverError(
            f"sentence {sentence} of the edited work came from neither the handed-over draft "
            "nor a redraft"
        ) from None


def _order(structure: Structure, of_sentence: Mapping[str, str]) -> list[str]:
    """The sources of the body sentences in reading order, with repeats next to each other
    collapsed: what the reader reads, source by source."""
    order: list[str] = []
    for sentence in structure.body_sentences:
        source = _source(of_sentence, sentence.id)
        if not order or order[-1] != source:
            order.append(source)
    return order


def _follows(
    order: Sequence[str], answer: str, raiser: str, group: frozenset[str]
) -> tuple[bool, str | None]:
    """Whether ``answer`` directly follows ``raiser`` in ``order``, or directly follows another
    answer to the same question (in ``group``) that does. Returns that, and what the answer
    directly follows now: a source, ``title``, or ``None`` when it is not in ``order``."""
    if answer not in order:
        return False, None
    index = order.index(answer)
    before = TITLE if index == 0 else order[index - 1]
    if before == raiser:
        return True, before
    if before in group and before != answer:
        follows, _ = _follows(order, before, raiser, group - {answer})
        return follows, before
    return False, before


def _displaced(
    state: RunState, draft: Sequence[str], edited: Sequence[str]
) -> tuple[DisplacedAnswer, ...]:
    body = state.body
    found: list[DisplacedAnswer] = []
    for question in state.questions:
        answers = [
            part for part in state.answer_parts(question.id) if state.segment(part) is not None
        ]
        if not answers:
            continue
        raiser = TITLE if question.asked_after == 0 else body[question.asked_after - 1].part
        group = frozenset(answers)
        for part in answers:
            before, _ = _follows(draft, part, raiser, group)
            if not before:
                continue  # it did not directly follow its question in the draft either
            after, now_after = _follows(edited, part, raiser, group)
            if after:
                continue
            if now_after is None:
                why = f"the answer {part} was removed whole by the edit loop"
            elif raiser != TITLE and raiser not in edited:
                why = (
                    f"the segment that raised the question ({raiser}) was removed by the edit "
                    f"loop; the answer {part} now follows {now_after}"
                )
            else:
                why = (
                    f"the answer {part} now follows {now_after}, not {raiser}, which raised "
                    "the question"
                )
            found.append(DisplacedAnswer(part, question.id, question.text, raiser, now_after, why))
    return tuple(found)


def _final_paragraphs(
    text: str, edited: Structure, outline: Outline, segmenter: Segmenter
) -> Structure | None:
    """The final text as a structure, when its paragraphs match the edited structure's one to
    one (the same kinds, sections, title and headings, in order); otherwise ``None``."""
    try:
        found = segmenter.segment(text, outline)
    except HeadingFault:
        return None

    def shape(structure: Structure) -> list[tuple[Any, int, str | None]]:
        return [
            (p.kind, p.section, structure.text_of(p) if p.is_anchor else None)
            for p in structure.paragraphs
        ]

    return found if shape(found) == shape(edited) else None


def trace(
    state: RunState,
    plan: EditingPlan,
    result: RunResult,
    redrafts: Sequence[tuple[Redraft, int] | None],
    segmenter: Segmenter,
) -> Tracing:
    """Work out, after the edit loop and the final draft, the truths of every paragraph (HO-7)
    and the answers the edit separated from their questions (RC-6).

    The segments of the handed-over draft are its body paragraphs, one to one. Sentences keep
    their identifiers through the edit loop, so each sentence of the edited structure is traced
    to the segment (or the redraft) it came from. The Stitcher and the Humanizer rewrite each
    body paragraph in place and the final check keeps their number, kinds, title and headings
    (FD-1 to FD-4), so the final text's paragraphs are the edited structure's: when that holds
    the truths are given per final paragraph, otherwise per paragraph of the edited structure.
    """
    final = result.report.final
    if final is None or result.text is None:
        return Tracing(level=None, notes=("No text was delivered, so there is nothing to trace.",))
    record = RunRecord.load(result.record_dir)
    if not record.passes:
        return Tracing(level=None, notes=("The edit loop recorded no pass to trace from.",))
    of_sentence, truths_of = _sources(plan, record, redrafts)
    edited = final.structure
    assert result.outline is not None
    found = _final_paragraphs(result.text, edited, result.outline, segmenter)
    level = LEVEL_FINAL if found is not None else LEVEL_EDITED
    notes: list[str] = []
    if found is None:
        notes.append(
            "The final text's paragraphs do not match the edited structure's one to one, so the "
            "truths are given for each paragraph of the edited structure it was made from."
        )

    project_order = [truth.id for truth in state.project.truths]
    anchors = {p.section: edited.text_of(p) for p in edited.anchors}
    paragraphs: list[ParagraphTruths] = []
    final_body = found.body_paragraphs if found is not None else ()
    for number, paragraph in enumerate(edited.body_paragraphs, start=1):
        sources = tuple(
            dict.fromkeys(_source(of_sentence, s.id) for s in edited.sentences_of(paragraph))
        )
        rests = {t for source in sources for t in truths_of.get(source, ())}
        text = (
            found.text_of(final_body[number - 1])
            if found is not None
            else edited.text_of(paragraph)
        )
        paragraphs.append(
            ParagraphTruths(
                number=number,
                paragraph=paragraph.id,
                heading=None if paragraph.section == 0 else anchors.get(paragraph.section),
                sources=sources,
                truths=tuple(t for t in project_order if t in rests),
                text=text,
            )
        )

    draft_order = [segment.part for segment in plan.segments]
    edited_order = _order(edited, of_sentence)
    displaced = _displaced(state, draft_order, edited_order)

    removed = state.conclusion is not None and CONCLUSION not in edited_order
    if removed:
        notes.append(
            "The edit loop removed the conclusion whole: every sentence of it was scored as "
            "noise, and HO-4 lets noise be removed from it. The final text ends without it."
        )
    return Tracing(level, tuple(paragraphs), displaced, removed, tuple(notes))


# ====================================================================== the hand-over


@dataclass(frozen=True)
class HandoverResult:
    """How the hand-over ended.

    ``run`` is the Controller's result: its ``outcome``, ``text`` (the final text, or ``None``
    when Rejected), ``report`` and ``record_dir``. ``handover_seq`` is the ``handover`` entry,
    ``edit_pass_seqs`` the ``edit_pass`` entries and ``redrafts`` the ``Redraft`` and entry of
    each redraft the Writer wrote. ``tracing`` holds the truths per paragraph (HO-7) and the
    displaced answers (RC-6). ``notes`` are lines for the run's report and its ``run_end``
    entry, such as that the conclusion was removed whole.
    """

    plan: EditingPlan
    run: RunResult
    handover_seq: int
    edit_pass_seqs: tuple[int, ...]
    redrafts: tuple[tuple[Redraft, int], ...]
    tracing: Tracing
    notes: tuple[str, ...] = field(default=())

    @property
    def outcome(self) -> Outcome:
        return self.run.outcome

    @property
    def text(self) -> str | None:
        return self.run.text

    @property
    def cancelled(self) -> bool:
        return self.run.cancelled


def hand_over(
    state: RunState,
    writer: WriterRole,
    record: RecordWriter,
    components: Any,
    run_folder: str | Path,
    *,
    progress: Callable[[Progress], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> HandoverResult:
    """Hand the draft over and run Editing and Final draft on it (Algorithm 4, lines 8 and 9).

    ``state`` is the run state after the ending; it is handed over here (``state.hand_over``).
    ``writer`` is the Writer of this flow, for redrafts (HO-5). ``record`` is the run's record.
    ``components`` are the run's ``Components`` (its Measurer, Finalizer, Segmenter, parameters
    and usage counts). ``run_folder`` is where the Controller writes its own record; it must not
    hold one yet. ``progress`` gets the Controller's events. ``should_cancel`` is asked between
    steps; once it is true no further request is made, and the result is the Controller's
    Partial (or Rejected) result with ``cancelled`` set.

    Raises ``ValueError`` (a ``StateError``) when the state cannot be handed over,
    ``FileExistsError`` when ``run_folder`` already holds an edit loop's record (both before
    anything is handed over or recorded), and ``HandoverError`` when the Controller rejects the
    plan or draft it is handed.
    """
    plan = editing_plan(state)
    if (Path(run_folder) / RUN_FILE).exists():  # refused before anything is handed over
        raise FileExistsError(f"{run_folder} already holds the record of an edit loop")
    state.hand_over()
    handover_seq = record.append(EntryKind.HANDOVER, Actor.CONTROLLER, plan.editing_brief)
    drafter = PersuasiveDrafter(state, writer, record, handover_seq, plan.plan.outline)
    controller = editing_controller(components, drafter)

    written: dict[int, dict[str, Any]] = {}
    seqs: list[int] = []

    def write_pass(entry: PassRecord) -> None:
        data = entry.to_dict()
        if written.get(entry.number) == data:
            return
        seqs.append(record.append(EntryKind.EDIT_PASS, Actor.CONTROLLER, data, refs=[handover_seq]))
        written[entry.number] = data

    def on_progress(event: Progress) -> None:
        if event.kind is ProgressKind.PASS and event.record is not None:
            write_pass(event.record)
        if progress is not None:
            progress(event)

    result = controller.run(
        plan.plan.brief,
        run_folder,
        plan=plan.plan,
        draft=plan.draft,
        fix_last_paragraph=plan.fix_last,
        progress=on_progress,
        should_cancel=should_cancel,
    )
    for entry in result.report.passes:  # a pass a cancel cut short had no event
        write_pass(entry)

    tracing = trace(state, plan, result, drafter.calls, components.segmenter)
    notes = list(tracing.notes)
    if not plan.fix_last:
        notes.insert(
            0,
            "The draft was handed over with no conclusion, so no paragraph was kept in last place.",
        )
    return HandoverResult(
        plan=plan,
        run=result,
        handover_seq=handover_seq,
        edit_pass_seqs=tuple(seqs),
        redrafts=tuple(call for call in drafter.calls if call is not None),
        tracing=tracing,
        notes=tuple(notes),
    )
