"""The structure: the work under edit, as sentences and paragraphs.

Specification, Sections 4.2 and 4.3. A ``Structure`` is two ordered sequences. The *sentence
sequence* runs from the first sentence of the work to the last. The *paragraph sequence* runs
from the title to the last paragraph, and each paragraph points at its slice of the sentence
sequence (``start`` up to, not including, ``stop``).

A structure never changes. Each of the four editing operations returns a new structure and
leaves the old one as it was, which is what makes a reshuffle atomic (IF-2) and lets a pass
record keep "the structure before" without copying it.

Scores live on the structure they were given to. A sentence carries its ``UtilityScore`` once
measured, and a paragraph carries its disjointedness. The scores of a sentence travel with it
through the editing operations, because the later steps of a reshuffle read them. A paragraph's
disjointedness describes its link from the paragraph before it, so every editing operation
clears it on every paragraph except the title, whose disjointedness is always 1.

Identifiers are stable. A sentence keeps its identifier for the whole run. A paragraph keeps
its identifier while it is moved or loses a sentence. Dividing paragraph ``p4`` gives ``p4.1``
and ``p4.2``; joining ``p3`` and ``p4`` gives ``p3+p4``.

A paragraph may be *fixed*: marked to stay the last paragraph of the work (ADR 0023). A fixed
paragraph is never moved, divided or joined, and nothing is ever put after it; it can still lose
a sentence. No structure has one unless ``with_last_paragraph_fixed`` was called, and a structure
with none is, in every method and in its JSON, exactly what it was before the mark existed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Self

from shannon_writer.core.jsonio import JsonRecord, as_tuples

if TYPE_CHECKING:
    from shannon_writer.core.outline import Metric, Outline


class StructureError(ValueError):
    """An editing operation was asked for something the specification does not allow."""


class ParagraphKind(StrEnum):
    """The kind of a paragraph (Definition 1). Titles and headings are anchors."""

    TITLE = "title"
    HEADING = "heading"
    BODY = "body"


class Reason(StrEnum):
    """Why a sentence got its utility score (ME-3).

    ``SIGNAL`` goes with a utility above zero. The other three go with a utility of zero or
    less, which makes the sentence noise.
    """

    SIGNAL = "signal"
    """The sentence gives the reader something new toward their goal."""
    IRRELEVANT = "irrelevant"
    """The sentence gives the reader nothing toward their goal."""
    REPEATS = "repeats"
    """The sentence repeats an earlier sentence, which the score names."""
    KNOWN = "known"
    """The reader already knew this before reading the work. Not in the specification: ADR 0002."""


@dataclass(frozen=True)
class UtilityScore(JsonRecord):
    """The Utility Scorer's answer for one sentence (the Utility response of Table 4)."""

    utility: float
    """The score on the metric's scale. Above zero is signal; zero or less is noise."""
    reason: Reason
    repeats: str | None = None
    """The identifier of the earlier sentence this one repeats; set only for ``REPEATS``."""
    key_points: tuple[str, ...] = ()
    """The identifiers of the outline's key points that the sentence conveys (ME-4)."""

    def __post_init__(self) -> None:
        as_tuples(self, "key_points")

    @property
    def is_signal(self) -> bool:
        """A sentence is signal when its utility is above zero."""
        return self.utility > 0

    def problems(
        self,
        metric: Metric | None = None,
        earlier_sentences: Collection[str] | None = None,
        key_points: Collection[str] | None = None,
    ) -> list[str]:
        """Return one line per reason to reject this score (IF-1); empty means it is valid.

        Always checked: the reason agrees with the sign of the score, and ``repeats`` is set
        exactly when the reason is ``REPEATS``. Checked when given: the score is on the
        ``metric``'s scale, the repeated sentence is one of ``earlier_sentences``, and every
        key point named is one of ``key_points``.
        """
        found: list[str] = []
        if self.is_signal != (self.reason is Reason.SIGNAL):
            found.append(f"reason '{self.reason}' contradicts a utility of {self.utility}")
        if (self.reason is Reason.REPEATS) != (self.repeats is not None):
            found.append("'repeats' must name a sentence exactly when the reason is 'repeats'")
        if metric is not None and not metric.on_scale(self.utility):
            found.append(f"utility {self.utility} is not on the metric's scale")
        if (
            earlier_sentences is not None
            and self.repeats is not None
            and self.repeats not in earlier_sentences
        ):
            found.append(f"repeats {self.repeats}, which is not an earlier sentence")
        if key_points is not None:
            for point in self.key_points:
                if point not in key_points:
                    found.append(f"names key point {point}, which is not in the outline")
        return found

    def to_dict(self) -> dict[str, Any]:
        return {
            "utility": self.utility,
            "reason": self.reason.value,
            "repeats": self.repeats,
            "key_points": list(self.key_points),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            utility=data["utility"],
            reason=Reason(data["reason"]),
            repeats=data.get("repeats"),
            key_points=tuple(data.get("key_points", ())),
        )


