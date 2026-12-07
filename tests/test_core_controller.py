"""Tests for the Controller: Algorithm 1, the four outcomes, every fault of Table 5, the record,
progress and cancelling. Every component a model would play is scripted (``controller_fakes``)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

import controller_fakes as fakes
import worked_example
from shannon_writer.core import (
    Brief,
    HeadingFault,
    MarkdownSegmenter,
    Measurement,
    Operation,
    Outcome,
    Parameters,
    Plan,
    PlanningFault,
    Reason,
    ScoringFault,
    Structure,
    UtilityScore,
    WritingFault,
)
from shannon_writer.core import controller as controller_module
from shannon_writer.core.conformance import check_record
from shannon_writer.core.controller import (
    OUTCOME_OF,
    Controller,
    FinalDraft,
    ProgressKind,
    RunRecord,
    State,
    StopReason,
    best_seen,
    describe_pass,
    is_stable,
    operation_counts,
    run,
)
from shannon_writer.core.restructurer import DefaultRestructurer, reshuffle
from shannon_writer.modes.planner import OutlineRejected, check_outline


def build(tmp_path: Path, **parts):
    """A Controller over the scripted components, any of which a test replaces by name."""
    parts.setdefault("planner", fakes.ScriptedPlanner())
    parts.setdefault("drafter", fakes.ScriptedDrafter())
    parts.setdefault("measurer", fakes.ScriptedMeasurer(parts.get("parameters")))
    parts.setdefault("finalizer", fakes.FakeFinalizer())
    return Controller(**parts)


def go(tmp_path: Path, name: str = "run", **parts):
    """Run the scripted piece; returns the result and the Controller."""
    options = {
        k: parts.pop(k) for k in ("plan", "draft", "progress", "should_cancel") if k in parts
    }
    controller = build(tmp_path, **parts)
    return controller.run(fakes.brief(), tmp_path / name, **options), controller


def body_texts(structure: Structure) -> list[str]:
    return [structure.text_of(paragraph) for paragraph in structure.body_paragraphs]


def record_files(folder: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def assert_replays(folder: Path) -> None:
    """GL-2: the Restructurer, given each pass as recorded, reproduces the next structure."""
    record = RunRecord.load(folder)
    redrafted = {entry["pass"] for entry in record.journal["redrafts"]}
    for index, entry in enumerate(record.passes):
        if entry.pair_table is None:
            continue
        after, operations = reshuffle(
            entry.structure, entry.measurement, entry.pair_table, record.parameters
        )
        assert operations == entry.operations
        replayed = entry.structure
        for operation in entry.operations:
            replayed = operation.apply(replayed)
        assert replayed == after
        if index + 1 < len(record.passes) and entry.number not in redrafted:
            following = record.passes[index + 1].structure
            assert after.without_scores() == following.without_scores()


# ====================================================================== the worked example


class WorkedSegmenter:
    """Hands out the worked example's draft, with the identifiers the specification uses."""

    def segment(self, text, outline):
        return worked_example.structure(measured=False)

    def render(self, structure):
        return MarkdownSegmenter().render(structure)


def _ends(paragraph_id: str) -> tuple[str, str]:
    """The original paragraphs a paragraph starts and ends with: ``C+D`` -> C, D."""
    first, last = paragraph_id.split("+")[0], paragraph_id.split("+")[-1]
    return first.split(".")[0], last.split(".")[0]


def worked_link(first_id: str, second_id: str) -> float:
    """D(first -> second) from the specification's Table 8, extended to the parts of B.

    A joined paragraph is entered by its first part and left by its last. The two halves of B
    read best in order (0.2) and badly the other way round; reaching the second half without the
    first, or leaving the first half without the second, costs 0.3 more.
    """
    if (first_id, second_id) == ("B.1", "B.2"):
        return 0.2
    if (first_id, second_id) == ("B.2", "B.1"):
        return 0.9
    table = {**worked_example.PAIRS, "title": {"h1": 0.5}}
    value = table[_ends(first_id)[1]][_ends(second_id)[0]]
    if first_id == "B.1" or second_id == "B.2":
        value = min(1.0, value + 0.3)
    return value


class WorkedMeasurer:
    """Scores from ``system-design/worked-example.py``: the same score for a sentence every time
    it is asked about, and every link from the one table."""

    def __init__(self):
        self.scores = {s.id: s.score for s in worked_example.structure().sentences}
        self.measure_calls = 0

    def measure(self, structure, brief, outline):
        self.measure_calls += 1
        paragraphs = structure.paragraphs
        links = {paragraphs[0].id: 1.0}
        for before, after in zip(paragraphs, paragraphs[1:], strict=False):
            links[after.id] = worked_link(before.id, after.id)
        scores = {s.id: self.scores[s.id] for s in structure.sentences}
        return Measurement.of(structure.with_scores(scores, links), outline, Parameters())

    def pair_table(self, structure, brief):
        from shannon_writer.core import PairTable

        return PairTable(
            {(a, b): worked_link(a, b) for a, b in PairTable.required_pairs(structure)}
        )


def worked_run(tmp_path, name="worked"):
    plan = Plan(
        Brief(overall_thought="It pays for itself.", reader_goal="Save money."),
        worked_example.outline(),
    )
    finalizer = fakes.FakeFinalizer()
    result = run(
        plan.brief,
        tmp_path / name,
        planner=fakes.ScriptedPlanner(plan),
        drafter=fakes.ScriptedDrafter(["(the draft of the worked example)"]),
        segmenter=WorkedSegmenter(),
        measurer=WorkedMeasurer(),
        finalizer=finalizer,
        parameters=worked_example.parameters(),
        outline_check=check_outline,
    )
    return result, finalizer


def test_the_worked_example_converges_after_one_reshuffle(tmp_path):
    result, finalizer = worked_run(tmp_path)

    assert result.outcome is Outcome.CONVERGED
    assert result.stop is StopReason.UNCHANGED  # "the reshuffle changes nothing" (Section 9.2)
    assert result.report.counts["reshuffles"] == 1
    assert len(result.report.passes) == 2

    final = result.report.final.structure
    assert final.same_as(worked_example.after_one_pass())
    assert [p.id for p in final.body_paragraphs] == ["A", "C+D", "B.1", "B.2", "E", "F", "G"]

    first, second = result.report.passes
    # The draft: J = 5.1, 4 noise sentences, smoothness 0.76, three paragraphs outside the band.
    assert first.measurement.total_disjointedness == pytest.approx(5.1)
    assert first.measurement.noise_count == 4
    assert first.measurement.signal_smoothness == pytest.approx(0.76, abs=0.005)
    assert first.measurement.outside_signal_band == ("B", "C", "D")
    assert operation_counts(first.operations) == {"move": 2, "remove": 4, "split": 1, "merge": 1}
    assert first.pair_table is not None
    # After one pass: J = 4.0, no noise, smoothness 0.30, every paragraph inside the band.
    assert second.measurement.total_disjointedness == pytest.approx(4.0)
    assert second.measurement.noise_count == 0
    assert second.measurement.signal_smoothness == pytest.approx(0.30, abs=0.005)
    assert second.measurement.total_signal == first.measurement.total_signal == 29
    assert second.measurement.outside_signal_band == ()
    assert list(second.measurement.paragraph_signal.values()) == [3, 2, 5, 6, 4, 5, 4]
    assert min(second.measurement.windowed_signal[3]) == pytest.approx(1.0)
    assert second.operations == () and second.pair_table is not None

    # The final text was built from the measured final structure, and from nothing else.
    assert finalizer.calls == [(final, result.report.final)]
    assert result.text == MarkdownSegmenter().render(final)
    assert_replays(tmp_path / "worked")


