"""The conformance checks of a persuasive run (persuasive specification, Section 9.1, Table 12;
Section 9.4; ADR 0031), and ``shannon check`` on a persuasive run.

Every run here is a whole persuasive run over a copy of ``examples/persuasive-cast-iron`` with
scripted models (``persuasive_run_fakes``). A record that does not conform is made by editing a
copy of a good record's entries, never by writing a record by hand. Nothing here calls a model.
"""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import conformance_runs as runs
import persuasive_run_fakes as pfakes
from shannon_writer.check.commands import render
from shannon_writer.cli import main
from shannon_writer.config.settings import load_settings
from shannon_writer.core.conformance import Status, check_record
from shannon_writer.persuasive import ReaderVerdict
from shannon_writer.persuasive.conformance import (
    PERSUASIVE_CHECKS,
    PersuasiveCheckResult,
    check_persuasive_run,
    compare_copies,
    is_persuasive_run,
)
from shannon_writer.persuasive.record import RECORD_FILE
from shannon_writer.persuasive.report import REPORT_JSON
from shannon_writer.persuasive.run import run_persuasive

WHO = "Who founded the company?"
INDUCTION = "Will it work on my induction hob?"
SAUCE = "Can I cook tomato sauce in it?"


# ====================================================================== making runs


def make_run(
    tmp_path: Path,
    name: str = "run",
    persuasive: str = "",
    writer: pfakes.WriterScript | None = None,
    reader: pfakes.ReaderScript | None = None,
    **options: Any,
) -> Path:
    """One whole run with scripted models; returns its run folder."""
    root = pfakes.copy_example(tmp_path / name, persuasive)
    result = run_persuasive(
        root,
        load_settings(project_dir=root),
        make_components=pfakes.factory(pfakes.writer(writer), pfakes.reader(reader)),
        say=lambda line: None,
        seed=7,
        **options,
    )
    return result.run_folder


def full_run(tmp_path: Path, name: str = "full") -> Path:
    """A reject after the title, an accept after the first body segment, then a gap."""
    return make_run(
        tmp_path,
        name,
        writer=pfakes.WriterScript(
            rulings=[pfakes.reject(), pfakes.accept(["T4"], "On induction"), pfakes.gap()]
        ),
        reader=pfakes.ReaderScript(questions=[WHO, INDUCTION, SAUCE]),
    )


def pause_run(tmp_path: Path, name: str = "pause", **options: Any) -> Path:
    """An unattended run whose first accept reaches the pause, which wraps up."""
    return make_run(
        tmp_path,
        name,
        "pause_every = 1",
        pfakes.WriterScript(rulings=[pfakes.accept(["T4"], "On induction")]),
        pfakes.ReaderScript(questions=[INDUCTION, "Is it heavy?"]),
        **options,
    )


SCENARIOS: dict[str, Callable[[Path], Path]] = {
    "questions, an accept and a gap": full_run,
    "the pause, unattended": pause_run,
    "no question at all": lambda tmp: make_run(tmp, "plain"),
    "a draft verdict of no, then a revision pass": lambda tmp: make_run(
        tmp, "no", reader=pfakes.ReaderScript(verdicts=[ReaderVerdict.no("Tomato sauce?")])
    ),
    "no agreement": lambda tmp: make_run(
        tmp, "rejected", reader=pfakes.ReaderScript(thesis_default=ReaderVerdict.no("No."))
    ),
    "a Writer fault in the loop": lambda tmp: make_run(
        tmp, "fault", writer=pfakes.WriterScript(fail_segment_after=2)
    ),
    "stop at an attended pause": lambda tmp: make_run(
        tmp,
        "stop",
        "pause_every = 1",
        pfakes.WriterScript(rulings=[pfakes.reject(), pfakes.accept(["T4"], "On induction")]),
        pfakes.ReaderScript(questions=[WHO, INDUCTION]),
        ask_pause=lambda x: "stop",
    ),
    "an incomplete project": lambda tmp: _incomplete(tmp),
}


def _incomplete(tmp_path: Path) -> Path:
    root = pfakes.copy_example(tmp_path / "incomplete")
    (root / "benefits.md").unlink()
    return run_persuasive(
        root,
        load_settings(project_dir=root),
        make_components=pfakes.factory(pfakes.writer(), pfakes.reader()),
        say=lambda line: None,
        seed=7,
    ).run_folder


