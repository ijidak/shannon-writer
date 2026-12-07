"""The Segmenter: sentence splitting, paragraphs, headings, faults, render and determinism."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from shannon_writer.core import HeadingFault, Outline, Segmenter, Structure
from shannon_writer.core.outline import ILLUSTRATIVE_SCALE, Metric, OutlineSection
from shannon_writer.core.segmenter import MarkdownSegmenter, heading_faults, split_sentences

TITLE = "Stop paying to pay your suppliers"
HEADINGS = ("Where the money goes", "What it costs to fix")


def outline(title: str = TITLE, headings: tuple[str, ...] = HEADINGS) -> Outline:
    metric = Metric("Helps the reader decide", ILLUSTRATIVE_SCALE, "m1")
    sections = [OutlineSection(title, "the opening", (), 100)]
    sections += [OutlineSection(h, f"part {n}", (), 100) for n, h in enumerate(headings)]
    return Outline(metric, tuple(sections))


SEG = MarkdownSegmenter()


def layout(structure: Structure) -> list[tuple[str, int, list[str]]]:
    return [
        (p.kind.value, p.section, [s.text for s in structure.sentences_of(p)])
        for p in structure.paragraphs
    ]


DRAFT = """\
# Stop paying to pay your suppliers

Late fees cost the average firm 1.5% a month. Most never
notice them.

## Where the money goes

Dr. Smith, the auditor, found $4,500.75 in fees. That is
the price of a car.

The fees come from three places:

- Late payments to suppliers.
- Bank charges, e.g. wire fees. These add up.
  They are easy to miss.
1. Manual entry.

## What it costs to fix

