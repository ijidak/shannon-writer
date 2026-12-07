"""The Segmenter: text in, structure out, and back again (specification ME-1, Sections 4.2, 4.3).

The Segmenter is deterministic (GL-2). It uses no model, no network and no randomness, and it
iterates over nothing whose order could change between runs, so the same text and outline always
give the same structure, byte for byte.

How a text is cut up (ADR 0007 records where this differs from the specification's Definition 1):

- **Paragraphs.** A paragraph is a block of lines separated from the next by a blank line. A
  Markdown heading line (``#`` to ``######``) is always a paragraph on its own, blank line or
  not. Lines wrapped inside a paragraph are joined with one space. A block that begins with a
  list item or an indented line continues the body paragraph above it, as Definition 1 says.
- **The title** is paragraph zero, whether or not it is marked with ``#``.
- **Headings** are the ``#`` lines after the title. In plain text, a paragraph of one line whose
  words are exactly one of the outline's headings is a heading too.
- **Sentences.** A list item is one sentence, marker included (``"- Buy milk."``), so that
  ``render`` can write the list back. Other text is split by ``split_sentences``. A title or a
  heading is one sentence.
- **Sections and identifiers** come from ``Structure.from_texts``: sentences ``s1, s2, ...``,
  paragraphs ``p0, p1, ...``, and each body paragraph in the section of the anchor above it.

``segment`` checks the title and headings against the outline (PL-3, Invariant 3) and raises
``HeadingFault`` naming every problem it finds. It never repairs one.

``render`` writes a structure as Markdown: ``# title``, ``## heading``, prose sentences joined by
a space, each list item on its own line, paragraphs separated by a blank line. For any structure
``segment`` produced, ``segment(render(s), outline) == s``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from shannon_writer.core.errors import HeadingFault
from shannon_writer.core.outline import Outline
from shannon_writer.core.structure import ParagraphKind, Structure

__all__ = ["MarkdownSegmenter", "is_list_item", "split_sentences"]


# ---------------------------------------------------------------------------------- sentences

_TERMINAL = ".!?…"  # . ! ? and the ellipsis character
_CLOSERS = "\"')]}”’»"  # straight quotes, brackets, curly closing quotes, >>
_OPENERS = "\"'([{“‘«*_`"  # what may come before the first letter of a sentence

_CANDIDATE = re.compile("([" + re.escape(_TERMINAL) + "]+)([" + re.escape(_CLOSERS) + r"]*)\s+")

_ALWAYS_JOIN = frozenset(
    """
    mr mrs ms mx dr prof sr jr st mt ft fr rev gen col lt capt cmdr sgt maj gov sen rep hon pres
    vs v cf viz al approx ca e.g i.e eg ie dept univ assn bros
    jan feb mar apr jun jul aug sep sept oct nov dec
    """.split()
)
"""Abbreviations that are never the end of a sentence: titles, Latin, months."""

_DIGIT_JOIN = frozenset(
    "no nos fig figs vol vols p pp eq eqs ch chap sec art ref refs op para ex".split()
)
"""Abbreviations that are not the end of a sentence when a number follows: "No. 5", "p. 12"."""

_DOTTED_CAPITALS = re.compile(r"(?:[A-Z]\.)+[A-Z]")
"""Capitals separated by periods, without the last period: "U.S", "J.R.R"."""


def _is_abbreviation(token: str, next_char: str) -> bool:
    """Say whether the period after ``token`` belongs to an abbreviation, not a sentence end."""
    token = token.lstrip(_OPENERS)
    lowered = token.lower()
    if lowered in _ALWAYS_JOIN:
        return True
    if lowered in _DIGIT_JOIN and next_char.isdigit():
        return True
    if len(token) == 1 and token.isupper() and token != "I":
        return True  # an initial: "John F. Kennedy"
    return bool(_DOTTED_CAPITALS.fullmatch(token))  # "the U.S. Army", "J.R.R. Tolkien"


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences. Whitespace runs become single spaces.

    A sentence ends at ``.``, ``!``, ``?``, ``...`` or ``…``, plus any closing quotes or
    brackets after it, when whitespace follows and the next word starts with a capital letter or
    a digit (after any opening quote or bracket). That one rule keeps decimals and money
    (``$4.50``), web addresses (``example.com/a.b``) and mid-sentence ellipses together, and puts a
    ``?`` or ``!`` inside quotes at the end of its sentence (``He asked, "Why?" Then...``).

    A single period is not a sentence end after an abbreviation that is never final ("Dr.",
    "e.g.", "Jan."), after "No.", "Fig.", "p." and the like when a number follows, after an
    initial ("F."), or after dotted capitals ("U.S."). The cost of the last two is that a
    sentence ending "plan B." or "the U.S." is joined to the next one.
    """
    text = " ".join(text.split())
    sentences: list[str] = []
    start = 0
    for match in _CANDIDATE.finditer(text):
        rest = text[match.end() :].lstrip(_OPENERS)
        if not rest or not (rest[0].isupper() or rest[0].isdigit()):
            continue
        punctuation, closers = match.group(1), match.group(2)
        if punctuation == "." and not closers:
            token_start = text.rfind(" ", start, match.start()) + 1
            token_start = max(token_start, start)
            if _is_abbreviation(text[token_start : match.start()], rest[0]):
                continue
        sentence = text[start : match.end()].strip()
        if sentence:
            sentences.append(sentence)
        start = match.end()
    last = text[start:].strip()
    if last:
        sentences.append(last)
    return sentences