def test_the_worked_example_writes_the_whole_record(tmp_path):
    result, _ = worked_run(tmp_path)
    folder = tmp_path / "worked"
    assert sorted(record_files(folder)) == [
        "brief.json",
        "final.json",
        "outline.json",
        "parameters.json",
        "passes/pass-001.json",
        "passes/pass-002.json",
        "report.json",
        "run.json",
    ]
    record = RunRecord.load(folder)
    assert record.report == result.report
    assert record.passes == result.report.passes
    assert record.outline == worked_example.outline()
    assert record.parameters == worked_example.parameters()
    # The reorder margin (ADR 0019) is recorded with the rest, so a check uses the run's own.
    recorded = json.loads((folder / "parameters.json").read_text(encoding="utf-8"))
    assert recorded["eps_r"] == worked_example.parameters().eps_r
    assert record.brief == result.brief
    assert record.final_text == result.text
    assert record.final_measurement == result.final_measurement == result.report.final
    assert record.journal["status"] == "finished"
    assert record.journal["outcome"] == "converged"
    assert record.journal["stop"] == {"reason": "unchanged", "pass": 2}
    assert record.journal["states"] == [
        "Planning", "Drafting", "Measuring", "Reshuffling", "Measuring", "Reshuffling",
        "Finalizing", "Delivered",
    ]  # fmt: skip
    assert [entry["pass"] for entry in record.journal["seen"]] == [1, 2]

    # The report carries what the specification's Report message lists (FD-5, Table 4).
    report = json.loads((folder / "report.json").read_text())
    assert report["outcome"] == "converged"
    assert set(report["final"]["windowed_signal"]) == {"3", "9"}
    assert report["final"]["outside_signal_band"] == []
    assert "outside_disjointedness_band" in report["final"]
    assert all(s["score"] is not None for s in report["final"]["structure"]["sentences"])
    assert report["counts"]["measurements"] == 2 and report["counts"]["pair_tables"] == 2
    assert report["counts"]["sentence_scores"] == 23 + 19
    assert [len(p["operations"]) for p in report["passes"]] == [8, 0]


def test_the_same_scripted_components_write_identical_records(tmp_path):
    worked_run(tmp_path, "one")
    worked_run(tmp_path, "two")
    assert record_files(tmp_path / "one") == record_files(tmp_path / "two")

    for name in ("three", "four"):  # and a run with a redraft, a retry and a re-plan in it
        go(
            tmp_path,
            name,
            planner=fakes.ScriptedPlanner(fakes.plan(5), fakes.plan()),
            drafter=fakes.ScriptedDrafter(
                [fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")],
                ["Gamma makes the second point (k2)."],
            ),
            measurer=fakes.ScriptedMeasurer(fail_measure=[2], spoil_pairs=[1]),
            outline_check=check_outline,
        )
    files = record_files(tmp_path / "three")
    assert files == record_files(tmp_path / "four")
    assert len(files) == 9  # three passes
    assert str(tmp_path) not in b"".join(files.values()).decode()


# ====================================================================== the four outcomes


def test_converged_when_the_measurement_is_stable(tmp_path):
    result, _ = go(tmp_path)
    assert (result.outcome, result.stop) == (Outcome.CONVERGED, StopReason.STABLE)
    first, second = result.report.passes
    assert [o.ids for o in first.operations] == [("s6",)]  # the filler sentence
    assert second.pair_table is None and second.operations == ()
    assert "stable relative to pass 1" in second.notes[0]
    assert is_stable(first.measurement, second.measurement, Parameters())
    assert "filler" not in result.text
    assert_replays(tmp_path / "run")


def test_converged_when_a_reshuffle_changes_nothing(tmp_path):
    clean = fakes.DRAFT.replace(" Beta filler line here.", "")
    result, _ = go(tmp_path, drafter=fakes.ScriptedDrafter([clean]))
    assert (result.outcome, result.stop) == (Outcome.CONVERGED, StopReason.UNCHANGED)
    assert len(result.report.passes) == 1 and result.report.counts["reshuffles"] == 0
    assert result.report.passes[0].pair_table is not None


def one_filler_at_a_time(call, structure, sentence):
    """Each measurement finds exactly one more noise sentence: the first filler still there."""
    fillers = [s.id for s in structure.body_sentences if "filler" in s.text]
    if fillers and sentence.id == fillers[0]:
        return UtilityScore(-1, Reason.IRRELEVANT)
    return fakes.text_utility(
        call, structure, replace(sentence, text=sentence.text.replace("filler", ""))
    )


PADDED = fakes.DRAFT.replace(
    "Delta adds a detail.",
    "Delta adds a detail. Delta filler one. Delta filler two. Delta filler three.",
)


def test_bounded_after_k_max_reshuffles_with_the_current_structure(tmp_path):
    parameters = Parameters(k_max=2)
    result, controller = go(
        tmp_path,
        parameters=parameters,
        drafter=fakes.ScriptedDrafter([PADDED]),
        measurer=fakes.ScriptedMeasurer(parameters, utility=one_filler_at_a_time),
    )
    assert (result.outcome, result.stop) == (Outcome.BOUNDED, StopReason.K_MAX)
    assert result.report.counts["reshuffles"] == 2
    removed = [operation_counts(p.operations)["remove"] for p in result.report.passes]
    assert removed == [1, 1, 0]
    last = result.report.passes[-1]
    assert last.pair_table is None and "not stable after 2 reshuffle(s)" in last.notes[0]
    # The current structure is delivered: two fillers gone, two still there.
    assert result.report.final == last.measurement
    assert result.text.count("filler") == 2
    assert controller.measurer.measure_calls == 3  # at most k_max + r_max + 1 (Proposition 1)
    assert_replays(tmp_path / "run")


def flipping_links(second_pass_link: float):
    """Pass 1 prefers Gamma before Beta; pass 2 has changed its mind and prefers Beta first.

    With a second-pass link of 0.3, pass 2's preferred order is only 0.2 cheaper, inside the
    default reorder margin, so the tests that want the flip set ``eps_r`` to 0 (ADR 0019).
    """
    tables = {
        1: {("First", "Beta"): 0.4, ("Beta", "Gamma"): 0.7, ("Gamma", "Beta"): 0.1},
        2: {("First", "Gamma"): 0.4, ("Gamma", "Beta"): second_pass_link, ("Beta", "Gamma"): 0.1},
    }

    def link(call, structure, first, second):
        return fakes.links(tables[call])(call, structure, first, second)

    return link


CLEAN = fakes.DRAFT.replace(" Beta filler line here.", "")


@pytest.mark.parametrize(("second_pass_link", "best"), [(0.95, 1), (0.3, 2)])
def test_bounded_on_a_repeated_structure_keeps_the_best_seen(tmp_path, second_pass_link, best):
    result, _ = go(
        tmp_path,
        drafter=fakes.ScriptedDrafter([CLEAN]),
        measurer=fakes.ScriptedMeasurer(link=flipping_links(second_pass_link)),
        parameters=Parameters(eps_r=0),
    )
    assert (result.outcome, result.stop) == (Outcome.BOUNDED, StopReason.CYCLE)
    first, second = result.report.passes
    assert first.structure.same_as(reshuffle_of(second))  # pass 2 went back to pass 1's structure
    assert first.measurement.noise_count == second.measurement.noise_count == 0
    lower = min(result.report.passes, key=lambda p: p.measurement.mean_disjointedness)
    assert lower.number == best
    assert result.report.final == result.report.passes[best - 1].measurement
    order = ["Beta", "Gamma"] if best == 1 else ["Gamma", "Beta"]
    assert [text.split()[0] for text in body_texts(result.report.final.structure)][1:3] == order
    journal = RunRecord.load(tmp_path / "run").journal
    assert journal["stop"] == {"reason": "cycle", "pass": 2, "repeats": 1}
    assert journal["final"]["pass"] == best
    assert f"the structure of pass {best} is the best seen" in result.report.notes[0]
    assert_replays(tmp_path / "run")


def reshuffle_of(record) -> Structure:
    structure = record.structure
    for operation in record.operations:
        structure = operation.apply(structure)
    return structure


def test_partial_when_a_key_point_is_still_missing_after_r_max_redrafts(tmp_path):
    """The first live run in miniature (ADR 0016): a key point stays missing through both
    redrafts, and the draft has a noise sentence. The run is Partial, but the loop carries on,
    so the noise is pruned from what is delivered, and the record passes every check."""
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    assert "Beta filler line here." in without_k2
    drafter = fakes.ScriptedDrafter([without_k2], ["Epsilon says something else."])
    events = []
    result, controller = go(tmp_path, drafter=drafter, progress=events.append)

    # Partial, though the loop itself ended as it does in a clean run: stable.
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.STABLE)
    assert len(drafter.redraft_calls) == 2 == Parameters().r_max
    assert controller.measurer.measure_calls == 4
    passes = result.report.passes
    assert [p.measurement.missing_key_points for p in passes] == [("k2",)] * 4
    assert [p.pair_table is not None for p in passes] == [False, False, True, False]
    assert result.report.counts["reshuffles"] == 1 and result.report.counts["redrafts"] == 2

    # Pass 3 has no redraft left: it says so, and goes on to reshuffle all the same.
    assert "no redraft is left" in passes[2].notes[0] and "ADR 0016" in passes[2].notes[1]
    assert [operation.kind.value for operation in passes[2].operations] == ["remove"]
    assert passes[0].measurement.noise_count == passes[2].measurement.noise_count == 1

    # The noise sentence is gone from the final structure and the final text.
    final = result.report.final
    assert final == passes[3].measurement and final.noise_count == 0
    assert all("filler" not in sentence.text for sentence in final.structure.sentences)
    assert result.text is not None and "filler" not in result.text
    assert result.text.count("Epsilon says something else.") == 2

    # The report gives the fault first, then the reason the loop stopped.
    fault, stop = result.report.notes
    assert fault.startswith(
        "In pass 3, key point(s) k2 have no signal sentence and no redraft is left"
    )
    assert "carried on" in fault and "Partial" in fault
    assert stop == "Pass 4 was stable relative to pass 3."
    assert events[-1].outcome is Outcome.PARTIAL and events[-1].message.startswith("Partial. ")
    assert any(e.kind is ProgressKind.NOTE and "carrying on" in e.message for e in events)

    # The record: the journal lists each pass the loop carried on from, and it conforms.
    record = RunRecord.load(tmp_path / "run")
    assert record.journal["stop"] == {"reason": "stable", "pass": 4, "compared_with": 3}
    assert record.journal["carried_on"] == [
        {"pass": 3, "key_points": ["k2"], "why": "none_left"},
        {"pass": 4, "key_points": ["k2"], "why": "none_left"},
    ]
    assert record.journal["outcome"] == "partial" and record.report.outcome is Outcome.PARTIAL
    conformance = check_record(tmp_path / "run")
    assert conformance.conforms, [c.findings for c in conformance.checks if c.findings]
    assert_replays(tmp_path / "run")


