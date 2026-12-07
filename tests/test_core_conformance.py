"""Tests for the conformance checks (specification, Section 9.1 and Table 6).

A correct record, written by the real Controller with scripted components, passes every check.
Each check then has a test that corrupts the record in one way and sees exactly that check fail.
Runs that end early (Rejected, Partial, cancelled) conform too: what they never reached is "not
applicable", not a failure. Nothing here calls a model.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import conformance_runs as runs
import controller_fakes as fakes
from shannon_writer.core import (
    MarkdownSegmenter,
    Measurement,
    Parameters,
    PlanningFault,
    Reason,
    UtilityScore,
    WritingFault,
)
from shannon_writer.core.conformance import CHECKS, Status, check_record
from shannon_writer.core.controller import FinalDraft, RunRecord
from shannon_writer.core.restructurer import reshuffle, reshuffle_in_detail
from test_core_controller import CLEAN, PADDED, CancelAfter, flipping_links, one_filler_at_a_time

NAMES = [check.name for check in CHECKS]


def statuses(folder: Path) -> dict[str, Status]:
    return {check.name: check.status for check in check_record(folder).checks}


def failed(folder: Path) -> set[str]:
    return {name for name, status in statuses(folder).items() if status is Status.FAIL}


def not_applicable(folder: Path) -> set[str]:
    return {name for name, status in statuses(folder).items() if status is Status.NOT_APPLICABLE}


def describe_failures(folder: Path) -> str:
    return "\n".join(
        f"{check.name}: {finding.line()}"
        for check in check_record(folder).checks
        for finding in check.findings
    )


# ====================================================================== a correct record


def test_the_checks_are_table_6_in_order_then_the_record():
    assert [check.codes for check in CHECKS] == [
        ("GL-1", "DR-1"),
        ("GL-2",),
        ("GL-3", "IF-1"),
        ("PL-3", "RS-5"),
        ("PL-5", "PL-6"),
        ("ME-2", "ME-3"),
        ("RS-1",),
        ("RS-2",),
        ("RS-3", "RS-4"),
        ("LP-1", "LP-2", "LP-3"),
        ("FD-1", "FD-2", "FD-3", "FD-4"),
        ("GL-4", "FD-5"),
    ]
    assert len(set(NAMES)) == len(NAMES)


@pytest.fixture
def worked(tmp_path) -> Path:
    """The worked example's record: one reshuffle that reorders, prunes, splits and merges."""
    folder = tmp_path / "worked"
    result = runs.worked_run(folder)
    assert result.outcome.value == "converged"
    return folder


def test_a_correct_record_passes_every_check(worked):
    result = check_record(worked)
    assert result.conforms, describe_failures(worked)
    assert [check.status for check in result.checks] == [Status.PASS] * len(CHECKS)
    by_name = {check.name: check for check in result.checks}
    # What the checks saw is the specification's worked example (Section 9.2).
    assert "J 5.1 -> 4" in by_name["reorder"].summary
    assert "median 4, thresholds 2 and 8, 1 split(s), 1 merge(s)" in by_name["split-merge"].summary
    assert "4 noise sentence(s) removed" in by_name["prune"].summary
    assert "unchanged at pass 2, after 1 reshuffle(s)" in by_name["stopping"].summary
    assert "Replayed 2 reshuffle(s)" in by_name["replay"].summary


def test_checking_makes_no_change_to_the_record(worked):
    before = {p: p.read_bytes() for p in worked.rglob("*") if p.is_file()}
    check_record(worked)
    assert {p: p.read_bytes() for p in worked.rglob("*") if p.is_file()} == before


# ====================================================================== one corruption per check


def _split_part(folder: Path) -> str:
    second = runs.read(folder, "passes/pass-002.json")
    return next(
        p["id"] for p in second["measurement"]["structure"]["paragraphs"] if ".1" in p["id"]
    )


def _corrupt_sequence(folder: Path) -> None:
    def swap(journal):
        journal["states"][0], journal["states"][1] = journal["states"][1], journal["states"][0]

    runs.edit(folder, "run.json", swap)


