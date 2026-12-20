"""A paragraph fixed in last place, and a work with no heading (ADR 0023).

The persuasive flow hands the edit loop a draft that ends with a conclusion and may have no
heading. ``Controller.run(..., fix_last_paragraph=True)`` keeps the last paragraph of the draft
last: the Restructurer never moves it, divides it or merges it, but still removes noise from it.
A run that is not told so must be, in what it does and in every byte of its record, what it was
before the option existed. Nothing here calls a model.
"""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from pathlib import Path

import pytest

import conformance_runs as runs
import controller_fakes as fakes
import e2e_fakes
from shannon_writer.cli import main
from shannon_writer.core import (
    ILLUSTRATIVE_SCALE,
    UTILITY_SCALE,
    Brief,
    KeyPoint,
    Measurement,
    Metric,
    Operation,
    OperationKind,
    Outline,
    OutlineSection,
    PairTable,
    Paragraph,
    ParagraphKind,
    Parameters,
    Plan,
    Reason,
    Sentence,
    Structure,
    StructureError,
    UtilityScore,
)
from shannon_writer.core.conformance import CHECKS, FIXED_PARAGRAPH_CHECK, Status, check_record
from shannon_writer.core.controller import Controller, RunRecord, StopReason
from shannon_writer.core.record import Outcome, PassRecord
from shannon_writer.core.restructurer import TOLERANCE, order_cost, reshuffle, reshuffle_in_detail
from test_core_restructurer import applied, brute_force, outline_for, random_work

FIXTURES = Path(__file__).resolve().parent / "fixtures"


# ====================================================================== the structure


def small() -> Structure:
    """A title, a heading and four body paragraphs; the last one has three sentences."""
    return Structure.from_texts(
        [
            ("title", ["Guide"]),
            ("body", ["Alpha one.", "Alpha two."]),
            ("heading", ["First"]),
            ("body", ["Beta one."]),
            ("body", ["Gamma one."]),
            ("body", ["Omega one.", "Omega two.", "Omega three."]),
        ]
    )


def test_nothing_is_fixed_until_asked_and_then_it_is_the_last_paragraph():
    structure = small()
    assert structure.fixed_paragraph is None
    fixed = structure.with_last_paragraph_fixed()
    assert fixed.fixed_paragraph is not None and fixed.fixed_paragraph.id == "p5"
    assert [p.fixed for p in fixed.paragraphs] == [False] * 5 + [True]
    assert structure.fixed_paragraph is None  # the structure it was made from is unchanged
    assert fixed.check_invariants() == []


def test_the_mark_is_written_to_json_only_when_set():
    structure = small()
    assert all("fixed" not in p for p in structure.to_dict()["paragraphs"])
    assert list(structure.paragraphs[-1].to_dict()) == [
        "id",
        "kind",
        "section",
        "start",
        "stop",
        "disjointedness",
    ]
    fixed = structure.with_last_paragraph_fixed()
    written = fixed.to_dict()["paragraphs"]
    assert [p.get("fixed") for p in written] == [None] * 5 + [True]
    assert Structure.from_dict(json.loads(json.dumps(fixed.to_dict()))) == fixed
    assert Structure.from_dict(structure.to_dict()) == structure


def test_the_mark_does_not_change_what_the_work_is():
    structure = small()
    fixed = structure.with_last_paragraph_fixed()
    assert fixed != structure  # == compares everything
    assert fixed.same_as(structure)
    assert fixed.stable_hash() == structure.stable_hash()
    assert fixed.without_scores().fixed_paragraph is not None


def test_only_a_last_body_paragraph_can_be_fixed_and_only_once():
    ends_with_heading = Structure.from_texts(
        [("title", ["Guide"]), ("body", ["Alpha one."]), ("heading", ["First"])]
    )
    with pytest.raises(StructureError, match="does not end with a body paragraph"):
        ends_with_heading.with_last_paragraph_fixed()
    with pytest.raises(StructureError, match="already fixed"):
        small().with_last_paragraph_fixed().with_last_paragraph_fixed()


def test_a_fixed_paragraph_is_never_moved_divided_or_merged_and_nothing_goes_after_it():
    fixed = small().with_last_paragraph_fixed()
    with pytest.raises(StructureError, match="p5 is fixed in last place and is never moved"):
        fixed.move_paragraph("p5", 0)
    with pytest.raises(StructureError, match="position 2 is the place of paragraph p5"):
        fixed.move_paragraph("p3", 2)
    with pytest.raises(StructureError, match="never divided"):
        fixed.split_paragraph("p5", after="s7")
    with pytest.raises(StructureError, match="never merged"):
        fixed.merge_paragraphs("p4", "p5")
    with pytest.raises(StructureError, match="nothing can be inserted after it"):
        fixed.insert_paragraph("p5", "new", [Sentence("n1", "New.")])
    # The same calls are fine when nothing is fixed.
    plain = small()
    assert [p.id for p in plain.move_paragraph("p5", 0).section_body(1)] == ["p5", "p3", "p4"]
    assert plain.split_paragraph("p5", after="s7").paragraphs[-1].id == "p5.2"
    assert plain.merge_paragraphs("p4", "p5").paragraphs[-1].id == "p4+p5"