# ---------------------------------------------------------------------------------- lines

_HEADING_LINE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+\S")


def is_list_item(line: str) -> bool:
    """Say whether a line is a list item: ``-``, ``*``, ``+``, ``1.`` or ``1)``, then text."""
    return bool(_LIST_ITEM.match(line))


def _clean(text: str) -> str:
    return " ".join(text.split())


@dataclass
class _Segment:
    """A run of prose lines, or one list item with its indented continuation lines."""

    is_item: bool
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return _clean(" ".join(self.lines))


@dataclass
class _Block:
    """One paragraph as read from the text, before it is classified."""

    heading_line: str | None = None  # the words of a ``#`` line; None for any other block
    segments: list[_Segment] = field(default_factory=list)
    line_count: int = 0

    @property
    def text(self) -> str:
        if self.heading_line is not None:
            return self.heading_line
        return _clean(" ".join(segment.text for segment in self.segments))

    def add(self, line: str, is_item: bool, indented: bool) -> None:
        self.line_count += 1
        last = self.segments[-1] if self.segments else None
        if is_item:
            self.segments.append(_Segment(True, [line]))
        elif last is not None and (indented or not last.is_item):
            last.lines.append(line)  # a wrapped line, or an indented continuation
        else:
            self.segments.append(_Segment(False, [line]))


def _read_blocks(text: str, outline_headings: frozenset[str]) -> list[tuple[_Block, bool]]:
    """Cut the text into blocks. Each comes with whether it is a heading.

    The first block is returned as not a heading; the caller decides what it is.
    """
    blocks: list[_Block] = []
    current: _Block | None = None

    def is_plain_heading(block: _Block) -> bool:
        return (
            block.heading_line is None
            and block.line_count == 1
            and len(block.segments) == 1
            and not block.segments[0].is_item
            and block.text in outline_headings
        )

    def can_continue(block: _Block) -> bool:
        """A list or indented block after a blank line joins this block if it is body text."""
        return block is not blocks[0] and block.heading_line is None and not is_plain_heading(block)

    for raw in text.splitlines():
        if not raw.strip():
            current = None
            continue
        heading = _HEADING_LINE.match(raw)
        if heading:
            blocks.append(_Block(heading_line=_clean(heading.group(1) or "")))
            current = None
            continue
        is_item = is_list_item(raw)
        indented = raw[:1] in (" ", "\t") and not is_item
        if current is None:
            if (is_item or indented) and blocks and can_continue(blocks[-1]):
                current = blocks[-1]
            else:
                current = _Block()
                blocks.append(current)
        current.add(raw.strip(), is_item, indented)

    return [
        (block, index > 0 and (block.heading_line is not None or is_plain_heading(block)))
        for index, block in enumerate(blocks)
    ]


def _body_sentences(block: _Block) -> list[str]:
    sentences: list[str] = []
    for segment in block.segments:
        if segment.is_item:
            sentences.append(segment.text)
        else:
            sentences += split_sentences(segment.text)
    return sentences


# ---------------------------------------------------------------------------------- heading faults


def _quote(text: str, limit: int = 60) -> str:
    return repr(text if len(text) <= limit else text[: limit - 3] + "...")


def _title_fault(first: _Block | None, first_is_heading: bool, title: str) -> str | None:
    if first is None:
        return f"the title {_quote(title)} is missing: the text is empty"
    found = first.text
    if found == title:
        return None
    if first_is_heading:
        return (
            f"the title {_quote(title)} is missing: "
            f"the text starts with the heading {_quote(found)}"
        )
    looks_like_a_title = (
        first.line_count == 1
        and not any(segment.is_item for segment in first.segments)
        and len(split_sentences(found)) == 1
    )
    if first.heading_line is not None or looks_like_a_title:
        return f"the title is {_quote(found)}, but the outline's title is {_quote(title)}"
    return f"the title {_quote(title)} is missing: the text starts with {_quote(found)}"