def _corrupt_replay(folder: Path) -> None:
    # Pass 2 holds the split part under another name, everywhere it appears: only replaying
    # pass 1 can tell (the Restructurer names the parts <id>.1 and <id>.2).
    old = _split_part(folder)
    new = old.replace(".1", ".one")
    runs.edit(folder, "passes/pass-002.json", lambda d: runs.rename(d, old, new))

    def report(data):
        data["passes"][1] = runs.rename(data["passes"][1], old, new)
        data["final"] = runs.rename(data["final"], old, new)

    runs.edit(folder, "report.json", report)
    runs.edit(folder, "final.json", lambda d: runs.rename(d, old, new))


def _corrupt_scores(folder: Path) -> None:
    def title_off_the_scale(final):
        final["measurement"]["structure"]["sentences"][0]["score"]["utility"] = 7

    runs.edit(folder, "final.json", title_off_the_scale)


def _corrupt_headings(folder: Path) -> None:
    def reword(brief):
        brief["headings"][0]["text"] = "Where the money went"

    runs.edit(folder, "brief.json", reword)


def _corrupt_plan(folder: Path) -> None:
    def lengthen_the_opening(outline):
        outline["sections"][0]["length_budget"] = 2000

    runs.edit(folder, "outline.json", lengthen_the_opening)


def _corrupt_reasons(folder: Path) -> None:
    def signal_called_irrelevant(final):
        sentences = final["measurement"]["structure"]["sentences"]
        body = next(s for s in sentences if s["score"]["utility"] > 1)
        body["score"]["reason"] = "irrelevant"

    runs.edit(folder, "final.json", signal_called_irrelevant)


def _first_operation(kind: str, name: str, change):
    def edit(record):
        operation = next(o for o in record["operations"] if o["kind"] == kind)
        operation["scores"][name] = change(operation["scores"][name])

    return edit


def _corrupt_reorder(folder: Path) -> None:
    # The record says the reorder made the section dearer than it was.
    runs.edit_pass(folder, 1, _first_operation("move", "cost_after", lambda v: v + 1.5))


def _corrupt_prune(folder: Path) -> None:
    runs.edit_pass(folder, 1, _first_operation("remove", "utility", lambda v: 2))


def _corrupt_split_merge(folder: Path) -> None:
    runs.edit_pass(folder, 1, _first_operation("split", "tau_hi", lambda v: v + 1))


def _corrupt_stopping(folder: Path) -> None:
    runs.edit(folder, "run.json", lambda journal: journal.update(reshuffles=2))


def _corrupt_final(folder: Path) -> None:
    def drop_the_last_paragraph(final):
        final["text"] = final["text"].rstrip("\n").rsplit("\n\n", 1)[0] + "\n"

    runs.edit(folder, "final.json", drop_the_last_paragraph)


def _corrupt_record(folder: Path) -> None:
    def drop_the_last_pass(report):
        del report["passes"][-1]

    runs.edit(folder, "report.json", drop_the_last_pass)


CORRUPTIONS = {
    "sequence": _corrupt_sequence,
    "replay": _corrupt_replay,
    "scores": _corrupt_scores,
    "headings-and-sentences": _corrupt_headings,
    "plan-spread": _corrupt_plan,
    "reasons": _corrupt_reasons,
    "reorder": _corrupt_reorder,
    "prune": _corrupt_prune,
    "split-merge": _corrupt_split_merge,
    "stopping": _corrupt_stopping,
    "final-text": _corrupt_final,
    "record": _corrupt_record,
}


