"""Tests for ``shannon check``: finding the record, the lines it prints, --json and exit codes."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import conformance_runs as runs
from shannon_writer.check.commands import latest_run, record_folder
from shannon_writer.cli import main
from shannon_writer.core.conformance import CHECKS


@pytest.fixture
def worked(tmp_path) -> Path:
    folder = tmp_path / "worked"
    runs.worked_run(folder)
    return folder


def corrupt(folder: Path) -> None:
    """Make the record say the run made two reshuffles when it made one (LP-2)."""
    runs.edit(folder, "run.json", lambda journal: journal.update(reshuffles=2))


def test_a_conforming_run_prints_one_line_per_check_and_exits_0(worked, capsys):
    assert main(["check", str(worked)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"Checking the run record in {worked}"
    lines = [line for line in out if line.startswith(("PASS", "FAIL", "N/A"))]
    assert len(lines) == len(CHECKS)
    assert all(line.startswith("PASS") for line in lines)
    assert lines[0].split()[1:3] == ["GL-1,", "DR-1"]
    assert out[-1] == "12 checks: 12 passed, 0 failed, 0 not applicable. The run conforms."


def test_a_failed_check_says_what_was_expected_and_found_and_exits_1(worked, capsys):
    corrupt(worked)
    assert main(["check", str(worked)]) == 1
    out = capsys.readouterr().out
    (line,) = [line for line in out.splitlines() if line.startswith("FAIL")]
    assert "LP-1, LP-2, LP-3" in line
    assert "run.json reshuffles: expected 1 (from the passes); found 2" in line
    assert out.rstrip().endswith("The run does not conform.")


def test_verbose_lists_every_finding_and_what_each_check_saw(worked, capsys):
    corrupt(worked)
    runs.edit(worked, "report.json", lambda report: report["counts"].update(reshuffles=3))
    assert main(["check", str(worked), "--verbose"]) == 1
    out = capsys.readouterr().out
    assert "(and 1 more; --verbose lists them)" in out
    assert "- report.json counts.reshuffles: expected 1 (from the passes); found 3" in out
    assert "J 5.1 -> 4" in out  # the reorder check's summary
    assert "Follows ADR 0008" in out


def test_json_prints_the_same_results(worked, capsys):
    corrupt(worked)
    assert main(["check", str(worked), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["folder"] == str(worked)
    assert data["conforms"] is False
    assert data["counts"] == {"pass": 11, "fail": 1, "not applicable": 0}
    (failed,) = [check for check in data["checks"] if check["status"] == "fail"]
    assert failed["codes"] == ["LP-1", "LP-2", "LP-3"]
    assert failed["findings"][0] == {
        "where": "run.json reshuffles",
        "expected": "1 (from the passes)",
        "found": "2",
    }


def test_not_applicable_checks_say_why_and_do_not_fail_the_run(tmp_path, capsys):
    from controller_fakes import ScriptedPlanner, plan

    folder = tmp_path / "rejected"
    runs.fake_run(folder, planner=ScriptedPlanner(plan(5)))
    assert main(["check", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "N/A   GL-2" in out
    assert "not applicable. Nothing to replay" in out
    assert "11 not applicable" in out


def project_with_runs(root: Path, record: Path, names: list[str]) -> Path:
    """A project folder whose .shannon/runs/ holds a copy of ``record`` under each name."""
    for name in names:
        shutil.copytree(record, root / ".shannon" / "runs" / name)
    return root


def test_with_no_folder_the_most_recent_run_of_the_project_is_checked(
    worked, tmp_path, monkeypatch, capsys
):
    names = ["2026-12-06_09-00-00", "2026-12-07_10-00-00", "2026-12-07_10-00-00-2"]
    project = project_with_runs(tmp_path / "piece", worked, names)
    newest = project / ".shannon" / "runs" / "2026-12-07_10-00-00-2"
    corrupt(newest)  # only the newest run fails, so the exit code shows which one was checked
    monkeypatch.chdir(project)
    assert main(["check"]) == 1
    assert f"Checking the run record in {newest.resolve()}" in capsys.readouterr().out


def test_runs_started_in_the_same_second_are_ordered_by_number(worked, tmp_path):
    names = ["2026-12-07_10-00-00", "2026-12-07_10-00-00-2", "2026-12-07_10-00-00-10"]
    project = project_with_runs(tmp_path / "piece", worked, names)
    (project / ".shannon" / "runs" / "notes").mkdir()  # not a run folder
    assert latest_run(project).name == "2026-12-07_10-00-00-10"


def test_a_record_one_folder_down_is_found(worked, tmp_path):
    run_folder = tmp_path / "runs" / "2026-12-07_10-00-00"
    shutil.copytree(worked, run_folder / "record")
    assert record_folder(run_folder) == run_folder / "record"
    assert record_folder(worked) == worked


def test_no_record_exits_2_with_a_message(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["check"]) == 2
    assert "There are no runs in" in capsys.readouterr().err
    assert main(["check", str(tmp_path)]) == 2
    assert "holds no run record" in capsys.readouterr().err
    (tmp_path / ".shannon" / "runs").mkdir(parents=True)
    assert main(["check"]) == 2
    assert "There are no run folders" in capsys.readouterr().err


def test_an_unreadable_record_exits_2(worked, capsys):
    (worked / "brief.json").write_text("{ not json", encoding="utf-8")
    assert main(["check", str(worked)]) == 2
    assert "could not be read" in capsys.readouterr().err


def test_help_explains_the_results_and_exit_codes(capsys):
    with pytest.raises(SystemExit):
        main(["check", "--help"])
    out = capsys.readouterr().out
    for words in ("usage: shannon check", "--json", "--verbose", "N/A", "exit code"):
        assert words in out