def test_the_other_paragraphs_still_move_split_and_merge_before_a_fixed_one():
    fixed = small().with_last_paragraph_fixed()
    moved = fixed.move_paragraph("p4", 0)
    assert [p.id for p in moved.section_body(1)] == ["p4", "p3", "p5"]
    merged = fixed.merge_paragraphs("p3", "p4")
    assert [p.id for p in merged.section_body(1)] == ["p3+p4", "p5"]
    inserted = fixed.insert_paragraph("p4", "new", [Sentence("n1", "New.")])
    assert [p.id for p in inserted.section_body(1)] == ["p3", "p4", "new", "p5"]
    for after in (moved, merged, inserted):
        assert after.fixed_paragraph is not None and after.paragraphs[-1].fixed
        assert after.check_invariants() == []


def test_a_fixed_paragraph_can_lose_sentences_and_goes_with_its_last_one():
    fixed = small().with_last_paragraph_fixed()
    shorter = fixed.remove_sentence("s8")
    assert shorter.paragraphs[-1].fixed and shorter.paragraphs[-1].size == 2
    gone = shorter.remove_sentence("s7").remove_sentence("s9")
    assert gone.fixed_paragraph is None
    assert [p.id for p in gone.paragraphs] == ["p0", "p1", "p2", "p3", "p4"]
    assert gone.check_invariants() == []


def test_the_invariants_say_when_a_fixed_paragraph_is_not_last_or_not_alone():
    fixed = small().with_last_paragraph_fixed()
    paragraphs = list(fixed.paragraphs)
    swapped = Structure(
        fixed.sentences,
        (
            *paragraphs[:4],
            Paragraph("p5", ParagraphKind.BODY, 1, 4, 5, fixed=True),
            Paragraph("p4", ParagraphKind.BODY, 1, 5, 8),
        ),
    )
    faults = swapped.check_invariants()
    assert any("p5 is fixed in last place, but the last" in line for line in faults)
    two = Structure(
        fixed.sentences,
        (*paragraphs[:4], Paragraph("p4", ParagraphKind.BODY, 1, 4, 5, fixed=True), paragraphs[5]),
    )
    assert any("more than one paragraph is fixed" in line for line in two.check_invariants())


# ====================================================================== the Restructurer

OUTLINE = Outline(
    Metric("A made-up metric.", ILLUSTRATIVE_SCALE, "m-test"),
    (OutlineSection("Guide", "A made-up part.", (), 100),),
)


def name_of(structure: Structure, paragraph: Paragraph | str) -> str:
    return structure.text_of(paragraph).split()[0].strip(".")


def piece(
    *paragraphs: tuple[str, Sequence[float]],
    links: dict[tuple[str, str], float] | None = None,
    default: float = 0.5,
    fix: bool = True,
) -> tuple[Structure, PairTable]:
    """A measured work with no heading, and its pair table.

    Each paragraph is ``(name, utilities)``: one sentence per utility. ``links`` gives the
    disjointedness of a pair of paragraphs by name (the title is ``Guide``).
    """
    parts: list[tuple[str, list[str]]] = [("title", ["Guide"])]
    utilities = [1.0]
    for name, values in paragraphs:
        parts.append(("body", [f"{name} sentence {n}." for n in range(1, len(values) + 1)]))
        utilities += list(values)
    structure = Structure.from_texts(parts)

    def link(first: Paragraph, second: Paragraph) -> float:
        return (links or {}).get((name_of(structure, first), name_of(structure, second)), default)

    scores = {
        sentence.id: UtilityScore(value, Reason.SIGNAL if value > 0 else Reason.IRRELEVANT)
        for sentence, value in zip(structure.sentences, utilities, strict=True)
    }
    order = structure.paragraphs
    disjointedness = {order[0].id: 1.0}
    disjointedness.update(
        {after.id: link(before, after) for before, after in zip(order, order[1:], strict=False)}
    )
    structure = structure.with_scores(scores, disjointedness)
    if fix:
        structure = structure.with_last_paragraph_fixed()
    table = PairTable(
        {
            (a, b): link(structure.paragraph(a), structure.paragraph(b))
            for a, b in PairTable.required_pairs(structure)
        }
    )
    return structure, table


def reshuffled(structure: Structure, table: PairTable, parameters: Parameters | None = None):
    parameters = parameters or Parameters()
    measurement = Measurement.of(structure, OUTLINE, parameters)
    result = reshuffle_in_detail(structure, measurement, table, parameters)
    # The replay property (ADR 0012): the same four arguments give the same answer, and the
    # operations, applied in turn to the input, give the output.
    again, operations = reshuffle(structure, measurement, table, parameters)
    assert again == result.structure and operations == result.operations
    replayed = structure
    for operation in result.operations:
        replayed = operation.apply(replayed)
    assert replayed == result.structure
    return result


def names(structure: Structure) -> list[str]:
    return [name_of(structure, paragraph) for paragraph in structure.body_paragraphs]


# The cheapest order of all four paragraphs starts with Omega. With Omega kept last, the
# cheapest order of the other three is Alpha, Gamma, Beta, because of the link into Omega.
PULL_FORWARD = {
    ("Guide", "Omega"): 0.1,
    ("Omega", "Alpha"): 0.1,
    ("Alpha", "Beta"): 0.1,
    ("Beta", "Gamma"): 0.1,
    ("Alpha", "Gamma"): 0.1,
    ("Gamma", "Beta"): 0.1,
    ("Beta", "Omega"): 0.1,
}
FOUR = (("Alpha", [2, 2]), ("Beta", [2, 2]), ("Gamma", [2, 2]), ("Omega", [2, 2]))


