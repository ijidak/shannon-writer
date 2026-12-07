"""Tests for the outline, the parameters, operations, pass records and the report, and for the
JSON round trip of every shared type."""

import json
from dataclasses import asdict, fields, replace

import pytest

import worked_example
from shannon_writer.core import (
    ILLUSTRATIVE_SCALE,
    Brief,
    BriefHeading,
    BriefKeyPoint,
    KeyPoint,
    Measurement,
    Metric,
    Operation,
    OperationKind,
    Origin,
    Outcome,
    Outline,
    OutlineSection,
    PairTable,
    Paragraph,
    ParagraphKind,
    Parameters,
    PassRecord,
    Plan,
    Reason,
    Report,
    ScalePoint,
    Sentence,
    Structure,
    StructureError,
    UtilityScore,
)

# ---------------------------------------------------------------------- metric and outline


def test_the_illustrative_scale_is_the_one_in_the_specification():
    metric = Metric("Shows a saving.", ILLUSTRATIVE_SCALE, "m1")
    assert metric.values == (-1, 1, 2, 3)
    assert metric.on_scale(2) and metric.on_scale(-1) and metric.on_scale(3.0)
    assert not metric.on_scale(0) and not metric.on_scale(4) and not metric.on_scale(1.5)
    assert metric.problems() == []


def test_metric_problems():
    assert "no statement" in Metric(" ", ILLUSTRATIVE_SCALE, "m1").problems()[0]
    assert "version" in Metric("s", ILLUSTRATIVE_SCALE, "").problems()[0]
    one_sided = Metric("s", (ScalePoint(1, "a"), ScalePoint(2, "b")), "m1")
    assert "negative and one positive" in one_sided.problems()[0]
    repeated = Metric("s", (ScalePoint(-1, "a"), ScalePoint(1, "b"), ScalePoint(1, "c")), "m1")
    assert "repeats a value" in repeated.problems()[0]
    assert Metric("s", (), "m1").problems() != []


def test_outline_lookups():
    outline = worked_example.outline()
    assert outline.title == worked_example.TITLE
    assert outline.headings == worked_example.HEADINGS
    assert [p.id for p in outline.key_points] == ["k1", "k2", "k3", "k4", "k5", "k6", "k7"]
    assert outline.section_of("k1") == 1 and outline.section_of("k7") == 2
    with pytest.raises(KeyError):
        outline.section_of("k99")
    assert [s.planned_utility for s in outline.sections] == [0, 13, 6]
    assert outline.total_planned_utility == 19 and outline.total_length == 400
    assert outline.problems() == []


def sections(lengths, weights) -> Outline:
    made = tuple(
        OutlineSection(f"Heading {i}", f"Part {i}", (KeyPoint(f"k{i}", "A point", weight),), length)
        for i, (length, weight) in enumerate(zip(lengths, weights, strict=True))
    )
    return Outline(Metric("s", ILLUSTRATIVE_SCALE, "m1"), made)


def test_shares_match_the_plan_evenness_example():
    even = sections([300, 500, 400], [6, 10, 8])
    lumpy = sections([300, 500, 400], [14, 6, 4])
    assert [round(x, 3) for x in even.length_shares()] == [0.25, 0.417, 0.333]
    assert [round(x, 3) for x in even.utility_shares()] == [0.25, 0.417, 0.333]
    assert [round(x, 3) for x in lumpy.utility_shares()] == [0.583, 0.25, 0.167]

    def largest_gap(outline):
        pairs = zip(outline.utility_shares(), outline.length_shares(), strict=True)
        return max(abs(u - length) for u, length in pairs)

    assert round(largest_gap(even), 3) == 0.0
    assert round(largest_gap(lumpy), 3) == 0.333
    assert largest_gap(even) <= Parameters().eps_plan < largest_gap(lumpy)


def test_shares_of_an_outline_with_nothing_planned_are_zero():
    empty = sections([0, 0], [1, 1])
    assert empty.length_shares() == (0.0, 0.0)
    assert replace(empty, sections=()).utility_shares() == ()