def test_a_run_that_carries_on_with_a_key_point_missing_can_still_end_bounded_as_partial(
    tmp_path,
):
    """Whatever stops the loop afterwards, the outcome stays Partial: here it is ``k_max``."""
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    parameters = Parameters(k_max=0)
    result, _ = go(
        tmp_path,
        parameters=parameters,
        drafter=fakes.ScriptedDrafter([without_k2], ["Epsilon says something else."]),
    )
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.K_MAX)
    assert len(result.report.notes) == 2 and "no redraft is left" in result.report.notes[0]
    assert result.report.counts["reshuffles"] == 0
    (stopping,) = [c for c in check_record(tmp_path / "run").checks if c.name == "stopping"]
    assert stopping.status.value == "pass" and "k_max at pass 3" in stopping.summary


def test_no_redrafts_allowed_still_edits_the_text(tmp_path):
    """With ``r_max`` at 0 a missing key point is never redrafted, and the loop still runs."""
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    drafter = fakes.ScriptedDrafter([without_k2])
    result, _ = go(tmp_path, parameters=Parameters(r_max=0), drafter=drafter)
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.STABLE)
    assert drafter.redraft_calls == [] and "filler" not in result.text
    assert check_record(tmp_path / "run").conforms


def test_key_points_missing_is_a_stop_no_run_ends_with_any_more():
    """Kept so that older records load; it still maps to Partial."""
    assert OUTCOME_OF[StopReason("key_points_missing")] is Outcome.PARTIAL


def test_rejected_when_the_brief_lacks_an_answer(tmp_path):
    fault = PlanningFault("the brief has no reader's goal", missing=("reader_goal",))
    planner, drafter, finalizer = (
        fakes.ScriptedPlanner(fault),
        fakes.ScriptedDrafter(),
        fakes.FakeFinalizer(),
    )
    result, _ = go(tmp_path, planner=planner, drafter=drafter, finalizer=finalizer)
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.BRIEF_INCOMPLETE)
    assert "reader_goal" in result.report.notes[0]
    assert result.text is None and result.report.final is None and result.outline is None
    assert len(planner.calls) == 1 and drafter.draft_calls == [] and finalizer.calls == []
    record = RunRecord.load(tmp_path / "run")
    assert record.outline is None and record.final is None and record.passes == ()
    assert record.report.outcome is Outcome.REJECTED
    assert record.journal["states"] == ["Planning", "Rejected"]


def test_every_stop_has_one_outcome():
    assert set(OUTCOME_OF) == set(StopReason)
    assert set(OUTCOME_OF.values()) == set(Outcome)


# ====================================================================== Table 5, row by row


def test_an_outline_that_fails_its_checks_is_replanned_with_the_failures_as_feedback(tmp_path):
    planner = fakes.ScriptedPlanner(fakes.plan(5), fakes.plan())
    result, _ = go(tmp_path, planner=planner, outline_check=check_outline)
    assert result.outcome is Outcome.CONVERGED
    assert len(planner.calls) == 2
    assert planner.calls[0][1] == ()
    assert any("PL-6" in line for line in planner.calls[1][1])
    journal = RunRecord.load(tmp_path / "run").journal
    assert [bool(a["faults"]) for a in journal["planning"]] == [True, False]
    assert journal["planning"][0]["outline"]["sections"][0]["key_points"][0]["weight"] == 5
    assert journal["planning"][1]["feedback"] == list(planner.calls[1][1])
    assert RunRecord.load(tmp_path / "run").outline == fakes.outline()


def test_an_outline_still_failing_after_r_max_replans_is_rejected_naming_the_section(tmp_path):
    planner = fakes.ScriptedPlanner(fakes.plan(5))
    result, _ = go(tmp_path, planner=planner, outline_check=check_outline)
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.OUTLINE_REJECTED)
    assert len(planner.calls) == Parameters().r_max + 1
    assert "after 2 re-plan(s)" in result.report.notes[0]
    assert "The opening ('Guide')" in result.report.notes[0]
    assert result.text is None


