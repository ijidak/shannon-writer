"""Tests for the Restructurer: stage 2 of the edit loop (Section 5.4, Algorithm 3, RS-1 to RS-6)."""

import itertools
import math
import random
import time
from dataclasses import replace

import pytest

import worked_example
from shannon_writer.core import (
    ILLUSTRATIVE_SCALE,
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
    Reason,
    Restructurer,
    Sentence,
    Structure,
    StructureError,
    UtilityScore,
)
from shannon_writer.core.measurement import paragraph_signals, signal_thresholds
from shannon_writer.core.restructurer import (
    TOLERANCE,
    DefaultRestructurer,
    best_order,
    improved_order,
    order_cost,
    reshuffle,
    reshuffle_in_detail,
)

# ---------------------------------------------------------------------- helpers


def measure(structure: Structure, outline: Outline | None = None) -> Measurement:
    """The measurement of a structure that has all its scores attached."""
    return Measurement.of(structure, outline or outline_for(structure), Parameters())


def outline_for(structure: Structure) -> Outline:
    """An outline whose headings are the structure's, with no key points."""
    metric = Metric("A made-up metric.", ILLUSTRATIVE_SCALE, "m-test")
    sections = [
        OutlineSection(structure.text_of(anchor), "A made-up part.", (), 100)
        for anchor in structure.anchors
    ]
    return Outline(metric, tuple(sections))


def run(structure: Structure, table: PairTable, parameters: Parameters | None = None):
    return reshuffle_in_detail(structure, measure(structure), table, parameters or Parameters())


def section_cost(structure: Structure, table: PairTable, section: int) -> float:
    """Equation 3 for one section; a section with no body paragraphs has no links to price."""
    if not structure.section_body(section):
        return 0.0
    anchors = structure.anchors
    path = [anchors[section].id] + [p.id for p in structure.section_body(section)]
    if section + 1 < len(anchors):
        path.append(anchors[section + 1].id)
    return table.cost(path)


def total_cost(structure: Structure, table: PairTable) -> float:
    return math.fsum(section_cost(structure, table, j) for j in range(len(structure.anchors)))


def replay(structure: Structure, operations, kinds=None):
    """Apply the operations in turn; yield the structure after each one."""
    for operation in operations:
        if kinds is None or operation.kind in kinds:
            structure = operation.apply(structure)
            yield operation, structure


def applied(structure: Structure, operations, kinds) -> Structure:
    """The structure after applying, in turn, only the operations of the given kinds."""
    for operation in operations:
        if operation.kind in kinds:
            structure = operation.apply(structure)
    return structure


def total_signal(structure: Structure) -> float:
    return math.fsum(paragraph_signals(structure).values())


GRID = [round(0.1 * k, 1) for k in range(1, 10)]


def random_work(
    rng: random.Random, sections: int = 3, most: int = 6
) -> tuple[Structure, PairTable]:
    """A random measured structure and a full pair table for it, with ties likely."""
    sentences: list[Sentence] = []
    paragraphs: list[Paragraph] = []
    number = 0

    def add(pid: str, kind: ParagraphKind, section: int, made: list[Sentence]) -> None:
        start = len(sentences)
        sentences.extend(made)
        link = 1.0 if kind is ParagraphKind.TITLE else rng.choice(GRID)
        paragraphs.append(Paragraph(pid, kind, section, start, len(sentences), link))

    def anchor_sentence() -> list[Sentence]:
        nonlocal number
        number += 1
        return [Sentence(f"s{number}", f"Anchor {number}.", UtilityScore(1, Reason.SIGNAL))]

    def body_sentences() -> list[Sentence]:
        nonlocal number
        made = []
        for _ in range(rng.randint(1, 5)):
            number += 1
            utility = rng.choice([-1, 0, 1, 1, 2, 2, 3, 4])
            sid = f"s{number}"
            earlier = [s.id for s in sentences + made if s.score.reason is not None]
            if utility > 0:
                score = UtilityScore(utility, Reason.SIGNAL)
            elif earlier and rng.random() < 0.4:
                score = UtilityScore(utility, Reason.REPEATS, repeats=rng.choice(earlier))
            elif rng.random() < 0.2:
                score = UtilityScore(utility, Reason.KNOWN)
            else:
                score = UtilityScore(utility, Reason.IRRELEVANT)
            made.append(Sentence(sid, f"Made-up sentence {number}.", score))
        return made

    add("title", ParagraphKind.TITLE, 0, anchor_sentence())
    for section in range(sections + 1):
        if section > 0:
            add(f"h{section}", ParagraphKind.HEADING, section, anchor_sentence())
        for k in range(rng.randint(0 if section == 0 else 1, most)):
            add(f"p{section}_{k}", ParagraphKind.BODY, section, body_sentences())
    structure = Structure(tuple(sentences), tuple(paragraphs))
    table = PairTable({pair: rng.choice(GRID) for pair in PairTable.required_pairs(structure)})
    return structure, table


