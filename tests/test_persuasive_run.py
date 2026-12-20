"""A persuasive run from start to result, and the writing type ``persuasive`` (persuasive
specification, Algorithm 1, PJ-1 to PJ-8, WT-1 to WT-5, RC-1 to RC-6, Section 8; ADR 0030).

Every run here is over a copy of ``examples/persuasive-cast-iron``, with both models scripted
(``persuasive_run_fakes``) and the real negotiation, writing loop, ending, hand-over, edit loop
and final draft. Nothing here calls a model.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

import e2e_fakes
import persuasive_run_fakes as pfakes
from shannon_writer.cli import main
from shannon_writer.config.settings import load_settings
from shannon_writer.core.record import Outcome
from shannon_writer.persuasive import (
    PauseChoice,
    ReaderVerdict,
    read_record,
    render_article,
    replay,
)
from shannon_writer.persuasive.report import REPORT_JSON
from shannon_writer.persuasive.run import (
    BRIEF_IGNORED,
    INCOMPLETE_PROJECT,
    RunOptions,
    combine_outcome,
    parse_pause_answer,
    pause_asker,
    run_persuasive,
)
from shannon_writer.projects import load_project
from shannon_writer.runner import assemble
from shannon_writer.runner.assemble import Components

QUESTION = "Will it work on my induction hob?"
SAUCE = "Can I cook tomato sauce in it?"


class Run:
    """One run over a copy of the example, with its scripted models and what it wrote."""

    def __init__(
        self,
        root: Path,
        writer: pfakes.WriterScript | None = None,
        reader: pfakes.ReaderScript | None = None,
        *,
        options: RunOptions | None = None,
        ask_pause=None,
        should_cancel=None,
        seed: int = 7,
    ) -> None:
        self.root = root
        self.writer_script = writer or pfakes.WriterScript()
        self.reader_script = reader or pfakes.ReaderScript()
        self.writer = pfakes.writer(self.writer_script)
        self.reader = pfakes.reader(self.reader_script)
        self.lines: list[str] = []
        self.result = run_persuasive(
            root,
            load_settings(project_dir=root),
            options=options,
            make_components=pfakes.factory(self.writer, self.reader),
            ask_pause=ask_pause,
            should_cancel=should_cancel,
            say=self.lines.append,
            seed=seed,
        )

    @property
    def entries(self):
        return read_record(self.result.record_path).entries

    def kinds(self) -> list[str]:
        return [entry.kind.value for entry in self.entries]

    @property
    def report(self) -> str:
        return (self.root / "report.md").read_text(encoding="utf-8")

    @property
    def data(self) -> dict:
        return json.loads((self.result.run_folder / REPORT_JSON).read_text(encoding="utf-8"))

    def run_end(self) -> dict:
        last = self.entries[-1]
        assert last.kind.value == "run_end"
        return last.data


def example(tmp_path: Path, persuasive: str = "") -> Path:
    return pfakes.copy_example(tmp_path / "cast-iron", persuasive)


def checks(folder: Path) -> int:
    return main(["check", str(folder)])


# ====================================================================== a whole run


def test_a_run_over_the_example_converges_and_writes_every_file(tmp_path, capsys):
    root = example(tmp_path)
    before = pfakes.corpus_snapshot(root)
    run = Run(
        root,
        pfakes.WriterScript(rulings=[pfakes.accept(["T4"], "On induction"), pfakes.gap()]),
        pfakes.ReaderScript(questions=[QUESTION, SAUCE]),
    )
    result = run.result
    assert result.outcome is Outcome.CONVERGED and result.exit_code == 0
    assert result.reason is None

    # The files: final.md and report.md at the top, a copy of the article under articles/,
    # and in the run folder the record, the report's JSON and the edit loop's own record.
    folder = result.run_folder
    assert folder.parent == root / ".shannon" / "runs"
    final = (root / "final.md").read_text(encoding="utf-8")
    assert final.startswith(f"# {pfakes.TITLE}\n")
    assert (root / "articles" / f"{folder.name}.md").read_text(encoding="utf-8") == final
    assert result.article_path == root / "articles" / f"{folder.name}.md"
    for name in ("record.jsonl", REPORT_JSON, "run.json", "report.json", "final.json"):
        assert (folder / name).is_file(), name
    assert pfakes.corpus_snapshot(root) == before  # PJ-7: the corpus is unchanged

    # The record begins with run_start, ends with run_end, and replays (RC-4).
    kinds = run.kinds()
    assert kinds[0] == "run_start" and kinds[-1] == "run_end"
    assert kinds.count("run_start") == kinds.count("run_end") == 1
    start = run.entries[0].data
    content = load_project(root)
    assert start["type"] == "persuasive"
    assert start["project"] == content.to_dict()  # the whole snapshot, version included
    assert start["models"] == {
        "writer": {"provider": "fake", "model": "fake-writer"},
        "reader": {"provider": "fake", "model": "fake-reader"},
    }
    assert start["attended"] is False and start["seed"] == 7
    assert start["fixed"] == {
        "benefit": None,
        "persona": None,
        "starting_truth": None,
        "length": None,
    }
    assert start["parameters"]["length"] == 8
    assert run.run_end() == {
        "outcome": "converged",
        "reason": None,
        "notes": list(run.result.notes),
    }
    rebuilt = replay(result.record_path)
    assert rebuilt.state.phase.value == "handed_over"
    assert kinds.index("handover") < kinds.index("edit_pass") < len(kinds) - 3
    assert [e.data["kind"] for e in run.entries if e.kind.value == "reader_request"][
        -1
    ] == "verdict"

    # shannon check passes on the run folder.
    capsys.readouterr()
    assert checks(folder) == 0

    # The report: RC-6, and the gap at the top.
    report = run.report
    assert report.startswith(f"# Report: {pfakes.TITLE}\n\n**Outcome: Converged")
    assert report.index("> **Gaps were found (1)") < report.index("## The run")
    for text in (
        f"Brindlecast Ironware (made up) (version {content.version})",
        "| Type | persuasive |",
        "| Persona | induction-cook: ",
        "| Benefit | B1: ",
        f"| Promise | {pfakes.PROMISE} |",
        f"| Thesis | {pfakes.THESIS} |",
        "| Starting truth | ",
        "## Negotiation",
        "Round 1 on the thesis: the Reader said yes.",
        f"| q1: {QUESTION} | the title | accept | It matters to her. |",
        f"| q2: {SAUCE} | 1 segment(s) | gap | No truth answers it. |",
        "1 question was accepted. The pause comes every 20 accepted questions, and it was not "
        "reached.",
        f"- {SAUCE} (ruled a gap on question q2)",
        "- On the draft: yes.",
        "- On the final text: yes.",
        "## The truths behind each paragraph",
        "| 1 | On induction | p5 | T4 |",
        "## Answers the edit moved away from their question",
        "## Editing and Final draft",
        "The edit loop's own outcome: Converged",
        "### Requests and tokens",
    ):
        assert text in report, text
    data = run.data
    assert data["project"]["version"] == content.version
    assert data["selection"]["persona"] == "induction-cook"
    assert data["questions"][0]["ruling"] == "accept" and data["accepted"] == 1
    assert data["pause_reached"] is False and data["convincing"] is True
    assert data["final_verdict"] == {"verdict": "yes", "reasons": []}
    assert data["paragraphs"]["level"] == "final"
    assert data["headline"] == run.run_end()["notes"][:1]

    # A line of progress for each step, and none of the project's text.
    lines = "\n".join(run.lines)
    assert "Negotiation, attempt 1: starting from truth" in lines
    assert "Attempt 1, round 1 on the thesis: the Reader said yes." in lines
    assert f"Question q1 \u201c{QUESTION}\u201d: ruled accept. 1 asked, 1 accepted so far." in lines
    assert "Segment 1 written (part p5)." in lines
    assert "The Reader's verdict on the final text: yes." in lines
    assert "Converged: the edit loop reached stability" in lines
    assert "Brindlecast" not in lines.replace("Brindlecast Ironware (made up)", "")
    assert pfakes.THESIS not in lines


def test_one_model_playing_both_roles_is_said_in_the_report_and_the_record(tmp_path):
    root = example(tmp_path)
    model = pfakes.one_model()

    def one_model(settings, cache_path, **options):
        return Components.assemble({"primary": model}, e2e_fakes.scoring_model(), persuasive=True)

    lines: list[str] = []
    result = run_persuasive(
        root, load_settings(project_dir=root), make_components=one_model, say=lines.append, seed=3
    )
    assert result.outcome is Outcome.CONVERGED
    note = next(line for line in lines if "one model" in line.lower())
    assert note in result.notes
    end = read_record(result.record_path).entries[-1]
    assert note in end.data["notes"]
    assert f"- {note}" in (root / "report.md").read_text(encoding="utf-8")


def test_the_draws_repeat_from_the_seed_in_run_start(tmp_path):
    first = Run(example(tmp_path), seed=11)
    second = Run(pfakes.copy_example(tmp_path / "again"), seed=11)
    draws = [[e.data for e in run.entries if e.kind.value == "draw"] for run in (first, second)]
    assert draws[0] == draws[1]
    assert first.entries[0].data["seed"] == 11
    assert replay(first.result.record_path).state.starting_truth == draws[0][0]["truth"]


def test_options_fix_the_choices_and_the_length(tmp_path):
    run = Run(
        example(tmp_path),
        options=RunOptions(persona="weekend-searer", benefit="B2", truth="T4", length=3),
    )
    start = run.entries[0].data
    assert start["fixed"] == {
        "benefit": "B2",
        "persona": "weekend-searer",
        "starting_truth": "T4",
        "length": 3,
    }
    assert start["parameters"]["length"] == 3  # the run's value wins (PJ-5)
    (draw,) = [e.data for e in run.entries if e.kind.value == "draw"]
    assert draw == {"start": 1, "truth": "T4", "fixed": True, "candidates": []}
    assert run.data["selection"]["persona_reason"] is None
    assert "| Persona | weekend-searer: fixed for the run |" in run.report


def test_an_identifier_that_is_not_in_the_project_is_an_error_before_the_run(tmp_path):
    root = example(tmp_path)
    run = Run(root, options=RunOptions(persona="nobody"))
    assert run.result.outcome is None and run.result.exit_code == 2
    assert "--persona nobody is not in the project" in run.lines[0]
    assert "induction-cook, weekend-searer" in run.lines[0]
    assert not (root / ".shannon").exists()
    assert run.writer.calls == [] and run.reader.calls == []


# ====================================================================== Rejected


def test_an_incomplete_project_is_rejected_before_any_request(tmp_path):
    root = example(tmp_path)
    (root / "benefits.md").unlink()
    run = Run(root)
    result = run.result
    assert result.outcome is Outcome.REJECTED and result.exit_code == 2
    assert result.reason == INCOMPLETE_PROJECT
    assert run.writer.calls == [] and run.reader.calls == []  # PJ-3
    assert run.kinds() == ["run_start", "run_end"]
    end = run.run_end()
    assert end["reason"] == "incomplete project"
    assert any("benefits.md: no benefit found" in line for line in run.lines)
    assert "## Why the project is not complete" in run.report
    assert "benefits.md: no benefit found" in run.report
    assert not (root / "final.md").exists() and not (root / "articles").exists()


def test_benefit_b3_finds_no_agreement_and_writes_no_article(tmp_path):
    root = example(tmp_path)
    reader = pfakes.ReaderScript(
        thesis_default=ReaderVerdict.no("Cast iron needs oil, so I would still use fat.")
    )
    run = Run(root, reader=reader, options=RunOptions(benefit="B3"))
    result = run.result
    assert result.outcome is Outcome.REJECTED and result.exit_code == 2
    assert result.reason == "no agreement"
    assert reader.asked == ["thesis"] * 3  # three starts, each abandoned (case c)
    assert run.kinds().count("draw") == 3
    assert run.run_end()["reason"] == "no agreement"
    assert any("No agreement after 3 starts" in note for note in run.run_end()["notes"])
    assert not (root / "final.md").exists() and not (root / "articles").exists()
    report = run.report
    assert "**Outcome: Rejected: no text was produced. (reason: no agreement)**" in report
    assert "No article was written." in report
    assert report.count("Round 1 on the thesis: the Reader said no") == 3
    assert "The Writer decided case (c): No truth answers her doubt." in report
    replay(result.record_path)


def test_a_fault_in_negotiation_is_rejected_and_keeps_the_exchange(tmp_path):
    run = Run(example(tmp_path), pfakes.WriterScript(fail={"proposal"}))
    assert run.result.outcome is Outcome.REJECTED and run.result.reason == "fault"
    kinds = run.kinds()
    assert kinds[:3] == ["run_start", "selection", "draw"]
    assert "fault" in kinds and kinds[-1] == "run_end"
    assert "The Writer failed at proposal" not in run.report  # it is worded from the record:
    assert "The writer failed at proposal" in run.report
    replay(run.result.record_path)


# ====================================================================== cut short


def test_a_writer_fault_in_the_loop_hands_over_the_draft_and_is_partial(tmp_path, capsys):
    run = Run(example(tmp_path), pfakes.WriterScript(fail_segment_after=2))
    result = run.result
    assert result.outcome is Outcome.PARTIAL and result.exit_code == 1
    assert result.reason == "fault"
    kinds = run.kinds()
    assert kinds.count("segment") == 3  # the title and two body segments
    assert "handover" in kinds and "edit_pass" in kinds
    assert run.data["draft_verdicts"] == []  # no ending after a Writer fault (Table 11)
    assert run.data["final_verdict"] is not None  # the final verdict is still asked (HO-6)
    assert (result.run_folder / "run.json").is_file()
    notes = run.run_end()["notes"]
    assert any("cut short" in note for note in notes)
    # The hand-over's own note reaches the record and the report.
    handed = "The draft was handed over with no conclusion, so no paragraph was kept in last place."
    assert handed in notes and f"- {handed}" in run.report
    assert "- On the draft: not asked (the drafting was cut short)." in run.report
    replay(result.record_path)
    capsys.readouterr()
    assert checks(result.run_folder) == 0


def test_a_writer_fault_before_any_body_segment_is_rejected(tmp_path):
    run = Run(example(tmp_path), pfakes.WriterScript(fail_segment_after=0))
    assert run.result.outcome is Outcome.REJECTED and run.result.reason == "fault"
    assert "handover" not in run.kinds()
    assert not (run.root / "final.md").exists()


def test_a_cancelled_run_delivers_the_draft_as_it_stands(tmp_path):
    cancel = {"now": False}

    def after_two(number: int) -> None:
        cancel["now"] = number >= 2

    run = Run(
        example(tmp_path),
        pfakes.WriterScript(on_segment=after_two),
        should_cancel=lambda: cancel["now"],
    )
    result = run.result
    assert result.outcome is Outcome.PARTIAL and result.exit_code == 1
    assert result.reason == "stopped"
    kinds = run.kinds()
    assert "handover" not in kinds and kinds[-1] == "run_end"
    assert not (result.run_folder / "run.json").exists()  # no further stage
    rebuilt = replay(result.record_path)
    final = (run.root / "final.md").read_text(encoding="utf-8")
    assert final == render_article(rebuilt.state)
    assert final.count("Paragraph ") == 2
    assert run.data["paragraphs"]["level"] == "draft"
    assert "The run was stopped by request during the writing loop." in result.notes


def test_a_run_cancelled_before_agreement_is_rejected(tmp_path):
    cancel = {"now": False}
    script = pfakes.WriterScript(on_select=lambda: cancel.update(now=True))
    run = Run(example(tmp_path), script, should_cancel=lambda: cancel["now"])
    assert run.result.outcome is Outcome.REJECTED and run.result.reason == "stopped"
    assert run.reader.calls == []
    assert not (run.root / "final.md").exists()


# ====================================================================== the pause


def test_an_unattended_run_reaches_the_pause_and_wraps_up(tmp_path):
    root = example(tmp_path, "pause_every = 1")
    run = Run(
        root,
        pfakes.WriterScript(rulings=[pfakes.accept(["T4"], "On induction")]),
        pfakes.ReaderScript(questions=[QUESTION, "Is it heavy?", "Does it rust?"]),
    )
    result = run.result
    assert result.outcome is Outcome.CONVERGED and result.exit_code == 0
    pauses = [e for e in run.entries if e.kind.value == "pause"]
    assert [(p.actor.value, p.data) for p in pauses] == [
        ("controller", {"x": 1, "attended": False, "choice": None})
    ]
    # After the wrap up the Reader is not consulted again: two questions were never asked.
    assert run.reader_script.questions == ["Is it heavy?", "Does it rust?"]
    assert run.reader_script.asked.count("question") == 1
    data = run.data
    assert data["pause_reached"] is True and data["accepted"] == 1
    fact = (
        "The pause was reached at 1 accepted questions, and nobody was there to answer, so the "
        "run wrapped up. The Reader was not consulted after that."
    )
    assert data["headline"][0] == fact
    assert run.report.index(f"> **{fact}**") < run.report.index("## The run")
    assert run.run_end()["notes"][0] == fact
    assert f"  {fact}" in run.lines


def test_stop_at_an_attended_pause_before_any_body_segment_is_rejected(tmp_path):
    asked: list[int] = []

    def ask(x: int) -> str:
        asked.append(x)
        return "stop"

    root = example(tmp_path, "pause_every = 1")
    run = Run(
        root,
        pfakes.WriterScript(rulings=[pfakes.accept(["T4"], "On induction")]),
        pfakes.ReaderScript(questions=[QUESTION]),
        ask_pause=ask,
    )
    result = run.result
    assert asked == [1]
    # The question after the title was accepted, so the pause came before any body segment:
    # there is no draft to deliver.
    assert result.outcome is Outcome.REJECTED and result.exit_code == 2
    assert result.reason == "stopped"
    (pause,) = [e for e in run.entries if e.kind.value == "pause"]
    assert pause.actor.value == "human" and pause.data["choice"] == "stop"
    assert run.entries[0].data["attended"] is True
    kinds = run.kinds()
    assert "handover" not in kinds and "edit_pass" not in kinds and kinds[-1] == "run_end"
    assert not (root / "final.md").exists()
    replay(result.record_path)


def test_stop_after_a_body_segment_delivers_that_draft(tmp_path):
    root = example(tmp_path, "pause_every = 1")
    run = Run(
        root,
        pfakes.WriterScript(rulings=[pfakes.reject(), pfakes.accept(["T4"], "On induction")]),
        pfakes.ReaderScript(questions=["Who founded the company?", QUESTION]),
        ask_pause=lambda x: PauseChoice.STOP,
    )
    result = run.result
    assert result.outcome is Outcome.PARTIAL and result.exit_code == 1
    final = (root / "final.md").read_text(encoding="utf-8")
    assert final == render_article(replay(result.record_path).state)
    assert final.count("Paragraph ") == 1
    assert "The pause was reached at 1 accepted questions, and the person chose to stop." in (
        run.report
    )


# ====================================================================== verdicts


def test_a_draft_the_reader_says_no_to_is_delivered_and_never_called_convincing(tmp_path):
    reader = pfakes.ReaderScript(
        verdicts=[ReaderVerdict.no("I still do not know if it can cook tomato sauce.")]
    )
    run = Run(example(tmp_path), reader=reader)
    result = run.result
    assert result.outcome is Outcome.CONVERGED  # the facts do not change the outcome
    data = run.data
    assert data["draft_verdicts"][-1]["verdict"] == "no"
    assert data["convincing"] is False
    assert data["gaps"] and data["gaps"][0]["source"] == "verdict"
    assert any("verdict was no on the draft" in line for line in data["headline"])
    report = run.report
    assert "The Reader was convinced" not in report
    assert "The article is not presented as convincing" in report
    assert "> **The Reader's verdict was no on the draft" in report


# ====================================================================== the project


def test_a_file_changed_during_a_run_has_no_effect_on_it(tmp_path):
    root = example(tmp_path)
    version = load_project(root).version
    truths = root / "truths.md"
    original = truths.read_text(encoding="utf-8")

    def edit() -> None:
        truths.write_text(
            original.replace("one piece of iron", "one piece of CHANGED iron"), encoding="utf-8"
        )

    run = Run(root, pfakes.WriterScript(on_select=edit))
    assert run.result.outcome is Outcome.CONVERGED
    assert load_project(root).version != version  # the file did change
    assert run.entries[0].data["project"]["version"] == version
    assert run.data["project"]["version"] == version
    sent = "".join(call.last_user_message for call in run.writer.calls)
    assert "CHANGED" not in sent and "one piece of iron" in sent


def test_two_runs_on_one_project_keep_both_articles(tmp_path):
    root = example(tmp_path)
    first = Run(root, seed=1)
    second = Run(root, seed=2)
    articles = sorted((root / "articles").iterdir())
    assert [a.name for a in articles] == sorted(
        [f"{first.result.run_folder.name}.md", f"{second.result.run_folder.name}.md"]
    )
    assert first.result.run_folder != second.result.run_folder
    assert (root / "final.md").read_text(encoding="utf-8") == second.result.article_path.read_text(
        encoding="utf-8"
    )


# ====================================================================== the outcome table


@pytest.mark.parametrize(
    ("how", "outcome"),
    [
        ({"agreed": False, "body_written": False}, Outcome.REJECTED),
        ({"agreed": True, "body_written": False}, Outcome.REJECTED),
        ({"agreed": True, "body_written": True, "delivered_as_it_stands": True}, Outcome.PARTIAL),
        ({"agreed": True, "body_written": True, "edit_loop": Outcome.CONVERGED}, Outcome.CONVERGED),
        ({"agreed": True, "body_written": True, "edit_loop": Outcome.BOUNDED}, Outcome.BOUNDED),
        ({"agreed": True, "body_written": True, "edit_loop": Outcome.PARTIAL}, Outcome.PARTIAL),
        ({"agreed": True, "body_written": True, "edit_loop": Outcome.REJECTED}, Outcome.REJECTED),
        (
            {
                "agreed": True,
                "body_written": True,
                "edit_loop": Outcome.CONVERGED,
                "drafting_cut_short": True,
            },
            Outcome.PARTIAL,
        ),
        (
            {
                "agreed": True,
                "body_written": True,
                "edit_loop": Outcome.REJECTED,
                "drafting_cut_short": True,
            },
            Outcome.REJECTED,
        ),
    ],
)
def test_the_outcome_combines_the_pieces_as_the_docs_table_says(how, outcome):
    assert combine_outcome(**how) is outcome


def test_the_pause_answer_is_read_in_plain_words():
    assert parse_pause_answer(" Wrap up ") is PauseChoice.WRAP_UP
    assert parse_pause_answer("wrap-up") is PauseChoice.WRAP_UP
    assert parse_pause_answer("STOP") is PauseChoice.STOP
    assert parse_pause_answer("c") is PauseChoice.CONTINUE
    assert parse_pause_answer("maybe") is None
    written: list[str] = []
    answers = iter(["maybe", "continue"])
    assert pause_asker(written.append, lambda: next(answers))(4) is PauseChoice.CONTINUE
    assert written[0].startswith("The Reader has asked 4 questions the Writer accepted.")
    assert written[1] == "Please answer continue, wrap up or stop."

    def no_more() -> str:
        raise EOFError

    assert pause_asker(written.append, no_more)(4) is None


# ====================================================================== through `shannon run`


@pytest.fixture
def fake_models(monkeypatch):
    """``shannon run`` builds the scripted models. Returns the two scripts and what was built."""
    writer_script = pfakes.WriterScript(rulings=[pfakes.accept(["T4"], "On induction")])
    reader_script = pfakes.ReaderScript(questions=[QUESTION])
    built: list = []
    factory = pfakes.factory(pfakes.writer(writer_script), pfakes.reader(reader_script), built)
    monkeypatch.setattr(assemble, "build_components", factory)
    return writer_script, reader_script, built


def test_shannon_run_type_persuasive_writes_the_article(tmp_path, capsys, fake_models):
    root = example(tmp_path)
    code = main(["run", "--type", "persuasive", "--project", str(root)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "Writing type: persuasive (chosen with --type)" in out
    assert f"Project: {root.resolve()}" in out
    assert "Negotiation, attempt 1" in out and "Segment 1 written" in out
    assert "Converged: the edit loop reached stability" in out
    (folder,) = (root / ".shannon" / "runs").iterdir()
    assert (root / "articles" / f"{folder.name}.md").is_file()
    assert (root / "final.md").is_file() and (root / "report.md").is_file()
    (made, cache_path) = fake_models[2][0]
    assert cache_path == folder / "scoring-cache.jsonl"
    assert made.persuasive is True
    replay(folder / "record.jsonl")


def test_shannon_run_reads_the_type_from_project_toml_and_says_brief_and_yes_do_not_apply(
    tmp_path, capsys, fake_models
):
    root = example(tmp_path)  # its project.toml says type = "persuasive"
    assert main(["run", "--project", str(root), "--yes", "--brief", "x.toml"]) == 0
    out = capsys.readouterr().out
    assert "Writing type: persuasive (from project.toml)" in out
    assert BRIEF_IGNORED in out


def test_shannon_run_with_an_unknown_identifier_makes_no_run(tmp_path, capsys, fake_models):
    root = example(tmp_path)
    assert main(["run", "--project", str(root), "--benefit", "B9"]) == 2
    out = capsys.readouterr().out
    assert "--benefit B9 is not in the project" in out and "B1, B2, B3" in out
    assert not (root / ".shannon" / "runs").exists() or not any(
        (root / ".shannon" / "runs").iterdir()
    )
    assert fake_models[2] == []


def test_shannon_run_on_an_incomplete_project_exits_two_before_any_request(
    tmp_path, capsys, fake_models
):
    root = tmp_path / "empty"
    root.mkdir()
    assert main(["run", "--type", "persuasive", "--project", str(root)]) == 2
    out = capsys.readouterr().out
    assert "is not complete for --type persuasive" in out
    assert "truths.md: 0 truths found" in out
    assert fake_models[0].asked == [] and fake_models[1].asked == []
    assert "Rejected: no text was produced." in out


def test_shannon_run_attended_asks_at_the_pause_on_standard_input(
    tmp_path, monkeypatch, capsys, fake_models
):
    root = example(tmp_path, "pause_every = 1")
    writer_script, reader_script, _ = fake_models
    writer_script.rulings[:] = [pfakes.reject(), pfakes.accept(["T4"], "On induction")]
    reader_script.questions[:] = ["Who founded the company?", QUESTION]
    monkeypatch.setattr("sys.stdin", io.StringIO("stop\n"))
    code = main(["run", "--type", "persuasive", "--project", str(root), "--attended"])
    out = capsys.readouterr().out
    assert code == 1, out
    assert "The Reader has asked 1 questions the Writer accepted. Continue, wrap up or stop?" in out
    assert "Pause at 1 accepted questions: the person chose stop." in out
    assert "Partial" in out


def test_shannon_run_unattended_asks_nothing(tmp_path, monkeypatch, capsys, fake_models):
    root = example(tmp_path, "pause_every = 1")

    def refuse(*_args):
        raise AssertionError("an unattended run read standard input")

    monkeypatch.setattr("builtins.input", refuse)
    assert main(["run", "--type", "persuasive", "--project", str(root)]) == 0
    assert "nobody answered, so the run wraps up" in capsys.readouterr().out


def test_the_options_of_persuasive_belong_to_it(tmp_path, capsys, fake_models):
    (tmp_path / "brief.toml").write_text("", encoding="utf-8")
    code = main(["run", "--type", "outlined", "--project", str(tmp_path), "--attended"])
    assert code == 2
    assert "--attended is an option of --type persuasive" in capsys.readouterr().out


def test_shannon_run_help_and_shannon_types_document_the_type(capsys):
    with pytest.raises(SystemExit):
        main(["run", "--help"])
    out = capsys.readouterr().out
    assert "options for --type persuasive:" in out
    for flag in ("--persona ID", "--benefit ID", "--truth ID", "--length N", "--attended"):
        assert flag in out
    assert main(["types"]) == 0
    out = capsys.readouterr().out
    assert "persuasive  A Writer and a simulated Reader" in out
    assert "not built yet" not in out
