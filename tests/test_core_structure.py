"""Tests for the structure: building, the four operations, the invariants, equality and hash."""

import hashlib
import itertools
import random
from dataclasses import replace

import pytest

import worked_example
from shannon_writer.core import (
    Paragraph,
    ParagraphKind,
    Reason,
    Sentence,
    Structure,
    StructureError,
    UtilityScore,
)


def small() -> Structure:
    """A title, a heading with three body paragraphs, and a heading with one."""
    return Structure.from_texts(
        [
            ("title", ["A made-up title"]),
            ("heading", ["First heading"]),
            ("body", ["One.", "Two."]),
            ("body", ["Three."]),
            ("body", ["Four.", "Five.", "Six."]),
            ("heading", ["Second heading"]),
            ("body", ["Seven."]),
        ]
    )


def with_paragraph(structure: Structure, index: int, **changes) -> Structure:
    """A copy with one paragraph altered directly, to build structures no operation allows."""
    paragraphs = list(structure.paragraphs)
    paragraphs[index] = replace(paragraphs[index], **changes)
    return replace(structure, paragraphs=tuple(paragraphs))


def with_text(structure: Structure, sentence_id: str, text: str) -> Structure:
    """A copy with one sentence reworded, which no operation allows."""
    sentences = tuple(
        replace(x, text=text) if x.id == sentence_id else x for x in structure.sentences
    )
    return replace(structure, sentences=sentences)


def layout(structure: Structure) -> list[tuple[str, list[str]]]:
    """Each paragraph's identifier with the identifiers of its sentences."""
    return [(p.id, [s.id for s in structure.sentences_of(p)]) for p in structure.paragraphs]


# ---------------------------------------------------------------------- building and lookups


def test_from_texts_numbers_sentences_paragraphs_and_sections():
    s = small()
    assert [x.id for x in s.sentences] == [f"s{n}" for n in range(1, 11)]
    assert [(p.id, p.kind.value, p.section, p.start, p.stop) for p in s.paragraphs] == [
        ("p0", "title", 0, 0, 1),
        ("p1", "heading", 1, 1, 2),
        ("p2", "body", 1, 2, 4),
        ("p3", "body", 1, 4, 5),
        ("p4", "body", 1, 5, 8),
        ("p5", "heading", 2, 8, 9),
        ("p6", "body", 2, 9, 10),
    ]
    assert s.paragraphs[0].disjointedness == 1
    assert all(p.disjointedness is None for p in s.paragraphs[1:])
    assert s.check_invariants() == []
    assert not s.is_measured


def test_lookups():
    s = small()
    assert s.sentence("s4").text == "Two."
    assert s.paragraph("p4").size == 3
    assert s.paragraph_of("s6").id == "p4"
    assert [x.text for x in s.sentences_of("p2")] == ["One.", "Two."]
    assert s.text_of("p4") == "Four. Five. Six."
    assert s.sentences[s.paragraph("p4").slice] == s.sentences_of(s.paragraph("p4"))
    assert [p.id for p in s.body_paragraphs] == ["p2", "p3", "p4", "p6"]
    assert [p.id for p in s.anchors] == ["p0", "p1", "p5"]
    assert [p.id for p in s.section_body(1)] == ["p2", "p3", "p4"]
    assert s.section_body(0) == ()
    assert [x.id for x in s.body_sentences] == ["s3", "s4", "s5", "s6", "s7", "s8", "s10"]
    for missing in (s.sentence, s.paragraph, s.paragraph_of):
        with pytest.raises(KeyError):
            missing("nope")


def test_a_structure_never_changes():
    s = small()
    before = s.to_json()
    s.move_paragraph("p4", 0)
    s.remove_sentence("s3")
    s.split_paragraph("p4", after="s6")
    s.merge_paragraphs("p2", "p3")
    s.with_scores({"s3": UtilityScore(2, Reason.SIGNAL)}, {"p2": 0.4})
    assert s.to_json() == before
    with pytest.raises(AttributeError):
        s.sentences = ()  # type: ignore[misc]


# ---------------------------------------------------------------------- scores