def brute_force(start, links, end):
    """Every order, cheapest first, and on a tie the smallest position by position."""
    count = len(start)
    return min(
        itertools.permutations(range(count)),
        key=lambda order: (round(order_cost(order, start, links, end), 6), order),
    )


def random_matrix(rng: random.Random, count: int, values=GRID):
    start = [rng.choice(values) for _ in range(count)]
    end = [rng.choice(values) for _ in range(count)]
    links = [[0.0 if i == j else rng.choice(values) for j in range(count)] for i in range(count)]
    return start, links, end


# ---------------------------------------------------------------------- the worked example


def test_worked_example_is_reproduced_exactly():
    draft = worked_example.structure()
    table = worked_example.pair_table()
    measurement = Measurement.of(draft, worked_example.outline(), worked_example.parameters())
    result = reshuffle_in_detail(draft, measurement, table, worked_example.parameters())
    after, operations = result.structure, result.operations

    # Step 1: the first section goes from A, B, C, D, E at 3.0 to A, C, D, B, E at 1.9.
    moves = [op for op in operations if op.kind is OperationKind.MOVE]
    assert [op.ids[0] for op in moves] == ["C", "D"]
    assert [op.scores["cost_before"] for op in moves] == pytest.approx([3.0, 3.0])
    assert [op.scores["cost_after"] for op in moves] == pytest.approx([1.9, 1.9])
    reordered = applied(draft, operations, {OperationKind.MOVE})
    assert [p.id for p in reordered.section_body(1)] == list(worked_example.BEST_ORDER)
    assert [p.id for p in reordered.section_body(2)] == ["F", "G"]
    assert section_cost(draft, table, 1) == pytest.approx(3.0)
    assert section_cost(reordered, table, 1) == pytest.approx(1.9)

    # Step 2: four sentences removed, G1 among them because F1 still precedes it.
    removed = [op.ids[0] for op in operations if op.kind is OperationKind.REMOVE]
    assert removed == ["A2", "C1", "E3", "G1"]

    # Thresholds 2 and 8; B is divided after its second sentence; C is joined with D.
    assert result.signal_band == (2.0, 8.0)
    splits = [op for op in operations if op.kind is OperationKind.SPLIT]
    assert [op.ids for op in splits] == [("B", "B2")]
    assert splits[0].scores["first_signal"] == 5 and splits[0].scores["second_signal"] == 6
    merges = [op for op in operations if op.kind is OperationKind.MERGE]
    assert [op.ids for op in merges] == [("C", "D")]
    assert merges[0].scores["link"] == pytest.approx(0.2)

    assert [p.id for p in after.body_paragraphs] == ["A", "C+D", "B.1", "B.2", "E", "F", "G"]
    assert list(paragraph_signals(after).values()) == [3, 2, 5, 6, 4, 5, 4]
    assert after.same_as(worked_example.after_one_pass())
    assert len(after.body_sentences) == 16
    assert after.check_invariants(worked_example.outline(), draft) == []


def test_operations_replay_to_the_result():
    draft = worked_example.structure()
    after, operations = reshuffle(draft, measure(draft), worked_example.pair_table(), Parameters())
    replayed = draft
    for operation in operations:
        replayed = operation.apply(replayed)
    assert replayed == after
    assert [Operation.from_dict(op.to_dict()) for op in operations] == list(operations)