def test_reorder_would_move_the_last_paragraph_and_does_not_when_it_is_fixed():
    plain, table = piece(*FOUR, links=PULL_FORWARD, default=0.9, fix=False)
    assert names(reshuffled(plain, table).structure) == ["Omega", "Alpha", "Beta", "Gamma"]

    fixed, table = piece(*FOUR, links=PULL_FORWARD, default=0.9)
    result = reshuffled(fixed, table)
    assert names(result.structure) == ["Alpha", "Gamma", "Beta", "Omega"]
    assert result.structure.paragraphs[-1].fixed
    moves = [o for o in result.operations if o.kind is OperationKind.MOVE]
    assert moves and all(o.ids[0] != fixed.paragraphs[-1].id for o in moves)
    # The cost counts the link from the last free paragraph into the fixed one: 0.9 + 0.1 +
    # 0.1 + 0.9 before, 0.9 + 0.1 + 0.1 + 0.1 after.
    assert moves[0].scores["cost_before"] == pytest.approx(2.0)
    assert moves[0].scores["cost_after"] == pytest.approx(1.2)


def test_reorder_leaves_a_section_alone_when_only_one_paragraph_is_free():
    fixed, table = piece(("Alpha", [2, 2]), ("Omega", [2, 2]), links={("Guide", "Omega"): 0.0})
    result = reshuffled(fixed, table, Parameters(eps_r=0.0))
    assert result.operations == () and names(result.structure) == ["Alpha", "Omega"]
    plain, table = piece(
        ("Alpha", [2, 2]), ("Omega", [2, 2]), links={("Guide", "Omega"): 0.0}, fix=False
    )
    assert names(reshuffled(plain, table, Parameters(eps_r=0.0)).structure) == ["Omega", "Alpha"]


def test_a_large_section_is_improved_around_its_fixed_paragraph():
    many = tuple((f"P{n}", [2, 2]) for n in range(1, 10)) + (("Omega", [2, 2]),)
    links = {("Guide", "Omega"): 0.0, ("Omega", "P1"): 0.0, ("P9", "P1"): 0.0, ("Guide", "P9"): 0.0}
    fixed, table = piece(*many, links=links, default=0.6)
    result = reshuffled(fixed, table, Parameters(r_exact=3, eps_r=0.0))
    assert names(result.structure)[-1] == "Omega" and result.structure.paragraphs[-1].fixed
    assert names(result.structure)[:2] == ["P9", "P1"]


BIG_LAST = (("Alpha", [2, 2]), ("Beta", [2, 2]), ("Gamma", [2, 2]), ("Omega", [2] * 6))


def test_split_would_divide_the_last_paragraph_and_does_not_when_it_is_fixed():
    plain, table = piece(*BIG_LAST, fix=False)
    result = reshuffled(plain, table)
    assert [o.kind for o in result.operations] == [OperationKind.SPLIT]
    assert [p.id for p in result.structure.body_paragraphs][-2:] == ["p4.1", "p4.2"]

    fixed, table = piece(*BIG_LAST)
    result = reshuffled(fixed, table)
    assert result.operations == ()
    assert result.structure == fixed
    assert result.signal_band == (2.0, 8.0)  # its signal still counts in the median
    assert (
        "Paragraph p4 is above the split threshold (12 > 8) but is fixed in last place and is "
        "never divided (ADR 0023)."
    ) in result.notes


THIN_LAST = (("Alpha", [2, 2]), ("Beta", [2, 2]), ("Gamma", [2, 2]), ("Omega", [1]))


def test_merge_would_join_the_last_paragraph_and_does_not_when_it_is_fixed():
    plain, table = piece(*THIN_LAST, fix=False)
    result = reshuffled(plain, table)
    assert [(o.kind, o.ids) for o in result.operations] == [(OperationKind.MERGE, ("p3", "p4"))]

    fixed, table = piece(*THIN_LAST)
    result = reshuffled(fixed, table)
    assert result.operations == () and result.structure == fixed
    assert (
        "Paragraph p4 stays below the merge threshold (1 < 2): it is fixed in last place and "
        "is never merged (ADR 0023)."
    ) in result.notes


THIN_BEFORE_LAST = (("Alpha", [2, 2]), ("Beta", [2, 2]), ("Gamma", [1]), ("Omega", [2, 2]))


def test_a_thin_paragraph_is_not_merged_into_the_fixed_one():
    # Gamma is thin and its link into Omega is the lower one, so it would join Omega.
    links = {("Gamma", "Omega"): 0.1, ("Beta", "Gamma"): 0.6}
    plain, table = piece(*THIN_BEFORE_LAST, links=links, fix=False)
    result = reshuffled(plain, table)
    assert [(o.kind, o.ids) for o in result.operations] == [(OperationKind.MERGE, ("p3", "p4"))]

    fixed, table = piece(*THIN_BEFORE_LAST, links=links)
    result = reshuffled(fixed, table)
    assert [(o.kind, o.ids) for o in result.operations] == [(OperationKind.MERGE, ("p2", "p3"))]
    assert result.structure.paragraphs[-1].id == "p4" and result.structure.paragraphs[-1].fixed


def test_a_thin_paragraph_whose_only_neighbour_is_fixed_stays_as_it_is():
    fixed, table = piece(("Alpha", [4, 4]), ("Gamma", [1]), ("Omega", [2, 2]))
    result = reshuffled(fixed, table)  # Alpha and Gamma together would be above tau_hi
    assert result.operations == ()
    assert any("p2 stays below the merge threshold" in note for note in result.notes)


