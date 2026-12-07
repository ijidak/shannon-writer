"""Tests for the component interfaces: small fakes satisfy them, and every call is blocking."""

import inspect

import pytest

import worked_example
from shannon_writer.core import (
    Brief,
    DisjointednessScorer,
    Drafter,
    Fault,
    HeadingFault,
    Humanizer,
    Measurement,
    Measurer,
    Operation,
    Parameters,
    Plan,
    Planner,
    PlanningFault,
    Restructurer,
    ScoringFault,
    Segmenter,
    Stitcher,
    Structure,
    UtilityScorer,
    WritingFault,
    interfaces,
)

PROTOCOLS = {
    Planner: ["plan"],
    Drafter: ["draft", "redraft"],
    Segmenter: ["segment", "render"],
    UtilityScorer: ["score"],
    DisjointednessScorer: ["score"],
    Measurer: ["measure", "pair_table"],
    Restructurer: ["reshuffle"],
    Stitcher: ["stitch"],
    Humanizer: ["humanize"],
}


class FakePlanner:
    def plan(self, brief, feedback=()):
        if "reader_goal" in brief.missing_answers():
            raise PlanningFault("the brief has no reader's goal", missing=("reader_goal",))
        return Plan(brief, worked_example.outline())


class FakeDrafter:
    def draft(self, outline, brief, feedback=()):
        return "\n\n".join([f"# {outline.title}", *(f"## {h}\n\nText." for h in outline.headings)])

    def redraft(self, key_points, section, surrounding_text, brief):
        return " ".join(point.statement + "." for point in key_points)


class FakeSegmenter:
    def segment(self, text, outline):
        if outline.title not in text:
            raise HeadingFault(("the title is missing",))
        return worked_example.structure(measured=False)

    def render(self, structure):
        return "\n\n".join(structure.text_of(p) for p in structure.paragraphs)


class FakeUtilityScorer:
    def score(self, structure, brief, outline):
        measured = worked_example.structure()
        return {s.id: measured.sentence(s.id).score for s in structure.sentences}


class FakeDisjointednessScorer:
    def score(self, pairs, brief):
        return [0.0 if first == second else 0.5 for first, second in pairs]


class FakeMeasurer:
    def measure(self, structure, brief, outline):
        measured = worked_example.structure()
        scored = structure.with_scores(
            {s.id: measured.sentence(s.id).score for s in structure.sentences},
            {p.id: measured.paragraph(p.id).disjointedness for p in structure.paragraphs},
        )
        return Measurement.of(scored, outline, Parameters())

    def pair_table(self, structure, brief):
        return worked_example.pair_table()


class FakeRestructurer:
    def reshuffle(self, structure, measurement, pair_table, parameters):
        operation = Operation.remove("A2", {"utility": -1})
        return operation.apply(structure), [operation]


class FakeStitcher:
    def stitch(self, structure, brief):
        return "\n\n".join(structure.text_of(p) for p in structure.paragraphs)


class FakeHumanizer:
    def humanize(self, text, brief, feedback=()):
        return text.replace("In today's fast-paced world, ", "")


FAKES = {
    Planner: FakePlanner(),
    Drafter: FakeDrafter(),
    Segmenter: FakeSegmenter(),
    UtilityScorer: FakeUtilityScorer(),
    DisjointednessScorer: FakeDisjointednessScorer(),
    Measurer: FakeMeasurer(),
    Restructurer: FakeRestructurer(),
    Stitcher: FakeStitcher(),
    Humanizer: FakeHumanizer(),
}


def test_there_is_one_interface_per_component():
    defined = {
        name for name, value in vars(interfaces).items() if getattr(value, "_is_protocol", False)
    }
    assert defined - {"Protocol"} == {protocol.__name__ for protocol in PROTOCOLS}


@pytest.mark.parametrize("protocol", PROTOCOLS, ids=lambda p: p.__name__)
def test_each_interface_is_small_blocking_and_documented(protocol):
    methods = [name for name, value in vars(protocol).items() if inspect.isfunction(value)]
    methods = [name for name in methods if not name.startswith("_")]
    assert methods == PROTOCOLS[protocol]
    assert protocol.__doc__
    for name in methods:
        method = getattr(protocol, name)
        assert not inspect.iscoroutinefunction(method), f"{name} must be an ordinary call"
        assert method.__doc__, f"{name} needs a description"


@pytest.mark.parametrize("protocol", PROTOCOLS, ids=lambda p: p.__name__)
def test_a_plain_class_with_the_right_methods_conforms(protocol):
    assert isinstance(FAKES[protocol], protocol)
    assert not isinstance(object(), protocol)


def test_a_fake_run_passes_the_shared_types_from_component_to_component():
    """Plan, draft, segment, measure, reshuffle and finalize, each through its interface."""
    brief = Brief(
        overall_thought="The service pays for itself.",
        reader_goal="Learn how it saves money.",
    )
    planner: Planner = FAKES[Planner]
    drafter: Drafter = FAKES[Drafter]
    segmenter: Segmenter = FAKES[Segmenter]
    measurer: Measurer = FAKES[Measurer]
    restructurer: Restructurer = FAKES[Restructurer]
    stitcher: Stitcher = FAKES[Stitcher]
    humanizer: Humanizer = FAKES[Humanizer]

    with pytest.raises(PlanningFault) as rejected:
        planner.plan(Brief())
    assert rejected.value.missing == ("reader_goal",)

    plan = planner.plan(brief)
    text = drafter.draft(plan.outline, plan.brief)
    structure = segmenter.segment(text, plan.outline)
    assert isinstance(structure, Structure) and not structure.is_measured

    measurement = measurer.measure(structure, plan.brief, plan.outline)
    assert measurement.structure.is_measured and measurement.structure.same_as(structure)
    assert not structure.is_measured  # measuring did not change what it was given (ME-7)

    table = measurer.pair_table(measurement.structure, plan.brief)
    assert table.missing_pairs(measurement.structure) == ()

    after, operations = restructurer.reshuffle(
        measurement.structure, measurement, table, Parameters()
    )
    assert not after.same_as(structure) and [o.ids for o in operations] == [("A2",)]
    assert after.check_invariants(plan.outline, original=structure) == []

    final = humanizer.humanize(stitcher.stitch(after, plan.brief), plan.brief)
    assert worked_example.TITLE in final


def test_the_scorer_interfaces_answer_in_the_shared_shapes():
    structure = worked_example.structure(measured=False)
    utility: UtilityScorer = FAKES[UtilityScorer]
    scores = utility.score(structure, Brief(), worked_example.outline())
    assert set(scores) == {s.id for s in structure.sentences}
    assert structure.with_scores(scores).sentence("G1").repeats == "F1"

    disjointedness: DisjointednessScorer = FAKES[DisjointednessScorer]
    pairs = [(structure.text_of("A"), structure.text_of("B")), ("Same.", "Same.")]
    assert list(disjointedness.score(pairs, Brief())) == [0.5, 0.0]


def test_faults_are_one_family_and_carry_what_the_controller_needs():
    for fault in (PlanningFault, HeadingFault, ScoringFault, WritingFault):
        assert issubclass(fault, Fault)
    heading = HeadingFault(("the heading 'What it costs to fix' is missing", "extra heading 'X'"))
    assert heading.faults == ("the heading 'What it costs to fix' is missing", "extra heading 'X'")
    assert "is missing; extra heading" in str(heading)
    assert PlanningFault("the outline is lumpy").missing == ()
    with pytest.raises(HeadingFault):
        FAKES[Segmenter].segment("no title here", worked_example.outline())