def test_conforms_to_the_restructurer_protocol():
    restructurer = DefaultRestructurer()
    assert isinstance(restructurer, Restructurer)
    draft = worked_example.structure()
    table = worked_example.pair_table()
    assert restructurer.reshuffle(draft, measure(draft), table, Parameters()) == reshuffle(
        draft, measure(draft), table, Parameters()
    )


def test_same_inputs_give_the_same_outputs():
    rng = random.Random(7)
    for _ in range(20):
        structure, table = random_work(rng)
        first = run(structure, table)
        second = run(structure, table)
        assert first == second


def test_input_structure_is_not_changed():
    draft = worked_example.structure()
    copy = Structure.from_dict(draft.to_dict())
    run(draft, worked_example.pair_table())
    assert draft == copy


# ---------------------------------------------------------------------- properties of random works


@pytest.mark.parametrize("seed", range(60))
def test_properties_hold_on_random_works(seed):
    rng = random.Random(seed)
    structure, table = random_work(rng)
    outline = outline_for(structure)
    parameters = Parameters()
    result = run(structure, table, parameters)
    operations = result.operations
    texts = {s.id: s.text for s in structure.sentences}

    # The invariants hold after every operation, and no sentence text changes.
    for _, step in replay(structure, operations):
        assert step.check_invariants(outline, structure) == []
        assert all(texts[s.id] == s.text for s in step.sentences)
    assert len(result.structure.sentences) <= len(structure.sentences)

    # The steps run in the order RS-1, RS-2, RS-3, RS-4.
    rank = {
        OperationKind.MOVE: 0,
        OperationKind.REMOVE: 1,
        OperationKind.SPLIT: 2,
        OperationKind.MERGE: 3,
    }
    kinds = [rank[op.kind] for op in operations]
    assert kinds == sorted(kinds)

    # Reordering never raises total disjointedness; each section ends at its best order.
    reordered = applied(structure, operations, {OperationKind.MOVE})
    assert total_cost(reordered, table) <= total_cost(structure, table) + TOLERANCE
    for section in range(len(structure.anchors)):
        assert section_cost(reordered, table, section) <= (
            section_cost(structure, table, section) + TOLERANCE
        )

    # Pruning leaves total signal unchanged and leaves only signal and deferred repeats.
    pruned = applied(reordered, operations, {OperationKind.REMOVE})
    assert total_signal(pruned) == pytest.approx(total_signal(structure))
    position = {s.id: i for i, s in enumerate(reordered.sentences)}
    for sentence in pruned.body_sentences:
        if sentence.is_noise:
            assert sentence.reason is Reason.REPEATS
            assert position[sentence.repeats] > position[sentence.id]
    # ...and removes every other noise sentence.
    for sentence in reordered.body_sentences:
        kept = any(s.id == sentence.id for s in pruned.sentences)
        deferred = (
            sentence.reason is Reason.REPEATS and position[sentence.repeats] > position[sentence.id]
        )
        assert kept == (sentence.is_signal or deferred)

    # Split and merge keep total signal, and respect the thresholds.
    assert total_signal(result.structure) == pytest.approx(total_signal(structure))
    band = signal_thresholds(
        list(paragraph_signals(pruned).values()), parameters.theta_lo, parameters.theta_hi
    )
    assert result.signal_band == band or (band is not None and band[1] <= 0)
    if band is None:
        assert all(op.kind in (OperationKind.MOVE, OperationKind.REMOVE) for op in operations)
        return
    low, high = band
    final_signals = paragraph_signals(result.structure)
    for operation in operations:
        if operation.kind is OperationKind.SPLIT:
            assert operation.scores["signal"] > high
            for part in operation.created:
                part_signal = final_signals.get(part)
                if part_signal is None:  # merged into a larger paragraph afterwards
                    continue
                assert part_signal >= low - TOLERANCE
            assert operation.scores["first_signal"] >= low - TOLERANCE
            assert operation.scores["second_signal"] >= low - TOLERANCE
        if operation.kind is OperationKind.MERGE:
            assert operation.scores["signal"] < low
            assert final_signals[operation.created[0]] <= high + TOLERANCE
    # Nothing merged twice, and at most one split per paragraph.
    merged = [pid for op in operations if op.kind is OperationKind.MERGE for pid in op.ids]
    assert len(merged) == len(set(merged))
    split = [op.ids[0] for op in operations if op.kind is OperationKind.SPLIT]
    assert len(split) == len(set(split))