def _common_subsequence(found: list[str], expected: list[str]) -> list[tuple[int, int]]:
    """The longest common subsequence, as (found index, expected index) pairs. Deterministic."""
    n, m = len(found), len(expected)
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if found[i] == expected[j]:
                table[i][j] = table[i + 1][j + 1] + 1
            else:
                table[i][j] = max(table[i + 1][j], table[i][j + 1])
    pairs: list[tuple[int, int]] = []
    i = j = 0
    while i < n and j < m:
        if found[i] == expected[j]:
            pairs.append((i, j))
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


def heading_faults(found: list[str], expected: list[str]) -> list[str]:
    """One line per difference between the headings found and the outline's, each naming it.

    Headings are matched in order, keeping as many as possible in place. An outline heading that
    is not matched is "out of order" if it appears elsewhere in the text and "missing" if it
    does not. A heading in the text that is left over is "not in the outline", or "repeated" if
    it is an outline heading that appears more than once.
    """
    pairs = _common_subsequence(found, expected)
    matched_found = {i for i, _ in pairs}
    matched_expected = {j for _, j in pairs}
    spare = [i for i in range(len(found)) if i not in matched_found]
    faults: list[str] = []
    for j, heading in enumerate(expected):
        if j in matched_expected:
            continue
        elsewhere = next((i for i in spare if found[i] == heading), None)
        if elsewhere is None:
            after = f"after {_quote(expected[j - 1])}" if j > 0 else "first"
            faults.append(f"the heading {_quote(heading)} is missing; it comes {after}")
        else:
            spare.remove(elsewhere)
            faults.append(
                f"the heading {_quote(heading)} is out of order; "
                f"it is heading {j + 1} of {len(expected)} in the outline"
            )
    for i in spare:
        if found[i] in expected:
            faults.append(f"the heading {_quote(found[i])} is repeated")
        else:
            faults.append(f"the heading {_quote(found[i])} is not in the outline")
    return faults


# ---------------------------------------------------------------------------------- the segmenter


class MarkdownSegmenter:
    """Segments Markdown or plain text into a ``Structure`` and renders one back (ME-1).

    Conforms to ``shannon_writer.core.interfaces.Segmenter``. It holds no state.
    """

    def segment(self, text: str, outline: Outline) -> Structure:
        """Turn Markdown or plain text into an unmeasured structure.

        Raises ``HeadingFault`` listing every fault if the title is missing or differs from the
        outline's, or if the headings are not the outline's headings in the outline's order.
        """
        if not outline.sections:
            raise HeadingFault(("the outline has no title to check the text against",))
        title = _clean(outline.title)
        expected = [_clean(heading) for heading in outline.headings]
        blocks = _read_blocks(text, frozenset(expected))

        first, first_is_heading = (None, False)
        if blocks:
            first = blocks[0][0]
            first_is_heading = (
                first.text != title
                and first.text in expected
                and (first.heading_line is not None or first.line_count == 1)
            )
        faults: list[str] = []
        title_fault = _title_fault(first, first_is_heading, title)
        if title_fault:
            faults.append(title_fault)

        anchors = [block.text for block, is_heading in blocks[1:] if is_heading]
        if first_is_heading and first is not None:
            anchors.insert(0, first.text)
        faults += heading_faults(anchors, expected)
        if faults:
            raise HeadingFault(tuple(faults))

        paragraphs: list[tuple[ParagraphKind, list[str]]] = [(ParagraphKind.TITLE, [title])]
        for block, is_heading in blocks[1:]:
            if is_heading:
                paragraphs.append((ParagraphKind.HEADING, [block.text]))
            else:
                paragraphs.append((ParagraphKind.BODY, _body_sentences(block)))
        return Structure.from_texts(paragraphs)

    def render(self, structure: Structure) -> str:
        """Write a structure out as Markdown. Segmenting the result gives the same structure.

        That holds exactly for anything ``segment`` produced. After editing, sentence
        identifiers are renumbered on the way back in, and two cases cannot be written so that
        they read back the same: a body paragraph that starts with a list item directly after
        another body paragraph (Definition 1 makes it continue that paragraph), and a joined
        paragraph whose sentences, side by side, split differently.
        """
        blocks: list[str] = []
        for paragraph in structure.paragraphs:
            texts = [sentence.text for sentence in structure.sentences_of(paragraph)]
            if paragraph.kind is ParagraphKind.TITLE:
                blocks.append("# " + " ".join(texts))
            elif paragraph.kind is ParagraphKind.HEADING:
                blocks.append("## " + " ".join(texts))
            else:
                lines: list[str] = []
                prose: list[str] = []
                for text in texts:
                    if is_list_item(text):
                        if prose:
                            lines.append(" ".join(prose))
                            prose = []
                        lines.append(text)
                    else:
                        prose.append(text)
                if prose:
                    lines.append(" ".join(prose))
                blocks.append("\n".join(lines))
        return "\n\n".join(blocks) + "\n" if blocks else ""