def test_outline_problems():
    outline = worked_example.outline()
    assert "no sections" in replace(outline, sections=()).problems()[0]
    zero_weight = sections([100, 100], [2, 0])
    assert any("k1" in line and "weight above zero" in line for line in zero_weight.problems())
    no_budget = sections([100, 0], [2, 2])
    assert any("no length budget" in line for line in no_budget.problems())
    twice = replace(outline, sections=(*outline.sections, outline.sections[2]))
    assert any("k6 appears more than once" in line for line in twice.problems())
    unnamed = replace(outline, sections=(replace(outline.sections[0], heading=" "),))
    assert any("section 0 has no heading" in line for line in unnamed.problems())


# ---------------------------------------------------------------------- parameters


def test_parameters_have_the_names_and_defaults_of_table_2():
    assert Parameters().to_dict() == {
        "eps_plan": 0.10,
        "rho_open": 0.20,
        "theta_lo": 0.5,
        "theta_hi": 2,
        "delta_lo": 0.1,
        "delta_hi": 0.7,
        "windows": [3, 9],
        "eps_d": 0.02,
        "eps_gamma": 0.05,
        "nu_max": 0,
        "k_max": 5,
        "r_max": 2,
        "t_max": 2,
        "r_exact": 8,
        "eps_r": 0.3,
        "eps_f": 0.05,
    }
    assert [f.name for f in fields(Parameters)] == [
        "eps_plan", "rho_open", "theta_lo", "theta_hi", "delta_lo", "delta_hi", "windows",
        "eps_d", "eps_gamma", "nu_max", "k_max", "r_max", "t_max", "r_exact", "eps_r", "eps_f",
    ]  # fmt: skip
    assert Parameters().problems() == []


def test_the_reorder_margin_is_an_addition_to_table_2():
    """eps_r is not in Table 2 (ADR 0019): 0.3 by default, 0 for a record made before it."""
    assert Parameters().eps_r == 0.3
    assert Parameters(eps_r=-0.1).problems() == ["eps_r must not be negative"]
    older = {k: v for k, v in Parameters().to_dict().items() if k != "eps_r"}
    assert Parameters.from_record(older).eps_r == 0
    assert Parameters.from_record({**older, "eps_r": 0.5}).eps_r == 0.5
    assert Parameters.from_dict(older).eps_r == 0.3


def test_parameters_from_a_settings_section():
    parameters = Parameters.from_dict({"k_max": 3, "windows": [2, 4, 8]})
    assert parameters.k_max == 3 and parameters.windows == (2, 4, 8)
    assert parameters.eps_f == 0.05  # everything not given keeps its default
    with pytest.raises(ValueError, match="kmax"):
        Parameters.from_dict({"kmax": 3})


def test_the_settings_file_parameters_convert_straight_into_the_core_type():
    """The ``parameters`` section of the settings uses the same names and the same defaults."""
    from shannon_writer.config import defaults, settings

    assert Parameters.from_dict(defaults.DEFAULT_PARAMETERS) == Parameters()
    from_settings = settings.Parameters(**{**defaults.DEFAULT_PARAMETERS, "k_max": 3})
    assert Parameters.from_dict(asdict(from_settings)) == Parameters(k_max=3)


def test_parameter_problems():
    bad = Parameters(
        eps_d=-0.1, rho_open=0, theta_lo=2, theta_hi=1, delta_lo=0.8, windows=(3, 3), k_max=-1,
        r_exact=0,
    )  # fmt: skip
    found = "\n".join(bad.problems())
    for name in ("eps_d", "rho_open", "theta_lo", "delta_lo", "windows", "k_max", "r_exact"):
        assert name in found
    assert len(bad.problems()) == 7


# ---------------------------------------------------------------------- operations


def test_operations_record_what_was_done_and_why():
    move = Operation.move("B", 3, {"cost_before": 3.0, "cost_after": 1.9})
    assert (move.kind, move.ids, move.position, move.created) == (OperationKind.MOVE, ("B",), 3, ())
    assert move.scores == {"cost_before": 3.0, "cost_after": 1.9}
    remove = Operation.remove("A2", {"utility": -1})
    assert (remove.kind, remove.ids, remove.position) == (OperationKind.REMOVE, ("A2",), None)
    split = Operation.split("B", "B2", {"signal": 11, "tau_hi": 8, "first": 5, "second": 6})
    assert (split.kind, split.ids, split.created) == (
        OperationKind.SPLIT,
        ("B", "B2"),
        ("B.1", "B.2"),
    )
    merge = Operation.merge("C", "D", {"signal": 1, "tau_lo": 2, "link": 0.2})
    assert (merge.kind, merge.ids, merge.created) == (OperationKind.MERGE, ("C", "D"), ("C+D",))
    assert Operation.remove("A2").scores == {}