@pytest.mark.parametrize("seed", range(40))
def test_reorder_finds_the_best_order_with_the_tie_rule(seed):
    rng = random.Random(1000 + seed)
    count = rng.randint(1, 7)
    values = rng.choice([GRID, [0.2, 0.4, 0.6], [0.5]])
    start, links, end = random_matrix(rng, count, values)
    if rng.random() < 0.3:
        end = [0.0] * count  # the last section of a work has no next anchor
    assert best_order(start, links, end) == brute_force(start, links, end)


def test_a_tie_keeps_the_current_order():
    count = 5
    flat = [[0.0 if i == j else 0.4 for j in range(count)] for i in range(count)]
    assert best_order([0.4] * count, flat, [0.4] * count) == (0, 1, 2, 3, 4)
    structure, table = random_work(random.Random(3))
    table = PairTable({pair: 0.5 for pair in table.scores})
    assert not [op for op in run(structure, table).operations if op.kind is OperationKind.MOVE]


def test_a_tie_puts_the_earlier_paragraph_first():
    # Paragraph 0 -> 1 and 1 -> 0 cost the same; every other link is dearer.
    start = [0.1, 0.1, 0.9]
    links = [[0, 0.5, 0.1], [0.5, 0, 0.1], [0.9, 0.9, 0]]
    end = [0.1, 0.1, 0.1]
    # Orders 0, 1, 2 and 1, 0, 2 both cost 0.8; every other order costs more.
    assert best_order(start, links, end) == brute_force(start, links, end)
    assert best_order(start, links, end)[0] == 0


def test_reorder_is_only_adopted_when_cheaper():
    structure, table = random_work(random.Random(11), sections=2, most=4)
    current = run(structure, table)
    # Make the current order of every section free: nothing else can beat it.
    scores = dict(table.scores)
    for section in range(len(structure.anchors)):
        anchors = structure.anchors
        path = [anchors[section].id] + [p.id for p in structure.section_body(section)]
        if section + 1 < len(anchors):
            path.append(anchors[section + 1].id)
        for pair in zip(path, path[1:], strict=False):
            scores[pair] = 0.0
    free = run(structure, PairTable(scores))
    assert not [op for op in free.operations if op.kind is OperationKind.MOVE]
    assert current.structure.check_invariants() == []


def test_a_section_of_eight_is_solved_well_under_a_second():
    rng = random.Random(8)
    start, links, end = random_matrix(rng, 8, [round(rng.random(), 3) for _ in range(50)])
    began = time.perf_counter()
    order = best_order(start, links, end)
    elapsed = time.perf_counter() - began
    assert elapsed < 0.25
    assert order_cost(order, start, links, end) == pytest.approx(
        order_cost(brute_force(start, links, end), start, links, end)
    )


def test_a_whole_reshuffle_with_a_section_of_eight_is_fast():
    sentences = [
        Sentence("t", "A made-up title", UtilityScore(1, Reason.SIGNAL)),
        Sentence("h", "A made-up heading", UtilityScore(1, Reason.SIGNAL)),
    ]
    paragraphs = [
        Paragraph("title", ParagraphKind.TITLE, 0, 0, 1, 1.0),
        Paragraph("h1", ParagraphKind.HEADING, 1, 1, 2, 0.5),
    ]
    for k in range(8):
        start = len(sentences)
        sentences += [
            Sentence(f"x{k}_{n}", f"Sentence {n} of {k}.", UtilityScore(2, Reason.SIGNAL))
            for n in range(3)
        ]
        paragraphs.append(Paragraph(f"P{k}", ParagraphKind.BODY, 1, start, len(sentences), 0.5))
    structure = Structure(tuple(sentences), tuple(paragraphs))
    rng = random.Random(5)
    table = PairTable({pair: rng.random() for pair in PairTable.required_pairs(structure)})
    began = time.perf_counter()
    result = run(structure, table)
    assert time.perf_counter() - began < 1.0
    order = [p.id for p in result.structure.section_body(1)]
    ids = [f"P{k}" for k in range(8)]
    best = min(
        itertools.permutations(ids),
        key=lambda o: (round(table.cost(["h1", *o]), 9), [ids.index(x) for x in o]),
    )
    assert order == list(best)