def test_a_planner_that_checks_itself_is_replanned_through_its_fault(tmp_path):
    failed = fakes.plan(5)
    lines = ("The opening ('Guide') holds 36% of the planned utility (PL-6).",)
    planner = fakes.ScriptedPlanner(
        OutlineRejected("the outline failed its checks", lines, failed),
        PlanningFault("lumpy"),
        fakes.plan(),
    )
    result, _ = go(tmp_path, planner=planner)  # no outline_check: the Planner did the checking
    assert result.outcome is Outcome.CONVERGED
    assert [feedback for _, feedback in planner.calls] == [(), lines, ("lumpy",)]
    assert planner.calls[1][0] is failed.brief  # the completed brief is not worked out again

    stubborn = fakes.ScriptedPlanner(
        OutlineRejected("the outline failed its checks", lines, failed)
    )
    result, _ = go(tmp_path, "again", planner=stubborn)
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.OUTLINE_REJECTED)
    assert len(stubborn.calls) == 3 and lines[0] in result.report.notes[0]


def test_a_malformed_outline_is_caught_without_an_outline_check(tmp_path):
    broken = fakes.outline()
    broken = replace(
        broken, sections=(replace(broken.sections[0], length_budget=0), *broken.sections[1:])
    )
    planner = fakes.ScriptedPlanner(Plan(fakes.brief(), broken), "not a plan", fakes.plan())
    result, _ = go(tmp_path, planner=planner)
    assert result.outcome is Outcome.CONVERGED
    assert "no length budget" in planner.calls[1][1][0]
    assert planner.calls[2][1] == ("the Planner did not return a plan",)


def test_a_planner_that_gives_nothing_ends_the_run_rejected(tmp_path):
    result, _ = go(tmp_path, planner=fakes.ScriptedPlanner(WritingFault("the model is down")))
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.PLANNING_FAULT)
    assert "the model is down" in result.report.notes[0]


def test_a_plan_made_beforehand_takes_the_place_of_the_first_planner_call(tmp_path):
    planner = fakes.ScriptedPlanner()
    result, _ = go(tmp_path, planner=planner, plan=fakes.plan(), outline_check=check_outline)
    assert result.outcome is Outcome.CONVERGED and planner.calls == []

    result, _ = go(
        tmp_path, "bad", planner=planner, plan=fakes.plan(5), outline_check=check_outline
    )
    assert result.outcome is Outcome.CONVERGED and len(planner.calls) == 1  # checked like any other


NO_SECOND = fakes.DRAFT.replace("## Second\n\n", "")


def test_a_draft_that_omits_a_heading_is_drafted_again_with_the_fault_as_feedback(tmp_path):
    drafter = fakes.ScriptedDrafter([NO_SECOND, fakes.DRAFT])
    result, _ = go(tmp_path, drafter=drafter)
    assert result.outcome is Outcome.CONVERGED
    assert drafter.draft_calls[0] == ()
    assert "the heading 'Second' is missing" in drafter.draft_calls[1][0]
    journal = RunRecord.load(tmp_path / "run").journal
    assert [a["text"] for a in journal["drafting"]] == [NO_SECOND, fakes.DRAFT]
    assert journal["drafting"][0]["faults"] == list(drafter.draft_calls[1])


def test_a_draft_still_missing_a_heading_after_r_max_redrafts_is_rejected(tmp_path):
    drafter, measurer = fakes.ScriptedDrafter([NO_SECOND]), fakes.ScriptedMeasurer()
    result, _ = go(tmp_path, drafter=drafter, measurer=measurer)
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.DRAFT_REJECTED)
    assert len(drafter.draft_calls) == Parameters().r_max + 1
    assert "the heading 'Second' is missing" in result.report.notes[0]
    assert measurer.measure_calls == 0 and result.text is None
    assert RunRecord.load(tmp_path / "run").journal["states"] == [
        "Planning",
        "Drafting",
        "Rejected",
    ]


def test_a_drafter_that_gives_nothing_ends_the_run_rejected(tmp_path):
    for name, drafts in (
        ("fault", [WritingFault("no reply")]),
        ("empty", ["# Guide\n\n## First\n\n## Second\n"]),
    ):
        result, _ = go(tmp_path, name, drafter=fakes.ScriptedDrafter(drafts))
        assert result.outcome is Outcome.REJECTED and result.text is None
    assert result.stop is StopReason.DRAFT_REJECTED and "no body text" in result.report.notes[0]


def test_a_draft_written_beforehand_takes_the_place_of_the_first_drafter_call(tmp_path):
    drafter = fakes.ScriptedDrafter()
    result, _ = go(tmp_path, drafter=drafter, draft=fakes.DRAFT)
    assert result.outcome is Outcome.CONVERGED and drafter.draft_calls == []


WITHOUT_K2_K3 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "").replace(
    "Delta makes the third point (k3). ", ""
)


def test_a_missing_key_point_is_redrafted_into_its_section_and_measured_again(tmp_path):
    drafter = fakes.ScriptedDrafter(
        [WITHOUT_K2_K3],
        ["Gamma makes the second point (k2). Gamma explains.\n\nEta rounds it off.",
         "Theta makes the third point (k3)."],
    )  # fmt: skip
    result, controller = go(tmp_path, drafter=drafter)
    assert result.outcome is Outcome.CONVERGED
    assert result.report.counts["redrafts"] == 1 and result.report.counts["redraft_calls"] == 2

    # One request per section, each with the key points, the section and its text as it stands.
    (first_ids, first_heading, first_text), (second_ids, second_heading, second_text) = (
        drafter.redraft_calls
    )
    assert (first_ids, first_heading) == (("k2",), "First")
    assert first_text == "## First\n\nBeta makes the first point (k1). Beta filler line here.\n"
    assert (second_ids, second_heading) == (("k3",), "Second")
    assert second_text == "## Second\n\nDelta adds a detail.\n"

    first, second = result.report.passes[:2]
    assert first.measurement.missing_key_points == ("k2", "k3")
    assert first.pair_table is None and first.operations == ()
    assert "sent for redraft (1 of 2)" in first.notes[0]
    assert second.measurement.missing_key_points == ()

    # The new paragraphs sit at the end of their sections, under identifiers new to the run.
    structure = second.structure
    assert [(p.id, p.section) for p in structure.body_paragraphs] == [
        ("p1", 0), ("p3", 1), ("r1p1", 1), ("r1p2", 1), ("p5", 2), ("r1p3", 2),
    ]  # fmt: skip
    assert [s.id for s in structure.sentences_of("r1p1")] == ["r1s1", "r1s2"]
    assert structure.text_of("r1p3") == "Theta makes the third point (k3)."
    assert structure.check_invariants(result.outline) == []
    assert not {s.id for s in first.structure.sentences} & {"r1s1", "r1s2", "r1s3", "r1s4"}

    # The record says what was added, so every sentence can be traced to the draft or a redraft.
    redrafts = RunRecord.load(tmp_path / "run").journal["redrafts"]
    assert [(r["round"], r["pass"], r["section"], r["key_points"]) for r in redrafts] == [
        (1, 1, 1, ["k2"]),
        (1, 1, 2, ["k3"]),
    ]
    assert redrafts[0]["paragraphs"][0] == {
        "id": "r1p1",
        "after": "p3",
        "sentences": [
            {"id": "r1s1", "text": "Gamma makes the second point (k2)."},
            {"id": "r1s2", "text": "Gamma explains."},
        ],
    }
    assert redrafts[0]["paragraphs"][1]["after"] == "r1p1"
    assert "Theta makes the third point (k3)." in result.text
    assert_replays(tmp_path / "run")