@dataclass(frozen=True)
class Sentence(JsonRecord):
    """One sentence: a stable identifier, its text, and its score once measured."""

    id: str
    text: str
    score: UtilityScore | None = None

    @property
    def utility(self) -> float | None:
        """The utility, or ``None`` before the sentence is measured."""
        return None if self.score is None else self.score.utility

    @property
    def reason(self) -> Reason | None:
        """The reason for the score, or ``None`` before the sentence is measured."""
        return None if self.score is None else self.score.reason

    @property
    def repeats(self) -> str | None:
        """The identifier of the earlier sentence this one repeats, if that is its reason."""
        return None if self.score is None else self.score.repeats

    @property
    def key_points(self) -> tuple[str, ...]:
        """The key points the sentence conveys; empty before it is measured."""
        return () if self.score is None else self.score.key_points

    @property
    def is_signal(self) -> bool:
        """Measured, with a utility above zero."""
        return self.score is not None and self.score.utility > 0

    @property
    def is_noise(self) -> bool:
        """Measured, with a utility of zero or less."""
        return self.score is not None and self.score.utility <= 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "score": None if self.score is None else self.score.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        score = data.get("score")
        return cls(
            id=data["id"],
            text=data["text"],
            score=None if score is None else UtilityScore.from_dict(score),
        )


@dataclass(frozen=True)
class Paragraph(JsonRecord):
    """One paragraph: an identifier, a kind, its section and its slice of the sentences.

    ``section`` is an index into the outline's sections: 0 for the title and the body
    paragraphs of the opening, ``j`` for the j-th heading and the body paragraphs under it.
    ``start`` is the index of the paragraph's first sentence in ``Structure.sentences`` and
    ``stop`` is one past its last. ``disjointedness`` is the paragraph's score after the
    paragraph before it, between 0 and 1, or ``None`` until measured. ``fixed`` marks the one
    body paragraph that must stay the last paragraph of the work (ADR 0023); it is written to
    JSON only when it is true.
    """

    id: str
    kind: ParagraphKind
    section: int
    start: int
    stop: int
    disjointedness: float | None = None
    fixed: bool = False

    @property
    def slice(self) -> slice:
        """The paragraph's slice, ready to index with: ``structure.sentences[p.slice]``."""
        return slice(self.start, self.stop)

    @property
    def size(self) -> int:
        """The number of sentences in the paragraph."""
        return self.stop - self.start

    @property
    def is_anchor(self) -> bool:
        """A title or a heading (Definition 4)."""
        return self.kind is not ParagraphKind.BODY

    @property
    def is_body(self) -> bool:
        return self.kind is ParagraphKind.BODY

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind.value,
            "section": self.section,
            "start": self.start,
            "stop": self.stop,
            "disjointedness": self.disjointedness,
        }
        if self.fixed:  # absent otherwise, so a record that fixes nothing is unchanged
            data["fixed"] = True
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            id=data["id"],
            kind=ParagraphKind(data["kind"]),
            section=data["section"],
            start=data["start"],
            stop=data["stop"],
            disjointedness=data.get("disjointedness"),
            fixed=bool(data.get("fixed", False)),
        )


def split_ids(paragraph_id: str) -> tuple[str, str]:
    """The identifiers of the two parts made by dividing a paragraph."""
    return f"{paragraph_id}.1", f"{paragraph_id}.2"


def merged_id(first_id: str, second_id: str) -> str:
    """The identifier of the paragraph made by joining two paragraphs."""
    return f"{first_id}+{second_id}"


_Block = tuple[Paragraph, tuple[Sentence, ...]]


