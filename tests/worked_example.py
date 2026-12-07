"""The specification's worked example (Section 9.2) as shared types, for tests to build on.

The scores are the invented ones of ``system-design/worked-example.py``: the utilities of
Table 7 and the pair scores of Table 8. The sentence texts are made up. Import this module from
a test with ``import worked_example``.

The draft has a title, two headings (``h1``, ``h2``) and seven body paragraphs, ``A`` to ``G``.
Section 1 holds ``A`` to ``E`` and section 2 holds ``F`` and ``G``. Sentence ``B3`` is the third
sentence of paragraph ``B``.
"""

from shannon_writer.core import (
    ILLUSTRATIVE_SCALE,
    KeyPoint,
    Metric,
    Outline,
    OutlineSection,
    PairTable,
    Paragraph,
    ParagraphKind,
    Parameters,
    Reason,
    Sentence,
    Structure,
    UtilityScore,
)

TITLE = "Stop paying to pay your suppliers"
HEADINGS = ("Where the money goes", "What it costs to fix")

# Table 7: the utility of each sentence of each body paragraph, in draft order.
UTILITIES = {
    "A": [2, -1, 1],
    "B": [3, 2, 2, 3, 1],
    "C": [-1, 1],
    "D": [1],
    "E": [2, 2, -1],
    "F": [2, 1, 2],
    "G": [-1, 2, 2],
}
SECTION = {"A": 1, "B": 1, "C": 1, "D": 1, "E": 1, "F": 2, "G": 2}

# The disjointedness of each paragraph after the one before it, in draft order.
DRAFT_LINKS = {
    "title": 1.0,
    "h1": 0.5,
    "A": 0.3,
    "B": 0.7,
    "C": 0.8,
    "D": 0.2,
    "E": 0.6,
    "h2": 0.4,
    "F": 0.3,
    "G": 0.3,
}

# Table 8: D(a -> b) for section 1. The two extra links of section 2 are invented here; the
# specification only says that section is already in its better order.
PAIRS = {
    "h1": {"A": 0.3, "B": 0.7, "C": 0.4, "D": 0.5, "E": 0.8},
    "A": {"B": 0.7, "C": 0.3, "D": 0.5, "E": 0.7, "h2": 0.9},
    "B": {"A": 0.8, "C": 0.8, "D": 0.8, "E": 0.3, "h2": 0.7},
    "C": {"A": 0.5, "B": 0.6, "D": 0.2, "E": 0.7, "h2": 0.9},
    "D": {"A": 0.6, "B": 0.4, "C": 0.4, "E": 0.6, "h2": 0.8},
    "E": {"A": 0.9, "B": 0.7, "C": 0.9, "D": 0.9, "h2": 0.4},
    "h2": {"F": 0.3, "G": 0.6},
    "F": {"G": 0.3},
    "G": {"F": 0.7},
}

# Which sentence conveys which key point of the outline below.
CONVEYS = {"A1": "k1", "C2": "k2", "D1": "k3", "B1": "k4", "E1": "k5", "F1": "k6", "G2": "k7"}

# The one noise sentence that repeats an earlier one; the other three are irrelevant.
REPEATS = {"G1": "F1"}

BEST_ORDER = ("A", "C", "D", "B", "E")


def _score(sentence_id: str, utility: float) -> UtilityScore:
    if utility > 0:
        points = (CONVEYS[sentence_id],) if sentence_id in CONVEYS else ()
        return UtilityScore(utility, Reason.SIGNAL, key_points=points)
    if sentence_id in REPEATS:
        return UtilityScore(utility, Reason.REPEATS, repeats=REPEATS[sentence_id])
    return UtilityScore(utility, Reason.IRRELEVANT)


def structure(measured: bool = True) -> Structure:
    """The draft of the worked example; with the scores of its first measurement by default."""
    sentences: list[Sentence] = []
    paragraphs: list[Paragraph] = []

    def add(paragraph_id: str, kind: ParagraphKind, section: int, new: list[Sentence]) -> None:
        start = len(sentences)
        sentences.extend(new)
        link = DRAFT_LINKS[paragraph_id] if measured or kind is ParagraphKind.TITLE else None
        paragraphs.append(Paragraph(paragraph_id, kind, section, start, len(sentences), link))

    def anchor(sentence_id: str, text: str) -> list[Sentence]:
        score = UtilityScore(1, Reason.SIGNAL) if measured else None
        return [Sentence(sentence_id, text, score)]

    def body(letter: str) -> list[Sentence]:
        made: list[Sentence] = []
        for number, utility in enumerate(UTILITIES[letter], start=1):
            sentence_id = f"{letter}{number}"
            score = _score(sentence_id, utility) if measured else None
            made.append(Sentence(sentence_id, f"Sentence {number} of paragraph {letter}.", score))
        return made

    add("title", ParagraphKind.TITLE, 0, anchor("t", TITLE))
    add("h1", ParagraphKind.HEADING, 1, anchor("h1s", HEADINGS[0]))
    for letter in "ABCDE":
        add(letter, ParagraphKind.BODY, 1, body(letter))
    add("h2", ParagraphKind.HEADING, 2, anchor("h2s", HEADINGS[1]))
    for letter in "FG":
        add(letter, ParagraphKind.BODY, 2, body(letter))
    return Structure(tuple(sentences), tuple(paragraphs))


def pair_table() -> PairTable:
    """Every link the reorder step may create in the draft."""
    return PairTable({(a, b): value for a, row in PAIRS.items() for b, value in row.items()})


def outline() -> Outline:
    """An outline the draft covers: seven key points under the two headings."""
    metric = Metric("Shows the reader how the service saves money.", ILLUSTRATIVE_SCALE, "m1")
    return Outline(
        metric,
        (
            OutlineSection(TITLE, "The service pays for itself.", (), 20),
            OutlineSection(
                HEADINGS[0],
                "Paying suppliers by hand costs more than it seems.",
                (
                    KeyPoint("k1", "The cost of late fees", 3),
                    KeyPoint("k2", "The cost of manual entry", 2),
                    KeyPoint("k3", "The cost of rework", 2),
                    KeyPoint("k4", "How the service removes each", 3),
                    KeyPoint("k5", "The total saving", 3),
                ),
                260,
            ),
            OutlineSection(
                HEADINGS[1],
                "The service costs less than the waste it ends.",
                (KeyPoint("k6", "The price", 3), KeyPoint("k7", "The payback period", 3)),
                120,
            ),
        ),
    )


def parameters() -> Parameters:
    """The illustrative parameters of the specification's Table 2."""
    return Parameters()


def after_one_pass() -> Structure:
    """The draft after the one reshuffle of Section 9.2, made with the four operations."""
    work = structure()
    for position, paragraph_id in enumerate(BEST_ORDER):  # step 1: reorder section 1
        work = work.move_paragraph(paragraph_id, position)
    for sentence in work.body_sentences:  # step 2: prune
        if sentence.is_noise:
            work = work.remove_sentence(sentence.id)
    work = work.split_paragraph("B", after="B2")  # step 3: split
    return work.merge_paragraphs("C", "D")  # step 4: merge