def test_with_scores_attaches_and_without_scores_strips():
    s = small()
    scored = s.with_scores(
        {x.id: UtilityScore(1, Reason.SIGNAL) for x in s.sentences},
        {p.id: 0.5 for p in s.paragraphs[1:]},
    )
    assert scored.is_measured
    assert scored.sentence("s3").utility == 1
    assert scored.sentence("s3").is_signal and not scored.sentence("s3").is_noise
    assert scored.paragraph("p0").disjointedness == 1
    assert scored.paragraph("p3").disjointedness == 0.5
    assert scored.same_as(s) and scored != s
    assert scored.without_scores() == s
    with pytest.raises(StructureError, match="nope"):
        s.with_scores({"nope": UtilityScore(1, Reason.SIGNAL)})
    with pytest.raises(StructureError, match="p99"):
        s.with_scores(disjointedness={"p99": 0.5})


def test_an_unmeasured_sentence_has_no_score():
    sentence = Sentence("s1", "Text.")
    assert sentence.utility is None and sentence.reason is None and sentence.repeats is None
    assert sentence.key_points == ()
    assert not sentence.is_signal and not sentence.is_noise


def test_a_noise_sentence_names_its_reason():
    repeat = Sentence("s2", "Again.", UtilityScore(-1, Reason.REPEATS, repeats="s1"))
    assert repeat.is_noise and repeat.reason is Reason.REPEATS and repeat.repeats == "s1"
    known = Sentence("s3", "You know this.", UtilityScore(0, Reason.KNOWN))
    assert known.is_noise and known.reason == "known"


def test_utility_score_problems():
    metric = worked_example.outline().metric
    good = UtilityScore(3, Reason.SIGNAL, key_points=("k1",))
    assert good.problems(metric, earlier_sentences=["s1"], key_points=["k1", "k2"]) == []
    assert UtilityScore(-1, Reason.REPEATS, repeats="s1").problems(metric, ["s1"]) == []
    assert UtilityScore(-1, Reason.KNOWN).problems(metric) == []
    assert "contradicts" in UtilityScore(2, Reason.IRRELEVANT).problems()[0]
    assert "contradicts" in UtilityScore(-1, Reason.SIGNAL).problems()[0]
    assert "contradicts" in UtilityScore(0, Reason.SIGNAL).problems()[0]
    assert "must name a sentence" in UtilityScore(-1, Reason.REPEATS).problems()[0]
    assert "must name a sentence" in UtilityScore(-1, Reason.KNOWN, repeats="s1").problems()[0]
    assert "scale" in UtilityScore(7, Reason.SIGNAL).problems(metric)[0]
    assert "earlier" in UtilityScore(-1, Reason.REPEATS, repeats="s9").problems(None, ["s1"])[0]
    assert "k9" in UtilityScore(2, Reason.SIGNAL, key_points=("k9",)).problems(key_points=["k1"])[0]


# ---------------------------------------------------------------------- move


def test_move_paragraph_within_its_section():
    s = small()
    moved = s.move_paragraph("p4", 0)
    assert layout(moved) == [
        ("p0", ["s1"]),
        ("p1", ["s2"]),
        ("p4", ["s6", "s7", "s8"]),
        ("p2", ["s3", "s4"]),
        ("p3", ["s5"]),
        ("p5", ["s9"]),
        ("p6", ["s10"]),
    ]
    assert [x.id for x in moved.sentences] == [
        "s1", "s2", "s6", "s7", "s8", "s3", "s4", "s5", "s9", "s10",
    ]  # fmt: skip
    assert moved.check_invariants(original=s) == []
    assert layout(s.move_paragraph("p2", 2))[2:5] == [
        ("p3", ["s5"]),
        ("p4", ["s6", "s7", "s8"]),
        ("p2", ["s3", "s4"]),
    ]
    assert layout(s.move_paragraph("p3", 1)) == layout(s)


def test_move_to_the_same_place_returns_the_same_structure():
    s = small()
    assert s.move_paragraph("p3", 1) is s


def test_moving_each_paragraph_in_turn_gives_any_order():
    s = small()
    for position, paragraph_id in enumerate(["p4", "p2", "p3"]):
        s = s.move_paragraph(paragraph_id, position)
    assert [p.id for p in s.section_body(1)] == ["p4", "p2", "p3"]


def test_move_refuses_anchors_other_sections_and_unknown_paragraphs():
    s = small()
    with pytest.raises(StructureError, match="RS-5"):
        s.move_paragraph("p0", 0)
    with pytest.raises(StructureError, match="RS-5"):
        s.move_paragraph("p1", 0)
    with pytest.raises(StructureError, match="outside section 1"):
        s.move_paragraph("p2", 3)
    with pytest.raises(StructureError, match="outside section 2"):
        s.move_paragraph("p6", 1)
    with pytest.raises(StructureError, match="outside section"):
        s.move_paragraph("p2", -1)
    with pytest.raises(StructureError, match="no paragraph"):
        s.move_paragraph("nope", 0)