@pytest.mark.parametrize(
    "redraft",
    [WritingFault("no reply"), "", "## A new heading\n\nGamma makes the second point (k2)."],
    ids=["fault", "empty", "heading"],
)
def test_a_redraft_that_gives_no_usable_text_makes_the_run_partial_and_the_loop_carries_on(
    tmp_path, redraft
):
    """The pass is not measured again, since nothing was added: it goes straight on to the
    stability test and the reshuffle, and the next pass may try the redraft again (ADR 0016)."""
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    drafter = fakes.ScriptedDrafter([without_k2], [redraft])
    result, controller = go(tmp_path, drafter=drafter)
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.STABLE)
    assert len(drafter.redraft_calls) == 2 and controller.measurer.measure_calls == 2
    first, second = result.report.passes
    assert "failed" in first.notes[1] and "gave no usable text" in first.notes[2]
    assert first.pair_table is not None and second.measurement.noise_count == 0
    assert "gave no usable text" in result.report.notes[0]
    assert result.report.notes[1] == "Pass 2 was stable relative to pass 1."
    assert body_texts(result.report.final.structure) == [
        "Alpha opens the piece (k0). Alpha sets the scene.",
        "Beta makes the first point (k1).",  # the filler sentence after it was pruned
        "Delta makes the third point (k3). Delta adds a detail.",
    ]
    journal = RunRecord.load(tmp_path / "run").journal
    assert journal["redrafts"][0]["fault"]
    assert journal["carried_on"] == [
        {"pass": 1, "key_points": ["k2"], "why": "no_text"},
        {"pass": 2, "key_points": ["k2"], "why": "no_text"},
    ]
    assert check_record(tmp_path / "run").conforms


def test_a_scorer_that_fails_is_retried_up_to_t_max_times(tmp_path):
    measurer = fakes.ScriptedMeasurer(fail_measure=[1, 2], spoil_pairs=[1], fail_pairs=[2])
    result, _ = go(tmp_path, measurer=measurer)
    assert result.outcome is Outcome.CONVERGED
    assert measurer.measure_calls == 4 and measurer.pair_calls == 3
    assert result.report.counts["scoring_retries"] == 4
    assert result.report.counts["measurements"] == 2 and result.report.counts["pair_tables"] == 1
    assert RunRecord.load(tmp_path / "run").journal["abandoned"] == []


@pytest.mark.parametrize("how", ["fail_measure", "spoil_measure"])
def test_a_scorer_that_keeps_failing_abandons_the_pass_and_keeps_the_last_measured_structure(
    tmp_path, how
):
    measurer = fakes.ScriptedMeasurer(**{how: [2, 3, 4]})
    result, _ = go(tmp_path, measurer=measurer)
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.SCORING_FAULT)
    assert measurer.measure_calls == 1 + Parameters().t_max + 1
    assert len(result.report.passes) == 1  # the abandoned pass has no measurement to record
    assert result.report.final == result.report.passes[0].measurement
    assert "filler" in result.text  # the structure of pass 1, as it was measured
    assert "The measurement of pass 2 failed after 3 tries" in result.report.notes[0]
    abandoned = RunRecord.load(tmp_path / "run").journal["abandoned"]
    assert [(a["pass"], a["step"], a["tries"]) for a in abandoned] == [(2, "measure", 3)]
    expected = "not on the metric's scale" if how == "spoil_measure" else "did not answer"
    assert expected in abandoned[0]["problems"][0]


@pytest.mark.parametrize("how", ["fail_pairs", "spoil_pairs"])
def test_a_pair_table_that_keeps_failing_abandons_the_pass(tmp_path, how):
    measurer = fakes.ScriptedMeasurer(**{how: [1, 2, 3]})
    result, _ = go(tmp_path, measurer=measurer)
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.SCORING_FAULT)
    assert measurer.pair_calls == 3 and measurer.measure_calls == 1
    (only,) = result.report.passes
    assert only.pair_table is None and only.operations == ()
    assert "the pass was abandoned and its structure kept" in only.notes[0]
    assert result.report.final == only.measurement and "filler" in result.text


def test_a_first_measurement_that_cannot_be_made_delivers_nothing(tmp_path):
    finalizer = fakes.FakeFinalizer()
    result, _ = go(
        tmp_path, measurer=fakes.ScriptedMeasurer(fail_measure=[1, 2, 3]), finalizer=finalizer
    )
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.SCORING_FAULT)
    assert result.text is None and result.report.final is None and finalizer.calls == []  # GL-1
    assert "Nothing had been measured" in result.report.notes[0]
    record = RunRecord.load(tmp_path / "run")
    assert record.final is None and record.passes == ()
    assert record.journal["states"] == ["Planning", "Drafting", "Measuring", "Rejected"]


def test_scoring_retries_can_be_left_to_the_measurer(tmp_path):
    measurer = fakes.ScriptedMeasurer(fail_measure=[2])
    result, _ = go(tmp_path, measurer=measurer, scoring_retries=0)
    assert result.stop is StopReason.SCORING_FAULT and measurer.measure_calls == 2
    assert "failed after 1 try" in result.report.notes[0]
    with pytest.raises(ValueError, match="scoring_retries"):
        build(tmp_path, scoring_retries=-1)


@pytest.mark.parametrize(
    ("spoil", "problem"),
    [
        (lambda m: None, "did not return a measurement"),
        (lambda m: replace(m, structure=m.structure.remove_sentence("s5")), "ME-7"),
        (
            lambda m: replace(m, structure=m.structure.with_scores(disjointedness={"p0": 0.5})),
            "not 1",
        ),
        (
            lambda m: replace(m, structure=m.structure.with_scores(disjointedness={"p3": 1.2})),
            "[0, 1]",
        ),
        (
            lambda m: replace(
                m, structure=m.structure.with_scores({"s5": UtilityScore(-1, Reason.SIGNAL)})
            ),
            "contradicts",
        ),
        (
            lambda m: replace(
                m, structure=m.structure.with_scores({"s5": UtilityScore(-1, Reason.REPEATS, "s9")})
            ),
            "not an earlier sentence",
        ),
        (
            lambda m: replace(
                m,
                structure=m.structure.with_scores(
                    {"s4": UtilityScore(3, Reason.SIGNAL, None, ("k9",))}
                ),
            ),
            "not in the outline",
        ),
        (lambda m: replace(m, structure=m.structure.without_scores()), "has no utility score"),
    ],
    ids=["nothing", "changed", "title", "range", "reason", "repeats", "key-point", "unscored"],
)
def test_every_score_is_validated_before_it_is_used(tmp_path, spoil, problem):
    class Spoiling(fakes.ScriptedMeasurer):
        def measure(self, structure, brief, outline):
            return spoil(super().measure(structure, brief, outline))

    result, _ = go(tmp_path, measurer=Spoiling(), scoring_retries=0)
    assert (result.outcome, result.stop) == (Outcome.REJECTED, StopReason.SCORING_FAULT)
    assert problem in result.report.notes[0]


def test_the_statistics_in_the_record_are_computed_with_the_runs_parameters(tmp_path):
    parameters = Parameters(windows=(2, 4))
    measurer = fakes.ScriptedMeasurer(Parameters())  # built with other parameters
    result, _ = go(tmp_path, parameters=parameters, measurer=measurer)
    assert set(result.report.final.windowed_signal) == {2, 4}


