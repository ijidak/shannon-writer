"""A whole piece, from a description to ``final.md`` and ``report.md``, with fake models.

The components are the real ones; only the writing model and the scoring model are faked
(``e2e_fakes``). The flow is driven twice: through the Session, as the interactive screen drives
it, and through ``shannon run``.
"""

from __future__ import annotations

import io
import json
import threading

import pytest

import e2e_fakes as fakes
from shannon_writer.cli import main
from shannon_writer.core import Brief
from shannon_writer.core.conformance import check_record
from shannon_writer.core.controller import RunRecord
from shannon_writer.core.record import Outcome
from shannon_writer.models import AuthenticationError, FakeWriter, InvalidAnswerError
from shannon_writer.runner import assemble
from shannon_writer.tui.output import PlainOutput, RecordingOutput
from shannon_writer.tui.session import STOPPING, RunState, Session
from shannon_writer.tui.writing import (
    APPROVE_QUESTION,
    DERIVED_QUESTION,
    NO_BRIEF,
    NO_DRAFT,
    NO_EDIT,
    NO_OUTLINE,
    NO_REPORT,
    SOURCE_QUESTION,
)


def make_session(folder, writer=None, scoring=None, **options) -> Session:
    built = options.pop("built", None)
    return Session(
        folder,
        output=RecordingOutput(),
        components_factory=fakes.factory(writer, scoring, built=built),
        **options,
    )


def writes(session) -> list[str]:
    return [event[1] for event in session.output.events if event[0] == "write"]


def streams(session) -> list[str]:
    return [event[1] for event in session.output.events if event[0] == "stream"]


def with_brief(folder, **changes):
    fakes.full_brief(**changes).save_toml(folder / "brief.toml")
    return folder


def run_dirs(folder):
    return sorted(p for p in (folder / ".shannon" / "runs").iterdir() if p.is_dir())


def check_delivered(folder, outcome=Outcome.CONVERGED) -> RunRecord:
    """final.md, report.md and the run record agree with each other and with ``outcome``."""
    final = (folder / "final.md").read_text(encoding="utf-8")
    report = (folder / "report.md").read_text(encoding="utf-8")
    assert final.startswith(f"# {fakes.TITLE}\n")
    assert f"## {fakes.HEADINGS[0]}" in final and f"## {fakes.HEADINGS[1]}" in final
    assert fakes.FILLER not in final  # the noise sentence was removed by the edit loop

    assert report.startswith(f"# Report: {fakes.TITLE}\n")
    assert f"**Outcome: {outcome.value.capitalize()}: " in report
    for heading in (
        "## Final scores",
        "## Paragraphs outside the preferred bands",
        "## What each pass did",
        "## Signal per paragraph, before and after",
        "## Requests and tokens",
    ):
        assert heading in report
    assert "| 1 | 0.39 | 0.31 | 1 | 0 | 1 | 0 | 0 |" in report  # pass 1 removed one sentence
    assert "fake-model (fake), primary writer" in report
    assert "fake-scorer (fake), scoring model" in report

    folders = [p for p in run_dirs(folder) if (p / "run.json").exists()]
    record = RunRecord.load(folders[-1])
    assert record.report is not None and record.report.outcome is outcome
    assert record.final_text == final
    assert record.outline is not None and record.outline.title == fakes.TITLE
    assert len(record.passes) == 2
    assert [op.kind.value for op in record.passes[0].operations] == ["remove"]
    counts = record.report.counts
    assert counts["primary_writer_requests"] >= 4
    assert counts["primary_writer_input_tokens"] > 0
    assert counts["scorer_requests"] > 0
    return record


# ====================================================================== through the Session