# ---------------------------------------------------------------------- remove


def test_remove_sentence():
    s = small()
    pruned = s.remove_sentence("s7")
    assert [x.id for x in pruned.sentences_of("p4")] == ["s6", "s8"]
    assert len(pruned.sentences) == len(s.sentences) - 1
    assert pruned.paragraph("p5").start == s.paragraph("p5").start - 1
    assert pruned.check_invariants(original=s) == []


def test_removing_the_only_sentence_removes_the_paragraph():
    s = small()
    pruned = s.remove_sentence("s5")
    assert [p.id for p in pruned.section_body(1)] == ["p2", "p4"]
    assert pruned.check_invariants(original=s) == []


def test_remove_refuses_anchors_and_unknown_sentences():
    s = small()
    with pytest.raises(StructureError, match="RS-5"):
        s.remove_sentence("s1")
    with pytest.raises(StructureError, match="RS-5"):
        s.remove_sentence("s2")
    with pytest.raises(StructureError, match="no sentence"):
        s.remove_sentence("nope")


# ---------------------------------------------------------------------- split


def test_split_paragraph_at_a_sentence_boundary():
    s = small()
    split = s.split_paragraph("p4", after="s6")
    assert layout(split)[4:6] == [("p4.1", ["s6"]), ("p4.2", ["s7", "s8"])]
    assert [x.id for x in split.sentences] == [x.id for x in s.sentences]
    assert split.paragraph("p4.2").section == 1
    assert split.paragraph("p4.2").kind is ParagraphKind.BODY
    assert split.check_invariants(original=s) == []
    assert layout(s.split_paragraph("p4", after="s7"))[4:6] == [
        ("p4.1", ["s6", "s7"]),
        ("p4.2", ["s8"]),
    ]


def test_split_refuses_bad_boundaries_and_anchors():
    s = small()
    with pytest.raises(StructureError, match="no boundary"):
        s.split_paragraph("p4", after="s8")
    with pytest.raises(StructureError, match="no boundary"):
        s.split_paragraph("p3", after="s5")
    with pytest.raises(StructureError, match="not in paragraph"):
        s.split_paragraph("p4", after="s3")
    with pytest.raises(StructureError, match="RS-5"):
        s.split_paragraph("p1", after="s2")
    with pytest.raises(StructureError, match="no paragraph"):
        s.split_paragraph("nope", after="s3")


# ---------------------------------------------------------------------- merge


def test_merge_two_adjacent_paragraphs():
    s = small()
    merged = s.merge_paragraphs("p2", "p3")
    assert layout(merged)[2:4] == [("p2+p3", ["s3", "s4", "s5"]), ("p4", ["s6", "s7", "s8"])]
    assert [x.id for x in merged.sentences] == [x.id for x in s.sentences]
    assert merged.check_invariants(original=s) == []


def test_merge_refuses_what_the_specification_forbids():
    s = small()
    with pytest.raises(StructureError, match="does not directly follow"):
        s.merge_paragraphs("p2", "p4")
    with pytest.raises(StructureError, match="does not directly follow"):
        s.merge_paragraphs("p3", "p2")
    with pytest.raises(StructureError, match="does not directly follow"):
        s.merge_paragraphs("p6", "p6")
    with pytest.raises(StructureError, match="RS-5"):
        s.merge_paragraphs("p1", "p2")
    with pytest.raises(StructureError, match="RS-5"):
        s.merge_paragraphs("p4", "p5")
    with pytest.raises(StructureError, match="no paragraph"):
        s.merge_paragraphs("p2", "nope")
    # p4 ends section 1 and p6 starts section 2: put them side by side and try to join them.
    across = Structure.from_texts([("title", ["T"]), ("body", ["a."]), ("body", ["b."])])
    across = with_paragraph(across, 2, section=1)
    with pytest.raises(StructureError, match="different sections"):
        across.merge_paragraphs("p1", "p2")