def test_a_large_section_is_never_made_worse():
    rng = random.Random(21)
    for count in (9, 12, 20, 30):
        start, links, end = random_matrix(rng, count, [round(rng.random(), 2) for _ in range(30)])
        began = time.perf_counter()
        order = improved_order(start, links, end)
        assert time.perf_counter() - began < 2.0
        assert sorted(order) == list(range(count))
        assert (
            order_cost(order, start, links, end)
            <= order_cost(range(count), start, links, end) + TOLERANCE
        )


def test_r_exact_chooses_between_exact_and_heuristic_search():
    structure, table = random_work(random.Random(4), sections=1, most=6)
    exact = run(structure, table, Parameters(r_exact=8))
    rough = run(structure, table, Parameters(r_exact=1))
    for result in (exact, rough):
        assert result.structure.check_invariants(original=structure) == []
    reordered = applied(structure, exact.operations, {OperationKind.MOVE})
    roughly = applied(structure, rough.operations, {OperationKind.MOVE})
    assert total_cost(reordered, table) <= total_cost(roughly, table) + TOLERANCE


# ---------------------------------------------------------------------- the reorder margin
# ADR 0019: a section takes a new order only if its cost falls by more than eps_r.


def two_paragraphs(to_first: float, back_link: float) -> tuple[Structure, PairTable]:
    """One section, H1 then p2 and p3, as the last section (no next anchor).

    The current order costs 0.5 + 0.5 = 1.0. The swapped order costs ``to_first`` (H1 -> p3)
    plus ``back_link`` (p3 -> p2).
    """
    structure = body_work([[2], [2]])
    assert [p.id for p in structure.section_body(1)] == ["p2", "p3"]
    scores = dict(flat_table(structure).scores)
    scores[("p1", "p3")] = to_first
    scores[("p3", "p2")] = back_link
    return structure, PairTable(scores)


def moves(result) -> list:
    return [op for op in result.operations if op.kind is OperationKind.MOVE]


def test_a_fall_of_exactly_eps_r_is_not_adopted_and_is_noted():
    structure, table = two_paragraphs(0.3, 0.4)  # 1.0 -> 0.7: a fall of 0.3
    result = run(structure, table)
    assert Parameters().eps_r == 0.3
    assert moves(result) == []
    assert [p.id for p in result.structure.section_body(1)] == ["p2", "p3"]
    (note,) = [n for n in result.notes if n.startswith("Section 1")]
    assert "kept its order" in note and "p3, p2" in note
    assert "from 1 to 0.7" in note and "by 0.3" in note and "eps_r = 0.3" in note


def test_a_fall_larger_than_eps_r_is_adopted():
    structure, table = two_paragraphs(0.3, 0.3)  # 1.0 -> 0.6: a fall of 0.4
    result = run(structure, table)
    assert [op.ids[0] for op in moves(result)] == ["p3"]
    assert moves(result)[0].scores == pytest.approx(
        {"section": 1.0, "cost_before": 1.0, "cost_after": 0.6}
    )
    assert [p.id for p in result.structure.section_body(1)] == ["p3", "p2"]
    assert not [n for n in result.notes if "kept its order" in n]


@pytest.mark.parametrize("r_exact", [8, 1])
def test_the_margin_holds_for_exact_and_heuristic_search(r_exact):
    structure, table = two_paragraphs(0.4, 0.4)  # 1.0 -> 0.8: a fall of 0.2
    assert moves(run(structure, table, Parameters(r_exact=r_exact))) == []
    assert moves(run(structure, table, Parameters(r_exact=r_exact, eps_r=0.1)))
    assert not moves(run(structure, table, Parameters(r_exact=r_exact, eps_r=0.2)))


