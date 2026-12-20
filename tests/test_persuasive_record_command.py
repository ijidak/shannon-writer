"""``shannon record``: the record of a persuasive run, one turn to a line. Every run here is over
a copy of ``examples/persuasive-cast-iron`` with both models scripted; nothing calls a model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import persuasive_run_fakes as pfakes
from shannon_writer.cli import COMMANDS, main
from shannon_writer.config.settings import load_settings
from shannon_writer.persuasive import read_record
from shannon_writer.persuasive.record import EntryKind
from shannon_writer.persuasive.run import PersuasiveRun, run_persuasive
from shannon_writer.persuasive.show import summarize

QUESTION = "Will it work on my induction hob?"


def make_run(root: Path, *, pause_every: int = 1) -> PersuasiveRun:
    writer = pfakes.WriterScript(rulings=[pfakes.reject(), pfakes.accept(["T4"], "On induction")])
    reader = pfakes.ReaderScript(questions=["Who founded the company?", QUESTION])
    return run_persuasive(
        root,
        load_settings(project_dir=root),
        make_components=pfakes.factory(pfakes.writer(writer), pfakes.reader(reader)),
        seed=7,
    )


@pytest.fixture
def project(tmp_path) -> Path:
    return pfakes.copy_example(tmp_path / "cast-iron", "pause_every = 1")


@pytest.fixture
def finished(project) -> PersuasiveRun:
    result = make_run(project)
    assert result.outcome is not None
    return result


def record(*args: str, capsys) -> tuple[int, str]:
    code = main(["record", *args])
    return code, capsys.readouterr().out


def table(out: str) -> list[list[str]]:
    """The entry lines of the output, split into seq, date, time, kind, actor and the rest."""
    rows = []
    for line in out.splitlines()[2:]:
        if line.strip():
            rows.append(line.split(None, 5))
    return rows


# ====================================================================== the readable form


def test_the_turns_come_out_in_order_one_to_a_line(project, finished, capsys):
    entries = read_record(finished.record_path).entries
    code, out = record("--project", str(project), capsys=capsys)
    assert code == 0
    rows = table(out)
    assert (
        [int(row[0]) for row in rows] == [e.seq for e in entries] == list(range(1, len(rows) + 1))
    )
    assert [row[3] for row in rows] == [e.kind.value for e in entries]
    assert [row[4] for row in rows] == [e.actor.value for e in entries]
    assert [f"{row[1]} {row[2]}" for row in rows] == [
        e.time[:19].replace("T", " ") for e in entries
    ]
    assert rows[0][3] == "run_start" and rows[-1][3] == "run_end"
    header = out.splitlines()[0]
    assert header.startswith(
        f"Record of the run {finished.run_folder.name} ({len(rows)} entries; times are UTC)"
    )


def test_each_line_says_what_was_said_or_decided(project, finished, capsys):
    _, out = record("--project", str(project), capsys=capsys)
    assert "type persuasive; project Brindlecast Ironware" in out
    assert "unattended; seed 7" in out
    assert "asks: Who founded the company?" in out
    assert f"asks: {QUESTION}" in out
    assert "question q1 reject:" in out and "question q2 accept:" in out
    assert "at 1 accepted question: unattended, so the run wraps up" in out
    assert "the title is written (" in out and "part p1 is written (" in out
    assert "converged; " in out.splitlines()[-1]


def test_it_does_not_print_the_text_of_the_project_or_of_the_article(project, finished, capsys):
    entries = read_record(finished.record_path).entries
    snapshot = entries[0].data["project"]
    article = (project / "final.md").read_text(encoding="utf-8")
    code, out = record("--project", str(project), capsys=capsys)
    assert code == 0
    for truth in snapshot["truths"]:
        assert truth["statement"] not in out
    for persona in snapshot["personas"]:
        assert persona["soul_document"][:60] not in out
    for paragraph in article.split("\n\n"):
        assert paragraph.strip() not in out
    assert "Paragraph 1 rests on" not in out
    assert pfakes.CONCLUSION not in out and pfakes.TITLE not in out
    assert all(len(line) < 260 for line in out.splitlines())
    # --json does print them: that is what it is for.
    _, raw = record("--project", str(project), "--json", capsys=capsys)
    assert snapshot["truths"][0]["statement"] in raw and pfakes.TITLE in raw


def test_a_long_question_is_cut_off(capsys):
    from shannon_writer.persuasive.record import Actor, Entry

    long = "Why " + "really " * 40 + "is it heavy?"
    entry = Entry(
        3, "2026-12-20T10:00:00.000000Z", EntryKind.READER_ANSWER, Actor.READER, {"question": long}
    )
    summary = summarize(entry)
    assert summary.endswith("\u2026") and len(summary) < 90


def test_an_entry_in_a_shape_the_page_does_not_describe_is_still_printed(capsys):
    from shannon_writer.persuasive.record import Actor, Entry

    entry = Entry(2, "2026-12-20T10:00:00.000000Z", EntryKind.RULING, Actor.WRITER, {"odd": 1})
    assert "not in the shape" in summarize(entry)


# ====================================================================== --json and --kind


def test_json_prints_the_raw_lines(project, finished, capsys):
    code, out = record("--project", str(project), "--json", capsys=capsys)
    assert code == 0
    lines = out.splitlines()
    written = finished.record_path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [json.loads(line) for line in written]
    assert [json.loads(line)["seq"] for line in lines] == list(range(1, len(lines) + 1))


def test_kind_shows_only_those_entries_and_can_be_repeated(project, finished, capsys):
    code, out = record(
        "--project", str(project), "--kind", "ruling", "--kind", "pause", capsys=capsys
    )
    assert code == 0
    rows = table(out)
    assert {row[3] for row in rows} == {"ruling", "pause"}
    seqs = [int(row[0]) for row in rows]
    assert seqs == sorted(seqs)
    wanted = [
        e for e in read_record(finished.record_path).entries if e.kind.value in ("ruling", "pause")
    ]
    assert seqs == [e.seq for e in wanted]
    assert f"({len(wanted)} of " in out.splitlines()[0]
    # with --json the same filter gives the raw lines of those entries only.
    _, raw = record("--project", str(project), "--kind", "pause", "--json", capsys=capsys)
    assert [json.loads(line)["kind"] for line in raw.splitlines()] == ["pause"]


def test_a_kind_that_does_not_exist_is_refused_with_the_list(project, finished, capsys):
    code, out = record("--project", str(project), "--kind", "banana", capsys=capsys)
    assert code == 2
    assert "--kind banana is not a kind of entry" in out and "reader_answer" in out


def test_a_kind_no_entry_has_prints_a_line_saying_so(project, finished, capsys):
    code, out = record("--project", str(project), "--kind", "redraft", capsys=capsys)
    assert code == 0 and "No entry has that kind." in out


# ====================================================================== which run


def test_with_no_run_it_reads_the_latest_and_a_name_or_a_path_picks_another(project, capsys):
    first = make_run(project)
    second = make_run(project)
    assert first.run_folder != second.run_folder
    _, latest = record("--project", str(project), capsys=capsys)
    assert f"Record of the run {second.run_folder.name} " in latest
    _, named = record(first.run_folder.name, "--project", str(project), capsys=capsys)
    assert f"Record of the run {first.run_folder.name} " in named
    _, by_folder = record(str(first.run_folder), capsys=capsys)
    assert by_folder == named
    _, by_file = record(str(first.record_path), capsys=capsys)
    assert by_file == named


def test_it_runs_in_the_current_folder_by_default(project, finished, capsys, monkeypatch):
    monkeypatch.chdir(project)
    code, out = record(capsys=capsys)
    assert code == 0 and finished.run_folder.name in out


def test_no_such_run_and_no_runs_are_plain_sentences_with_exit_code_two(project, tmp_path, capsys):
    code, out = record("nothing", "--project", str(project), capsys=capsys)
    assert code == 2 and "There is no run called nothing" in out
    code, out = record("--project", str(tmp_path / "empty"), capsys=capsys)
    assert code == 2 and "There are no runs in" in out


def test_an_outlined_run_has_no_record_to_print(project, capsys):
    folder = project / ".shannon" / "runs" / "2026-12-20_09-00-00"
    folder.mkdir(parents=True)
    (folder / "run.json").write_text("{}", encoding="utf-8")
    code, out = record("--project", str(project), capsys=capsys)
    assert code == 2
    assert out.strip() == (
        "shannon record: The run 2026-12-20_09-00-00 has no record.jsonl: it is an outlined "
        "run, which keeps its record in run.json. `shannon check` reads that one."
    )


def test_a_folder_with_nothing_in_it_is_a_plain_sentence_too(project, capsys):
    folder = project / ".shannon" / "runs" / "2026-12-20_09-00-00"
    folder.mkdir(parents=True)
    code, out = record("--project", str(project), capsys=capsys)
    assert code == 2 and "has no record.jsonl, so there is no record of a run" in out


def test_a_record_cut_short_is_printed_with_a_line_saying_so(project, finished, capsys):
    with finished.record_path.open("a", encoding="utf-8") as stream:
        stream.write('{"seq": 99, "time": "2026-')
    code, out = record("--project", str(project), capsys=capsys)
    assert code == 0 and "The last line of the record was cut short" in out


def test_a_broken_record_is_a_sentence_with_exit_code_two(project, finished, capsys):
    finished.record_path.write_text("not json\n", encoding="utf-8")
    code, out = record("--project", str(project), capsys=capsys)
    assert code == 2 and "cannot be read" in out


# ====================================================================== --help and the list


def test_help_says_what_it_prints_and_what_it_does_not(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["record", "--help"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    for flag in ("RUN", "--project DIR", "--json", "--kind KIND"):
        assert flag in out
    assert "does not print the project's text or the article" in out
    assert "Only --json prints the full lines" in out
    assert "Exit code 0 when the record was printed, 2 when there was none" in out


def test_record_is_a_command_in_the_list_of_shannon(capsys):
    assert ("record", "print the record of a persuasive run, one turn to a line") in COMMANDS
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "record  print the record of a persuasive run" in capsys.readouterr().out.replace(
        "   ", "  "
    )