def test_split_then_merge_gives_the_same_work_back():
    s = small()
    again = s.split_paragraph("p4", after="s6").merge_paragraphs("p4.1", "p4.2")
    assert again.paragraph("p4.1+p4.2").size == 3
    assert again.same_as(s)
    assert again.stable_hash() == s.stable_hash()


# ---------------------------------------------------------------------- what operations keep


def test_operations_keep_sentence_scores_and_clear_paragraph_links():
    s = worked_example.structure()
    moved = s.move_paragraph("B", 3)
    assert [x.score for x in moved.sentences_of("B")] == [x.score for x in s.sentences_of("B")]
    assert moved.paragraph("title").disjointedness == 1
    assert all(p.disjointedness is None for p in moved.paragraphs[1:])
    for edited in (
        s.remove_sentence("A2"),
        s.split_paragraph("B", after="B2"),
        s.merge_paragraphs("C", "D"),
    ):
        assert edited.paragraph("title").disjointedness == 1
        assert all(p.disjointedness is None for p in edited.paragraphs[1:])
        assert all(x.score is not None for x in edited.sentences)
        assert not edited.is_measured


def test_operations_never_change_text_or_create_sentences():
    s = worked_example.structure()
    after = worked_example.after_one_pass()
    before_text = {x.id: x.text for x in s.sentences}
    assert all(before_text[x.id] == x.text for x in after.sentences)
    assert {x.id for x in after.sentences} < set(before_text)
    assert after.check_invariants(worked_example.outline(), original=s) == []


def test_the_worked_example_ends_as_the_specification_says():
    after = worked_example.after_one_pass()
    assert [p.id for p in after.body_paragraphs] == ["A", "C+D", "B.1", "B.2", "E", "F", "G"]
    assert len(after.body_sentences) == 16
    assert [x.id for x in after.sentences_of("B.1")] == ["B1", "B2"]
    assert [x.id for x in after.sentences_of("C+D")] == ["C2", "D1"]


# ---------------------------------------------------------------------- redraft


def test_insert_paragraph_adds_redrafted_text_to_a_section():
    s = small()
    new = [Sentence("r1.s1", "A redrafted sentence."), Sentence("r1.s2", "And another.")]
    after_body = s.insert_paragraph("p3", "r1", new)
    assert layout(after_body)[3:5] == [("p3", ["s5"]), ("r1", ["r1.s1", "r1.s2"])]
    assert after_body.paragraph("r1").section == 1 and after_body.paragraph("r1").is_body
    assert after_body.check_invariants() == []
    after_heading = s.insert_paragraph("p5", "r1", new)
    assert layout(after_heading)[5:7] == [("p5", ["s9"]), ("r1", ["r1.s1", "r1.s2"])]
    assert after_heading.paragraph("r1").section == 2
    with pytest.raises(StructureError, match="at least one sentence"):
        s.insert_paragraph("p3", "r1", [])
    with pytest.raises(StructureError, match="already in use"):
        s.insert_paragraph("p3", "p2", new)
    with pytest.raises(StructureError, match="not already in use"):
        s.insert_paragraph("p3", "r1", [Sentence("s3", "Clash.")])
    with pytest.raises(StructureError, match="no paragraph"):
        s.insert_paragraph("nope", "r1", new)


# ---------------------------------------------------------------------- invariants




def test_invariants_hold_for_the_worked_example():
    s = worked_example.structure()
    assert s.check_invariants(worked_example.outline(), original=s) == []


def test_invariant_1_partition():
    s = small()
    gap = with_paragraph(s, 2, stop=3)  # sentence s4 belongs to no paragraph
    assert any("Invariant 1" in line and "p3" in line for line in gap.check_invariants())
    overlap = with_paragraph(s, 3, start=3)  # sentence s4 belongs to two paragraphs
    assert any("Invariant 1" in line and "p3" in line for line in overlap.check_invariants())
    empty = with_paragraph(s, 3, stop=4)
    assert any("p3 is empty" in line for line in empty.check_invariants())
    short = replace(s, paragraphs=s.paragraphs[:-1])  # the last sentence is not covered
    assert any("cover 9 sentence(s) of 10" in line for line in short.check_invariants())
    order = (*s.paragraphs[:2], s.paragraphs[3], s.paragraphs[2], *s.paragraphs[4:])
    swapped = replace(s, paragraphs=order)  # the slices are no longer in paragraph order
    assert any("Invariant 1" in line for line in swapped.check_invariants())
    for broken in (gap, overlap, empty, short, swapped):
        with pytest.raises(StructureError, match="Invariant 1"):
            broken.remove_sentence("s3")