def test_eps_r_of_zero_is_the_specifications_rule():
    """With no margin any fall is adopted and a tie is not, as before ADR 0019."""
    no_margin = Parameters(eps_r=0)
    structure, table = two_paragraphs(0.4, 0.5)  # 1.0 -> 0.9: a fall of 0.1
    assert [op.ids[0] for op in moves(run(structure, table, no_margin))] == ["p3"]
    assert moves(run(structure, table)) == []  # the default margin holds it back
    tie, tie_table = two_paragraphs(0.5, 0.5)
    assert moves(run(tie, tie_table, no_margin)) == []
    assert not [n for n in run(tie, tie_table, no_margin).notes if "kept its order" in n]
    for seed in range(20):
        work, pairs = random_work(random.Random(500 + seed))
        before = run(work, pairs, no_margin)
        for section in range(len(work.anchors)):
            reordered = applied(work, before.operations, {OperationKind.MOVE})
            if [p.id for p in reordered.section_body(section)] != [
                p.id for p in work.section_body(section)
            ]:
                assert section_cost(reordered, pairs, section) < (
                    section_cost(work, pairs, section) - TOLERANCE
                )


def test_the_worked_example_reorders_with_the_default_margin():
    """Its fall, 3.0 to 1.9, is 1.1: well above eps_r = 0.3."""
    draft = worked_example.structure()
    table = worked_example.pair_table()
    result = run(draft, table, Parameters())
    reordered = applied(draft, result.operations, {OperationKind.MOVE})
    assert [p.id for p in reordered.section_body(1)] == list(worked_example.BEST_ORDER)
    assert result.structure.same_as(worked_example.after_one_pass())
    assert section_cost(draft, table, 1) - section_cost(reordered, table, 1) == pytest.approx(1.1)


# ---------------------------------------------------------------------- prune


def tiny(scores_b: list[UtilityScore], scores_c: list[UtilityScore] | None = None) -> Structure:
    """Title, heading, and body paragraphs A (signal 4), B and C, all in one section."""
    texts = [
        ("title", ["T"]),
        ("heading", ["H"]),
        ("body", ["a1", "a2"]),
        ("body", [f"b{n}" for n in range(1, len(scores_b) + 1)]),
    ]
    scores_c = scores_c or [UtilityScore(4, Reason.SIGNAL)]
    texts.append(("body", [f"c{n}" for n in range(1, len(scores_c) + 1)]))
    structure = Structure.from_texts(texts)
    all_scores = [UtilityScore(1, Reason.SIGNAL)] * 2 + [UtilityScore(2, Reason.SIGNAL)] * 2
    all_scores += scores_b + scores_c
    utility = {s.id: score for s, score in zip(structure.sentences, all_scores, strict=True)}
    links = {p.id: 0.5 for p in structure.paragraphs if p.kind is not ParagraphKind.TITLE}
    return structure.with_scores(utility, links)


def flat_table(structure: Structure, value: float = 0.5) -> PairTable:
    return PairTable({pair: value for pair in PairTable.required_pairs(structure)})


def test_prune_removes_irrelevant_known_and_preceded_repeats():
    structure = tiny(
        [
            UtilityScore(3, Reason.SIGNAL),
            UtilityScore(-1, Reason.IRRELEVANT),
            UtilityScore(0, Reason.KNOWN),
            UtilityScore(-1, Reason.REPEATS, repeats="s3"),
        ]
    )
    result = run(structure, flat_table(structure))
    removed = [op.ids[0] for op in result.operations if op.kind is OperationKind.REMOVE]
    assert removed == ["s6", "s7", "s8"]
    assert all(op.scores["utility"] <= 0 for op in result.operations if op.kind == "remove")


def test_prune_keeps_a_repeat_whose_original_now_follows_it():
    # s6 repeats s7, which comes after it (as if a reorder had moved it).
    structure = tiny(
        [UtilityScore(3, Reason.SIGNAL), UtilityScore(-1, Reason.REPEATS, repeats="s7")],
        [UtilityScore(4, Reason.SIGNAL)],
    )
    result = run(structure, flat_table(structure))
    assert not [op for op in result.operations if op.kind is OperationKind.REMOVE]
    assert any("s6" in note and "RS-2" in note for note in result.notes)


def test_prune_judges_repeats_after_the_reorder():
    # C's sentence repeats B's first sentence. B comes before C until the reorder puts C first.
    structure = tiny(
        [UtilityScore(3, Reason.SIGNAL)],
        [UtilityScore(-1, Reason.REPEATS, repeats="s5"), UtilityScore(3, Reason.SIGNAL)],
    )
    scores = {pair: 0.9 for pair in PairTable.required_pairs(structure)}
    scores.update({("p1", "p4"): 0.1, ("p4", "p2"): 0.1, ("p2", "p3"): 0.1})
    result = run(structure, PairTable(scores))
    assert [p.id for p in result.structure.section_body(1)][:3] == ["p4", "p2", "p3"]
    assert not [op for op in result.operations if op.kind is OperationKind.REMOVE]


