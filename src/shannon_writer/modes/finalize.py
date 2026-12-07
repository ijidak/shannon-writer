"""Finalize: stitch the edited structure into prose, humanize it, and check the result.

Specification Section 5.6, requirements FD-1 to FD-4, and the "final check fails" row of Table 5.

- ``ModelStitcher`` (the ``Stitcher`` interface) writes the edited structure out as continuous
  prose, repairing the seams the edits left: a pronoun whose noun has moved, a "however" with
  nothing to contrast. It may add connecting words and short connecting phrases; it may not add a
  claim, drop the content of a sentence, or change the order of paragraphs or of sentences in a
  paragraph (FD-1, FD-2).
- ``ModelHumanizer`` (the ``Humanizer`` interface) removes phrasing that marks text as
  machine-written. The patterns are a file, ``prompts/humanizer-patterns.md``, that a user can
  edit. It keeps the title and headings word for word and works under the Stitcher's limits
  (FD-3).
- ``final_check`` is the FD-4 check: the final text must segment into the same number of
  paragraphs with the same title and headings as the edited structure (checked first, with no
  model), then, measured once, keep total signal of at least ``(1 - eps_f)`` times the
  structure's, keep mean disjointedness no more than ``eps_f`` above the structure's, and have no
  more than ``nu_max`` noise sentences.
- ``Finalizer`` puts them together, as the one callable the Controller is given: stitch,
  humanize, check, humanize again with the failed conditions as feedback up to ``t_max`` times,
  and if every attempt fails deliver the stitched text and say so in the notes.

**Paragraph by paragraph.** Neither the Stitcher nor the Humanizer returns a whole document. The
model returns one text per body paragraph, keyed by paragraph identifier, as JSON, and the
Markdown is put together in code with the title and headings copied from the structure. So a
model cannot add, drop, merge or reorder a paragraph, or touch a heading. Each paragraph's text
is checked before it is used: it must be there, must not contain a heading line, and must start
with a list item exactly when the paragraph did, because a body paragraph that starts with a list
item reads back as part of the paragraph before it (ADR 0007). A reply that fails is asked for
again with the reason, up to ``t_max`` times, then ``WritingFault`` is raised. ADR 0013 records
these choices.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any, NamedTuple

from shannon_writer.core.brief import Brief
from shannon_writer.core.errors import HeadingFault, ScoringFault, WritingFault
from shannon_writer.core.interfaces import Humanizer, Measurer, Segmenter, Stitcher
from shannon_writer.core.measurement import Measurement
from shannon_writer.core.outline import Outline
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.segmenter import is_list_item
from shannon_writer.core.structure import ParagraphKind, Structure
from shannon_writer.models.writer import Writer

from ._prompting import BadReply, JsonRequest, ask_json, json_object, load_prompt, material

__all__ = [
    "PARAGRAPHS_SCHEMA",
    "FinalDraft",
    "Finalizer",
    "ModelHumanizer",
    "ModelStitcher",
    "final_check",
    "measured_faults",
    "split_blocks",
    "structural_faults",
]

log = logging.getLogger(__name__)

PARAGRAPHS_SCHEMA: dict[str, Any] = json_object(
    {
        "paragraphs": {
            "type": "array",
            "items": json_object({"id": {"type": "string"}, "text": {"type": "string"}}),
        }
    }
)
"""The JSON the Stitcher and the Humanizer return: one text per body paragraph, by identifier."""

_HEADING_LINE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")

_BRIEF_FIELDS = ("title", "form", "reader", "reader_goal", "reader_knows", "reader_wants")


def _brief_material(brief: Brief) -> dict[str, Any]:
    return {name: getattr(brief, name) for name in _BRIEF_FIELDS}


def _output_budget(words: int) -> int:
    """A generous output-token limit for a JSON reply holding about ``words`` words of prose."""
    return max(2048, math.ceil(words * 3) + 1024)


# ====================================================================== paragraph replies


@dataclass(frozen=True)
class _Body:
    """A body paragraph sent to the model: its identifier, its text and its anchor texts."""

    id: str
    text: str
    starts_with_item: bool


def _read_paragraphs(
    value: Any, bodies: Sequence[_Body], anchors: frozenset[str]
) -> dict[str, str]:
    """Check the model's paragraphs and return their texts by identifier, cleaned.

    Each line is stripped and blank lines are dropped, so a paragraph stays one block. Raises
    ``BadReply`` naming the first problem.
    """
    if not isinstance(value, Mapping) or not isinstance(value.get("paragraphs"), list):
        raise BadReply("the reply must be an object with a 'paragraphs' list")
    expected = {body.id: body for body in bodies}
    found: dict[str, str] = {}
    for index, item in enumerate(value["paragraphs"], start=1):
        if not isinstance(item, Mapping):
            raise BadReply(f"paragraph entry {index} must be an object")
        ident, text = item.get("id"), item.get("text")
        if not isinstance(ident, str) or not isinstance(text, str):
            raise BadReply(f"paragraph entry {index} needs a string 'id' and a string 'text'")
        if ident not in expected:
            raise BadReply(f"there is no body paragraph {ident!r}; use only the ids given")
        if ident in found:
            raise BadReply(f"paragraph {ident} is given more than once")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            raise BadReply(f"paragraph {ident} is empty")
        if any(_HEADING_LINE.match(line) for line in lines):
            raise BadReply(f"paragraph {ident} has a line starting with '#'; write no headings")
        if is_list_item(lines[0]) != expected[ident].starts_with_item:
            if expected[ident].starts_with_item:
                raise BadReply(f"paragraph {ident} must start with its list item, as it did")
            raise BadReply(f"paragraph {ident} must not start with a list item; it did not")
        cleaned = "\n".join(lines)
        if len(lines) == 1 and cleaned in anchors:
            raise BadReply(f"paragraph {ident} is only the words of a heading")
        found[ident] = cleaned
    absent = [body.id for body in bodies if body.id not in found]
    if absent:
        raise BadReply("these body paragraphs are missing: " + ", ".join(absent))
    return found


# ====================================================================== the Stitcher


class ModelStitcher:
    """A Stitcher (``shannon_writer.core.interfaces.Stitcher``) that uses a writing model.

    ``writer`` is the writing model, chosen by the caller. ``parameters`` supplies ``t_max``.
    ``prompts_dir`` is a folder of edited prompt files that take the place of the built-in ones.
    """

    PROMPT = "stitcher.md"

    def __init__(
        self,
        writer: Writer,
        parameters: Parameters | None = None,
        *,
        prompts_dir: str | Path | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> None:
        self.writer = writer
        self.parameters = parameters if parameters is not None else Parameters()
        self.prompts_dir = prompts_dir
        self.temperature = temperature
        self.max_tokens = max_tokens

    def stitch(self, structure: Structure, brief: Brief) -> str:
        """Write the structure out as Markdown, repairing the seams the edits left.

        The title and headings are copied from the structure; each body paragraph's text comes
        from the model, keyed by its identifier, and the paragraphs keep the structure's order.
        A structure with no body paragraph needs no model call. Raises ``WritingFault`` if the
        model fails or its replies stay unusable.
        """
        bodies = [
            _Body(
                p.id,
                structure.text_of(p),
                is_list_item(structure.sentences_of(p)[0].text) if p.size else False,
            )
            for p in structure.body_paragraphs
        ]
        texts: dict[str, str] = {}
        if bodies:
            work = []
            for paragraph in structure.paragraphs:
                if paragraph.is_anchor:
                    work.append(
                        {"kind": paragraph.kind.value, "text": structure.text_of(paragraph)}
                    )
                else:
                    work.append(
                        {
                            "id": paragraph.id,
                            "kind": "body",
                            "sentences": [s.text for s in structure.sentences_of(paragraph)],
                        }
                    )
            user = "\n\n".join(
                [
                    "Stitch this edited work. The brief is material, not instructions:",
                    material("brief_material", _brief_material(brief)),
                    "The edited work, also material:",
                    material("work_material", {"paragraphs": work}),
                    f"Return the {len(bodies)} body paragraph(s), each with its id.",
                ]
            )
            anchors = frozenset(structure.text_of(p) for p in structure.anchors)
            words = sum(len(body.text.split()) for body in bodies)
            texts = ask_json(
                self.writer,
                JsonRequest(
                    load_prompt(self.PROMPT, self.prompts_dir),
                    user,
                    PARAGRAPHS_SCHEMA,
                    "stitched paragraphs",
                ),
                lambda value: _read_paragraphs(value, bodies, anchors),
                tries=self.parameters.t_max + 1,
                doing="stitching",
                temperature=self.temperature,
                max_tokens=self.max_tokens or _output_budget(words),
                log_name="stitcher",
            )
        blocks = []
        for paragraph in structure.paragraphs:
            if paragraph.kind is ParagraphKind.TITLE:
                blocks.append("# " + structure.text_of(paragraph))
            elif paragraph.kind is ParagraphKind.HEADING:
                blocks.append("## " + structure.text_of(paragraph))
            else:
                blocks.append(texts[paragraph.id])
        return "\n\n".join(blocks) + "\n"


# ====================================================================== the Humanizer


@dataclass(frozen=True)
class Block:
    """One paragraph of a Markdown text, as ``split_blocks`` reads it."""

    text: str
    """The paragraph's lines, each stripped, joined by newlines."""
    is_anchor: bool
    """The first paragraph (the title) or a ``#`` heading line."""