def test_a_description_becomes_a_finished_piece(tmp_path):
    writer = fakes.piece_writer()
    session = make_session(tmp_path, writer)

    session.handle("A short how-to about keeping a basil plant alive")
    assert session.question is not None
    assert writes(session)[-1].startswith("Question 1 of 7")

    # Answer two questions, skip the rest with Enter.
    session.handle("a how-to article, about 100 words")
    assert writes(session)[-1].startswith("Question 2 of 7")
    asked = 1
    while not writes(session)[-1].startswith(SOURCE_QUESTION):
        session.handle("")
        asked += 1
    assert asked == 7  # no headings were given, so the key points were asked for once
    assert writer.calls == []  # the interview itself asks no model

    session.handle("Made-up notes: basil wants six hours of sun.")
    brief = Brief.load_toml(tmp_path / "brief.toml")
    assert brief.form == "a how-to article" and brief.target_length == 100
    assert "keeping a basil plant alive" in brief.source_material
    assert "six hours of sun" in brief.source_material

    # The Planner worked the rest out and shows it before going on.
    assert writes(session)[-1] == DERIVED_QUESTION
    assert "  Title (derived): Keeping basil alive" in writes(session)
    session.handle("yes")

    # The outline is shown as a table, and nothing is drafted until it is approved.
    assert writes(session)[-1] == APPROVE_QUESTION
    _, title, columns, rows = session.output.tables()[-1]
    assert title == f"Outline: {fakes.TITLE}"
    assert columns[:3] == ["Section", "Key points (weight)", "Words"]
    assert rows[1] == ["1. Light", "Six hours of sun (5)\nTurn the pot (4)", "45", "45%", "45%"]
    assert rows[-1] == ["Total", "", "100", "100%", "100%"]
    assert not any(call.stream for call in writer.calls)
    assert streams(session) == []
    assert not (tmp_path / "final.md").exists()
    session.handle("what?")
    assert writes(session)[-1] == APPROVE_QUESTION and streams(session) == []

    session.handle("yes")
    assert session.question is None
    assert streams(session) == [fakes.DRAFT]  # the draft was streamed as it was written
    lines = writes(session)
    assert (
        "Pass 1: mean disjointedness 0.39, signal smoothness 0.31, 1 noise sentence(s); "
        "moved 0, removed 1, split 0, merged 0"
    ) in lines
    assert any(line.startswith("Pass 2: ") and "no reshuffle" in line for line in lines)
    chart = lines[lines.index("Signal per paragraph:") + 1]
    assert chart.startswith("Draft\n") and "After the edit loop" in chart and "#" in chart
    assert any(
        line.startswith("Converged: the edit loop reached stability") for line in lines
    )
    assert session.state is RunState.DELIVERED
    assert session.writing.exit_code == 0

    record = check_delivered(tmp_path)
    assert record.brief.title == fakes.TITLE
    assert (record.folder / "scoring-cache.jsonl").name == "scoring-cache.jsonl"
    session.close()


def test_each_heading_gets_its_own_key_point_question(tmp_path):
    session = make_session(tmp_path)
    session.handle("basil")
    for _ in range(5):
        session.handle("")
    assert writes(session)[-1].startswith("Question 6 of 7")
    session.handle("Light; Water")
    assert "Light" in writes(session)[-1] and writes(session)[-1].startswith("Question 7 of 7")
    session.handle("Six hours of sun; Turn the pot")
    assert "Water" in writes(session)[-1] and writes(session)[-1].startswith("Question 7 of 7")
    session.handle("Water when dry")
    assert writes(session)[-1] == SOURCE_QUESTION
    session.handle("")
    brief = Brief.load_toml(tmp_path / "brief.toml")
    assert brief.heading_texts == ("Light", "Water")
    assert [p.statement for p in brief.headings[0].key_points] == [
        "Six hours of sun",
        "Turn the pot",
    ]


def test_run_with_a_brief_asks_only_for_approval(tmp_path):
    writer = fakes.piece_writer()
    session = make_session(with_brief(tmp_path), writer)
    session.handle("/run")
    assert writes(session)[-1] == APPROVE_QUESTION  # a full brief leaves nothing to work out
    assert DERIVED_QUESTION not in writes(session)
    session.handle("yes")
    check_delivered(tmp_path)
    kinds = ["draft" if call.stream else "json" for call in writer.calls]
    assert kinds == ["json", "draft", "json", "json"]  # outline, draft, stitch, humanize