def test_prune_removes_a_paragraph_left_empty():
    structure = tiny([UtilityScore(-1, Reason.IRRELEVANT), UtilityScore(0, Reason.IRRELEVANT)])
    result = run(structure, flat_table(structure))
    assert "p3" not in [p.id for p in result.structure.paragraphs]
    assert any("p3" in note for note in result.notes)


def test_fewer_than_three_body_paragraphs_stops_after_prune():
    structure = tiny(
        [UtilityScore(-1, Reason.IRRELEVANT)],
        [UtilityScore(20, Reason.SIGNAL), UtilityScore(20, Reason.SIGNAL)],
    )
    result = run(structure, flat_table(structure))
    assert result.signal_band is None
    assert [op.kind for op in result.operations] == [OperationKind.REMOVE]
    assert any("fewer than three" in note for note in result.notes)


# ---------------------------------------------------------------------- split and merge


def body_work(utilities: list[list[float]], section_of: list[int] | None = None) -> Structure:
    """A title, headings, and body paragraphs with these utilities, all scored as signal."""
    section_of = section_of or [1] * len(utilities)
    texts: list[tuple[str, list[str]]] = [("title", ["T"])]
    current = 0
    for k, (us, section) in enumerate(zip(utilities, section_of, strict=True)):
        while current < section:
            current += 1
            texts.append(("heading", [f"H{current}"]))
        texts.append(("body", [f"P{k} sentence {n}." for n in range(len(us))]))
    structure = Structure.from_texts(texts)
    utility = {}
    body = iter(u for us in utilities for u in us)
    for paragraph in structure.paragraphs:
        for sentence in structure.sentences_of(paragraph):
            u = 1.0 if paragraph.is_anchor else next(body)
            utility[sentence.id] = UtilityScore(u, Reason.SIGNAL if u > 0 else Reason.IRRELEVANT)
    links = {p.id: 0.5 for p in structure.paragraphs if p.kind is not ParagraphKind.TITLE}
    return structure.with_scores(utility, links)


def test_split_takes_the_earliest_balanced_boundary():
    # Signals 4, 4, 12, 10, 4: median 4, so tau_lo 2 and tau_hi 8.
    # 3, 3, 3, 3 balances after its second sentence (6 | 6).
    # 3, 4, 3 ties: 3 | 7 and 7 | 3 are equally far apart, so the earlier boundary wins.
    structure = body_work([[4], [4], [3, 3, 3, 3], [3, 4, 3], [4]])
    result = run(structure, flat_table(structure))
    splits = {op.ids[0]: op.ids[1] for op in result.operations if op.kind is OperationKind.SPLIT}
    assert splits == {"p4": "s6", "p5": "s9"}  # p4 holds s5 to s8; p5 holds s9 to s11
    signals = paragraph_signals(result.structure)
    assert (signals["p4.1"], signals["p4.2"], signals["p5.1"], signals["p5.2"]) == (6, 6, 3, 7)


def test_split_is_refused_when_a_part_would_be_below_the_low_threshold():
    # Median 4: tau_lo 2, tau_hi 8. 9 = 8, 1: the best cut gives 8 | 1, and 1 < 2.
    structure = body_work([[4], [4], [8, 1], [4]])
    result = run(structure, flat_table(structure))
    assert not [op for op in result.operations if op.kind is OperationKind.SPLIT]
    assert any("not divided" in note for note in result.notes)


def test_a_one_sentence_paragraph_is_not_split():
    structure = body_work([[4], [4], [20], [4]])
    result = run(structure, flat_table(structure))
    assert not [op for op in result.operations if op.kind is OperationKind.SPLIT]
    assert any("one sentence" in note for note in result.notes)