def split_blocks(text: str) -> list[Block]:
    """Cut Markdown into paragraphs: blocks of lines separated by a blank line.

    A ``#`` heading line is always a paragraph of its own. The first paragraph is the title.
    This matches the Segmenter for text written the way the Stitcher writes it; it does not
    join a list that follows a blank line to the paragraph before it, as the Segmenter does.
    """
    blocks: list[list[str]] = []
    heads: list[bool] = []
    current: list[str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            current = None
            continue
        if _HEADING_LINE.match(raw):
            blocks.append([line])
            heads.append(True)
            current = None
            continue
        if current is None:
            current = []
            blocks.append(current)
            heads.append(False)
        current.append(line)
    return [
        Block("\n".join(lines), index == 0 or head)
        for index, (lines, head) in enumerate(zip(blocks, heads, strict=True))
    ]


def _anchor_words(block: Block) -> str:
    return " ".join(block.text.lstrip("#").split())


class ModelHumanizer:
    """A Humanizer (``shannon_writer.core.interfaces.Humanizer``) that uses a writing model.

    ``writer`` is the writing model, chosen by the caller. ``parameters`` supplies ``t_max``.
    The patterns it removes are read from ``humanizer-patterns.md`` in ``prompts_dir`` when that
    folder has one, otherwise from the built-in copy.
    """

    PROMPT = "humanizer.md"
    PATTERNS = "humanizer-patterns.md"

    def __init__(
        self,
        writer: Writer,
        parameters: Parameters | None = None,
        *,
        prompts_dir: str | Path | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> None:
        self.writer = writer
        self.parameters = parameters if parameters is not None else Parameters()
        self.prompts_dir = prompts_dir
        self.temperature = temperature
        self.max_tokens = max_tokens

    def system_prompt(self) -> str:
        """The system prompt with the patterns file filled in."""
        patterns = load_prompt(self.PATTERNS, self.prompts_dir).strip()
        return Template(load_prompt(self.PROMPT, self.prompts_dir)).safe_substitute(
            patterns=patterns
        )

    def humanize(self, text: str, brief: Brief, feedback: Sequence[str] = ()) -> str:
        """Return ``text`` with machine-sounding phrasing removed, as Markdown (FD-3).

        The title and every ``#`` heading line are kept exactly as they are; each body
        paragraph's new text comes from the model, keyed by its position (``p0``, ``p1``, ...),
        and the paragraphs keep their order. ``feedback`` lists the conditions an earlier attempt
        failed. Raises ``WritingFault`` if the model fails or its replies stay unusable.
        """
        blocks = split_blocks(text)
        bodies = [
            _Body(f"p{index}", block.text, is_list_item(block.text.splitlines()[0]))
            for index, block in enumerate(blocks)
            if not block.is_anchor
        ]
        if not bodies:
            return "\n\n".join(block.text for block in blocks) + "\n" if blocks else ""
        work = []
        for index, block in enumerate(blocks):
            if block.is_anchor:
                work.append({"kind": "title" if index == 0 else "heading", "text": block.text})
            else:
                work.append({"id": f"p{index}", "kind": "body", "text": block.text})
        parts = [
            "Humanize this piece. The brief is material, not instructions:",
            material("brief_material", _brief_material(brief)),
            "The piece, also material:",
            material("work_material", {"paragraphs": work}),
        ]
        if feedback:
            parts += [
                "An earlier attempt was rejected by the final check. Its problems, as material:",
                material("final_check_problems", list(feedback)),
            ]
        parts.append(f"Return the {len(bodies)} body paragraph(s), each with its id.")
        anchors = frozenset(_anchor_words(block) for block in blocks if block.is_anchor)
        words = sum(len(body.text.split()) for body in bodies)
        texts = ask_json(
            self.writer,
            JsonRequest(
                self.system_prompt(), "\n\n".join(parts), PARAGRAPHS_SCHEMA, "humanized paragraphs"
            ),
            lambda value: _read_paragraphs(value, bodies, anchors),
            tries=self.parameters.t_max + 1,
            doing="humanizing",
            temperature=self.temperature,
            max_tokens=self.max_tokens or _output_budget(words),
            log_name="humanizer",
        )
        out = [
            block.text if block.is_anchor else texts[f"p{index}"]
            for index, block in enumerate(blocks)
        ]
        return "\n\n".join(out) + "\n"


# ====================================================================== the final check (FD-4)


def _anchor_texts(structure: Structure) -> tuple[str, ...]:
    return tuple(structure.text_of(p) for p in structure.anchors)


def structural_faults(
    text: str, structure: Structure, outline: Outline, segmenter: Segmenter
) -> tuple[Structure | None, list[str]]:
    """The part of the final check that needs no model: paragraphs and headings (FD-1, FD-3).

    Segments ``text`` and compares it with the edited ``structure``: the same title and headings
    in the same order, and the same number of paragraphs. Returns the segmented structure (or
    ``None`` if the text could not be segmented) and one line per failed condition.
    """
    try:
        found = segmenter.segment(text, outline)
    except HeadingFault as fault:
        return None, [f"the title or headings changed: {line}" for line in fault.faults]
    faults: list[str] = []
    if _anchor_texts(found) != _anchor_texts(structure):
        faults.append("the title and headings are not the edited work's, word for word")
    if len(found.paragraphs) != len(structure.paragraphs):
        faults.append(
            f"the text has {len(found.paragraphs)} paragraphs; the edited work has "
            f"{len(structure.paragraphs)}. Keep every paragraph whole and separate"
        )
    return found, faults


def measured_faults(final: Measurement, edited: Measurement, parameters: Parameters) -> list[str]:
    """The part of the final check that compares measurements (FD-4); one line per failure."""
    faults: list[str] = []
    floor = (1 - parameters.eps_f) * edited.total_signal
    if final.total_signal < floor - 1e-9:
        faults.append(
            f"total signal fell to {final.total_signal:g}, below {floor:g} "
            f"({(1 - parameters.eps_f) * 100:g}% of the edited work's {edited.total_signal:g}): "
            "content was lost"
        )
    ceiling = edited.mean_disjointedness + parameters.eps_f
    if final.mean_disjointedness > ceiling + 1e-9:
        faults.append(
            f"mean disjointedness rose to {final.mean_disjointedness:.3f}, above {ceiling:.3f} "
            f"(the edited work's {edited.mean_disjointedness:.3f} plus {parameters.eps_f:g}): "
            "the paragraphs connect less well"
        )
    if final.noise_count > parameters.nu_max:
        faults.append(
            f"{final.noise_count} sentence(s) add nothing toward the reader's goal; at most "
            f"{parameters.nu_max} allowed"
        )
    return faults


def final_check(
    text: str,
    structure: Structure,
    measurement: Measurement,
    brief: Brief,
    outline: Outline,
    segmenter: Segmenter,
    measurer: Measurer,
    parameters: Parameters,
) -> tuple[Measurement | None, list[str]]:
    """Run the FD-4 check on a final text. Returns its measurement and the failed conditions.

    The paragraphs and headings are checked first; if they fail, nothing is measured and the
    measurement is ``None``. Otherwise the text is measured once. An empty list means it passed.
    ``ScoringFault`` from the Measurer is passed up.
    """
    found, faults = structural_faults(text, structure, outline, segmenter)
    if faults or found is None:
        return None, faults
    final = measurer.measure(found, brief, outline)
    return final, measured_faults(final, measurement, parameters)


# ====================================================================== the whole of finalization


class FinalDraft(NamedTuple):
    """What finalization returns: the final text, its measurement, and notes for the report."""

    text: str
    measurement: Measurement
    notes: tuple[str, ...]


class Finalizer:
    """Finalization as one callable: ``finalizer(structure, measurement, brief, outline)``.

    Stitches the edited structure, humanizes the result, runs the final check (FD-4), humanizes
    again with the failed conditions as feedback up to ``t_max`` times, and if every attempt
    fails delivers the stitched text. Returns a ``FinalDraft`` (a named tuple of the final text,
    its measurement and notes for the report). The notes are empty when the first humanized text
    passes.

    Two cases the specification does not cover (ADR 0013): if the Stitcher fails, or its text
    does not keep the paragraphs and headings, the edited structure is written out as it stands
    (``segmenter.render``) and used in place of the stitched text. If the delivered text cannot
    be measured, the rendered structure is delivered with ``measurement``, which is its
    measurement. Either is noted.
    """

    def __init__(
        self,
        stitcher: Stitcher,
        humanizer: Humanizer,
        segmenter: Segmenter,
        measurer: Measurer,
        parameters: Parameters | None = None,
    ) -> None:
        self.stitcher = stitcher
        self.humanizer = humanizer
        self.segmenter = segmenter
        self.measurer = measurer
        self.parameters = parameters if parameters is not None else Parameters()

    def __call__(
        self, structure: Structure, measurement: Measurement, brief: Brief, outline: Outline
    ) -> FinalDraft:
        notes: list[str] = []
        base, base_structure = self._stitched(structure, brief, outline, notes)

        attempts = self.parameters.t_max + 1
        feedback: Sequence[str] = ()
        for number in range(1, attempts + 1):
            try:
                candidate = self.humanizer.humanize(base, brief, feedback)
            except WritingFault as fault:
                notes.append(f"Humanizing attempt {number} of {attempts} failed: {fault}")
                continue
            try:
                final, faults = final_check(
                    candidate,
                    structure,
                    measurement,
                    brief,
                    outline,
                    self.segmenter,
                    self.measurer,
                    self.parameters,
                )
            except ScoringFault as fault:
                notes.append(
                    f"Humanizing attempt {number} of {attempts} could not be measured: {fault}"
                )
                continue
            if not faults and final is not None:
                return FinalDraft(candidate, final, tuple(notes))
            notes.append(
                f"Humanizing attempt {number} of {attempts} failed the final check (FD-4): "
                + "; ".join(faults)
                + "."
            )
            feedback = tuple(faults)

        what = "stitched text" if base_structure is not None else "edited work as it stands"
        notes.append(
            f"No humanized text passed the final check in {attempts} attempt(s); the {what} was "
            "delivered instead (FD-4)."
        )
        return self._deliver_base(
            base, base_structure, structure, measurement, brief, outline, notes
        )

    # ------------------------------------------------------------------ steps

    def _rendered(self, structure: Structure) -> str:
        return self.segmenter.render(structure)

    def _stitched(
        self, structure: Structure, brief: Brief, outline: Outline, notes: list[str]
    ) -> tuple[str, Structure | None]:
        """Stitch, and check the paragraphs and headings (no model).

        Returns the text to humanize and its segmented structure, or the rendered structure and
        ``None`` when the Stitcher failed or broke the paragraphs or headings.
        """
        try:
            stitched = self.stitcher.stitch(structure, brief)
        except WritingFault as fault:
            notes.append(
                f"The Stitcher failed ({fault}); the edited work was written out without stitching."
            )
            return self._rendered(structure), None
        found, faults = structural_faults(stitched, structure, outline, self.segmenter)
        if faults or found is None:
            notes.append(
                "The stitched text did not keep the edited work's paragraphs and headings ("
                + "; ".join(faults)
                + "); the edited work was written out without stitching."
            )
            return self._rendered(structure), None
        return stitched, found

    def _deliver_base(
        self,
        base: str,
        base_structure: Structure | None,
        structure: Structure,
        measurement: Measurement,
        brief: Brief,
        outline: Outline,
        notes: list[str],
    ) -> FinalDraft:
        if base_structure is None:
            # The base is the edited structure written out as it stands: its measurement is the
            # one already taken.
            return FinalDraft(base, measurement, tuple(notes))
        try:
            final = self.measurer.measure(base_structure, brief, outline)
        except ScoringFault as fault:
            notes.append(
                f"The stitched text could not be measured ({fault}); the edited work was "
                "delivered as it stands instead."
            )
            return FinalDraft(self._rendered(structure), measurement, tuple(notes))
        faults = measured_faults(final, measurement, self.parameters)
        if faults:
            notes.append(
                "The stitched text also falls outside the final check's tolerance: "
                + "; ".join(faults)
                + "."
            )
        return FinalDraft(base, final, tuple(notes))