def test_replan_builds_another_outline_and_edit_opens_the_brief(tmp_path):
    writer = fakes.piece_writer()
    opened = []

    def editor(path):
        opened.append(path)
        brief = Brief.load_toml(path)
        Brief.from_dict({**brief.to_dict(), "reader": "A new gardener."}).save_toml(path)
        return True

    session = make_session(with_brief(tmp_path), writer, editor=editor)
    session.handle("/plan")
    assert len(writer.calls) == 1
    session.handle("re-plan")
    assert len(writer.calls) == 2
    assert "asked for a different one" in writer.calls[1].last_user_message
    assert writes(session)[-1] == APPROVE_QUESTION

    session.handle("edit")
    assert opened == [tmp_path / "brief.toml"]
    assert len(writer.calls) == 3  # planned again, from the changed brief
    assert "A new gardener." in writer.calls[2].last_user_message
    assert writes(session)[-1] == APPROVE_QUESTION
    assert streams(session) == []

    session.handle("yes")  # /plan stops at the approved outline
    assert "The outline is approved." in writes(session)[-1]
    assert streams(session) == [] and not (tmp_path / "final.md").exists()
    assert session.state is RunState.READY


def test_edit_without_an_editor_says_what_to_do_and_asks_again(tmp_path):
    session = make_session(with_brief(tmp_path), editor=lambda path: False)
    session.handle("/plan")
    session.handle("edit")
    assert "No editor could be opened" in writes(session)[-2]
    assert writes(session)[-1] == APPROVE_QUESTION


def test_one_mode_at_a_time(tmp_path):
    writer = fakes.piece_writer()
    scoring = fakes.scoring_model()
    session = make_session(with_brief(tmp_path), writer, scoring)

    session.handle("/draft")
    assert writes(session)[-1] == NO_OUTLINE
    session.handle("/plan")
    session.handle("/status")  # a command does not answer the question; it is shown again
    assert writes(session)[-1] == APPROVE_QUESTION
    session.handle("/draft")  # not approved yet: asks again instead of drafting
    assert writes(session)[-1] == APPROVE_QUESTION and streams(session) == []
    session.handle("yes")

    session.handle("/edit")
    assert writes(session)[-1] == NO_DRAFT
    session.handle("/final")
    assert writes(session)[-1] == NO_EDIT

    session.handle("/draft")
    assert streams(session) == [fakes.DRAFT]
    run_dir = session.writing.piece.run_dir
    assert (run_dir / "draft.md").read_text(encoding="utf-8") == fakes.DRAFT
    assert "The draft is written (89 words)" in writes(session)[-1]

    session.handle("/edit")
    lines = writes(session)
    assert any(line.startswith("Pass 1: ") and "removed 1" in line for line in lines)
    assert "Signal per paragraph:" in lines
    assert lines[-1] == "Type /final to stitch and humanize it into final.md."
    assert not (tmp_path / "final.md").exists()
    edit_record = RunRecord.load(run_dir / "edit-loop")
    assert len(edit_record.passes) == 2
    asked = len(scoring.calls)
    drafts = sum(call.stream for call in writer.calls)

    session.handle("/final")
    check_delivered(tmp_path)
    # The loop was repeated from what was remembered: only the final text was measured anew,
    # and the draft was not written again.
    assert sum(call.stream for call in writer.calls) == drafts
    lines = writes(session)
    assert sum(line.startswith("Pass 1: ") for line in lines) == 1
    assert len(scoring.calls) - asked < asked
    assert RunRecord.load(run_dir).final_text == (tmp_path / "final.md").read_text("utf-8")

    session.handle("/status")
    rows = dict(session.output.tables()[-1][3])
    assert rows["Outline"] == "3 sections, approved"
    assert rows["Edit loop"].startswith("2 pass(es)")
    assert rows["Final text"] == "final.md, converged"
    assert rows["Run folder"] == str(run_dir)

    session.handle("/report")
    assert writes(session)[-1].startswith(f"# Report: {fakes.TITLE}")


def test_draft_is_asked_for_again_when_its_headings_do_not_match(tmp_path):
    writer = fakes.piece_writer(draft="# Something else\n\nA paragraph.\n")
    session = make_session(with_brief(tmp_path), writer, assume_yes=True)
    session.handle("/plan")
    session.handle("/draft")
    assert len(streams(session)) == 3  # the first try and r_max = 2 more
    assert "the heading 'Light' is missing" in writer.calls[-1].last_user_message
    assert "still did not match the outline after 3 tries" in writes(session)[-1]
    assert session.writing.piece.draft is None and session.state is RunState.READY
    session.handle("/edit")
    assert writes(session)[-1] == NO_DRAFT