def test_merge_prefers_the_lower_link_and_the_previous_one_on_a_tie():
    structure = body_work([[4], [1], [4], [4]])  # median 4; p3 at 1 is below tau_lo 2
    ids = [p.id for p in structure.body_paragraphs]
    table = flat_table(structure)
    tie = run(structure, table)
    assert [op.ids for op in tie.operations if op.kind is OperationKind.MERGE] == [(ids[0], ids[1])]
    scores = dict(table.scores)
    scores[(ids[1], ids[2])] = 0.2
    lower_next = run(structure, PairTable(scores))
    assert [op.ids for op in lower_next.operations if op.kind is OperationKind.MERGE] == [
        (ids[1], ids[2])
    ]


def test_merge_never_crosses_a_heading_or_exceeds_the_high_threshold():
    # p at 1 sits alone between two headings: it has no neighbour in its section.
    structure = body_work([[4], [4], [1], [4], [4]], section_of=[1, 1, 2, 3, 3])
    result = run(structure, flat_table(structure))
    assert not [op for op in result.operations if op.kind is OperationKind.MERGE]
    # Median 4, tau_hi 8: a neighbour at 7.5 cannot take a paragraph at 1.
    structure = body_work([[7.5], [1], [7.5], [4], [4]])
    result = run(structure, flat_table(structure))
    assert not [op for op in result.operations if op.kind is OperationKind.MERGE]
    assert any("no neighbour" in note for note in result.notes)


def test_a_paragraph_is_merged_at_most_once():
    # Three thin paragraphs in a row: the first joins the second; the third may not join them.
    structure = body_work([[4], [4], [1], [1], [1], [4]])
    result = run(structure, flat_table(structure))
    merges = [op.ids for op in result.operations if op.kind is OperationKind.MERGE]
    joined = [pid for pair in merges for pid in pair]
    assert len(joined) == len(set(joined))
    assert all("+" not in pid for pid in joined)


def test_a_split_part_uses_its_parents_links():
    # p4 is split; thin p5 follows it and chooses between p4.2 (link from p4) and p6.
    structure = body_work([[4], [4], [4], [5, 5], [1], [4]])
    ids = [p.id for p in structure.body_paragraphs]
    scores = dict(flat_table(structure).scores)
    scores[(ids[3], ids[4])] = 0.1  # parent of the part before the thin paragraph
    scores[(ids[4], ids[5])] = 0.3  # lower than the default, so a missed lookup would show
    result = run(structure, PairTable(scores))
    merges = [op for op in result.operations if op.kind is OperationKind.MERGE]
    assert [op.ids for op in merges] == [(f"{ids[3]}.2", ids[4])]
    assert merges[0].scores["link"] == pytest.approx(0.1)


# ---------------------------------------------------------------------- bad inputs


def test_rejects_an_unmeasured_structure():
    draft = worked_example.structure()
    unmeasured = draft.without_scores()
    with pytest.raises(ValueError, match="not been measured"):
        reshuffle(unmeasured, measure(draft), worked_example.pair_table(), Parameters())


def test_rejects_a_structure_that_is_not_the_measured_one():
    draft = worked_example.structure()
    other = draft.remove_sentence("A2").with_scores(
        disjointedness={p.id: 0.5 for p in draft.paragraphs if p.id != "title"}
    )
    with pytest.raises(ValueError, match="not the one"):
        reshuffle(other, measure(draft), worked_example.pair_table(), Parameters())


def test_rejects_a_pair_table_with_missing_pairs():
    draft = worked_example.structure()
    scores = dict(worked_example.pair_table().scores)
    del scores[("A", "C")]
    with pytest.raises(ValueError, match="A->C"):
        reshuffle(draft, measure(draft), PairTable(scores), Parameters())


def test_rejects_a_structure_that_breaks_an_invariant():
    draft = worked_example.structure()
    paragraphs = list(draft.paragraphs)
    paragraphs[2] = replace(paragraphs[2], section=2)
    broken = Structure(draft.sentences, tuple(paragraphs))
    with pytest.raises(StructureError):
        reshuffle(broken, measure(draft), worked_example.pair_table(), Parameters())


def test_rejects_out_of_range_parameters():
    draft = worked_example.structure()
    with pytest.raises(ValueError, match="theta_lo"):
        reshuffle(draft, measure(draft), worked_example.pair_table(), Parameters(theta_lo=3.0))