def test_noise_is_removed_from_a_fixed_paragraph():
    fixed, table = piece(
        ("Alpha", [2, 2]), ("Beta", [2, 2]), ("Gamma", [2, 2]), ("Omega", [2, -1, 2])
    )
    result = reshuffled(fixed, table)
    assert [(o.kind, o.ids) for o in result.operations] == [(OperationKind.REMOVE, ("s9",))]
    last = result.structure.paragraphs[-1]
    assert last.fixed and last.id == "p4"
    assert [s.id for s in result.structure.sentences_of(last)] == ["s8", "s10"]


def test_a_fixed_paragraph_that_is_all_noise_is_removed_and_nothing_is_fixed_after():
    fixed, table = piece(("Alpha", [2, 2]), ("Beta", [2, 2]), ("Gamma", [2, 2]), ("Omega", [-1]))
    result = reshuffled(fixed, table)
    assert names(result.structure) == ["Alpha", "Beta", "Gamma"]
    assert result.structure.fixed_paragraph is None
    assert "Removed paragraph p4: no sentences were left." in result.notes


def test_the_restructurer_refuses_a_structure_whose_fixed_paragraph_is_not_last():
    fixed, table = piece(*FOUR)
    paragraphs = list(fixed.paragraphs)
    broken = Structure(
        fixed.sentences,
        (
            *paragraphs[:3],
            Paragraph("p4", ParagraphKind.BODY, 0, 5, 7, 0.5, fixed=True),
            Paragraph("p3", ParagraphKind.BODY, 0, 7, 9, 0.5),
        ),
    )
    with pytest.raises(StructureError, match="fixed in last place, but the last"):
        reshuffle(broken, Measurement.of(broken, OUTLINE, Parameters()), table, Parameters())


@pytest.mark.parametrize("seed", range(150))
def test_random_works_keep_their_fixed_paragraph_and_reshuffle_the_rest(seed):
    rng = random.Random(seed)
    plain, table = random_work(rng, sections=rng.randint(1, 3), most=rng.choice([2, 4, 6]))
    fixed = plain.with_last_paragraph_fixed()
    parameters = Parameters(eps_r=0.0)
    outline = outline_for(fixed)
    result = reshuffle_in_detail(
        fixed, Measurement.of(fixed, outline, parameters), table, parameters
    )
    replayed = fixed
    for operation in result.operations:
        replayed = operation.apply(replayed)
    assert replayed == result.structure
    assert result.structure.check_invariants(outline, original=fixed) == []

    last = fixed.paragraphs[-1]
    section = last.section
    for operation in result.operations:
        if operation.kind is not OperationKind.REMOVE:
            assert last.id not in operation.ids
    kept = [s.id for s in fixed.sentences_of(last) if not s.is_noise or s.reason is Reason.REPEATS]
    ids = [paragraph.id for paragraph in result.structure.paragraphs]
    if last.id in ids:
        end = result.structure.paragraphs[-1]
        assert end.id == last.id and end.fixed
        left = [s.id for s in result.structure.sentences_of(end)]
        assert set(kept) >= set(left) >= {s.id for s in fixed.sentences_of(last) if s.is_signal}
    else:
        assert not any(s.is_signal for s in fixed.sentences_of(last))
        assert result.structure.fixed_paragraph is None

    # Step 1 gives the other paragraphs of the last section their cheapest order before the
    # fixed one, counting the link into it; the sections before it are reordered as ever.
    moved = applied(fixed, result.operations, {OperationKind.MOVE})
    free = [paragraph.id for paragraph in fixed.section_body(section)][:-1]
    after = [paragraph.id for paragraph in moved.section_body(section)]
    assert after[-1] == last.id and sorted(after[:-1]) == sorted(free)
    if len(free) >= 2:
        anchor = fixed.anchors[section].id
        start = [table.link(anchor, b) for b in free]
        links = [[0.0 if a == b else table.link(a, b) for b in free] for a in free]
        into = [table.link(b, last.id) for b in free]
        best = brute_force(start, links, into)
        current = order_cost(range(len(free)), start, links, into)
        wanted = list(range(len(free)))
        if order_cost(best, start, links, into) < current - TOLERANCE:
            wanted = list(best)
        assert after[:-1] == [free[i] for i in wanted]

    def moves_elsewhere(operations):
        return [
            o.to_dict()
            for o in operations
            if o.kind is OperationKind.MOVE and o.scores["section"] != section
        ]

    measured = Measurement.of(plain, outline, parameters)
    usual = reshuffle_in_detail(plain, measured, table, parameters)
    assert moves_elsewhere(result.operations) == moves_elsewhere(usual.operations)


# ====================================================================== whole runs

HEADLESS = (
    "# Guide\n\n"
    "Alpha opens the piece (k0). Alpha sets the scene.\n\n"
    "Beta makes a point (k1). Beta adds a detail.\n\n"
    "Gamma makes a point (k2). Gamma adds a detail.\n\n"
    "{last}\n"
)
"""A title and four paragraphs, with no heading: one section, anchored by the title (HO-3)."""

CONCLUSION = "Omega closes the piece. Omega filler line here. Omega asks the reader to act."


def headless(last: str = CONCLUSION) -> str:
    return HEADLESS.format(last=last)


def one_section(*extra: KeyPoint) -> Outline:
    points = (
        KeyPoint("k0", "The promise", 1),
        KeyPoint("k1", "The first point", 1),
        KeyPoint("k2", "The second point", 1),
        *extra,
    )
    return Outline(
        Metric("Shows the reader the method.", ILLUSTRATIVE_SCALE, "m1"),
        (OutlineSection("Guide", "There is a method.", points, 120),),
    )