def test_run_after_draft_keeps_the_draft(tmp_path):
    writer = fakes.piece_writer()
    session = make_session(with_brief(tmp_path), writer, assume_yes=True)
    session.handle("/plan")
    session.handle("/draft")
    session.handle("/run")
    check_delivered(tmp_path)
    assert sum(call.stream for call in writer.calls) == 1


def test_new_sets_the_brief_aside_and_starts_again(tmp_path):
    session = make_session(with_brief(tmp_path), assume_yes=True)
    session.handle("another piece please")
    assert "already has a brief" in writes(session)[-1]
    session.handle("/run")
    check_delivered(tmp_path)

    session.handle("/new")
    assert not (tmp_path / "brief.toml").exists()
    kept = list((tmp_path / ".shannon" / "briefs").glob("*-brief.toml"))
    assert len(kept) == 1 and Brief.load_toml(kept[0]).title == fakes.TITLE
    assert str(kept[0]) in writes(session)[-1]
    assert session.state is RunState.READY
    session.handle("/brief")
    assert writes(session)[-1] == NO_BRIEF
    session.handle("/run")
    assert writes(session)[-1] == NO_BRIEF
    session.handle("a new piece")
    assert writes(session)[-1].startswith("Question 1 of 7")


def test_brief_shows_the_answers_and_where_they_came_from(tmp_path):
    session = make_session(with_brief(tmp_path))
    session.handle("/brief")
    _, title, columns, rows = session.output.tables()[-1]
    assert title == "Brief" and columns == ["Answer", "Value", "From"]
    assert ["Title", fakes.TITLE, "supplied"] in rows
    assert ["Heading 1", "Light\n- Six hours of sun\n- Turn the pot", "supplied"] in rows
    session.handle("/report")
    assert writes(session)[-1] == NO_REPORT


def test_a_brief_that_does_not_load_is_explained(tmp_path):
    (tmp_path / "brief.toml").write_text("title = [unclosed", encoding="utf-8")
    session = make_session(tmp_path)
    session.handle("/run")
    assert "brief.toml does not load" in writes(session)[-1]
    assert "type /new" in writes(session)[-1]


def test_a_brief_edited_by_hand_starts_the_plan_again(tmp_path):
    writer = fakes.piece_writer()
    session = make_session(with_brief(tmp_path), writer, assume_yes=True)
    session.handle("/plan")
    assert session.writing.piece.approved
    with_brief(tmp_path, reader="Someone else.")
    session.handle("/draft")
    assert writes(session)[-1] == NO_OUTLINE


# ---------------------------------------------------------------------- when things go wrong


def test_a_rejected_key_is_explained_in_plain_words(tmp_path):
    writer = FakeWriter(default=AuthenticationError("401 for key sk-ant-abcdefghijklmnopqrstu"))
    session = make_session(with_brief(tmp_path), writer, assume_yes=True)
    session.handle("/run")
    assert writes(session)[-1] == "The primary writer rejected the key. Run `shannon doctor`."
    assert "sk-ant" not in session.output.text
    assert session.writing.exit_code == 2
    assert session.state is RunState.READY


def test_a_missing_key_is_explained_and_leaves_no_empty_run_folder(tmp_path):
    session = Session(with_brief(tmp_path), output=RecordingOutput())  # the real factory
    session.handle("/run")
    assert writes(session)[-1].startswith("No API key was found for the primary writer")
    assert "run `shannon setup`" in writes(session)[-1]
    assert run_dirs(tmp_path) == []


def test_an_outline_that_keeps_failing_its_checks_ends_planning(tmp_path):
    writer = fakes.piece_writer(outline=fakes.outline_reply(opening=10))
    session = make_session(with_brief(tmp_path), writer, assume_yes=True)
    session.handle("/run")
    last = writes(session)[-1]
    assert last.startswith("Planning failed: the outline still failed its checks")
    assert last.endswith("Type /plan to try again.")
    assert len(writer.calls) == 3  # the first plan and r_max = 2 re-plans
    assert streams(session) == []