def worked_example_operations() -> tuple[Operation, ...]:
    """The operations of the worked example's one reshuffle, in the order they are applied."""
    moves = [Operation.move(p, i) for i, p in enumerate(worked_example.BEST_ORDER)]
    removes = [Operation.remove(s) for s in ("A2", "C1", "E3", "G1")]
    return (*moves, *removes, Operation.split("B", "B2"), Operation.merge("C", "D"))


def test_applying_the_recorded_operations_replays_the_pass():
    structure = worked_example.structure()
    for operation in worked_example_operations():
        after = operation.apply(structure)
        assert after.check_invariants(worked_example.outline(), original=structure) == []
        for name in operation.created:
            assert after.paragraph(name)
        structure = after
    assert structure == worked_example.after_one_pass()


def test_an_operation_that_cannot_be_applied_raises():
    structure = worked_example.structure()
    with pytest.raises(StructureError):
        Operation.merge("A", "C").apply(structure)
    with pytest.raises(StructureError):
        Operation.remove("h1s").apply(structure)
    with pytest.raises(ValueError, match="position"):
        Operation(OperationKind.MOVE, ("A",)).apply(structure)


# ---------------------------------------------------------------------- the JSON round trip


def pass_record() -> PassRecord:
    draft = worked_example.structure()
    measurement = Measurement.of(draft, worked_example.outline(), worked_example.parameters())
    return PassRecord(
        number=1,
        measurement=measurement,
        pair_table=worked_example.pair_table(),
        operations=worked_example_operations(),
        notes=("Paragraph D has one sentence and cannot be divided.",),
    )


def report() -> Report:
    final = worked_example.after_one_pass()
    final = final.with_scores(disjointedness={p.id: 0.3 for p in final.paragraphs[1:]})
    measurement = Measurement.of(final, worked_example.outline(), worked_example.parameters())
    quiet = PassRecord(number=2, measurement=measurement)
    return Report(
        outcome=Outcome.CONVERGED,
        final=measurement,
        passes=(pass_record(), quiet),
        notes=("The humanized text passed the final check.",),
        counts={"utility_requests": 46, "disjointedness_requests": 54},
    )


def brief() -> Brief:
    return Brief(
        title=worked_example.TITLE,
        form="advertorial",
        target_length=400,
        overall_thought="The service pays for itself.",
        reader_goal="Learn how the service saves money.",
        reader_knows="What an invoice is.",
        reader_wants="What it costs.",
        headings=(
            BriefHeading("Where the money goes", (BriefKeyPoint("Late fees"),)),
            BriefHeading("What it costs to fix", (BriefKeyPoint("The price", Origin.DERIVED),)),
        ),
        derived=frozenset({"reader_goal"}),
    )


EXAMPLES = [
    brief(),
    Brief(),
    BriefHeading("A heading", (BriefKeyPoint("A point"),), Origin.DERIVED),
    BriefKeyPoint("A point", Origin.DERIVED),
    ScalePoint(-1, "nothing new toward the goal"),
    Metric("Shows a saving.", ILLUSTRATIVE_SCALE, "m1"),
    KeyPoint("k1", "The cost of late fees", 2.5),
    worked_example.outline().sections[1],
    worked_example.outline(),
    Plan(brief(), worked_example.outline()),
    UtilityScore(3, Reason.SIGNAL, key_points=("k1", "k2")),
    UtilityScore(-1, Reason.REPEATS, repeats="s4"),
    UtilityScore(0, Reason.KNOWN),
    Sentence("s1", "An unmeasured sentence."),
    Sentence("s2", 'A measured one, with "quotes" and café.', UtilityScore(2, Reason.SIGNAL)),
    Paragraph("p0", ParagraphKind.TITLE, 0, 0, 1, 1.0),
    Paragraph("p3", ParagraphKind.BODY, 1, 4, 7),
    worked_example.structure(),
    worked_example.structure(measured=False),
    worked_example.after_one_pass(),
    Structure((), ()),
    Measurement.of(worked_example.structure(), worked_example.outline(), Parameters()),
    worked_example.pair_table(),
    PairTable({}),
    Parameters(),
    Parameters(windows=(2, 5, 8), k_max=3, eps_f=0.1),
    *worked_example_operations(),
    Operation.move("B", 3, {"cost_before": 3.0, "cost_after": 1.9}),
    pass_record(),
    PassRecord(number=2, measurement=pass_record().measurement),
    report(),
    Report(Outcome.REJECTED, notes=("The brief has no reader's goal.",)),
    Report(Outcome.PARTIAL),
    Report(Outcome.BOUNDED),
]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: type(e).__name__)
def test_everything_saves_to_json_and_loads_back_unchanged(example, tmp_path):
    kind = type(example)
    text = example.to_json()
    loaded = kind.from_json(text)
    assert loaded == example
    assert type(loaded) is kind
    assert loaded.to_json() == text  # writing it again gives the same file, byte for byte
    assert kind.from_dict(example.to_dict()) == example
    json.loads(text)  # it is ordinary JSON
    path = tmp_path / "record.json"
    example.save_json(path)
    assert kind.load_json(path) == example
    assert path.read_text(encoding="utf-8") == text