def run_piece(
    folder: Path,
    draft: str,
    *,
    fix: bool = True,
    outline: Outline | None = None,
    links: dict[tuple[str, str], float] | None = None,
    default: float = 0.4,
    **parts,
):
    """One run of the real Controller, Segmenter and Restructurer over scripted scores.

    No ``outline_check`` is given: PL-5 and PL-6 are requirements on the Planner and do not
    apply to a draft handed over with its outline.
    """
    parameters = parts.get("parameters") or Parameters()
    plan = Plan(fakes.brief(), outline or one_section())
    parts.setdefault("planner", fakes.ScriptedPlanner(plan))
    parts.setdefault("drafter", fakes.ScriptedDrafter([draft]))
    parts.setdefault(
        "measurer", fakes.ScriptedMeasurer(parameters, link=fakes.links(links, default))
    )
    parts.setdefault("finalizer", runs.CheckingFinalizer(parameters))
    controller = Controller(**parts)
    return controller.run(fakes.brief(), folder, plan=plan, draft=draft, fix_last_paragraph=fix)


def first_words(structure: Structure) -> list[str]:
    return [fakes.name_of(structure, paragraph) for paragraph in structure.body_paragraphs]


def assert_conforms(folder: Path, checks: int) -> dict[str, str]:
    result = check_record(folder)
    lines = [f"{c.name}: {f.line()}" for c in result.checks for f in c.findings]
    assert result.conforms, "\n".join(lines)
    assert len(result.checks) == checks
    return {check.name: check.summary for check in result.checks}