def test_a_draft_that_never_matches_the_outline_is_rejected(tmp_path):
    writer = fakes.piece_writer(draft="# Something else\n\nA paragraph.\n")
    session = make_session(with_brief(tmp_path), writer, assume_yes=True)
    session.handle("/run")
    assert any(line.startswith("Rejected: no text was produced") for line in writes(session))
    assert not (tmp_path / "final.md").exists()
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "**Outcome: Rejected: " in report
    assert session.writing.exit_code == 2
    assert session.state is RunState.REJECTED
    record = RunRecord.load(run_dirs(tmp_path)[-1])
    assert record.report.outcome is Outcome.REJECTED and record.final_text is None


def test_a_key_point_that_is_never_conveyed_ends_the_run_as_partial(tmp_path):
    """The scoring model never credits one key point, sentence by sentence or at the second
    look: it is redrafted r_max times, then the run is marked Partial and the editing carries
    on, so the filler line is still pruned (ADR 0016). The report names the key point, the
    fault and why the loop stopped, and the record passes `shannon check`."""

    def never_the_saucer(request):
        answers = fakes.score(request)
        if "key_point_2" in answers and "Empty the saucer" in request.context:
            answers["key_point_2"] = False
        return answers

    writer = fakes.piece_writer()
    scoring = fakes.scoring_model(default=never_the_saucer)
    session = make_session(with_brief(tmp_path), writer, scoring, assume_yes=True)
    session.handle("/run")
    assert streams(session) == [fakes.DRAFT, fakes.REDRAFT, fakes.REDRAFT]
    labels = [event[1] for event in session.output.events if event[0] == "progress"]
    assert labels.count("Drafting") == 1 and labels.count("Drafting again") == 2
    lines = writes(session)
    assert any(line.startswith("Partial: ") for line in lines)
    assert session.writing.exit_code == 1
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "Key points that no signal sentence conveys:" in report
    assert "- `k2.2`, under 'Water': Empty the saucer" in report
    assert "key point(s) k2.2 have no signal sentence and no redraft is left" in report
    assert "The edit loop carried on without them" in report
    assert "was stable relative to pass" in report  # and why the loop stopped
    final = (tmp_path / "final.md").read_text(encoding="utf-8")
    assert fakes.FILLER not in final and "Turn the pot every week" in final

    # The second look was asked each time the key point was missing, and never credited it.
    looks = [call for call in scoring.calls if {q.id for q in call.questions} >= {"conveyed"}]
    assert looks and all("Empty the saucer" in call.context for call in looks)
    record = RunRecord.load(run_dirs(tmp_path)[-1])
    assert record.report.outcome is Outcome.PARTIAL
    assert record.journal["stop"]["reason"] == "stable"
    assert [entry["key_points"] for entry in record.journal["carried_on"]] == [["k2.2"]] * 2
    assert check_record(run_dirs(tmp_path)[-1]).conforms


def test_a_key_point_spread_over_two_sentences_is_credited_by_the_second_look(tmp_path):
    """No single sentence is credited with "Empty the saucer", but the section conveys it and
    the scoring model names the sentence that carries most of it: nothing is redrafted and the
    run converges."""

    def spread(request):
        answers = fakes.score(request)
        if "key_point_2" in answers and "Empty the saucer" in request.context:
            answers["key_point_2"] = False
        if "conveyed" in answers:
            carrier = next(q for q in request.questions if q.id == "carrier")
            answers.update(conveyed=True, carrier=carrier.options[-2])  # the last signal sentence
        return answers

    writer = fakes.piece_writer()
    session = make_session(
        with_brief(tmp_path), writer, fakes.scoring_model(default=spread), assume_yes=True
    )
    session.handle("/run")
    assert streams(session) == [fakes.DRAFT]  # no redraft
    assert session.writing.exit_code == 0
    record = RunRecord.load(run_dirs(tmp_path)[-1])
    assert record.report.outcome is Outcome.CONVERGED
    assert record.journal["carried_on"] == [] and record.journal["redrafts"] == []
    first = record.passes[0].measurement
    assert first.missing_key_points == ()
    saucer = next(s for s in first.structure.sentences if s.text.startswith("Empty the saucer"))
    assert saucer.key_points == ("k2.1", "k2.2")  # the second by the second look
    assert check_record(run_dirs(tmp_path)[-1]).conforms