def test_the_round_trip_keeps_the_types_inside():
    loaded = Report.from_json(report().to_json())
    record = loaded.passes[0]
    assert isinstance(record.operations, tuple) and isinstance(record.operations[0], Operation)
    assert record.operations[0].kind is OperationKind.MOVE
    assert isinstance(record.pair_table, PairTable)
    assert record.pair_table.link("C", "D") == 0.2
    assert list(record.measurement.windowed_signal) == [3, 9]  # whole numbers, not "3" and "9"
    assert isinstance(record.measurement.windowed_signal[3], tuple)
    assert record.measurement.signal_band == (2, 8)
    assert record.structure.sentence("G1").reason is Reason.REPEATS
    assert record.structure.sentence("G1").repeats == "F1"
    assert record.structure.paragraph("A").kind is ParagraphKind.BODY
    assert loaded.outcome is Outcome.CONVERGED
    assert loaded.final is not None and loaded.final.noise_count == 0
    assert loaded.passes[1].pair_table is None and loaded.passes[1].operations == ()
    assert record.structure.stable_hash() == worked_example.structure().stable_hash()


def test_a_record_built_from_lists_equals_one_built_from_tuples():
    """Sequences are held as tuples, so a list given by a caller makes no difference."""
    outline = worked_example.outline()
    assert Outline(outline.metric, list(outline.sections)) == outline
    assert Metric("s", list(ILLUSTRATIVE_SCALE), "m1").scale == ILLUSTRATIVE_SCALE
    assert OutlineSection("H", "part", [KeyPoint("k1", "p", 1)], 100).key_points == (
        KeyPoint("k1", "p", 1),
    )
    draft = worked_example.structure()
    assert Structure(list(draft.sentences), list(draft.paragraphs)) == draft
    assert hash(Structure(list(draft.sentences), list(draft.paragraphs))) == hash(draft)
    assert UtilityScore(2, Reason.SIGNAL, key_points=["k1"]).key_points == ("k1",)
    assert Parameters(windows=[3, 9]) == Parameters()
    assert Operation(OperationKind.REMOVE, ["A2"]) == Operation.remove("A2")
    assert Brief(headings=[BriefHeading("H", [BriefKeyPoint("p")])]).headings[0].key_points == (
        BriefKeyPoint("p"),
    )
    record = pass_record()
    assert PassRecord(1, record.measurement, record.pair_table, list(record.operations)) == (
        PassRecord(1, record.measurement, record.pair_table, record.operations)
    )
    assert Report(Outcome.PARTIAL, notes=["a note"]).notes == ("a note",)


def test_json_is_written_as_readable_text():
    text = Sentence("s1", "Café “quoted”.").to_json()
    assert "Café “quoted”." in text  # not escaped to \\u sequences
    assert text.endswith("}\n")


def test_the_report_carries_what_table_4_asks_for():
    final = report().final
    assert final is not None
    assert report().outcome == "converged"
    assert final.structure.is_measured  # the final structure with its scores
    assert set(final.windowed_signal) == {3, 9}  # the windowed signal for each window length
    assert final.outside_signal_band == () and final.outside_disjointedness_band == ()
    assert [record.number for record in report().passes] == [1, 2]  # every pass record
    record = pass_record()
    assert record.structure is record.measurement.structure


def test_the_four_outcomes():
    assert [o.value for o in Outcome] == ["converged", "bounded", "partial", "rejected"]