class BreakingRestructurer:
    """A Restructurer that fails in the way it is told to."""

    def __init__(self, how):
        self.how = how

    def reshuffle(self, structure, measurement, pair_table, parameters):
        after, operations = reshuffle(structure, measurement, pair_table, parameters)
        if self.how == "raises":
            raise RuntimeError("the search fell over")
        if self.how == "rewrites":
            sentences = tuple(replace(s, text=s.text.upper()) for s in after.sentences)
            return replace(after, sentences=sentences), operations
        if self.how == "moves a heading":
            paragraphs = list(after.paragraphs)
            paragraphs[2] = replace(paragraphs[2], section=0)
            return replace(after, paragraphs=tuple(paragraphs)), operations
        if self.how == "unrecorded":
            return after, operations[:-1]
        return "not a structure", operations


@pytest.mark.parametrize(
    "how", ["raises", "rewrites", "moves a heading", "unrecorded", "wrong type"]
)
def test_a_reshuffle_is_all_or_nothing(tmp_path, how):
    result, _ = go(tmp_path, restructurer=BreakingRestructurer(how))
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.RESHUFFLE_FAULT)
    (only,) = result.report.passes
    assert only.operations == () and only.pair_table is not None
    assert "the reshuffle was discarded and the structure before it kept" in only.notes[0]
    # The structure in force is the one that was measured, untouched (IF-2).
    assert result.report.final == only.measurement
    assert result.report.final.structure.same_as(
        MarkdownSegmenter().segment(fakes.DRAFT, fakes.outline())
    )
    assert RunRecord.load(tmp_path / "run").journal["abandoned"][0]["step"] == "reshuffle"


def test_a_restructurer_with_only_the_interface_works_and_notes_are_copied_when_offered(tmp_path):
    class Plain:
        def reshuffle(self, structure, measurement, pair_table, parameters):
            return reshuffle(structure, measurement, pair_table, parameters)

    plain, _ = go(tmp_path, "plain", restructurer=Plain())
    detailed, _ = go(tmp_path, "detailed", restructurer=DefaultRestructurer())
    assert plain.report.passes[0].operations == detailed.report.passes[0].operations
    assert plain.report.passes[0].notes == ()

    assert plain.text == detailed.text


def test_fewer_than_three_body_paragraphs_skips_split_and_merge(tmp_path):
    short = "# Guide\n\n## First\n\nBeta (k0) (k1) (k2). Beta filler.\n\n## Second\n\nDelta (k3).\n"
    result, _ = go(tmp_path, drafter=fakes.ScriptedDrafter([short]))
    assert result.outcome is Outcome.CONVERGED
    first = result.report.passes[0]
    assert [o.kind.value for o in first.operations] == ["remove"]
    assert "Split and merge skipped: 2 body paragraph(s), fewer than three." in first.notes
    assert first.measurement.signal_band is None


def test_the_final_check_falling_back_is_noted_and_does_not_change_the_outcome(tmp_path):
    note = "The final check failed after 2 retries; the stitched text was delivered (FD-4)."
    result, _ = go(tmp_path, finalizer=fakes.FakeFinalizer(notes=[note]))
    assert result.outcome is Outcome.CONVERGED
    assert result.report.notes[-1] == note
    assert RunRecord.load(tmp_path / "run").final["notes"] == [note]


def test_a_finalizer_that_fails_delivers_the_edited_structure_as_partial(tmp_path):
    result, _ = go(
        tmp_path, finalizer=fakes.FakeFinalizer(fault=WritingFault("the Stitcher gave no text"))
    )
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, StopReason.STABLE)  # not Converged
    assert result.text == MarkdownSegmenter().render(result.report.final.structure)
    assert "the Stitcher gave no text" in result.report.notes[-1]
    final = RunRecord.load(tmp_path / "run").final
    assert final["delivered"] == "rendered" and final["measurement"] is None


@pytest.mark.parametrize(
    "answer",
    [
        lambda s, m: "The final text.",
        lambda s, m: ("The final text.", m, ["a note"]),
        lambda s, m: ("The final text.",),
        lambda s, m: FinalDraft("The final text.", m, ("a note",)),
        lambda s, m: type(
            "Answer", (), {"text": "The final text.", "measurement": m, "notes": "a note"}
        )(),
    ],
    ids=["text", "tuple", "short-tuple", "final-draft", "object"],
)
def test_a_finalizer_may_be_a_function_and_answer_in_several_shapes(tmp_path, answer):
    result, _ = go(
        tmp_path,
        finalizer=lambda structure, measurement, brief, outline: answer(structure, measurement),
    )
    assert result.outcome is Outcome.CONVERGED and result.text == "The final text."
    assert result.final_measurement in (None, result.report.final)


@pytest.mark.parametrize("answer", ["  ", None, ("text", "not a measurement", ())])
def test_a_finalizer_answer_without_text_counts_as_a_failure(tmp_path, answer):
    result, _ = go(tmp_path, finalizer=lambda *_: answer)
    assert result.outcome is Outcome.PARTIAL
    assert result.text == MarkdownSegmenter().render(result.report.final.structure)


def test_no_text_is_delivered_without_a_measurement_of_the_structure_it_is_built_from(tmp_path):
    """GL-1: whatever ends a run, the finalizer gets a structure measured in one of the passes."""
    scripts = {
        "stable": {},
        "k_max": {"parameters": Parameters(k_max=0)},
        "pairs": {"measurer": fakes.ScriptedMeasurer(fail_pairs=[1, 2, 3])},
        "measure": {"measurer": fakes.ScriptedMeasurer(fail_measure=[2, 3, 4])},
        "reshuffle": {"restructurer": BreakingRestructurer("raises")},
    }
    for name, parts in scripts.items():
        finalizer = fakes.FakeFinalizer()
        result, _ = go(tmp_path, name, finalizer=finalizer, **parts)
        ((structure, measurement),) = finalizer.calls
        assert structure.is_measured and structure is measurement.structure
        assert measurement in [p.measurement for p in result.report.passes]
        assert measurement == result.report.final


# ====================================================================== loop control


def test_stable_means_all_three_conditions_at_once():
    base = Measurement.of(worked_example.structure(), worked_example.outline(), Parameters())
    quiet = replace(base, noise_count=0)
    parameters = Parameters()
    assert is_stable(quiet, quiet, parameters)
    assert is_stable(
        quiet, replace(quiet, mean_disjointedness=base.mean_disjointedness + 0.02), parameters
    )
    assert not is_stable(
        quiet, replace(quiet, mean_disjointedness=base.mean_disjointedness + 0.03), parameters
    )
    assert is_stable(
        quiet, replace(quiet, signal_smoothness=base.signal_smoothness - 0.05), parameters
    )
    assert not is_stable(
        quiet, replace(quiet, signal_smoothness=base.signal_smoothness - 0.06), parameters
    )
    assert not is_stable(quiet, replace(quiet, noise_count=1), parameters)
    assert is_stable(quiet, replace(quiet, noise_count=1), Parameters(nu_max=1))
    assert is_stable(replace(quiet, noise_count=9), quiet, parameters)  # only the new count matters


def test_the_best_structure_seen_has_least_noise_then_lowest_disjointedness_then_smoothness():
    base = Measurement.of(worked_example.structure(), worked_example.outline(), Parameters())

    def seen(*rows):
        return [
            (n, replace(base, noise_count=noise, mean_disjointedness=d, signal_smoothness=gamma))
            for n, (noise, d, gamma) in enumerate(rows, start=1)
        ]

    assert best_seen(seen((2, 0.1, 0.1), (1, 0.9, 0.9), (3, 0.0, 0.0)))[0] == 2  # least noise
    assert (
        best_seen(seen((1, 0.5, 0.1), (1, 0.4, 0.9), (1, 0.6, 0.0)))[0] == 2
    )  # then lowest mean D
    assert best_seen(seen((1, 0.4, 0.3), (1, 0.4, 0.2), (1, 0.4, 0.25)))[0] == 2  # then smoothness
    assert best_seen(seen((1, 0.4, 0.2), (1, 0.4, 0.2)))[0] == 1  # then the earliest