def test_cancelling_stops_between_steps_and_keeps_the_record(tmp_path):
    """Ctrl-C while the edit loop runs: the run ends as Partial with the text as it stood."""
    session = make_session(with_brief(tmp_path), threaded=True, assume_yes=True)
    reached, release = threading.Event(), threading.Event()
    scored = fakes.score

    def slow_score(request):
        reached.set()
        release.wait(10)
        return scored(request)

    session.components_factory = fakes.factory(scoring=fakes.scoring_model(default=slow_score))
    session.handle("/run")
    assert reached.wait(10)  # measuring has begun, in the other thread
    assert session.busy
    session.cancel()
    assert writes(session)[-1] == STOPPING
    release.set()
    assert session.wait(20)

    lines = writes(session)
    assert any(line.startswith("Partial: ") for line in lines)
    assert any(line.startswith("The run was stopped. Its record is in ") for line in lines)
    assert session.writing.exit_code == 1
    record = RunRecord.load(run_dirs(tmp_path)[-1])
    assert record.report.outcome is Outcome.PARTIAL
    assert (tmp_path / "final.md").read_text("utf-8") == record.final_text
    # The outline is still approved, so /run writes the piece again in a new run folder.
    assert session.writing.piece.approved and session.writing.piece.result is None
    session.components_factory = fakes.factory()
    session.handle("/run")
    assert session.wait(20)
    assert len(run_dirs(tmp_path)) == 2
    check_delivered(tmp_path)
    session.close()


# ====================================================================== through `shannon run`


@pytest.fixture
def fake_models(monkeypatch):
    """Make ``shannon run`` build its components on the fake models. Returns what was built."""
    built = []
    monkeypatch.setattr(assemble, "build_components", fakes.factory(built=built))
    return built


def test_shannon_run_writes_the_piece_and_exits_zero(tmp_path, monkeypatch, capsys, fake_models):
    (tmp_path / "briefs").mkdir()
    brief_path = with_brief(tmp_path / "briefs") / "brief.toml"
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)

    assert main(["run", "--brief", str(brief_path), "--yes"]) == 0
    out = capsys.readouterr().out
    assert f"Brief: {brief_path}" in out
    assert "Outline: Keeping basil alive" in out
    assert "1. Light" in out and "Six hours of sun (5)" in out
    assert APPROVE_QUESTION not in out  # --yes approved it
    assert "Drafting...\n# Keeping basil alive\n" in out  # the draft, as plain text
    assert "Pass 1: mean disjointedness 0.39" in out
    assert "After the edit loop" in out
    assert "Converged: the edit loop reached stability" in out
    assert "\x1b[" not in out  # plain lines, no colour codes

    check_delivered(project)
    (components, cache_path) = fake_models[0]
    assert cache_path == run_dirs(project)[0] / "scoring-cache.jsonl"
    assert (project / ".shannon" / "runs").is_dir()
    assert not (project / "brief.toml").exists()  # the brief stayed where it was


def test_shannon_run_asks_on_standard_input(tmp_path, monkeypatch, capsys, fake_models):
    monkeypatch.chdir(with_brief(tmp_path))
    monkeypatch.setattr("sys.stdin", io.StringIO("maybe\nyes\n"))
    assert main(["run"]) == 0
    out = capsys.readouterr().out
    assert out.count(APPROVE_QUESTION) == 2
    assert out.index(APPROVE_QUESTION) < out.index("Drafting...")
    check_delivered(tmp_path)


def test_shannon_run_without_an_answer_drafts_nothing(tmp_path, monkeypatch, capsys, fake_models):
    monkeypatch.chdir(with_brief(tmp_path))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["run"]) == 2
    out = capsys.readouterr().out
    assert "No answer was given" in out and "--yes" in out
    assert "Drafting..." not in out
    assert not (tmp_path / "final.md").exists()


def test_shannon_run_exits_two_when_the_run_is_rejected(tmp_path, monkeypatch, capsys):
    writer = fakes.piece_writer(draft="# Something else\n\nA paragraph.\n")
    monkeypatch.setattr(assemble, "build_components", fakes.factory(writer))
    assert main(["run", "--project", str(with_brief(tmp_path)), "--yes"]) == 2
    out = capsys.readouterr().out
    assert "Rejected: no text was produced." in out
    assert (tmp_path / "report.md").exists() and not (tmp_path / "final.md").exists()