def record_bytes(folder: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_a_run_keeps_its_conclusion_last_where_reordering_would_have_moved_it(tmp_path):
    plain = run_piece(tmp_path / "plain", headless(), fix=False, links=PULL_FORWARD, default=0.9)
    assert plain.outcome is Outcome.CONVERGED
    assert first_words(plain.report.final.structure) == ["Omega", "Alpha", "Beta", "Gamma"]
    assert plain.text.rstrip().endswith("Gamma adds a detail.")

    result = run_piece(tmp_path / "fixed", headless(), links=PULL_FORWARD, default=0.9)
    assert result.outcome is Outcome.CONVERGED
    record = RunRecord.load(tmp_path / "fixed")
    assert record.fixed_paragraph == "p4" and record.journal["fixed_paragraph"] == "p4"
    for entry in record.passes:
        assert entry.structure.paragraphs[-1].id == "p4" and entry.structure.paragraphs[-1].fixed
    assert first_words(record.passes[0].structure) == ["Alpha", "Beta", "Gamma", "Omega"]
    assert first_words(record.passes[1].structure) == ["Alpha", "Gamma", "Beta", "Omega"]
    kinds = [o.kind for o in record.passes[0].operations]
    assert OperationKind.MOVE in kinds and OperationKind.REMOVE in kinds
    # The conclusion closes the text, and its noise sentence was still removed (HO-4).
    assert result.text.rstrip().endswith("Omega closes the piece. Omega asks the reader to act.")
    assert "filler" not in result.text

    summaries = assert_conforms(tmp_path / "fixed", len(CHECKS) + 1)
    assert summaries["fixed-paragraph"].startswith(
        "Paragraph p4 was fixed in last place and is the last paragraph of 10 structure(s)"
    )
    assert_conforms(tmp_path / "plain", len(CHECKS))


def test_a_run_does_not_divide_a_conclusion_that_a_split_would_have_divided(tmp_path):
    long_last = " ".join(f"Omega makes closing remark {n}." for n in range(1, 7))
    plain = run_piece(tmp_path / "plain", headless(long_last), fix=False)
    assert [o.kind for o in plain.report.passes[0].operations] == [OperationKind.SPLIT]
    assert first_words(plain.report.final.structure) == ["Alpha", "Beta", "Gamma", "Omega", "Omega"]

    result = run_piece(tmp_path / "fixed", headless(long_last))
    assert result.outcome is Outcome.CONVERGED and result.stop is StopReason.UNCHANGED
    (only,) = result.report.passes
    assert only.operations == ()
    assert any("fixed in last place and is never divided" in note for note in only.notes)
    last = result.report.final.structure.paragraphs[-1]
    assert last.fixed and last.size == 6
    summaries = assert_conforms(tmp_path / "fixed", len(CHECKS) + 1)
    assert "0 split(s), 0 merge(s)" in summaries["split-merge"]


def test_a_run_does_not_merge_a_conclusion_that_a_merge_would_have_joined(tmp_path):
    short_last = "Omega asks the reader to act."
    plain = run_piece(tmp_path / "plain", headless(short_last), fix=False)
    assert [o.kind for o in plain.report.passes[0].operations] == [OperationKind.MERGE]
    assert first_words(plain.report.final.structure) == ["Alpha", "Beta", "Gamma"]

    result = run_piece(tmp_path / "fixed", headless(short_last))
    assert result.outcome is Outcome.CONVERGED
    (only,) = result.report.passes
    assert only.operations == ()
    assert any("fixed in last place and is never merged" in note for note in only.notes)
    assert first_words(result.report.final.structure) == ["Alpha", "Beta", "Gamma", "Omega"]
    assert result.text.rstrip().endswith(short_last)
    assert_conforms(tmp_path / "fixed", len(CHECKS) + 1)


def test_a_run_removes_a_noise_sentence_from_its_conclusion(tmp_path):
    result = run_piece(tmp_path / "run", headless())
    first = result.report.passes[0]
    (removal,) = first.operations
    assert removal.kind is OperationKind.REMOVE
    removed = first.structure.sentence(removal.ids[0])
    assert removed.text == "Omega filler line here."
    assert first.structure.paragraph_of(removed.id).fixed
    last = result.report.final.structure.paragraphs[-1]
    assert last.fixed and last.id == "p4"
    assert result.report.final.structure.text_of(last) == (
        "Omega closes the piece. Omega asks the reader to act."
    )
    assert_conforms(tmp_path / "run", len(CHECKS) + 1)


def test_a_conclusion_that_is_all_noise_goes_and_the_record_still_conforms(tmp_path):
    result = run_piece(tmp_path / "run", headless("Omega filler line here."))
    assert result.outcome is Outcome.CONVERGED
    record = RunRecord.load(tmp_path / "run")
    assert record.fixed_paragraph == "p4"
    assert record.passes[0].structure.paragraphs[-1].fixed
    assert all(entry.structure.fixed_paragraph is None for entry in record.passes[1:])
    assert first_words(record.passes[-1].structure) == ["Alpha", "Beta", "Gamma"]
    summaries = assert_conforms(tmp_path / "run", len(CHECKS) + 1)
    assert "until its last sentence was removed as noise (pass 1, after the prune step)" in (
        summaries["fixed-paragraph"]
    )


def test_a_redraft_goes_in_before_the_fixed_paragraph(tmp_path):
    outline = one_section(KeyPoint("k3", "The third point", 1))
    result = run_piece(
        tmp_path / "run",
        headless(),
        outline=outline,
        drafter=fakes.ScriptedDrafter([headless()], ["Epsilon restates the point (k3)."]),
    )
    assert result.outcome is Outcome.CONVERGED
    record = RunRecord.load(tmp_path / "run")
    (redraft,) = record.journal["redrafts"]
    assert redraft["paragraphs"][0]["after"] == "p3"  # not p4, the conclusion
    assert first_words(record.passes[1].structure) == ["Alpha", "Beta", "Gamma", "Epsilon", "Omega"]
    assert record.passes[1].structure.paragraphs[-1].fixed
    assert any(
        "added to section 0, before the paragraph fixed in last place" in note
        for note in record.passes[0].notes
    )
    assert result.text.rstrip().endswith("Omega asks the reader to act.")
    assert_conforms(tmp_path / "run", len(CHECKS) + 1)


def test_a_draft_that_ends_with_a_heading_has_no_paragraph_to_fix(tmp_path):
    outline = Outline(
        Metric("Shows the reader the method.", ILLUSTRATIVE_SCALE, "m1"),
        (
            OutlineSection("Guide", "There is a method.", (KeyPoint("k0", "The promise", 1),), 60),
            OutlineSection("First", "It has a part.", (), 60),
        ),
    )
    draft = "# Guide\n\nAlpha opens the piece (k0). Alpha sets the scene.\n\n## First\n"
    plain = run_piece(tmp_path / "plain", draft, fix=False, outline=outline)
    assert plain.outcome is Outcome.CONVERGED  # as before: such a draft is accepted

    result = run_piece(tmp_path / "fixed", draft, outline=outline)
    assert result.outcome is Outcome.REJECTED and result.stop is StopReason.DRAFT_REJECTED
    journal = RunRecord.load(tmp_path / "fixed").journal
    assert "fixed_paragraph" not in journal
    assert all(
        attempt["faults"]
        == [
            "the draft ends with a heading; its last paragraph must be body text, because "
            "that paragraph is kept in last place"
        ]
        for attempt in journal["drafting"]
    )
    checked = check_record(tmp_path / "fixed")  # nothing was fixed, so no check for it
    assert [check.name for check in checked.checks] == [check.name for check in CHECKS]


class MovesTheLastParagraph:
    """A Restructurer that ignores the mark and puts the last paragraph first."""

    def reshuffle(self, structure, measurement, pair_table, parameters):
        blocks = [(p, structure.sentences_of(p)) for p in structure.paragraphs]
        blocks.insert(1, blocks.pop())
        return Structure._from_blocks(blocks), ()


def test_a_restructurer_that_moves_the_fixed_paragraph_has_its_reshuffle_discarded(tmp_path):
    result = run_piece(tmp_path / "run", headless(), restructurer=MovesTheLastParagraph())
    assert result.outcome is Outcome.PARTIAL and result.stop is StopReason.RESHUFFLE_FAULT
    assert "is fixed in last place, but the last paragraph is" in " ".join(result.report.notes)
    assert first_words(result.report.final.structure)[-1] == "Omega"
    assert_conforms(tmp_path / "run", len(CHECKS) + 1)


def test_the_module_function_takes_the_option_too(tmp_path):
    from shannon_writer.core.controller import run

    plan = Plan(fakes.brief(), one_section())
    result = run(
        fakes.brief(),
        tmp_path / "run",
        planner=fakes.ScriptedPlanner(plan),
        drafter=fakes.ScriptedDrafter([headless()]),
        measurer=fakes.ScriptedMeasurer(),
        finalizer=runs.CheckingFinalizer(),
        fix_last_paragraph=True,
    )
    assert result.outcome is Outcome.CONVERGED
    assert RunRecord.load(tmp_path / "run").fixed_paragraph == "p4"


# ====================================================================== a run that fixes nothing


def test_a_run_that_fixes_nothing_leaves_no_trace_of_the_option(tmp_path):
    runs.worked_run(tmp_path / "worked")
    runs.fake_run(tmp_path / "fake")
    for folder in (tmp_path / "worked", tmp_path / "fake"):
        files = record_bytes(folder)
        assert files and all(b"fixed" not in content for content in files.values())
        record = RunRecord.load(folder)
        assert record.fixed_paragraph is None and "fixed_paragraph" not in record.journal
        assert all(entry.structure.fixed_paragraph is None for entry in record.passes)
        result = check_record(folder)
        assert [check.name for check in result.checks] == [check.name for check in CHECKS]
        assert FIXED_PARAGRAPH_CHECK.name not in {check.name for check in result.checks}


def test_saying_no_to_the_option_is_the_same_as_not_giving_it(tmp_path):
    plan = Plan(fakes.brief(), one_section())

    def controller() -> Controller:
        return Controller(
            planner=fakes.ScriptedPlanner(plan),
            drafter=fakes.ScriptedDrafter([headless()]),
            measurer=fakes.ScriptedMeasurer(link=fakes.links(PULL_FORWARD, 0.9)),
            finalizer=runs.CheckingFinalizer(),
        )

    controller().run(fakes.brief(), tmp_path / "default")
    controller().run(fakes.brief(), tmp_path / "false", fix_last_paragraph=False)
    assert record_bytes(tmp_path / "default") == record_bytes(tmp_path / "false")
    controller().run(fakes.brief(), tmp_path / "true", fix_last_paragraph=True)
    assert record_bytes(tmp_path / "default") != record_bytes(tmp_path / "true")


def dumped(data) -> str:
    """JSON as the Controller writes a record file."""
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def test_a_record_made_before_the_option_reads_writes_and_replays_byte_for_byte():
    """``tests/fixtures/reorder-margin-run`` was written by a real run before a paragraph could
    be fixed. Reading each pass and writing it again gives the file's bytes, and the Restructurer
    gives, from each pass, the very operations and structure the record holds."""
    folder = FIXTURES / "reorder-margin-run"
    record = RunRecord.load(folder)
    assert record.fixed_paragraph is None
    paths = sorted((folder / "passes").glob("pass-*.json"))
    assert len(paths) == len(record.passes) >= 2
    for path, entry in zip(paths, record.passes, strict=True):
        assert dumped(PassRecord.load_json(path).to_dict()) == path.read_text(encoding="utf-8")
        if entry.pair_table is None:
            continue
        result = reshuffle_in_detail(
            entry.structure, entry.measurement, entry.pair_table, record.parameters
        )
        assert [o.to_dict() for o in result.operations] == [o.to_dict() for o in entry.operations]
        following = next((p for p in record.passes if p.number == entry.number + 1), None)
        if following is not None:
            assert dumped(result.structure.without_scores().to_dict()) == dumped(
                following.structure.without_scores().to_dict()
            )
    assert dumped(record.report.to_dict()) == (folder / "report.json").read_text(encoding="utf-8")
    assert len(check_record(folder).checks) == len(CHECKS)


# ====================================================================== the check on a bad record


@pytest.fixture
def fixed_run(tmp_path) -> Path:
    folder = tmp_path / "fixed"
    result = run_piece(folder, headless(), links=PULL_FORWARD, default=0.9)
    assert result.outcome is Outcome.CONVERGED
    return folder


def failed(folder: Path) -> dict[str, list[str]]:
    return {
        check.name: [finding.line() for finding in check.findings]
        for check in check_record(folder).checks
        if check.status is Status.FAIL
    }


def swap_last_two(entry: dict) -> None:
    """Put the conclusion before the paragraph that came before it, keeping the slices right."""
    structure = entry["measurement"]["structure"]
    paragraphs, sentences = structure["paragraphs"], structure["sentences"]
    before, last = paragraphs[-2], paragraphs[-1]
    first = sentences[before["start"] : before["stop"]]
    second = sentences[last["start"] : last["stop"]]
    sentences[before["start"] :] = second + first
    last["start"], last["stop"] = before["start"], before["start"] + len(second)
    before["start"], before["stop"] = last["stop"], last["stop"] + len(first)
    paragraphs[-2:] = [last, before]


def test_the_check_fails_when_the_fixed_paragraph_is_not_last(fixed_run):
    runs.edit_pass(fixed_run, 2, swap_last_two)
    lines = failed(fixed_run)["fixed-paragraph"]
    assert lines[0] == "pass 2: expected paragraph p4 as the last paragraph; found p2 is last"


def test_the_check_fails_when_the_record_does_not_name_the_fixed_paragraph(fixed_run):
    runs.edit(fixed_run, "run.json", lambda journal: journal.pop("fixed_paragraph") and None)
    result = check_record(fixed_run)
    assert len(result.checks) == len(CHECKS) + 1  # the marks alone call for the check
    assert set(failed(fixed_run)) == {"fixed-paragraph"}


def test_the_check_fails_when_a_structure_has_lost_the_mark(fixed_run):
    def unmark(entry: dict) -> None:
        for paragraph in entry["measurement"]["structure"]["paragraphs"]:
            paragraph.pop("fixed", None)

    runs.edit_pass(fixed_run, 2, unmark)
    lines = failed(fixed_run)["fixed-paragraph"]
    assert "pass 2: expected paragraph p4, and no other, marked as fixed; found marked: none" in (
        lines
    )


def test_the_check_fails_when_the_fixed_paragraph_vanishes_without_being_pruned(fixed_run):
    def drop_last(entry: dict) -> None:
        structure = entry["measurement"]["structure"]
        last = structure["paragraphs"].pop()
        del structure["sentences"][last["start"] :]

    runs.edit_pass(fixed_run, 2, drop_last)
    lines = failed(fixed_run)["fixed-paragraph"]
    assert any("which only the prune step can remove" in line for line in lines)


def test_the_other_checks_do_not_expect_the_fixed_paragraph_to_be_moved_divided_or_merged(tmp_path):
    # Each of these records would fail RS-1 or RS-3/RS-4 if the checks ignored the mark: the
    # cheapest order moves the conclusion, the thresholds call for it to be divided or joined.
    run_piece(tmp_path / "reorder", headless(), links=PULL_FORWARD, default=0.9)
    long_last = " ".join(f"Omega makes closing remark {n}." for n in range(1, 7))
    run_piece(tmp_path / "split", headless(long_last))
    run_piece(tmp_path / "merge", headless("Omega asks the reader to act."))
    for name in ("reorder", "split", "merge"):
        assert failed(tmp_path / name) == {}

    # And they still catch a wrong reshuffle of the free paragraphs: undo the reorder's moves.
    def no_moves(entry: dict) -> None:
        entry["operations"] = [o for o in entry["operations"] if o["kind"] != "move"]

    runs.edit_pass(tmp_path / "reorder", 1, no_moves)
    assert "reorder" in failed(tmp_path / "reorder")


# ====================================================================== no heading, real components

BASIL_TITLE = "Why basil dies"
BASIL = f"""# {BASIL_TITLE}

Basil dies in most kitchens within a month. Two habits keep it alive all summer.

Basil needs six hours of direct sun each day. A south window gives it that.

This is a filler line about nothing. Water the pot only when the top of the soil is dry.

Sun and careful watering are all it takes. Start with the window today.
"""


def basil_plan() -> Plan:
    brief = Brief(
        title=BASIL_TITLE,
        form="persuasive article",
        overall_thought="Basil lives all summer with enough sun and careful watering.",
        reader_goal="Keep a basil plant alive.",
        reader="Someone who has killed a supermarket basil plant.",
    )
    outline = Outline(
        Metric("Progress toward keeping a basil plant alive.", UTILITY_SCALE, "m1"),
        (
            OutlineSection(
                BASIL_TITLE,
                "Basil lives all summer with enough sun and careful watering.",
                (KeyPoint("k1", "Six hours of sun", 1), KeyPoint("k2", "Water when dry", 1)),
                80,
            ),
        ),
    )
    return Plan(brief, outline)


@pytest.mark.parametrize("fix", [False, True])
def test_a_title_and_four_paragraphs_with_no_heading_runs_and_passes_shannon_check(
    tmp_path, capsys, fix
):
    """HO-3, with the real Segmenter, Measurer, Restructurer and Finalizer over fake models."""
    made = e2e_fakes.components()
    plan = basil_plan()
    controller = Controller(
        planner=made.run_planner,
        drafter=made.drafter,
        measurer=made.measurer,
        finalizer=made.finalizer,
        segmenter=made.segmenter,
        parameters=made.parameters,
        scoring_retries=0,
        usage=made.usage_counts,
    )
    folder = tmp_path / "run"
    result = controller.run(plan.brief, folder, plan=plan, draft=BASIL, fix_last_paragraph=fix)
    assert result.outcome is Outcome.CONVERGED
    assert result.outline is not None and result.outline.headings == ()
    final = result.report.final.structure
    assert [p.kind for p in final.paragraphs] == [ParagraphKind.TITLE] + [ParagraphKind.BODY] * 4
    assert {p.section for p in final.paragraphs} == {0}
    assert e2e_fakes.FILLER not in result.text
    assert result.text.rstrip().endswith("Start with the window today.")
    assert final.paragraphs[-1].fixed is fix

    assert main(["check", str(folder)]) == 0
    out = capsys.readouterr().out.splitlines()
    count = len(CHECKS) + (1 if fix else 0)
    assert out[-1] == (
        f"{count} checks: {count} passed, 0 failed, 0 not applicable. The run conforms."
    )
    assert any(line.startswith("PASS  HO-4") for line in out) is fix


def test_a_work_with_two_body_paragraphs_and_no_heading_skips_split_and_merge(tmp_path):
    draft = "# Guide\n\nAlpha opens the piece (k0). Beta makes a point (k1).\n\nOmega ends (k2).\n"
    result = run_piece(tmp_path / "run", draft)
    assert result.outcome is Outcome.CONVERGED
    (only,) = result.report.passes
    assert "Split and merge skipped: 2 body paragraph(s), fewer than three." in only.notes
    summaries = assert_conforms(tmp_path / "run", len(CHECKS) + 1)
    assert "skipped, 2 body paragraph(s), fewer than three" in summaries["split-merge"]
    assert "the cap on the opening's share does not apply" in summaries["plan-spread"]


def test_the_opening_cap_still_applies_to_a_work_with_headings(tmp_path):
    result = runs.fake_run(
        tmp_path / "run", planner=fakes.ScriptedPlanner(fakes.plan(5)), outline_check=None
    )
    assert result.outcome is Outcome.CONVERGED
    lines = failed(tmp_path / "run")["plan-spread"]
    assert any("the opening: expected at most 20% of the planned utility" in line for line in lines)


def test_an_operation_on_a_fixed_paragraph_cannot_be_replayed():
    fixed, _ = piece(*FOUR)
    for operation in (
        Operation.move("p4", 0),
        Operation.move("p1", 3),
        Operation.split("p4", "s8"),
        Operation.merge("p3", "p4"),
    ):
        with pytest.raises(StructureError):
            operation.apply(fixed)
    assert Operation.remove("s9").apply(fixed).paragraphs[-1].fixed