def test_k_max_of_zero_measures_once_and_never_reshuffles(tmp_path):
    result, controller = go(tmp_path, parameters=Parameters(k_max=0))
    assert (result.outcome, result.stop) == (Outcome.BOUNDED, StopReason.K_MAX)
    assert controller.measurer.measure_calls == 1 and controller.measurer.pair_calls == 0
    assert result.report.final is not None and "filler" in result.text


def test_the_loop_never_makes_more_than_k_max_reshuffles_or_measurements_than_proposition_1(
    tmp_path,
):
    lots = fakes.DRAFT.replace("Delta adds a detail.", "Delta adds. " + "Delta filler. " * 12)
    for k_max in (1, 3, 5):
        parameters = Parameters(k_max=k_max)
        measurer = fakes.ScriptedMeasurer(parameters, utility=one_filler_at_a_time)
        result, _ = go(tmp_path, f"k{k_max}", parameters=parameters, measurer=measurer,
                       drafter=fakes.ScriptedDrafter([lots]))  # fmt: skip
        assert result.stop is StopReason.K_MAX
        assert result.report.counts["reshuffles"] == k_max
        assert measurer.measure_calls == k_max + 1 <= k_max + parameters.r_max + 1


# ====================================================================== progress and cancelling

LEGAL = {
    ("Planning", "Drafting"), ("Planning", "Rejected"), ("Drafting", "Measuring"),
    ("Drafting", "Rejected"), ("Measuring", "Drafting"), ("Measuring", "Reshuffling"),
    ("Reshuffling", "Measuring"), ("Measuring", "Finalizing"), ("Reshuffling", "Finalizing"),
    ("Finalizing", "Delivered"), ("Measuring", "Rejected"),
    # A cancelled run goes straight to its end state.
    ("Measuring", "Delivered"), ("Reshuffling", "Delivered"), ("Drafting", "Delivered"),
}  # fmt: skip


def test_progress_reports_every_state_change_each_pass_and_the_outcome(tmp_path):
    events = []
    result, _ = go(tmp_path, progress=events.append)
    states = [event.state.value for event in events if event.kind is ProgressKind.STATE]
    assert states == [
        "Planning", "Drafting", "Measuring", "Reshuffling", "Measuring", "Finalizing", "Delivered",
    ]  # fmt: skip
    assert all(pair in LEGAL for pair in zip(states, states[1:], strict=False))
    passes = [event for event in events if event.kind is ProgressKind.PASS]
    assert [event.record for event in passes] == list(result.report.passes)
    assert (
        passes[0].message
        == describe_pass(result.report.passes[0])
        == (
            "Pass 1: mean disjointedness 0.49, signal smoothness 0.25, 1 noise sentence(s); "
            "moved 0, removed 1, split 0, merged 0"
        )
    )
    assert passes[1].message.endswith("0 noise sentence(s); no reshuffle")
    last = events[-1]
    assert last.kind is ProgressKind.OUTCOME and last.outcome is Outcome.CONVERGED
    assert last.state is State.DELIVERED
    assert last.message == "Converged. Pass 2 was stable relative to pass 1."


def test_progress_mentions_retries_replans_and_missing_key_points(tmp_path):
    events = []
    go(
        tmp_path,
        progress=events.append,
        planner=fakes.ScriptedPlanner(fakes.plan(5), fakes.plan()),
        drafter=fakes.ScriptedDrafter([NO_SECOND, WITHOUT_K2_K3], ["Gamma (k2).", "Theta (k3)."]),
        measurer=fakes.ScriptedMeasurer(fail_measure=[1]),
        outline_check=check_outline,
    )
    notes = [event.message for event in events if event.kind is ProgressKind.NOTE]
    assert notes == [
        "The outline failed 3 check(s); re-planning.",
        "The draft has 1 heading fault(s); drafting again.",
        "A scoring step failed (the scorer did not answer (measure call 1)); trying again.",
    ]
    states = [event.state.value for event in events if event.kind is ProgressKind.STATE]
    assert states[:6] == [
        "Planning",
        "Drafting",
        "Measuring",
        "Drafting",
        "Measuring",
        "Reshuffling",
    ]
    first = next(event for event in events if event.kind is ProgressKind.PASS)
    assert first.message.endswith("2 key point(s) missing; no reshuffle")


class CancelAfter:
    """Says "stop" from the given check onward, and counts how often it was asked."""

    def __init__(self, checks: int):
        self.checks, self.asked = checks, 0

    def __call__(self) -> bool:
        self.asked += 1
        return self.asked > self.checks