def test_every_check_has_a_corruption_test():
    assert sorted(CORRUPTIONS) == sorted(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_one_corruption_fails_exactly_its_check(worked, name):
    CORRUPTIONS[name](worked)
    result = check_record(worked)
    assert failed(worked) == {name}, describe_failures(worked)
    assert not result.conforms
    (check,) = [c for c in result.checks if c.name == name]
    assert check.findings and all(f.expected and f.found for f in check.findings)


# ====================================================================== real breaches


def test_a_worse_order_is_caught_by_the_reorder_check(worked):
    # Undo the reorder of pass 1: the operations no longer reproduce what the Restructurer
    # does (GL-2), and the section is left in a dearer order than its best (RS-1).
    runs.edit_pass(
        worked,
        1,
        lambda r: r.update(operations=[o for o in r["operations"] if o["kind"] != "move"]),
    )
    assert {"reorder", "replay"} <= failed(worked)
    (reorder,) = [c for c in check_record(worked).checks if c.name == "reorder"]
    assert "expected the lowest cost, 1.9" in reorder.findings[0].line()
    assert "found the order kept at 3" in reorder.findings[0].line()


def test_a_noise_sentence_left_in_is_caught_by_the_prune_check(worked):
    def keep_one(record):
        removes = [o for o in record["operations"] if o["kind"] == "remove"]
        record["operations"].remove(removes[0])

    runs.edit_pass(worked, 1, keep_one)
    assert "prune" in failed(worked)
    (prune,) = [c for c in check_record(worked).checks if c.name == "prune"]
    assert "found kept" in prune.findings[0].line()


def test_a_merge_with_the_wrong_neighbour_is_caught(worked):
    def wrong_neighbour(record):
        merge = next(o for o in record["operations"] if o["kind"] == "merge")
        merge["ids"] = ["X", merge["ids"][1]]

    runs.edit_pass(worked, 1, wrong_neighbour)
    assert "split-merge" in failed(worked)


def test_a_wrong_stop_reason_is_caught(worked):
    runs.edit(worked, "run.json", lambda journal: journal["stop"].update(reason="stable"))
    assert "stopping" in failed(worked)


def test_a_bounded_run_presented_as_converged_is_caught(tmp_path):
    parameters = Parameters(k_max=2)
    folder = tmp_path / "run"
    runs.fake_run(
        folder,
        parameters=parameters,
        drafter=fakes.ScriptedDrafter([PADDED]),
        measurer=fakes.ScriptedMeasurer(parameters, utility=one_filler_at_a_time),
    )
    assert failed(folder) == set()
    runs.edit(folder, "report.json", lambda report: report.update(outcome="converged"))
    runs.edit(folder, "run.json", lambda journal: journal.update(outcome="converged"))
    assert failed(folder) == {"stopping"}


def test_a_sentence_whose_text_changed_is_caught(worked):
    def rewrite(record):
        record["measurement"]["structure"]["sentences"][3]["text"] = "Something else entirely."

    runs.edit_pass(worked, 1, rewrite)
    assert "headings-and-sentences" in failed(worked)


def test_a_final_text_outside_tolerance_without_a_note_fails_and_with_one_passes(tmp_path):
    class NoisyFinalizer:
        """Delivers the edited work, measured with one body sentence scored as noise."""

        def __init__(self, notes=()):
            self.notes = tuple(notes)

        def __call__(self, structure, measurement, brief, outline):
            first = structure.body_sentences[0]
            noisy = structure.with_scores({first.id: UtilityScore(-1, Reason.IRRELEVANT)})
            measured = Measurement.of(noisy, outline, Parameters())
            return FinalDraft(MarkdownSegmenter().render(structure), measured, self.notes)

    runs.fake_run(tmp_path / "silent", finalizer=NoisyFinalizer())
    assert failed(tmp_path / "silent") == {"final-text"}
    note = "No humanized text passed the final check in 3 attempt(s); the stitched text was "
    runs.fake_run(
        tmp_path / "noted", finalizer=NoisyFinalizer([note + "delivered instead (FD-4)."])
    )
    assert failed(tmp_path / "noted") == set()
    (final,) = [c for c in check_record(tmp_path / "noted").checks if c.name == "final-text"]
    assert "notes the fallback" in final.summary


def test_a_final_text_that_was_never_measured_fails_fd_4(tmp_path):
    runs.fake_run(
        tmp_path / "run",
        finalizer=lambda s, m, b, o: FinalDraft(MarkdownSegmenter().render(s), None, ()),
    )
    assert failed(tmp_path / "run") == {"final-text"}


def test_an_unfinished_record_fails_the_record_check(worked):
    (worked / "report.json").unlink()
    runs.edit(worked, "run.json", lambda journal: journal.update(status="running"))
    assert "record" in failed(worked)


def test_a_check_that_cannot_read_the_record_fails_instead_of_crashing(worked):
    def unparsable_pair(record):
        record["pair_table"]["pairs"][0]["disjointedness"] = "high"

    runs.edit_pass(worked, 1, unparsable_pair)
    result = check_record(worked)
    assert not result.conforms
    assert "scores" in failed(worked)


# ====================================================================== runs that end early


def _rejected_outline(folder):
    return runs.fake_run(folder, planner=fakes.ScriptedPlanner(fakes.plan(5)))


def _rejected_brief(folder):
    fault = PlanningFault("the brief has no reader's goal", missing=("reader_goal",))
    return runs.fake_run(folder, planner=fakes.ScriptedPlanner(fault))


def _rejected_draft(folder):
    return runs.fake_run(
        folder, drafter=fakes.ScriptedDrafter([fakes.DRAFT.replace("## Second\n\n", "")])
    )


def _rejected_measurement(folder):
    return runs.fake_run(folder, measurer=fakes.ScriptedMeasurer(fail_measure=[1, 2, 3]))


def _partial_key_point(folder):
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    return runs.fake_run(
        folder, drafter=fakes.ScriptedDrafter([without_k2], ["Epsilon says something else."])
    )


def _partial_empty_redraft(folder):
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    return runs.fake_run(folder, drafter=fakes.ScriptedDrafter([without_k2], [WritingFault("x")]))


def _partial_measurement(folder):
    return runs.fake_run(
        folder, measurer=fakes.ScriptedMeasurer(fail_measure=[2]), scoring_retries=0
    )


def _partial_pairs(folder):
    return runs.fake_run(folder, measurer=fakes.ScriptedMeasurer(fail_pairs=[1, 2, 3]))


class _Breaking:
    def reshuffle(self, structure, measurement, pair_table, parameters):
        reshuffle(structure, measurement, pair_table, parameters)
        raise RuntimeError("the search fell over")


def _partial_reshuffle(folder):
    return runs.fake_run(folder, restructurer=_Breaking())


def _partial_finalizer(folder):
    return runs.fake_run(folder, finalizer=fakes.FakeFinalizer(fault=WritingFault("no text")))


def _redrafted(folder):
    without_k2 = fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")
    return runs.fake_run(
        folder, drafter=fakes.ScriptedDrafter([without_k2], ["Gamma makes the second point (k2)."])
    )


def _replanned_with_a_retry(folder):
    return runs.fake_run(
        folder,
        planner=fakes.ScriptedPlanner(fakes.plan(5), fakes.plan()),
        measurer=fakes.ScriptedMeasurer(fail_measure=[2], spoil_pairs=[1]),
    )


def _unchanged(folder):
    return runs.fake_run(folder, drafter=fakes.ScriptedDrafter([CLEAN]))


def _k_max(folder):
    parameters = Parameters(k_max=2)
    return runs.fake_run(
        folder,
        parameters=parameters,
        drafter=fakes.ScriptedDrafter([PADDED]),
        measurer=fakes.ScriptedMeasurer(parameters, utility=one_filler_at_a_time),
    )


def _k_max_zero(folder):
    return runs.fake_run(folder, parameters=Parameters(k_max=0))


def _cycle(second_pass_link):
    def make(folder):
        return runs.fake_run(
            folder,
            drafter=fakes.ScriptedDrafter([CLEAN]),
            measurer=fakes.ScriptedMeasurer(link=flipping_links(second_pass_link)),
            parameters=Parameters(eps_r=0),
        )

    return make


EVERY_CHECK = set(NAMES)
NO_MEASUREMENT = EVERY_CHECK - {"plan-spread", "headings-and-sentences", "record"}
NO_RESHUFFLE = {"replay", "reorder", "prune", "split-merge"}

ENDINGS = {
    # name: (make the run, outcome, the checks that do not apply)
    "stable": (lambda f: runs.fake_run(f), "converged", set()),
    "unchanged": (_unchanged, "converged", set()),
    "redrafted": (_redrafted, "converged", set()),
    "replanned": (_replanned_with_a_retry, "converged", set()),
    "k_max": (_k_max, "bounded", set()),
    "k_max_zero": (_k_max_zero, "bounded", NO_RESHUFFLE),
    "cycle_keeps_first": (_cycle(0.95), "bounded", set()),
    "cycle_keeps_second": (_cycle(0.3), "bounded", set()),
    # A key point left missing no longer stops the loop (ADR 0016): both runs go on to reshuffle.
    "key_point_missing": (_partial_key_point, "partial", set()),
    "redraft_failed": (_partial_empty_redraft, "partial", set()),
    "measurement_failed": (_partial_measurement, "partial", set()),
    "pair_table_failed": (_partial_pairs, "partial", NO_RESHUFFLE),
    "reshuffle_failed": (_partial_reshuffle, "partial", NO_RESHUFFLE),
    "finalizer_failed": (_partial_finalizer, "partial", set()),
    "brief_incomplete": (_rejected_brief, "rejected", EVERY_CHECK - {"record"}),
    "outline_rejected": (_rejected_outline, "rejected", EVERY_CHECK - {"record"}),
    "draft_rejected": (
        _rejected_draft,
        "rejected",
        NO_MEASUREMENT,
    ),
    "first_measurement_failed": (_rejected_measurement, "rejected", NO_MEASUREMENT),
}


@pytest.mark.parametrize("ending", list(ENDINGS))
def test_runs_that_end_any_way_conform(tmp_path, ending):
    make, outcome, inapplicable = ENDINGS[ending]
    folder = tmp_path / ending
    result = make(folder)
    assert result.outcome.value == outcome
    assert failed(folder) == set(), describe_failures(folder)
    assert not_applicable(folder) == inapplicable
    for check in check_record(folder).checks:
        assert check.summary  # a pass says what it saw; "not applicable" says why


def test_not_applicable_says_why(tmp_path):
    _rejected_outline(tmp_path / "run")
    by_name = {c.name: c for c in check_record(tmp_path / "run").checks}
    assert "(Rejected)" in by_name["replay"].summary
    assert "rejected outlines" in by_name["plan-spread"].summary
    assert "never ran" in by_name["stopping"].summary


def test_a_run_cancelled_at_any_point_conforms(tmp_path):
    def cancelled(checks):
        planner = fakes.ScriptedPlanner(fakes.plan(5), fakes.plan())
        drafter = fakes.ScriptedDrafter(
            [fakes.DRAFT.replace("Gamma makes the second point (k2).\n\n", "")],
            ["Gamma makes the second point (k2)."],
        )
        cancel = CancelAfter(checks)
        folder = tmp_path / f"cancel{checks}"
        result = runs.fake_run(folder, planner=planner, drafter=drafter, should_cancel=cancel)
        return folder, result, cancel

    _, whole, cancel = cancelled(1000)
    assert not whole.cancelled
    for checks in range(cancel.asked):
        folder, result, _ = cancelled(checks)
        assert result.cancelled
        assert failed(folder) == set(), f"cancelled after {checks}:\n{describe_failures(folder)}"
        if result.text is not None:
            final = {c.name: c for c in check_record(folder).checks}["final-text"]
            assert final.status is Status.PASS and "delivered as it stands" in final.summary


def test_a_run_that_carried_on_with_a_key_point_missing_is_partial_whatever_stopped_it(tmp_path):
    """ADR 0016: the stopping check works the carry-on out from the passes, expects the journal
    to list it, and expects Partial though the loop itself stopped as stable."""
    folder = tmp_path / "run"
    result = _partial_key_point(folder)
    assert (result.outcome.value, result.stop.value) == ("partial", "stable")
    (stopping,) = [c for c in check_record(folder).checks if c.name == "stopping"]
    assert stopping.status is Status.PASS
    assert "stable at pass 4" in stopping.summary and "ADR 0016" in stopping.summary
    assert "key point(s) k2 missing" in stopping.summary
    assert any("ADR 0016" in line for line in stopping.basis)

    # Presented as Converged, the stop reason being "stable": caught.
    runs.edit(folder, "report.json", lambda report: report.update(outcome="converged"))
    runs.edit(folder, "run.json", lambda journal: journal.update(outcome="converged"))
    assert "stopping" in failed(folder)


def test_a_journal_that_does_not_list_the_carry_on_is_caught(tmp_path):
    folder = tmp_path / "run"
    _partial_key_point(folder)
    runs.edit(folder, "run.json", lambda journal: journal.update(carried_on=[]))
    (stopping,) = [c for c in check_record(folder).checks if c.name == "stopping"]
    assert stopping.status is Status.FAIL
    assert "run.json carried_on" in stopping.findings[0].line()


def test_a_record_that_stopped_for_missing_key_points_no_longer_conforms(tmp_path):
    """What the Controller did before ADR 0016: stop at the pass where no redraft was left."""
    folder = tmp_path / "run"
    _partial_key_point(folder)

    def as_before(journal):
        journal["stop"] = {"reason": "key_points_missing", "pass": 3}
        journal["carried_on"] = []

    runs.edit(folder, "run.json", as_before)
    (stopping,) = [c for c in check_record(folder).checks if c.name == "stopping"]
    assert stopping.status is Status.FAIL
    assert any("key_points_missing at pass 3" in f.line() for f in stopping.findings)


def test_a_measurer_that_retries_does_not_confuse_the_stop(tmp_path):
    measurer = fakes.ScriptedMeasurer(fail_measure=[1, 2], spoil_pairs=[1], fail_pairs=[2])
    runs.fake_run(tmp_path / "run", measurer=measurer)
    assert failed(tmp_path / "run") == set()


def test_a_large_section_is_held_only_to_no_rise(tmp_path):
    # With r_exact at 1 the two-paragraph section is searched, not solved; the check only asks
    # that its cost did not rise (ADR 0008, point 3).
    parameters = Parameters(r_exact=1)
    folder = tmp_path / "run"
    runs.worked_run(folder, parameters=parameters, measurer=runs.WorkedMeasurer(parameters))
    assert failed(folder) == set(), describe_failures(folder)


# ========================================================== the reorder margin (ADR 0019)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_a_section_held_back_by_the_margin_passes_rs_1(tmp_path):
    # The worked example's section 1 falls from 3.0 to 1.9. With a margin of 1.2 it keeps its
    # order, which the reorder check accepts because the best order is within eps_r.
    parameters = Parameters(eps_r=1.2)
    folder = tmp_path / "run"
    runs.worked_run(folder, parameters=parameters, measurer=runs.WorkedMeasurer(parameters))
    assert failed(folder) == set(), describe_failures(folder)
    assert runs.read(folder, "parameters.json")["eps_r"] == 1.2
    (reorder,) = [c for c in check_record(folder).checks if c.name == "reorder"]
    assert "Held back by the margin: pass 1, section 1 kept its order at 3" in reorder.summary
    first = runs.read(folder, "passes/pass-001.json")
    assert not [o for o in first["operations"] if o["kind"] == "move"]
    assert any("kept its order" in note and "1.9" in note for note in first["notes"])


def test_a_reorder_on_a_fall_within_the_recorded_margin_fails_rs_1(worked):
    # The worked example reordered section 1 (3.0 -> 1.9). Recorded as made with a margin of
    # 1.2, that move is one the margin forbids.
    runs.edit(worked, "parameters.json", lambda data: {**data, "eps_r": 1.2})
    assert {"reorder", "replay"} <= failed(worked)
    (reorder,) = [c for c in check_record(worked).checks if c.name == "reorder"]
    assert reorder.findings[0].where == "pass 1, section 1"
    assert "eps_r = 1.2 less than 3" in reorder.findings[0].expected


def test_a_real_run_that_reordered_on_a_fall_of_0_1(tmp_path):
    """A live run (made-up text, record copied into tests/fixtures): in pass 2 the reorder step
    swapped the halves of a divided paragraph because section 2's cost fell from 1.8 to 1.7.

    The record was made before the margin existed, so it has no eps_r and is checked with a
    margin of 0: it conforms. Recorded with the default margin, RS-1 rejects that move.
    """
    source = FIXTURES / "reorder-margin-run"
    folder = tmp_path / "run"
    shutil.copytree(source, folder)
    assert "eps_r" not in runs.read(folder, "parameters.json")

    as_recorded = check_record(folder)
    assert as_recorded.conforms, describe_failures(folder)
    (reorder,) = [c for c in as_recorded.checks if c.name == "reorder"]
    assert reorder.status is Status.PASS
    assert "eps_r = 0 " in reorder.summary
    second = runs.read(folder, "passes/pass-002.json")
    (move,) = second["operations"]
    assert move["scores"] == {"section": 2.0, "cost_before": 1.8, "cost_after": 1.7}

    # Under the new rule, with the default margin of 0.3, the Restructurer keeps the order...
    record = RunRecord.load(folder)
    entry = next(p for p in record.passes if p.number == 2)
    result = reshuffle_in_detail(entry.structure, entry.measurement, entry.pair_table, Parameters())
    assert not [o for o in result.operations if o.kind.value == "move"]
    assert any(
        note.startswith("Section 2: kept its order") and "1.7" in note for note in result.notes
    )

    # ...and RS-1 says the recorded move breaks it.
    runs.edit(folder, "parameters.json", lambda data: {**data, "eps_r": Parameters().eps_r})
    checks = {c.name: c for c in check_record(folder).checks}
    assert checks["reorder"].status is Status.FAIL
    assert [f.where for f in checks["reorder"].findings] == ["pass 2, section 2"]
    finding = checks["reorder"].findings[0]
    assert "eps_r = 0.3 less than 1.8" in finding.expected
    assert finding.found == "a new order costing 1.7"
    assert checks["replay"].status is Status.FAIL  # GL-2: the Restructurer now keeps the order


def test_missing_scores_are_reported_not_raised(worked):
    def unscore(record):
        record["measurement"]["structure"]["sentences"][2]["score"] = None

    runs.edit_pass(worked, 2, unscore)
    result = check_record(worked)
    assert "scores" in failed(worked)
    assert all(check.summary for check in result.checks)


def test_the_result_turns_into_plain_data(worked):
    data = check_record(worked).to_dict()
    assert data["conforms"] is True
    assert data["counts"] == {"pass": 12, "fail": 0, "not applicable": 0}
    assert [c["name"] for c in data["checks"]] == NAMES
    assert data["checks"][0]["codes"] == ["GL-1", "DR-1"]


def test_an_empty_folder_has_no_record(tmp_path):
    with pytest.raises(FileNotFoundError):
        check_record(tmp_path)


# ====================================================================== the real modes


class _MergingHumanizer:
    """Joins the last two paragraphs, which the final check must refuse (FD-1)."""

    def humanize(self, text, brief, feedback=()):
        head, last = text.rstrip("\n").rsplit("\n\n", 1)
        return head + " " + last + "\n"


@pytest.mark.parametrize("humanizer", ["quiet", "merging"])
def test_a_run_with_the_real_measurer_and_finalizer_conforms(tmp_path, humanizer):
    from shannon_writer.modes.finalize import Finalizer
    from shannon_writer.modes.measure import ModelMeasurer
    from test_core_controller import (
        EvenDisjointednessScorer,
        QuietHumanizer,
        RenderingStitcher,
        TextUtilityScorer,
    )

    parameters = Parameters()
    measurer = ModelMeasurer(TextUtilityScorer(), EvenDisjointednessScorer(), parameters)
    chosen = QuietHumanizer() if humanizer == "quiet" else _MergingHumanizer()
    finalizer = Finalizer(RenderingStitcher(), chosen, MarkdownSegmenter(), measurer, parameters)
    folder = tmp_path / "run"
    result = runs.fake_run(
        folder, measurer=measurer, finalizer=finalizer, parameters=parameters, scoring_retries=0
    )
    assert result.outcome.value == "converged"
    assert failed(folder) == set(), describe_failures(folder)
    (final,) = [c for c in check_record(folder).checks if c.name == "final-text"]
    assert final.status is Status.PASS
    if humanizer == "merging":  # the stitched text was delivered, and the report says so
        assert "delivered instead" in " ".join(result.report.notes)