@dataclass(frozen=True)
class Structure(JsonRecord):
    """The work under edit: its sentences in reading order, and its paragraphs in reading order.

    ``==`` compares everything, scores and the fixed mark included. To ask whether two
    structures are the same arrangement of the same sentences, whatever their scores, use
    ``same_as`` or compare ``stable_hash()``; that is the test the edit loop uses (LP-3).
    """

    sentences: tuple[Sentence, ...]
    paragraphs: tuple[Paragraph, ...]

    def __post_init__(self) -> None:
        as_tuples(self, "sentences", "paragraphs")

    # ------------------------------------------------------------------ building

    @classmethod
    def from_texts(cls, paragraphs: Iterable[tuple[ParagraphKind | str, Sequence[str]]]) -> Self:
        """Build an unmeasured structure from paragraphs given as ``(kind, sentence texts)``.

        Sentences are numbered ``s1``, ``s2``, ... and paragraphs ``p0``, ``p1``, ..., as in
        the specification. Sections are counted from the anchors: the title starts section 0
        and each heading starts the next. The title's disjointedness is set to 1.
        """
        sentences: list[Sentence] = []
        built: list[Paragraph] = []
        section = 0
        for index, (kind, texts) in enumerate(paragraphs):
            kind = ParagraphKind(kind)
            if kind is ParagraphKind.HEADING:
                section += 1
            start = len(sentences)
            sentences += [Sentence(f"s{start + n + 1}", text) for n, text in enumerate(texts)]
            title = kind is ParagraphKind.TITLE
            built.append(
                Paragraph(f"p{index}", kind, section, start, len(sentences), 1.0 if title else None)
            )
        return cls(tuple(sentences), tuple(built))

    # ------------------------------------------------------------------ looking things up

    def sentence(self, sentence_id: str) -> Sentence:
        """Return the sentence with this identifier. Raises ``KeyError``."""
        for sentence in self.sentences:
            if sentence.id == sentence_id:
                return sentence
        raise KeyError(sentence_id)

    def paragraph(self, paragraph_id: str) -> Paragraph:
        """Return the paragraph with this identifier. Raises ``KeyError``."""
        for paragraph in self.paragraphs:
            if paragraph.id == paragraph_id:
                return paragraph
        raise KeyError(paragraph_id)

    def paragraph_of(self, sentence_id: str) -> Paragraph:
        """Return the paragraph that holds a sentence. Raises ``KeyError``."""
        for paragraph in self.paragraphs:
            if any(s.id == sentence_id for s in self.sentences[paragraph.slice]):
                return paragraph
        raise KeyError(sentence_id)

    def sentences_of(self, paragraph: Paragraph | str) -> tuple[Sentence, ...]:
        """Return a paragraph's sentences in order. Takes the paragraph or its identifier."""
        if isinstance(paragraph, str):
            paragraph = self.paragraph(paragraph)
        return self.sentences[paragraph.slice]

    def text_of(self, paragraph: Paragraph | str) -> str:
        """Return a paragraph's text: its sentences joined by single spaces.

        This is the text of the window a Disjointedness Scorer is given for the paragraph.
        """
        return " ".join(sentence.text for sentence in self.sentences_of(paragraph))

    @property
    def body_paragraphs(self) -> tuple[Paragraph, ...]:
        """The body paragraphs, in reading order."""
        return tuple(p for p in self.paragraphs if p.is_body)

    @property
    def body_sentences(self) -> tuple[Sentence, ...]:
        """The sentences of the body paragraphs, in reading order."""
        return tuple(s for p in self.paragraphs if p.is_body for s in self.sentences[p.slice])

    @property
    def anchors(self) -> tuple[Paragraph, ...]:
        """The title and the headings, in reading order. ``anchors[j]`` starts section ``j``."""
        return tuple(p for p in self.paragraphs if p.is_anchor)

    def section_body(self, section: int) -> tuple[Paragraph, ...]:
        """The body paragraphs of one section, in reading order."""
        return tuple(p for p in self.paragraphs if p.is_body and p.section == section)

    @property
    def fixed_paragraph(self) -> Paragraph | None:
        """The paragraph fixed in last place (ADR 0023), or ``None`` when nothing is fixed."""
        return next((p for p in self.paragraphs if p.fixed), None)

    def with_last_paragraph_fixed(self) -> Self:
        """Return a copy whose last paragraph is fixed: it stays the last paragraph of the work.

        The four operations then refuse to move it, divide it or join it, and refuse to put
        another paragraph after it; removing a sentence from it is still allowed (ADR 0023).
        Raises ``StructureError`` if the last paragraph is a title or a heading, or if a
        paragraph is already fixed.
        """
        if self.fixed_paragraph is not None:
            raise StructureError(f"paragraph {self.fixed_paragraph.id} is already fixed")
        if not self.paragraphs or not self.paragraphs[-1].is_body:
            raise StructureError(
                "the work does not end with a body paragraph, so there is none to fix in last place"
            )
        last = replace(self.paragraphs[-1], fixed=True)
        return replace(self, paragraphs=(*self.paragraphs[:-1], last))

    @property
    def is_measured(self) -> bool:
        """Every sentence has a utility score and every paragraph has a disjointedness."""
        return all(s.score is not None for s in self.sentences) and all(
            p.disjointedness is not None for p in self.paragraphs
        )

    # ------------------------------------------------------------------ scores

    def with_scores(
        self,
        utility: Mapping[str, UtilityScore] | None = None,
        disjointedness: Mapping[str, float] | None = None,
    ) -> Self:
        """Return a copy with scores attached; the structure itself is not changed (ME-7).

        ``utility`` maps sentence identifiers to scores and ``disjointedness`` maps paragraph
        identifiers to scores. Anything not named keeps the score it had. An identifier that is
        not in the structure raises ``StructureError``.
        """
        utility = utility or {}
        disjointedness = disjointedness or {}
        unknown = sorted(set(utility) - {s.id for s in self.sentences}) + sorted(
            set(disjointedness) - {p.id for p in self.paragraphs}
        )
        if unknown:
            raise StructureError(f"scores given for unknown identifier(s): {', '.join(unknown)}")
        return replace(
            self,
            sentences=tuple(
                replace(s, score=utility[s.id]) if s.id in utility else s for s in self.sentences
            ),
            paragraphs=tuple(
                replace(p, disjointedness=disjointedness[p.id]) if p.id in disjointedness else p
                for p in self.paragraphs
            ),
        )

    def without_scores(self) -> Self:
        """Return a copy with every score removed. The title keeps its disjointedness of 1."""
        return replace(
            self,
            sentences=tuple(replace(s, score=None) for s in self.sentences),
            paragraphs=tuple(
                replace(p, disjointedness=1.0 if p.kind is ParagraphKind.TITLE else None)
                for p in self.paragraphs
            ),
        )

    # ------------------------------------------------------------------ the four operations

    def move_paragraph(self, paragraph_id: str, position: int) -> Self:
        """Move a body paragraph within its section.

        ``position`` is the place the paragraph ends up in, counted from 0 among the body
        paragraphs of its section. To put a section in the order ``ids``, call
        ``move_paragraph(pid, i)`` for each ``i, pid`` of ``enumerate(ids)``. Returns this same
        structure if the paragraph is already there. A fixed paragraph is never moved, and no
        paragraph is moved to the place after it.
        """
        blocks = self._blocks()
        index = self._index_of(blocks, paragraph_id)
        paragraph = self._require_free(self._require_body(blocks[index][0], "moved"), "moved")
        siblings = [
            i for i, (p, _) in enumerate(blocks) if p.is_body and p.section == paragraph.section
        ]
        if siblings != list(range(siblings[0], siblings[0] + len(siblings))):
            raise StructureError(f"the body paragraphs of section {paragraph.section} are split up")
        if not 0 <= position < len(siblings):
            raise StructureError(
                f"position {position} is outside section {paragraph.section}, "
                f"which has {len(siblings)} body paragraph(s)"
            )
        target = siblings[0] + position
        if blocks[target][0].fixed:
            raise StructureError(
                f"position {position} is the place of paragraph {blocks[target][0].id}, "
                "which is fixed in last place"
            )
        if target == index:
            return self
        block = blocks.pop(index)
        blocks.insert(target, block)
        return self._from_blocks(blocks)

    def remove_sentence(self, sentence_id: str) -> Self:
        """Remove one sentence from a body paragraph.

        If it was the paragraph's only sentence the paragraph is removed with it, so that no
        paragraph is ever left empty (Invariant 1).
        """
        blocks = self._blocks()
        for index, (paragraph, sentences) in enumerate(blocks):
            if any(s.id == sentence_id for s in sentences):
                self._require_body(paragraph, "pruned")
                kept = tuple(s for s in sentences if s.id != sentence_id)
                blocks[index : index + 1] = [(paragraph, kept)] if kept else []
                return self._from_blocks(blocks)
        raise StructureError(f"there is no sentence {sentence_id}")

    def split_paragraph(self, paragraph_id: str, after: str) -> Self:
        """Divide a body paragraph in two at the boundary after the sentence ``after``.

        The parts take the identifiers ``split_ids(paragraph_id)``: ``<id>.1`` and ``<id>.2``.
        """
        blocks = self._blocks()
        index = self._index_of(blocks, paragraph_id)
        paragraph, sentences = blocks[index]
        self._require_free(self._require_body(paragraph, "divided"), "divided")
        ids = [s.id for s in sentences]
        if after not in ids:
            raise StructureError(f"sentence {after} is not in paragraph {paragraph_id}")
        cut = ids.index(after) + 1
        if cut == len(sentences):
            raise StructureError(
                f"sentence {after} is the last of paragraph {paragraph_id}; "
                "there is no boundary after it"
            )
        first_id, second_id = split_ids(paragraph_id)
        self._require_new(first_id, second_id)
        blocks[index : index + 1] = [
            (replace(paragraph, id=first_id), sentences[:cut]),
            (replace(paragraph, id=second_id), sentences[cut:]),
        ]
        return self._from_blocks(blocks)

    def merge_paragraphs(self, first_id: str, second_id: str) -> Self:
        """Join two adjacent body paragraphs of one section, given in reading order.

        The joined paragraph takes the identifier ``merged_id(first_id, second_id)``:
        ``<first>+<second>``.
        """
        blocks = self._blocks()
        index = self._index_of(blocks, first_id)
        first, first_sentences = blocks[index]
        self._require_free(self._require_body(first, "merged"), "merged")
        if index + 1 == len(blocks) or blocks[index + 1][0].id != second_id:
            self._index_of(blocks, second_id)  # raises if there is no such paragraph
            raise StructureError(f"paragraph {second_id} does not directly follow {first_id}")
        second, second_sentences = blocks[index + 1]
        self._require_free(self._require_body(second, "merged"), "merged")
        if first.section != second.section:
            raise StructureError(f"paragraphs {first_id} and {second_id} are in different sections")
        new_id = merged_id(first_id, second_id)
        self._require_new(new_id)
        joined = (replace(first, id=new_id), first_sentences + second_sentences)
        blocks[index : index + 2] = [joined]
        return self._from_blocks(blocks)

    # ------------------------------------------------------------------ redraft

    def insert_paragraph(
        self, after: str, paragraph_id: str, sentences: Sequence[Sentence]
    ) -> Self:
        """Insert a new body paragraph directly after the paragraph ``after``, in its section.

        This is not one of the four reshuffle operations. It is how redrafted text enters the
        work (Table 5: "redraft that key point and insert it in its section"). The caller
        supplies the identifiers, which must be new to the whole run, not only to this
        structure, because sentences that were removed earlier keep their identifiers. Nothing
        can be inserted after a fixed paragraph.
        """
        if not sentences:
            raise StructureError("a new paragraph needs at least one sentence")
        blocks = self._blocks()
        index = self._index_of(blocks, after)
        if blocks[index][0].fixed:
            raise StructureError(
                f"paragraph {after} is fixed in last place; nothing can be inserted after it"
            )
        self._require_new(paragraph_id)
        new_ids = [s.id for s in sentences]
        taken = {s.id for s in self.sentences}
        if len(set(new_ids)) != len(new_ids) or taken & set(new_ids):
            raise StructureError("the new sentences need identifiers that are not already in use")
        paragraph = Paragraph(paragraph_id, ParagraphKind.BODY, blocks[index][0].section, 0, 0)
        blocks.insert(index + 1, (paragraph, tuple(sentences)))
        return self._from_blocks(blocks)

    # ------------------------------------------------------------------ invariants

    def check_invariants(
        self, outline: Outline | None = None, original: Structure | None = None
    ) -> list[str]:
        """Return one line per broken invariant (Section 4.3); an empty list means all hold.

        Invariants 1 and 2 are always checked in full, along with what Invariants 3 and 4 say
        about the structure on its own: every anchor is one sentence, and sections are numbered
        from the anchors. Give the ``outline`` to check that the headings are the outline's, in
        order (Invariant 3). Give ``original``, the structure as it was first segmented (or as
        it was after the latest redraft), to check that every sentence is still in the section
        it was drafted in (Invariant 4) and still has its first text (Invariant 5). If a
        paragraph is fixed, it must be the only one, a body paragraph, and the last paragraph
        (ADR 0023).
        """
        found: list[str] = []
        found += self._duplicate_ids()
        found += self._fixed_faults()

        # Invariant 1: the slices are non-empty, in order, and cover every sentence once.
        position = 0
        for paragraph in self.paragraphs:
            if paragraph.start != position:
                found.append(
                    f"Invariant 1 (Partition): paragraph {paragraph.id} starts at sentence "
                    f"{paragraph.start}, expected {position}"
                )
            if paragraph.stop <= paragraph.start:
                found.append(f"Invariant 1 (Partition): paragraph {paragraph.id} is empty")
            position = max(position, paragraph.stop)
        if position != len(self.sentences):
            found.append(
                f"Invariant 1 (Partition): the paragraphs cover {position} sentence(s) "
                f"of {len(self.sentences)}"
            )

        # Invariant 2: the first paragraph is the title, one sentence, disjointedness 1.
        titles = [p for p in self.paragraphs if p.kind is ParagraphKind.TITLE]
        if not self.paragraphs or self.paragraphs[0].kind is not ParagraphKind.TITLE:
            found.append("Invariant 2 (Title): the first paragraph is not the title")
        if len(titles) > 1:
            found.append("Invariant 2 (Title): there is more than one title")
        for title in titles:
            if title.size != 1:
                found.append(f"Invariant 2 (Title): the title has {title.size} sentences, not 1")
            if title.disjointedness != 1:
                found.append(
                    f"Invariant 2 (Title): the title's disjointedness is "
                    f"{title.disjointedness}, not 1"
                )

        # Invariant 3: the headings are the outline's, in order, one sentence each.
        headings = [p for p in self.paragraphs if p.kind is ParagraphKind.HEADING]
        for heading in headings:
            if heading.size != 1:
                found.append(
                    f"Invariant 3 (Anchors): heading {heading.id} has {heading.size} "
                    "sentences, not 1"
                )
        if outline is not None:
            texts = tuple(self.text_of(heading) for heading in headings)
            if texts != outline.headings:
                found.append(
                    f"Invariant 3 (Anchors): the headings are {list(texts)}, "
                    f"but the outline has {list(outline.headings)}"
                )

        # Invariant 4: every paragraph is in the section its anchor starts.
        section = 0
        for paragraph in self.paragraphs:
            if paragraph.kind is ParagraphKind.HEADING:
                section += 1
            if paragraph.section != section:
                found.append(
                    f"Invariant 4 (Sections): paragraph {paragraph.id} is marked section "
                    f"{paragraph.section} but sits in section {section}"
                )

        if original is not None:
            first = {s.id: s for s in original.sentences}
            drafted_in = {
                s.id: p.section for p in original.paragraphs for s in original.sentences[p.slice]
            }
            for paragraph in self.paragraphs:
                for sentence in self.sentences[paragraph.start : paragraph.stop]:
                    if sentence.id not in first:
                        found.append(
                            f"Invariant 5 (Provenance): sentence {sentence.id} was not in "
                            "the original structure"
                        )
                        continue
                    if sentence.text != first[sentence.id].text:
                        found.append(
                            f"Invariant 5 (Provenance): the text of sentence {sentence.id} "
                            "has changed"
                        )
                    if drafted_in[sentence.id] != paragraph.section:
                        found.append(
                            f"Invariant 4 (Sections): sentence {sentence.id} was drafted in "
                            f"section {drafted_in[sentence.id]} and is now in section "
                            f"{paragraph.section}"
                        )
        return found

    def _fixed_faults(self) -> list[str]:
        """What is wrong with the fixed mark; empty when nothing is fixed (ADR 0023)."""
        fixed = [p for p in self.paragraphs if p.fixed]
        if not fixed:
            return []
        found: list[str] = []
        if len(fixed) > 1:
            found.append(
                "Fixed paragraph: more than one paragraph is fixed: "
                + ", ".join(p.id for p in fixed)
            )
        for paragraph in fixed:
            if not paragraph.is_body:
                found.append(
                    f"Fixed paragraph: {paragraph.id} is a {paragraph.kind}, not a body paragraph"
                )
        if not self.paragraphs[-1].fixed:
            found.append(
                f"Fixed paragraph: {fixed[-1].id} is fixed in last place, but the last "
                f"paragraph is {self.paragraphs[-1].id}"
            )
        return found

    def _duplicate_ids(self) -> list[str]:
        found: list[str] = []
        for what, ids in (
            ("sentence", [s.id for s in self.sentences]),
            ("paragraph", [p.id for p in self.paragraphs]),
        ):
            repeated = sorted({i for i in ids if ids.count(i) > 1})
            if repeated:
                found.append(f"Identifiers: {what} identifier(s) used twice: {', '.join(repeated)}")
        return found

    # ------------------------------------------------------------------ equality and hash

    def _arrangement(self) -> list[list[Any]]:
        """The structure without scores or paragraph identifiers: what ``same_as`` compares."""
        return [
            [p.kind.value, p.section, [[s.id, s.text] for s in self.sentences[p.slice]]]
            for p in self.paragraphs
        ]

    def same_as(self, other: Structure) -> bool:
        """Say whether ``other`` is the same arrangement of the same sentences.

        Two structures are the same when they have the same paragraphs in the same order, each
        of the same kind, in the same section, holding the same sentences (identifier and text)
        in the same order. Scores are ignored, because a second measurement of an unchanged
        work may score it differently. Paragraph identifiers are ignored, because dividing a
        paragraph and joining the parts again gives the same work under a new identifier. The
        fixed mark is ignored: it says how the work may be edited, not what the work is.
        """
        return self._arrangement() == other._arrangement()

    def stable_hash(self) -> str:
        """Return a hash that is equal for two structures exactly when ``same_as`` is true.

        It is a SHA-256 digest in hexadecimal. It is the same in every process and on every
        machine, so it can be written to the run record and compared later (LP-3).
        """
        canonical = json.dumps(self._arrangement(), ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------ JSON

    def to_dict(self) -> dict[str, Any]:
        return {
            "sentences": [sentence.to_dict() for sentence in self.sentences],
            "paragraphs": [paragraph.to_dict() for paragraph in self.paragraphs],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            sentences=tuple(Sentence.from_dict(s) for s in data["sentences"]),
            paragraphs=tuple(Paragraph.from_dict(p) for p in data["paragraphs"]),
        )

    # ------------------------------------------------------------------ internals

    def _blocks(self) -> list[_Block]:
        """Each paragraph with its sentences. Editing works on this list, then rebuilds."""
        position = 0
        for paragraph in self.paragraphs:
            if paragraph.start != position or paragraph.stop <= paragraph.start:
                raise StructureError("the structure breaks Invariant 1 and cannot be edited")
            position = paragraph.stop
        if position != len(self.sentences):
            raise StructureError("the structure breaks Invariant 1 and cannot be edited")
        return [(p, self.sentences[p.slice]) for p in self.paragraphs]

    @classmethod
    def _from_blocks(cls, blocks: Sequence[_Block]) -> Self:
        """Rebuild a structure from edited blocks: new slices, and paragraph links cleared."""
        sentences: list[Sentence] = []
        paragraphs: list[Paragraph] = []
        for paragraph, block in blocks:
            start = len(sentences)
            sentences += block
            link = paragraph.disjointedness if paragraph.kind is ParagraphKind.TITLE else None
            paragraphs.append(
                replace(paragraph, start=start, stop=len(sentences), disjointedness=link)
            )
        return cls(tuple(sentences), tuple(paragraphs))

    @staticmethod
    def _index_of(blocks: Sequence[_Block], paragraph_id: str) -> int:
        for index, (paragraph, _) in enumerate(blocks):
            if paragraph.id == paragraph_id:
                return index
        raise StructureError(f"there is no paragraph {paragraph_id}")

    @staticmethod
    def _require_body(paragraph: Paragraph, verb: str) -> Paragraph:
        if not paragraph.is_body:
            raise StructureError(
                f"paragraph {paragraph.id} is a {paragraph.kind}; "
                f"titles and headings are never {verb} (RS-5)"
            )
        return paragraph

    @staticmethod
    def _require_free(paragraph: Paragraph, verb: str) -> Paragraph:
        if paragraph.fixed:
            raise StructureError(
                f"paragraph {paragraph.id} is fixed in last place and is never {verb} (ADR 0023)"
            )
        return paragraph

    def _require_new(self, *paragraph_ids: str) -> None:
        taken = {p.id for p in self.paragraphs}
        for paragraph_id in paragraph_ids:
            if paragraph_id in taken:
                raise StructureError(f"paragraph identifier {paragraph_id} is already in use")