def cancelled_run(tmp_path, checks):
    planner = fakes.ScriptedPlanner(fakes.plan(5), fakes.plan())
    drafter = fakes.ScriptedDrafter(
        [fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")],
        ["Gamma makes the second point (k2)."],
    )
    measurer, finalizer = fakes.ScriptedMeasurer(), fakes.FakeFinalizer()
    cancel = CancelAfter(checks)
    result, _ = go(
        tmp_path, f"cancel{checks}", planner=planner, drafter=drafter, measurer=measurer,
        finalizer=finalizer, outline_check=check_outline, should_cancel=cancel,
    )  # fmt: skip
    calls = (len(planner.calls), len(drafter.draft_calls), len(drafter.redraft_calls),
             measurer.measure_calls, measurer.pair_calls, len(finalizer.calls))  # fmt: skip
    return result, calls, cancel


def test_a_run_can_be_cancelled_between_any_two_steps_and_leaves_a_valid_record(tmp_path):
    whole, whole_calls, cancel = cancelled_run(tmp_path, 1000)
    assert whole.outcome is Outcome.CONVERGED and not whole.cancelled
    steps = cancel.asked
    assert steps >= 9  # two plans, a draft, three measurements, a redraft, a reshuffle, finalize

    seen_calls = set()
    for checks in range(steps):
        result, calls, _ = cancelled_run(tmp_path, checks)
        seen_calls.add(calls)
        assert result.cancelled and calls[-1] == 0  # finalizing is a step, and was not taken
        # Cancelled inside the loop, the run stops for that reason; cancelled after it (the last
        # check, before finalizing), it keeps the reason the loop stopped.
        assert result.stop is (StopReason.CANCELLED if checks < steps - 1 else whole.stop)
        assert all(made <= whole for made, whole in zip(calls, whole_calls, strict=True))

        record = RunRecord.load(tmp_path / f"cancel{checks}")  # every file is whole JSON
        assert record.journal["status"] == "cancelled"
        assert record.report == result.report
        assert "The run was cancelled during" in " ".join(result.report.notes)
        assert record.passes == result.report.passes
        assert not list((tmp_path / f"cancel{checks}").rglob("*.tmp"))
        states = record.journal["states"]
        assert all(pair in LEGAL for pair in zip(states, states[1:], strict=False))
        if calls[3] == 0:  # nothing measured yet: nothing may be delivered (GL-1)
            assert result.outcome is Outcome.REJECTED and result.text is None
            assert record.final is None and states[-1] == "Rejected"
        else:
            assert result.outcome is Outcome.PARTIAL
            last = record.passes[-1].measurement
            assert result.report.final == last
            assert result.text == MarkdownSegmenter().render(last.structure)
            assert record.final["delivered"] == "rendered" and states[-1] == "Delivered"
    assert len(seen_calls) == steps  # each check really is a different point of the run


def test_cancelling_after_the_loop_keeps_why_the_loop_stopped(tmp_path):
    whole, _, cancel = cancelled_run(tmp_path, 1000)
    result, calls, _ = cancelled_run(tmp_path, cancel.asked - 1)  # the check before finalizing
    assert result.cancelled and calls[-1] == 0
    assert (result.outcome, result.stop) == (Outcome.PARTIAL, whole.stop)
    assert result.report.final == whole.report.final


# ====================================================================== the record and the rest


def test_a_record_folder_holds_one_run(tmp_path):
    go(tmp_path)
    before = record_files(tmp_path / "run")
    with pytest.raises(FileExistsError):
        go(tmp_path)
    assert record_files(tmp_path / "run") == before
    with pytest.raises(FileNotFoundError):
        RunRecord.load(tmp_path / "nothing-here")


def test_an_error_that_is_not_a_fault_passes_through_and_marks_the_record(tmp_path):
    class Exploding(fakes.ScriptedMeasurer):
        def pair_table(self, structure, brief):
            raise KeyError("a bug, not a fault")

    with pytest.raises(KeyError):
        go(tmp_path, measurer=Exploding())
    record = RunRecord.load(tmp_path / "run")
    assert record.journal["status"] == "failed" and record.journal["error"] == "KeyError"
    assert record.report is None and len(record.passes) == 1  # what was measured is kept


def test_usage_totals_from_the_model_clients_are_added_to_the_counts(tmp_path):
    class Usage:
        def to_dict(self):
            return {"requests": 31, "cache_hits": 4, "passes": 99, "cost": 0.5}

    for name, usage in (("mapping", lambda: {"tokens": 1200, "flag": True}), ("object", Usage)):
        result, _ = go(tmp_path, name, usage=usage)
    assert result.report.counts["requests"] == 31 and result.report.counts["cache_hits"] == 4
    assert result.report.counts["passes"] == 2 and "cost" not in result.report.counts
    first = RunRecord.load(tmp_path / "mapping").report.counts
    assert first["tokens"] == 1200 and "flag" not in first


def test_out_of_range_parameters_are_refused_before_anything_is_written(tmp_path):
    with pytest.raises(ValueError, match="k_max"):
        build(tmp_path, parameters=Parameters(k_max=-1))


def test_the_structure_handed_to_the_measurer_never_carries_old_scores(tmp_path):
    measurer = fakes.ScriptedMeasurer()
    go(tmp_path, measurer=measurer)
    assert len(measurer.measured) == 2
    for structure in measurer.measured:
        assert all(sentence.score is None for sentence in structure.sentences)
        assert [p.disjointedness for p in structure.paragraphs][1:] == [None] * (
            len(structure.paragraphs) - 1
        )


def test_new_identifiers_never_collide_with_ones_the_run_has_used():
    used = {"r1p1", "r1p1x1"}
    assert controller_module._Run._fresh("r1p1", used) == "r1p1x2"
    assert controller_module._Run._fresh("r1p2", used) == "r1p2"
    assert {"r1p1x2", "r1p2"} <= used


def test_operation_counts_and_the_pass_file_name():
    operations = [Operation.remove("s1"), Operation.move("p1", 0), Operation.remove("s2")]
    assert operation_counts(operations) == {"move": 1, "remove": 2, "split": 0, "merge": 0}
    assert controller_module.pass_file(7) == "passes/pass-007.json"


def test_heading_faults_from_any_segmenter_are_fed_back(tmp_path):
    class Fussy(MarkdownSegmenter):
        def segment(self, text, outline):
            if "Alpha" in text and not text.startswith("# Guide\n\nAlpha opens"):
                raise HeadingFault(())
            return super().segment(text, outline)

    drafter = fakes.ScriptedDrafter(
        ["# Guide\n\nAlpha is odd.\n\n## First\n\n## Second\n", fakes.DRAFT]
    )
    result, _ = go(tmp_path, segmenter=Fussy(), drafter=drafter)
    assert result.outcome is Outcome.CONVERGED and len(drafter.draft_calls) == 2
    assert drafter.draft_calls[1] != ()  # a fault with no lines still gives the Drafter something


def test_scoring_faults_are_the_only_measurer_errors_that_are_retried(tmp_path):
    class Flaky(fakes.ScriptedMeasurer):
        def measure(self, structure, brief, outline):
            if self.measure_calls == 0:
                self.measure_calls += 1
                raise ScoringFault("timeout")
            return super().measure(structure, brief, outline)

    result, controller = go(tmp_path, measurer=Flaky())
    assert result.outcome is Outcome.CONVERGED and result.report.counts["scoring_retries"] == 1


def test_answers_of_the_wrong_kind_are_treated_as_failures(tmp_path):
    class NoTable(fakes.ScriptedMeasurer):
        def pair_table(self, structure, brief):
            table = super().pair_table(structure, brief)
            return None if self.pair_calls == 1 else table

    drafter, measurer = fakes.ScriptedDrafter([None, fakes.DRAFT]), NoTable()
    result, _ = go(tmp_path, drafter=drafter, measurer=measurer)
    assert result.outcome is Outcome.CONVERGED
    assert drafter.draft_calls[1] == ("the Drafter did not return text",)
    assert result.report.counts["scoring_retries"] == 1 and measurer.pair_calls == 2


# ====================================================================== with the real modes


class TextUtilityScorer:
    """A Utility Scorer for ``ModelMeasurer``: the scripted rule of ``controller_fakes``."""

    def score(self, structure, brief, outline):
        body = {sentence.id for sentence in structure.body_sentences}
        return {
            sentence.id: fakes.text_utility(1, structure, sentence)
            if sentence.id in body
            else fakes.ANCHOR_SCORE
            for sentence in structure.sentences
        }


class EvenDisjointednessScorer:
    def score(self, pairs, brief):
        return [0.4 for _ in pairs]


class RenderingStitcher:
    def stitch(self, structure, brief):
        return MarkdownSegmenter().render(structure)


class QuietHumanizer:
    def humanize(self, text, brief, feedback=()):
        return text.replace("Delta adds a detail.", "Delta adds one detail.")


def test_the_controller_runs_with_the_real_measurer_and_finalizer(tmp_path):
    """The Measurer and the Finalizer of ``shannon_writer.modes``, over scripted scorers and
    writers: the Controller needs nothing from them beyond the interfaces."""
    from shannon_writer.modes.finalize import Finalizer
    from shannon_writer.modes.measure import ModelMeasurer

    parameters = Parameters()
    measurer = ModelMeasurer(TextUtilityScorer(), EvenDisjointednessScorer(), parameters)
    finalizer = Finalizer(
        RenderingStitcher(), QuietHumanizer(), MarkdownSegmenter(), measurer, parameters
    )
    result, _ = go(
        tmp_path,
        measurer=measurer,
        finalizer=finalizer,
        parameters=parameters,
        outline_check=check_outline,
        scoring_retries=0,
    )
    assert (result.outcome, result.stop) == (Outcome.CONVERGED, StopReason.STABLE)
    assert "Delta adds one detail." in result.text and "filler" not in result.text
    assert result.final_measurement.total_signal == result.report.final.total_signal
    assert result.report.notes == ("Pass 2 was stable relative to pass 1.",)
    record = RunRecord.load(tmp_path / "run")
    assert record.final["delivered"] == "final" and record.final_text == result.text
    assert_replays(tmp_path / "run")