# ====================================================================== editing a record


def entries(folder: Path) -> list[dict[str, Any]]:
    lines = (folder / RECORD_FILE).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def save(folder: Path, items: list[dict[str, Any]]) -> None:
    """Write the entries back, numbered 1, 2, 3 ... again. An entry keeps its place by its old
    ``seq``; an inserted one has ``seq`` None. Every ref names an old ``seq`` and is renumbered."""
    renumber = {item["seq"]: n for n, item in enumerate(items, 1) if item["seq"] is not None}
    lines = []
    for n, item in enumerate(items, 1):
        refs = [renumber[ref] for ref in item["refs"] if ref in renumber]
        lines.append(json.dumps({**item, "seq": n, "refs": refs}, ensure_ascii=False))
    (folder / RECORD_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")


def edit(folder: Path, change: Callable[[list[dict[str, Any]]], Any]) -> None:
    items = entries(folder)
    change(items)
    save(folder, items)


def new_entry(kind: str, actor: str, data: dict, refs=(), like: dict | None = None) -> dict:
    time = like["time"] if like else "2026-12-20T00:00:00.000000Z"
    return {
        "seq": None,
        "time": time,
        "kind": kind,
        "actor": actor,
        "data": data,
        "refs": list(refs),
    }


def find(items: list[dict], kind: str, where: Callable[[dict], bool] = lambda e: True) -> list:
    return [e for e in items if e["kind"] == kind and where(e)]


def requests(items: list[dict], kind: str) -> list[dict]:
    return find(items, "reader_request", lambda e: e["data"]["kind"] == kind)


def answer_to(items: list[dict], request: dict) -> dict:
    return find(items, "reader_answer", lambda e: e["refs"] == [request["seq"]])[0]


def checked(folder: Path, **options: Any) -> dict[str, PersuasiveCheckResult]:
    result = check_persuasive_run(folder, **options)
    return {check.name: check for check in result.own_checks}  # type: ignore[misc]


def failing(folder: Path, name: str, **options: Any) -> list[str]:
    """The findings of check ``name``, which must have failed."""
    check = checked(folder, **options)[name]
    assert check.status is Status.FAIL, (name, check.summary)
    return [finding.line() for finding in check.findings]


def passing(folder: Path, name: str) -> None:
    check = checked(folder)[name]
    assert check.status is Status.PASS, (name, [f.line() for f in check.findings])


# ====================================================================== conforming runs


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_a_conforming_run_passes_every_check(tmp_path, scenario):
    folder = SCENARIOS[scenario](tmp_path)
    assert is_persuasive_run(folder)
    result = check_persuasive_run(folder)
    failed = [(c.name, [f.line() for f in c.findings]) for c in result.checks if c.findings]
    assert result.conforms, failed
    assert [c.name for c in result.own_checks] == [c.name for c in PERSUASIVE_CHECKS]


def test_every_check_of_table_12_passes_on_some_conforming_run(tmp_path):
    passed: set[str] = set()
    for number, scenario in enumerate(SCENARIOS.values()):
        folder = scenario(tmp_path / str(number))
        passed |= {
            c.name for c in check_persuasive_run(folder).own_checks if c.status is Status.PASS
        }
    # The row on outlined runs never applies to a persuasive run (see the test below).
    assert passed == {c.name for c in PERSUASIVE_CHECKS} - {"outlined-type"}


def test_a_full_run_passes_the_rows_replay_cannot_see(tmp_path):
    folder = full_run(tmp_path)
    for name in (
        "run-start",
        "unattended",
        "project-content",
        "reader-isolation",
        "replay",
        "starts",
        "negotiation",
        "agreement",
        "consulting",
        "outline-changes",
        "segments",
        "rulings",
        "gaps",
        "verdicts",
        "handover",
        "final-verdict-and-report",
        "record",
    ):
        passing(folder, name)


# ====================================================================== Section 9.4


def test_the_reader_shown_the_outline_fails_reader_isolation(tmp_path):
    folder = full_run(tmp_path)

    def show_outline(items):
        outline = find(items, "outline_change")[0]["data"]["outline"]
        requests(items, "question")[0]["data"]["outline"] = outline

    edit(folder, show_outline)
    (line, *_) = failing(folder, "reader-isolation")
    assert "only the content of a question request (Table 6)" in line
    assert "found also outline" in line


def test_a_reader_request_carrying_an_earlier_question_fails_reader_isolation(tmp_path):
    folder = full_run(tmp_path)

    def carry(items):
        second = requests(items, "question")[1]
        second["data"]["text"] += f"\nYou asked before: {WHO}\n"

    edit(folder, carry)
    findings = failing(folder, "reader-isolation")
    assert any(f"the earlier question q1 '{WHO}'" in line for line in findings), findings


def test_a_gap_answered_by_a_segment_fails_the_gap_check(tmp_path):
    folder = full_run(tmp_path)

    def answer_the_gap(items):
        # Rule q2 a gap, yet keep the part that answers it and the segment written from it.
        ruling = find(items, "ruling", lambda e: e["data"]["question"] == "q2")[0]
        ruling["data"].update(kind="gap", new_parts=[])
        at = items.index(ruling) + 1
        gap = {"source": "ruling", "question": "q2", "text": INDUCTION}
        items.insert(at, new_entry("gap", "controller", gap, [ruling["seq"]], like=ruling))

    edit(folder, answer_the_gap)
    findings = failing(folder, "gaps")
    assert any(
        "no part answering a question ruled a gap; found it answers q2" in f for f in findings
    )


def test_an_answer_inserted_between_written_parts_fails_the_outline_check(tmp_path):
    folder = full_run(tmp_path)

    def insert_between(items):
        add = find(items, "outline_change", lambda e: e["data"]["change"] == "add")[0]
        outline = add["data"]["outline"]
        assert add["data"]["pointer"] == 1 and outline[1]["origin"] == "answer"
        outline[0], outline[1] = outline[1], outline[0]  # the answer before the written p1

    edit(folder, insert_between)
    (line, *_) = failing(folder, "outline-changes")
    assert "the written parts unchanged, in order: p1; found p5" in line


def test_the_whole_draft_written_before_any_question_fails_the_consulting_check(tmp_path):
    folder = make_run(tmp_path, "plain")

    def ask_only_at_the_end(items):
        body = find(items, "segment", lambda e: e["data"]["part"] not in ("title", "conclusion"))
        last = items.index(body[-1])
        consulting = {
            e["seq"]
            for e in items[:last]
            if (e["kind"] == "reader_request" and e["data"]["kind"] == "question")
            or (e["kind"] == "ruling")
        }
        consulting |= {
            e["seq"]
            for e in items[:last]
            if e["kind"] == "reader_answer" and e["refs"][0] in consulting
        }
        items[:] = [e for e in items if e["seq"] not in consulting]

    edit(folder, ask_only_at_the_end)
    findings = failing(folder, "consulting")
    assert "exactly one question request (one consultation) before segment p1" in findings[0]
    assert findings[0].endswith("found 0")


def test_the_pause_passed_with_no_answer_fails_the_pause_check(tmp_path):
    folder = pause_run(tmp_path)

    def go_on_consulting(items):
        pause = find(items, "pause")[0]
        assert pause["actor"] == "controller" and pause["data"]["choice"] is None
        asked = copy.deepcopy(requests(items, "question")[0])
        asked["seq"] = None
        at = items.index(pause) + 2  # after the next segment
        items.insert(at, asked)
        items.insert(at + 1, new_entry("reader_answer", "reader", {"question": None}, like=pause))

    edit(folder, go_on_consulting)
    findings = failing(folder, "pause")
    assert any("no consultation after wrap up" in line for line in findings), findings


def test_an_entry_changed_after_it_was_written_fails_the_record_check(tmp_path):
    folder = full_run(tmp_path)

    def change(items):
        answer = find(items, "reader_answer", lambda e: e["data"].get("question") == INDUCTION)[0]
        answer["data"]["question"] = "Is it good for steak?"

    edit(folder, change)
    findings = failing(folder, "record")
    assert any(INDUCTION in line and "Is it good for steak?" in line for line in findings)


def test_an_earlier_copy_shows_any_entry_changed_since(tmp_path):
    folder = full_run(tmp_path)
    earlier = tmp_path / "earlier-record.jsonl"
    shutil.copy(folder / RECORD_FILE, earlier)
    assert compare_copies(earlier, folder / RECORD_FILE) == []
    record = checked(folder, earlier=earlier)["record"]
    assert record.status is Status.PASS and record.not_checkable == ()
    assert "every entry of the earlier copy" in record.summary

    def change(items):  # a reason the report does not repeat
        find(items, "ruling", lambda e: e["data"]["kind"] == "reject")[0]["data"]["reason"] = "x"

    edit(folder, change)
    (line,) = [f.line() for f in compare_copies(earlier, folder / RECORD_FILE)]
    assert "the entry as the earlier copy holds it; found it was changed: data: reason" in line
    assert any("it was changed" in f for f in failing(folder, "record", earlier=earlier))


# ====================================================================== each check fails


def test_run_start_fails_on_a_version_that_is_not_its_content(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: items[0]["data"]["project"].update(version="000000000000"))
    (line,) = failing(folder, "run-start")
    assert "project.version: expected the version of the content recorded beside it" in line


def test_run_start_fails_when_an_incomplete_project_goes_on(tmp_path):
    folder = make_run(tmp_path)

    def drop_benefits(items):
        project = items[0]["data"]["project"]
        project["benefits"] = []
        from shannon_writer.persuasive.state import _project_from_snapshot

        project["version"] = _project_from_snapshot(project).version

    edit(folder, drop_benefits)
    (line,) = failing(folder, "run-start")
    assert "the project is incomplete in its recorded content" in line


def test_unattended_fails_on_a_pause_a_human_answered_in_an_unattended_run(tmp_path):
    folder = pause_run(tmp_path)

    def answered(items):
        pause = find(items, "pause")[0]
        pause["actor"], pause["data"]["choice"] = "human", "wrap_up"

    edit(folder, answered)
    (line,) = failing(folder, "unattended")
    assert "in an unattended run, a pause nobody answered" in line


def test_project_content_fails_on_a_soul_document_the_project_does_not_hold(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: requests(items, "thesis")[0]["data"].update(soul_document="Bob."))
    findings = failing(folder, "project-content")
    assert "the soul document of a persona in the project's recorded content" in findings[0]


def test_project_content_fails_on_a_truth_the_project_does_not_hold(tmp_path):
    folder = make_run(tmp_path)
    edit(
        folder,
        lambda items: requests(items, "truths")[0]["data"]["truths"][0].update(
            statement="Cast iron never rusts."
        ),
    )
    assert any(
        "as the project's recorded content holds it" in line
        for line in failing(folder, "project-content")
    )


def test_replay_fails_on_a_segment_from_a_part_that_is_not_next(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: find(items, "segment")[1]["data"].update(part="p2"))
    (line,) = failing(folder, "replay")
    assert line.startswith("entry ") and "(segment)" in line and "WL-3" in line


def test_starts_fails_on_a_draw_the_seed_does_not_give(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: items[0]["data"].update(seed=8))
    (line,) = failing(folder, "starts")
    assert "the truth random.Random(seed) draws from the candidates" in line


def test_starts_fails_on_candidates_that_are_not_the_untried_truths(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: find(items, "draw")[0]["data"]["candidates"].pop(0))
    assert any(
        "every untried truth of the project, in project order" in line
        for line in failing(folder, "starts")
    )


def test_negotiation_fails_on_a_no_with_no_decision_after_it(tmp_path):
    folder = SCENARIOS["no agreement"](tmp_path)

    def drop_decision(items):
        items.remove(find(items, "decision")[0])

    edit(folder, drop_decision)
    findings = failing(folder, "negotiation")
    assert "the Writer's decision after the no of entry" in findings[0]


def test_negotiation_fails_on_a_thesis_changed_during_the_truths(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: requests(items, "truths")[0]["data"].update(thesis="Another."))
    assert any(
        "unchanged across the truths requests" in line for line in failing(folder, "negotiation")
    )


def test_agreement_fails_on_a_starting_outline_out_of_the_agreed_order(tmp_path):
    folder = make_run(tmp_path)

    def swap(items):
        outline = find(items, "outline_change")[0]["data"]["outline"]
        outline[0]["truths"], outline[1]["truths"] = outline[1]["truths"], outline[0]["truths"]

    edit(folder, swap)
    (line,) = failing(folder, "agreement")
    assert "one proof step per agreed truth, in order" in line


def test_segments_fail_on_a_truth_the_project_does_not_have(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: find(items, "segment")[1]["data"].update(truths=["T99"]))
    line = failing(folder, "segments")[0]
    assert "truths of the project's recorded content; found T99" in line


def test_segments_fail_on_a_conclusion_resting_on_a_truth_no_body_segment_uses(tmp_path):
    folder = make_run(tmp_path)

    def widen(items):
        used = {t for e in find(items, "segment") for t in e["data"]["truths"]}
        unused = next(f"T{n}" for n in range(1, 30) if f"T{n}" not in used)
        conclusion = find(items, "segment", lambda e: e["data"]["part"] == "conclusion")[0]
        conclusion["data"]["truths"].append(unused)

    edit(folder, widen)
    (line,) = failing(folder, "segments")
    assert "the conclusion resting only on truths a body segment rests on" in line


def test_rulings_fail_on_a_question_with_no_ruling(tmp_path):
    folder = full_run(tmp_path)
    edit(
        folder,
        lambda items: items.remove(
            find(items, "ruling", lambda e: e["data"]["kind"] == "reject")[0]
        ),
    )
    findings = failing(folder, "rulings")
    assert any(f"a ruling on q1 ({WHO!r}); found none" in line for line in findings), findings


def test_verdicts_fail_on_a_verdict_asked_again_after_a_yes(tmp_path):
    folder = make_run(tmp_path)

    def ask_again(items):
        first = requests(items, "verdict")[0]
        again = [copy.deepcopy(first), copy.deepcopy(answer_to(items, first))]
        again[0]["seq"] = again[1]["seq"] = None
        at = items.index(find(items, "handover")[0])
        items[at:at] = again

    edit(folder, ask_again)
    assert any("no verdict after a yes" in line for line in failing(folder, "verdicts"))


def test_handover_fails_on_a_brief_that_is_not_the_draft(tmp_path):
    folder = make_run(tmp_path)
    edit(folder, lambda items: find(items, "handover")[0]["data"].update(form="Essay"))
    (line,) = failing(folder, "handover")
    assert "(handover) form: expected Persuasive article; found Essay" in line


def test_final_verdict_and_report_fail_without_a_verdict_on_the_final_text(tmp_path):
    folder = make_run(tmp_path)

    def drop_final(items):
        final = requests(items, "verdict")[-1]
        items.remove(answer_to(items, final))
        items.remove(final)

    edit(folder, drop_final)
    findings = failing(folder, "final-verdict-and-report")
    assert findings[0] == (
        "after the last edit_pass: expected a verdict request on the final text; found none"
    )


def test_final_verdict_and_report_fail_on_a_report_missing_an_item_of_rc6(tmp_path):
    folder = make_run(tmp_path)
    report = json.loads((folder / REPORT_JSON).read_text(encoding="utf-8"))
    del report["displaced"]
    (folder / REPORT_JSON).write_text(json.dumps(report), encoding="utf-8")
    (line,) = failing(folder, "final-verdict-and-report")
    assert line == f"{REPORT_JSON}: expected every item of RC-6; found no displaced"


def test_record_fails_on_two_run_ends(tmp_path):
    folder = make_run(tmp_path)

    def twice(items):
        extra = copy.deepcopy(items[-1])
        extra["seq"] = None
        items.append(extra)

    edit(folder, twice)
    assert any(
        "exactly one run_end, the last entry; found 2" in line for line in failing(folder, "record")
    )


def test_record_fails_on_a_break_in_the_sequence_and_the_rest_do_not_apply(tmp_path):
    folder = make_run(tmp_path)
    lines = (folder / RECORD_FILE).read_text(encoding="utf-8").splitlines()
    del lines[3]
    (folder / RECORD_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = checked(folder)
    (line,) = [f.line() for f in result["record"].findings]
    assert "sequence breaks: expected 4, found 5" in line
    assert all(c.status is Status.NOT_APPLICABLE for n, c in result.items() if n != "record")


def test_the_outlined_row_does_not_apply_to_a_persuasive_run(tmp_path):
    check = checked(make_run(tmp_path))["outlined-type"]
    assert check.status is Status.NOT_APPLICABLE
    assert "runs of the outlined type: they have no record.jsonl" in check.summary


# ====================================================================== shannon check


def test_shannon_check_on_a_persuasive_run_prints_both_tables(tmp_path, capsys):
    folder = full_run(tmp_path)
    capsys.readouterr()
    assert main(["check", str(folder)]) == 0
    out = capsys.readouterr().out
    assert (
        "A persuasive run. The base specification, Table 6 (its edit loop and final text):" in out
    )
    assert (
        "  Skipped for this type: plan-spread (PL-5, PL-6), because it checks the Planner's" in out
    )
    assert "The persuasive specification, Table 12 (from record.jsonl):" in out
    assert "PASS  RL-1, RL-2" in out and "PASS  HO-4" in out
    assert "      Not checkable from the record: RL-2 inside the model" in out
    assert out.rstrip().endswith("The run conforms.")


def test_shannon_check_fails_a_doctored_persuasive_run_and_says_where(tmp_path, capsys):
    folder = full_run(tmp_path)
    edit(folder, lambda items: requests(items, "question")[0]["data"].update(outline=[]))
    capsys.readouterr()
    assert main(["check", str(folder)]) == 1
    out = capsys.readouterr().out
    (line,) = [line for line in out.splitlines() if line.startswith("FAIL")]
    assert line.startswith("FAIL  RL-1, RL-2") and "found also outline" in line


def test_shannon_check_json_on_a_persuasive_run(tmp_path, capsys):
    folder = full_run(tmp_path)
    capsys.readouterr()
    assert main(["check", str(folder), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["type"] == "persuasive" and data["conforms"] is True and data["edited"] is True
    assert data["skipped"][0]["name"] == "plan-spread"
    own = {c["name"]: c for c in data["checks"] if "not_checkable" in c}
    assert set(own) == {c.name for c in PERSUASIVE_CHECKS}
    assert own["reader-isolation"]["not_checkable"]


def test_shannon_check_finds_a_persuasive_run_that_never_reached_the_edit_loop(
    tmp_path, capsys, monkeypatch
):
    folder = SCENARIOS["an incomplete project"](tmp_path)
    assert not (folder / "run.json").exists()
    monkeypatch.chdir(folder.parents[2])  # the project folder
    capsys.readouterr()
    assert main(["check"]) == 0
    out = capsys.readouterr().out
    assert "A persuasive run that never reached the edit loop." in out
    assert "N/A   GL-1, DR-1" in out and "The draft never reached the edit loop" in out
    assert "PASS  PJ-1, PJ-3, WT-1" in out


def test_shannon_check_earlier_compares_a_copy(tmp_path, capsys):
    folder = full_run(tmp_path)
    earlier = tmp_path / "copy.jsonl"
    shutil.copy(folder / RECORD_FILE, earlier)
    edit(folder, lambda items: find(items, "segment")[0]["data"].update(text="A new title"))
    capsys.readouterr()
    assert main(["check", str(folder), "--earlier", str(earlier)]) == 1
    out = capsys.readouterr().out
    assert "FAIL  RC-2, RC-3" in out


def test_an_outlined_run_is_checked_exactly_as_before(tmp_path, capsys):
    folder = tmp_path / "worked"
    runs.worked_run(folder)
    assert not is_persuasive_run(folder)
    capsys.readouterr()
    assert main(["check", str(folder)]) == 0
    assert capsys.readouterr().out == "\n".join(render(check_record(folder))) + "\n"
    assert main(["check", str(folder), "--json"]) == 0
    expected = json.dumps(check_record(folder).to_dict(), indent=2, ensure_ascii=False)
    assert capsys.readouterr().out == expected + "\n"


def test_earlier_is_refused_for_an_outlined_run(tmp_path, capsys):
    folder = tmp_path / "worked"
    runs.worked_run(folder)
    assert main(["check", str(folder), "--earlier", str(folder / "run.json")]) == 2
    assert "--earlier applies only to a persuasive run" in capsys.readouterr().err


def test_shannon_check_help_says_what_is_checked_for_each_type(capsys):
    with pytest.raises(SystemExit):
        main(["check", "--help"])
    out = capsys.readouterr().out
    for text in (
        "outlined",
        "persuasive",
        "Table 12",
        "plan-spread",
        "not checkable from the record",
        "--earlier",
    ):
        assert text in out, text