def test_duplicate_identifiers_are_reported():
    s = small()
    renamed = replace(s.sentences[3], id="s3")
    twice = replace(s, sentences=(*s.sentences[:3], renamed, *s.sentences[4:]))
    assert any("Identifiers" in line and "s3" in line for line in twice.check_invariants())
    same_paragraph = with_paragraph(s, 3, id="p2")
    assert any("Identifiers" in line and "p2" in line for line in same_paragraph.check_invariants())


def test_invariant_2_title():
    s = small()
    no_title = with_paragraph(s, 0, kind=ParagraphKind.BODY)
    assert any("first paragraph is not the title" in line for line in no_title.check_invariants())
    two_titles = with_paragraph(s, 3, kind=ParagraphKind.TITLE)
    assert any("more than one title" in line for line in two_titles.check_invariants())
    wrong_link = with_paragraph(s, 0, disjointedness=0.4)
    assert any("disjointedness is 0.4, not 1" in line for line in wrong_link.check_invariants())
    no_link = with_paragraph(s, 0, disjointedness=None)
    assert any("Invariant 2" in line for line in no_link.check_invariants())
    long_title = Structure(
        s.sentences,
        (replace(s.paragraphs[0], stop=2), *s.paragraphs[2:]),
    )
    assert any("the title has 2 sentences" in line for line in long_title.check_invariants())
    assert any("Invariant 2" in line for line in Structure((), ()).check_invariants())


def test_invariant_3_anchors():
    s = worked_example.structure()
    outline = worked_example.outline()
    long_heading = Structure.from_texts(
        [("title", ["T"]), ("heading", ["A heading.", "With two sentences."]), ("body", ["a."])]
    )
    found = long_heading.check_invariants()
    assert any("Invariant 3" in line and "2 sentences" in line for line in found)
    reworded = with_text(s, "h1s", "Changed")
    assert any("Invariant 3" in line for line in reworded.check_invariants(outline))
    assert reworded.check_invariants() == []  # without the outline there is nothing to compare
    missing = Structure.from_texts(
        [("title", ["T"]), ("heading", [worked_example.HEADINGS[0]]), ("body", ["a."])]
    )
    assert any("Invariant 3" in line for line in missing.check_invariants(outline))
    reordered = Structure.from_texts(
        [
            ("title", ["T"]),
            ("heading", [worked_example.HEADINGS[1]]),
            ("heading", [worked_example.HEADINGS[0]]),
        ]
    )
    assert any("Invariant 3" in line for line in reordered.check_invariants(outline))


def test_invariant_4_sections():
    s = small()
    mislabelled = with_paragraph(s, 3, section=2)
    assert any("Invariant 4" in line and "p3" in line for line in mislabelled.check_invariants())
    # A paragraph carried into another section, with its section number changed to match:
    # only the original structure can show that it was drafted elsewhere.
    blocks = [(p, s.sentences_of(p)) for p in s.paragraphs]
    blocks.append((replace(blocks.pop(3)[0], section=2), s.sentences_of("p3")))
    sentences = tuple(x for _, group in blocks for x in group)
    paragraphs, start = [], 0
    for paragraph, group in blocks:
        paragraphs.append(replace(paragraph, start=start, stop=start + len(group)))
        start += len(group)
    carried = Structure(sentences, tuple(paragraphs))
    assert carried.check_invariants() == []
    found = carried.check_invariants(original=s)
    assert any("Invariant 4" in line and "s5" in line for line in found)


def test_invariant_5_provenance():
    s = small()
    reworded = with_text(s, "s4", "Rewritten.")
    assert reworded.check_invariants() == []
    found = reworded.check_invariants(original=s)
    assert found == ["Invariant 5 (Provenance): the text of sentence s4 has changed"]
    created = s.insert_paragraph("p3", "new", [Sentence("x1", "Made up.")])
    found = created.check_invariants(original=s)
    assert any("Invariant 5" in line and "x1" in line for line in found)
    assert created.check_invariants(original=created) == []


# ---------------------------------------------------------------------- equality and hash