def test_shannon_run_exits_one_when_the_run_is_partial(tmp_path, monkeypatch, capsys):
    """The scoring model fails in the second pass: the text as it stood is delivered."""

    def failing_score(request):
        ids = {question.id for question in request.questions}
        context = request.context
        # A pair with the paragraph the noise sentence was removed from: asked in pass 2 only.
        if "disjointedness" in ids and "Turn the pot" in context and "filler" not in context:
            return InvalidAnswerError(["disjointedness: no answer"], attempts=3)
        return fakes.score(request)

    scoring = fakes.scoring_model(default=failing_score)
    monkeypatch.setattr(assemble, "build_components", fakes.factory(scoring=scoring))
    code = main(["run", "--project", str(with_brief(tmp_path)), "--yes"])
    out = capsys.readouterr().out
    assert code == 1, out
    assert "Partial: " in out
    assert (tmp_path / "final.md").exists()
    assert "**Outcome: Partial: " in (tmp_path / "report.md").read_text("utf-8")


def test_shannon_run_explains_a_missing_brief_and_missing_keys(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["run"]) == 2
    assert "There is no brief at" in capsys.readouterr().out
    assert main(["run", "--project", str(tmp_path / "nowhere")]) == 2
    assert "does not exist" in capsys.readouterr().out
    with_brief(tmp_path)
    assert main(["run", "--yes"]) == 2
    out = capsys.readouterr().out
    assert "No API key was found for the primary writer" in out
    assert "Traceback" not in out


def test_shannon_run_help_names_the_exit_codes(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["run", "--help"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    assert "--brief" in out and "--yes" in out
    assert "0 for Converged or Bounded, 1 for Partial, 2 for Rejected" in out


# ====================================================================== the plain output


def test_plain_output_prints_tables_and_streams_as_lines():
    file = io.StringIO()
    out = PlainOutput(file)
    out.write("hello", style="bold")
    out.table(["Name", "Value"], [["a", "one\ntwo"], ["bb", "three"]], title="Things")
    wide = "one two three four five six seven eight nine ten eleven twelve thirteen"
    out.table(["Wide"], [[wide]])
    stream = out.open_stream()
    stream.write("one ")
    stream.write("two")
    assert stream.close() == "one two"
    assert out.stream(["x", "y\n"]) == "xy\n"
    with out.progress("Working") as line:
        line.update(label="Still working")
    out.clear()
    assert file.getvalue() == (
        "hello\n"
        "Things\n"
        "  Name  Value\n"
        "  ----  -----\n"
        "  a     one\n"
        "        two\n"
        "  bb    three\n"
        "  Wide\n"
        "  " + "-" * 55 + "\n"
        "  one two three four five six seven eight nine ten eleven\n"
        "    twelve thirteen\n"
        "one two\n"
        "xy\n"
        "Working...\n"
        "Still working...\n"
    )


def test_the_records_of_a_run_pass_shannon_check(tmp_path, monkeypatch, capsys):
    """The conformance checks of Table 6 pass on what /run, /edit and /final record."""
    whole = tmp_path / "whole"
    whole.mkdir()
    session = make_session(with_brief(whole), assume_yes=True)
    session.handle("/run")
    monkeypatch.chdir(whole)
    assert main(["check"]) == 0  # the most recent run of the project

    steps = tmp_path / "steps"
    steps.mkdir()
    session = make_session(with_brief(steps), assume_yes=True)
    for command in ("/plan", "/draft", "/edit"):
        session.handle(command)
    run_dir = session.writing.piece.run_dir
    assert main(["check", str(run_dir / "edit-loop")]) == 0  # the edit loop on its own
    session.handle("/final")
    assert main(["check", str(run_dir)]) == 0
    assert "The run conforms." in capsys.readouterr().out


def test_the_recorded_run_can_be_read_as_json(tmp_path):
    session = make_session(with_brief(tmp_path), assume_yes=True)
    session.handle("/run")
    folder = run_dirs(tmp_path)[0]
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    assert report["outcome"] == "converged"
    assert {"primary_writer_requests", "scorer_requests", "passes"} <= set(report["counts"])