She asked, "Is it worth it?" Then she checked the numbers.
"""


# ---------------------------------------------------------------------------------- sentences


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("One. Two! Three? Four", ["One.", "Two!", "Three?", "Four"]),
        # abbreviations
        ("Dr. Smith met Mrs. Jones. They talked.", ["Dr. Smith met Mrs. Jones.", "They talked."]),
        ("Use a tool, e.g. Python. Or i.e. Ruby.", ["Use a tool, e.g. Python.", "Or i.e. Ruby."]),
        ("We sell fruit, etc. and more.", ["We sell fruit, etc. and more."]),
        ("We sell fruit, etc. Then we close.", ["We sell fruit, etc.", "Then we close."]),
        ("See Fig. 3 and No. 5. Done.", ["See Fig. 3 and No. 5.", "Done."]),
        ("I said no. Nobody listened.", ["I said no.", "Nobody listened."]),
        ("It shipped on Jan. 5 this year.", ["It shipped on Jan. 5 this year."]),
        # decimals and money
        (
            "It costs $4.50 a month. That is 3.5% more.",
            ["It costs $4.50 a month.", "That is 3.5% more."],
        ),
        ("Pi is 3.14. E is 2.72.", ["Pi is 3.14.", "E is 2.72."]),
        ("We grew in 2020. 42 people joined.", ["We grew in 2020.", "42 people joined."]),
        # initials
        (
            "J. R. R. Tolkien wrote it. John F. Kennedy read it.",
            ["J. R. R. Tolkien wrote it.", "John F. Kennedy read it."],
        ),
        (
            "The U.S. Army agreed. So did I. Then we left.",
            ["The U.S. Army agreed.", "So did I.", "Then we left."],
        ),
        # quotations
        (
            'She asked, "Are you coming?" Then she left.',
            ['She asked, "Are you coming?"', "Then she left."],
        ),
        ('"Wait!" she cried. He waited.', ['"Wait!" she cried.', "He waited."]),
        ('He said "Go." She went.', ['He said "Go."', "She went."]),
        ('It ended. "Never again," she said.', ["It ended.", '"Never again," she said.']),
        ("“Really?” He laughed.", ["“Really?”", "He laughed."]),
        ("(See below.) The rest follows.", ["(See below.)", "The rest follows."]),
        # ellipses
        ("He paused... then left.", ["He paused... then left."]),
        ("Wait... What happened?", ["Wait...", "What happened?"]),
        ("And then… Silence.", ["And then…", "Silence."]),
        # web addresses
        (
            "Visit https://example.com/a.b?q=1. Then www.example.org. Done.",
            ["Visit https://example.com/a.b?q=1.", "Then www.example.org.", "Done."],
        ),
        ("Mail me at a.b@example.com today.", ["Mail me at a.b@example.com today."]),
        # whitespace
        ("  One.   Two.\n Three.  ", ["One.", "Two.", "Three."]),
        ("", []),
    ],
)
def test_split_sentences(text, expected):
    assert split_sentences(text) == expected


# ---------------------------------------------------------------------------------- paragraphs


def test_a_draft_is_segmented_into_paragraphs_sentences_and_sections():
    structure = SEG.segment(DRAFT, outline())
    assert layout(structure) == [
        ("title", 0, [TITLE]),
        ("body", 0, ["Late fees cost the average firm 1.5% a month.", "Most never notice them."]),
        ("heading", 1, ["Where the money goes"]),
        (
            "body",
            1,
            ["Dr. Smith, the auditor, found $4,500.75 in fees.", "That is the price of a car."],
        ),
        (
            "body",
            1,
            [
                "The fees come from three places:",
                "- Late payments to suppliers.",
                "- Bank charges, e.g. wire fees. These add up. They are easy to miss.",
                "1. Manual entry.",
            ],
        ),
        ("heading", 2, ["What it costs to fix"]),
        ("body", 2, ['She asked, "Is it worth it?"', "Then she checked the numbers."]),
    ]
    assert structure.check_invariants(outline()) == []


def test_identifiers_follow_structure_from_texts():
    structure = SEG.segment(DRAFT, outline())
    assert [p.id for p in structure.paragraphs] == [f"p{i}" for i in range(7)]
    assert [s.id for s in structure.sentences] == [f"s{i}" for i in range(1, 14)]
    assert structure == Structure.from_texts((kind, texts) for kind, _, texts in layout(structure))
    assert structure.paragraphs[0].disjointedness == 1.0


def test_wrapped_lines_are_joined_with_a_space():
    text = f"# {TITLE}\n\nThis sentence\nwas wrapped   over\n   three lines.\n"
    structure = SEG.segment(text, outline(headings=()))
    assert layout(structure)[1] == ("body", 0, ["This sentence was wrapped over three lines."])


def test_a_blank_line_starts_a_new_paragraph_and_a_heading_line_always_does():
    text = (
        f"# {TITLE}\nFirst.\n\n\n\nSecond.\n"
        "## Where the money goes\nThird.\n## What it costs to fix\n"
    )
    structure = SEG.segment(text, outline())
    assert layout(structure) == [
        ("title", 0, [TITLE]),
        ("body", 0, ["First."]),
        ("body", 0, ["Second."]),
        ("heading", 1, ["Where the money goes"]),
        ("body", 1, ["Third."]),
        ("heading", 2, ["What it costs to fix"]),
    ]


def test_a_list_after_a_blank_line_continues_the_paragraph_above():
    text = f"# {TITLE}\n\nWe need:\n\n- one\n* two\n+ three\n\n2) four\n"
    structure = SEG.segment(text, outline(headings=()))
    assert layout(structure)[1:] == [
        ("body", 0, ["We need:", "- one", "* two", "+ three", "2) four"]),
    ]


def test_indented_text_continues_the_paragraph_or_item_above():
    text = (
        f"# {TITLE}\n\nIntro here.\n\n    An indented note.\n\n"
        "- item\n  wrapped item.\nBack to prose.\n"
    )
    structure = SEG.segment(text, outline(headings=()))
    assert layout(structure)[1:] == [
        ("body", 0, ["Intro here.", "An indented note.", "- item wrapped item.", "Back to prose."]),
    ]


def test_a_list_straight_after_an_anchor_starts_a_paragraph():
    text = (
        f"# {TITLE}\n\n- one\n- two\n\n"
        "## Where the money goes\n\n- three\n\n## What it costs to fix\n"
    )
    structure = SEG.segment(text, outline())
    assert layout(structure) == [
        ("title", 0, [TITLE]),
        ("body", 0, ["- one", "- two"]),
        ("heading", 1, ["Where the money goes"]),
        ("body", 1, ["- three"]),
        ("heading", 2, ["What it costs to fix"]),
    ]


def test_a_numbered_sentence_inside_an_item_stays_in_the_item():
    structure = SEG.segment(f"# {TITLE}\n\n1. Do this. Then that!\n", outline(headings=()))
    assert layout(structure)[1] == ("body", 0, ["1. Do this. Then that!"])


def test_plain_text_title_and_headings():
    text = (
        f"{TITLE}\n\nOpening text.\n\nWhere the money goes\n\nBody one.\n\n"
        "What it costs to fix\nNot a heading: two lines.\n"
    )
    structure = SEG.segment(text, outline(headings=("Where the money goes",)))
    assert layout(structure) == [
        ("title", 0, [TITLE]),
        ("body", 0, ["Opening text."]),
        ("heading", 1, ["Where the money goes"]),
        ("body", 1, ["Body one."]),
        ("body", 1, ["What it costs to fix Not a heading: two lines."]),
    ]


def test_heading_markup_is_removed_and_any_level_counts():
    text = f"### {TITLE} ###\n\n#### Where the money goes\n\n# What it costs to fix #\n"
    structure = SEG.segment(text, outline())
    assert [k for k, _, _ in layout(structure)] == ["title", "heading", "heading"]
    assert structure.text_of("p0") == TITLE


def test_windows_line_endings():
    structure = SEG.segment(DRAFT.replace("\n", "\r\n"), outline())
    assert structure == SEG.segment(DRAFT, outline())


# ---------------------------------------------------------------------------------- heading faults


def faults_of(text: str, the_outline: Outline | None = None) -> tuple[str, ...]:
    with pytest.raises(HeadingFault) as caught:
        SEG.segment(text, the_outline or outline())
    return caught.value.faults


def test_empty_text_is_a_missing_title():
    assert faults_of("", outline(headings=())) == (
        f"the title {TITLE!r} is missing: the text is empty",
    )
    assert faults_of("  \n\n ", outline(headings=())) == faults_of("", outline(headings=()))


def test_a_text_that_starts_with_body_has_a_missing_title():
    faults = faults_of("Late fees hurt. Most never notice.\n", outline(headings=()))
    assert faults == (
        f"the title {TITLE!r} is missing: "
        "the text starts with 'Late fees hurt. Most never notice.'",
    )


def test_a_text_that_starts_with_a_heading_has_a_missing_title():
    text = "## Where the money goes\n\nBody.\n\n## What it costs to fix\n"
    assert faults_of(text) == (
        f"the title {TITLE!r} is missing: the text starts with the heading 'Where the money goes'",
    )


def test_a_differently_worded_title_is_reported():
    faults = faults_of("# Stop paying your suppliers\n", outline(headings=()))
    assert faults == (
        f"the title is 'Stop paying your suppliers', but the outline's title is {TITLE!r}",
    )


def test_a_missing_heading_is_reported():
    text = f"# {TITLE}\n\n## What it costs to fix\n"
    assert faults_of(text) == ("the heading 'Where the money goes' is missing; it comes first",)
    text = f"# {TITLE}\n\n## Where the money goes\n"
    assert faults_of(text) == (
        "the heading 'What it costs to fix' is missing; it comes after 'Where the money goes'",
    )


def test_an_extra_heading_is_reported():
    text = (
        f"# {TITLE}\n\n## Where the money goes\n\n## A bonus section\n\n## What it costs to fix\n"
    )
    assert faults_of(text) == ("the heading 'A bonus section' is not in the outline",)


def test_a_heading_out_of_order_is_reported():
    text = f"# {TITLE}\n\n## What it costs to fix\n\n## Where the money goes\n"
    assert faults_of(text) == (
        "the heading 'What it costs to fix' is out of order; it is heading 2 of 2 in the outline",
    )


def test_a_repeated_heading_and_a_reworded_heading_are_reported():
    text = (
        f"# {TITLE}\n\n## Where the money goes\n\n"
        "## Where the money goes\n\n## What it cost to fix\n"
    )
    assert faults_of(text) == (
        "the heading 'What it costs to fix' is missing; it comes after 'Where the money goes'",
        "the heading 'Where the money goes' is repeated",
        "the heading 'What it cost to fix' is not in the outline",
    )


def test_every_fault_is_reported_at_once_and_nothing_is_repaired():
    text = "# Wrong title\n\n## Extra\n"
    fault = pytest.raises(HeadingFault, SEG.segment, text, outline()).value
    assert len(fault.faults) == 4
    assert str(fault) == "; ".join(fault.faults)


def test_heading_faults_matches_as_many_headings_in_place_as_it_can():
    assert heading_faults(["a", "b", "c"], ["a", "b", "c"]) == []
    assert heading_faults(["b", "c", "a"], ["a", "b", "c"]) == [
        "the heading 'a' is out of order; it is heading 1 of 3 in the outline",
    ]


def test_an_outline_without_sections_is_a_fault():
    empty = Outline(Metric("m", ILLUSTRATIVE_SCALE, "v"), ())
    assert pytest.raises(HeadingFault, SEG.segment, "# T\n", empty).value.faults


# ---------------------------------------------------------------------------------- render


def test_render_writes_markdown():
    structure = SEG.segment(DRAFT, outline())
    assert SEG.render(structure) == (
        f"# {TITLE}\n\n"
        "Late fees cost the average firm 1.5% a month. Most never notice them.\n\n"
        "## Where the money goes\n\n"
        "Dr. Smith, the auditor, found $4,500.75 in fees. That is the price of a car.\n\n"
        "The fees come from three places:\n"
        "- Late payments to suppliers.\n"
        "- Bank charges, e.g. wire fees. These add up. They are easy to miss.\n"
        "1. Manual entry.\n\n"
        "## What it costs to fix\n\n"
        'She asked, "Is it worth it?" Then she checked the numbers.\n'
    )


@pytest.mark.parametrize(
    "text",
    [
        DRAFT,
        f"{TITLE}\n\nWhere the money goes\n\nOne. Two.\n\nWhat it costs to fix\n",
        f"# {TITLE}\n\n- a\n- b\n\n## Where the money goes\n\n"
        "Intro:\n- x\n  more x.\nAfter.\n\n## What it costs to fix\n",
    ],
)
def test_segmenting_what_render_wrote_gives_the_same_structure(text):
    structure = SEG.segment(text, outline())
    rendered = SEG.render(structure)
    assert SEG.segment(rendered, outline()) == structure
    assert SEG.render(SEG.segment(rendered, outline())) == rendered


def test_an_edited_structure_renders_and_reads_back_with_the_same_text():
    structure = SEG.segment(DRAFT, outline())
    edited = (
        structure.move_paragraph("p4", 0)
        .remove_sentence("s2")
        .split_paragraph("p3", "s5")
        .merge_paragraphs("p4", "p3.1")
    )
    again = SEG.segment(SEG.render(edited), outline())
    assert layout(again) == layout(edited)


def test_a_paragraph_that_starts_with_a_list_item_cannot_follow_another_body_paragraph():
    """Definition 1 makes that list continue the paragraph above; render cannot keep it apart."""
    structure = SEG.segment(DRAFT, outline()).split_paragraph("p4", "s7")
    again = SEG.segment(SEG.render(structure), outline())
    assert [p.id for p in again.body_paragraphs] == ["p1", "p3", "p4", "p6"]
    assert [s.text for s in again.sentences] == [s.text for s in structure.sentences]


def test_render_of_an_empty_structure_is_empty():
    assert SEG.render(Structure((), ())) == ""


# ---------------------------------------------------------------------------------- determinism


def test_the_segmenter_conforms_to_the_interface():
    assert isinstance(SEG, Segmenter)


def test_the_same_text_gives_byte_for_byte_the_same_structure():
    first = SEG.segment(DRAFT, outline()).to_json()
    for _ in range(5):
        assert MarkdownSegmenter().segment(DRAFT, outline()).to_json() == first


def test_the_same_structure_in_another_process_with_another_hash_seed(tmp_path):
    draft = tmp_path / "draft.md"
    draft.write_text(DRAFT, encoding="utf-8")
    script = (
        "import sys\n"
        "from tests_helper import outline\n"
        "from shannon_writer.core.segmenter import MarkdownSegmenter\n"
        "text = open(sys.argv[1], encoding='utf-8').read()\n"
        "sys.stdout.write(MarkdownSegmenter().segment(text, outline()).to_json())\n"
    )
    helper = tmp_path / "tests_helper.py"
    helper.write_text(
        "from shannon_writer.core.outline import (\n"
        "    ILLUSTRATIVE_SCALE, Metric, Outline, OutlineSection)\n"
        f"def outline():\n"
        f"    m = Metric('Helps the reader decide', ILLUSTRATIVE_SCALE, 'm1')\n"
        f"    names = {(TITLE, *HEADINGS)!r}\n"
        f"    return Outline(m, tuple(OutlineSection(n, 'x', (), 100) for n in names))\n",
        encoding="utf-8",
    )
    outputs = set()
    for seed in ("0", "1", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(tmp_path)}
        result = subprocess.run(
            [sys.executable, "-c", script, str(draft)],
            capture_output=True,
            text=True,
            env=env,
            check=True,
            cwd=tmp_path,
        )
        outputs.add(result.stdout)
    assert outputs == {SEG.segment(DRAFT, outline()).to_json()}


# ------------------------------------------------------------------------ Markdown emphasis
# ADR 0019: a sentence never ends inside paired emphasis or code, an enumerator does not end a
# sentence, a run-in label stays with the sentence it introduces, and an unpaired marker is text.

EMPHASIS_CASES = [
    # bold, italic and code spans that hold a full stop
    pytest.param(
        "Use **one coat. Not two** of oil. Then bake it.",
        ["Use **one coat. Not two** of oil.", "Then bake it."],
        id="bold-stars",
    ),
    pytest.param(
        "Use __one coat. Not two__ of oil. Then bake it.",
        ["Use __one coat. Not two__ of oil.", "Then bake it."],
        id="bold-underscores",
    ),
    pytest.param(
        "Wipe it *until it looks dry. Really dry* and stop. Then bake it.",
        ["Wipe it *until it looks dry. Really dry* and stop.", "Then bake it."],
        id="italic-star",
    ),
    pytest.param(
        "Wipe it _until it looks dry. Really dry_ and stop. Then bake it.",
        ["Wipe it _until it looks dry. Really dry_ and stop.", "Then bake it."],
        id="italic-underscore",
    ),
    pytest.param(
        "Type `oven.set(230). Then wait` and leave it. Next, cool it.",
        ["Type `oven.set(230). Then wait` and leave it.", "Next, cool it."],
        id="code",
    ),
    pytest.param(
        "It was *done.* Then it cooled.",
        ["It was *done.*", "Then it cooled."],
        id="emphasis-closing-a-sentence",
    ),
    pytest.param(
        "Ask *Dr.* Smith. She knows.",
        ["Ask *Dr.* Smith.", "She knows."],
        id="abbreviation-in-emphasis",
    ),
    pytest.param(
        "Keep max_value low. Then raise min_value. Done.",
        ["Keep max_value low.", "Then raise min_value.", "Done."],
        id="underscores-inside-words",
    ),
    # enumerators
    pytest.param(
        "1. Wash the pan. 2. Dry it. 3) Oil it.",
        ["1. Wash the pan.", "2. Dry it.", "3) Oil it."],
        id="enumerator-alone",
    ),
    pytest.param(
        "a. Wash the pan. b) Dry it.",
        ["a. Wash the pan.", "b) Dry it."],
        id="letter-enumerator",
    ),
    pytest.param(
        "**1.** Wash the pan. **2.** Dry it.",
        ["**1.** Wash the pan.", "**2.** Dry it."],
        id="enumerator-in-bold",
    ),
    # run-in labels
    pytest.param(
        "**Clean and dry.** Wash the new pan once.",
        ["**Clean and dry.** Wash the new pan once."],
        id="run-in-label",
    ),
    pytest.param(
        "**1. Clean and dry.** Wash the new pan once.",
        ["**1. Clean and dry.** Wash the new pan once."],
        id="numbered-run-in-label",
    ),
    pytest.param(
        "1. **Clean and dry.** Wash the new pan once. Then dry it.",
        ["1. **Clean and dry.** Wash the new pan once.", "Then dry it."],
        id="enumerator-then-run-in-label",
    ),
    pytest.param(
        "*Oil thinly.* Rub in a thin coat. Wipe off the rest.",
        ["*Oil thinly.* Rub in a thin coat.", "Wipe off the rest."],
        id="italic-run-in-label",
    ),
    # unpaired markers are ordinary text and swallow nothing
    pytest.param(
        "**Clean and dry. Wash the pan. Dry it.",
        ["**Clean and dry.", "Wash the pan.", "Dry it."],
        id="unclosed-bold",
    ),
    pytest.param(
        "Wipe it *until dry. Then bake. Then cool.",
        ["Wipe it *until dry.", "Then bake.", "Then cool."],
        id="unclosed-italic",
    ),
    pytest.param(
        "Type `oven.set. Then wait. Then cool.",
        ["Type `oven.set.", "Then wait.", "Then cool."],
        id="unclosed-code",
    ),
    pytest.param(
        "Clean and dry.** Wash the pan. Then dry it.",
        ["Clean and dry.** Wash the pan.", "Then dry it."],
        id="stray-closing-bold",
    ),
    pytest.param(
        r"Rated 4\* by cooks. Then *rated. Again* by more.",
        [r"Rated 4\* by cooks.", "Then *rated. Again* by more."],
        id="escaped-marker",
    ),
]


@pytest.mark.parametrize(("text", "expected"), EMPHASIS_CASES)
def test_split_sentences_respects_markdown_emphasis(text, expected):
    assert split_sentences(text) == expected


@pytest.mark.parametrize(("text", "expected"), EMPHASIS_CASES)
def test_emphasis_survives_the_round_trip_through_render(text, expected):
    """The text follows a first sentence, so a leading "1." is prose, not a list item."""
    draft = f"# {TITLE}\n\n## {HEADINGS[0]}\n\nStart here. {text}\n\n## {HEADINGS[1]}\n\nThe end.\n"
    structure = SEG.segment(draft, outline())
    assert [s.text for s in structure.sentences_of("p2")] == ["Start here.", *expected]
    rendered = SEG.render(structure)
    assert SEG.segment(rendered, outline()) == structure
    assert SEG.render(SEG.segment(rendered, outline())) == rendered


def test_a_pruned_run_in_label_goes_with_its_sentence():
    draft = (
        f"# {TITLE}\n\n## {HEADINGS[0]}\n\n"
        "**1. Clean and dry.** Wash the new pan once. Then dry it.\n\n"
        f"## {HEADINGS[1]}\n\nThe end.\n"
    )
    structure = SEG.segment(draft, outline())
    first = structure.sentences_of("p2")[0]
    pruned = structure.remove_sentence(first.id)
    assert SEG.render(pruned).count("*") == 0
    assert [s.text for s in SEG.segment(SEG.render(pruned), outline()).sentences_of("p2")] == [
        "Then dry it."
    ]


FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _unpaired_edge(sentence: str) -> bool:
    """True when the sentence starts or ends with an emphasis marker that has no partner in it."""
    bold = sentence.count("**") + sentence.count("__")
    single = sentence.replace("**", "").replace("__", "")
    italic = single.count("*") + single.count("_")
    starts = sentence[:1] in "*_"
    ends = sentence.rstrip(".!?")[-1:] in "*_"
    return (starts or ends) and (bold % 2 == 1 or italic % 2 == 1)


def test_a_real_draft_with_numbered_run_in_labels_has_no_split_emphasis():
    """A live run's draft (made-up text): '**1. Clean and dry.**' was cut after '**1.'."""
    draft = (FIXTURES / "emphasis-run-in-labels-draft.md").read_text(encoding="utf-8")
    headings = ("What seasoning is", "The three steps", "How to tell it worked")
    structure = SEG.segment(draft, outline("How to season a cast-iron pan", headings))
    texts = [s.text for s in structure.sentences]
    assert not [t for t in texts if _unpaired_edge(t)]
    assert (
        "**1. Clean and dry.** Wash the new pan once with soap and water to remove any "
        "factory residue." in texts
    )
    assert (
        "**3. Bake and repeat.** Put the pan upside down in the oven at 230 C for one "
        "hour." in texts
    )
    assert (
        SEG.segment(SEG.render(structure), outline("How to season a cast-iron pan", headings))
        == structure
    )