def test_same_as_ignores_scores_and_paragraph_identifiers():
    measured = worked_example.structure()
    unmeasured = worked_example.structure(measured=False)
    assert measured != unmeasured
    assert measured.same_as(unmeasured) and unmeasured.same_as(measured)
    assert measured.stable_hash() == unmeasured.stable_hash()
    paragraphs = tuple(replace(p, id=f"x{i}") for i, p in enumerate(measured.paragraphs))
    renamed = replace(measured, paragraphs=paragraphs)
    assert renamed.same_as(measured) and renamed.stable_hash() == measured.stable_hash()


def test_same_as_sees_every_kind_of_change():
    s = worked_example.structure()
    changes = {
        "moved": s.move_paragraph("B", 3),
        "removed": s.remove_sentence("A2"),
        "split": s.split_paragraph("B", after="B2"),
        "merged": s.merge_paragraphs("C", "D"),
        "reworded": with_text(s, "A1", "Other words."),
        "renumbered": replace(s, sentences=(replace(s.sentences[0], id="zz"), *s.sentences[1:])),
    }
    hashes = {s.stable_hash()}
    for name, changed in changes.items():
        assert not changed.same_as(s), name
        hashes.add(changed.stable_hash())
    assert len(hashes) == len(changes) + 1


def test_a_reorder_that_is_undone_is_seen_as_the_earlier_structure():
    s = worked_example.structure()
    seen = {s.stable_hash()}
    there = s.move_paragraph("B", 3)
    assert there.stable_hash() not in seen
    back = there.move_paragraph("B", 1)
    assert back.stable_hash() in seen


def test_the_hash_is_a_fixed_value_not_a_per_process_one():
    s = Structure.from_texts([("title", ["T"]), ("heading", ["H"]), ("body", ["One.", "Two."])])
    assert s.stable_hash() == Structure.from_dict(s.to_dict()).stable_hash()
    # The hash is SHA-256 over this exact text: kind, section and sentences of each paragraph.
    canonical = (
        '[["title",0,[["s1","T"]]],["heading",1,[["s2","H"]]],'
        '["body",1,[["s3","One."],["s4","Two."]]]]'
    )
    assert s.stable_hash() == hashlib.sha256(canonical.encode()).hexdigest()
    assert s.stable_hash() == "fc2b681f01b532a8cd956d7a4bc47720bb9b72b5169b3112cf0b882859e8e123"


def test_paragraph_helpers():
    p = Paragraph("p1", ParagraphKind.BODY, 1, 2, 5, 0.25)
    assert p.size == 3 and p.is_body and not p.is_anchor
    assert p.slice == slice(2, 5)
    assert Paragraph("p0", ParagraphKind.TITLE, 0, 0, 1, 1.0).is_anchor


def test_random_runs_of_operations_keep_every_invariant():
    """Apply many random legal operations; after each one the invariants hold, no text changes,
    no sentence appears, the structure survives JSON, and equal arrangements hash equally."""
    rng = random.Random(20261206)
    original = worked_example.structure()
    outline = worked_example.outline()
    for _ in range(40):
        work = original
        for _ in range(25):
            body = work.body_paragraphs
            choice = rng.choice(["move", "remove", "split", "merge"])
            before = work
            if choice == "move":
                paragraph = rng.choice(body)
                position = rng.randrange(len(work.section_body(paragraph.section)))
                work = work.move_paragraph(paragraph.id, position)
            elif choice == "remove" and len(work.body_sentences) > 2:
                work = work.remove_sentence(rng.choice(work.body_sentences).id)
            elif choice == "split":
                long = [p for p in body if p.size > 1]
                if long:
                    paragraph = rng.choice(long)
                    after = rng.choice(work.sentences_of(paragraph)[:-1]).id
                    work = work.split_paragraph(paragraph.id, after=after)
            elif choice == "merge":
                pairs = [
                    (a, b)
                    for a, b in itertools.pairwise(work.paragraphs)
                    if a.is_body and b.is_body and a.section == b.section
                ]
                if pairs:
                    first, second = rng.choice(pairs)
                    work = work.merge_paragraphs(first.id, second.id)
            assert work.check_invariants(outline, original=original) == []
            assert Structure.from_json(work.to_json()) == work
            assert work.same_as(before) == (work.stable_hash() == before.stable_hash())
            assert [p.id for p in work.anchors] == ["title", "h1", "h2"]
            kept = [s for s in original.sentences if s.id in {x.id for x in work.sentences}]
            assert sorted(work.sentences, key=lambda s: s.id) == sorted(kept, key=lambda s: s.id)
