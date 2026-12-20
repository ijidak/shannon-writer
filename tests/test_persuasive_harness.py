"""A persuasive run in the harness: ``/type persuasive``, ``/run``, the question at the pause
asked through the session, the stages on the status line, and the commands of the outlined type.

A Session drives it with a RecordingOutput. Its work runs in another thread
(``threaded=True``), as it does on the screen, because the pause waits for an answer: the test
answers with ``handle`` as the screen does. Both models are scripted (``persuasive_run_fakes``);
nothing here calls a model.
"""

from __future__ import annotations

import time
from pathlib import Path

import persuasive_run_fakes as pfakes
from shannon_writer.config.settings import load_settings
from shannon_writer.persuasive import read_record, replay
from shannon_writer.persuasive.messages import ReaderVerdict
from shannon_writer.persuasive.run import HARNESS_PAUSE_QUESTION, NO_PAUSE_ANSWER, run_persuasive
from shannon_writer.persuasive.stages import STAGES, stage_of
from shannon_writer.persuasive.state import Phase
from shannon_writer.tui.output import RecordingOutput
from shannon_writer.tui.session import Session

QUESTION = "Will it work on my induction hob?"
PAUSE = "1 reader questions have been accepted so far. Continue, wrap up or stop?"


class Harness:
    """A session over a copy of the example, on scripted models, that remembers the stages."""

    def __init__(
        self,
        tmp_path: Path,
        writer: pfakes.WriterScript | None = None,
        reader: pfakes.ReaderScript | None = None,
        *,
        persuasive: str = "pause_every = 1",
        threaded: bool = True,
    ) -> None:
        self.root = pfakes.copy_example(tmp_path / "cast-iron", persuasive)
        self.reader_script = reader or pfakes.ReaderScript()
        self.output = RecordingOutput()
        self.session = Session(
            self.root,
            output=self.output,
            threaded=threaded,
            components_factory=pfakes.factory(
                pfakes.writer(writer or pfakes.WriterScript()),
                pfakes.reader(self.reader_script),
            ),
        )
        self.stages: list[str] = []
        self.status_lines: list[str] = []
        original = self.session.set_stage

        def watch(stage: str | None) -> None:
            original(stage)
            self.stages.append(stage or "")
            self.status_lines.append(self.session.status_line())

        self.session.set_stage = watch  # type: ignore[method-assign]

    def run(self) -> None:
        self.session.handle("/type persuasive")
        self.session.handle("/run")

    def wait_for_question(self, timeout: float = 20.0) -> str:
        """The question the run is waiting on, once it has asked one."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            question = self.session.question
            if question is not None:
                return question.prompt
            assert self.session.busy, "the run ended without asking"
            time.sleep(0.01)
        raise AssertionError("the run did not ask a question")

    def finish(self, timeout: float = 20.0) -> None:
        assert self.session.wait(timeout), "the run did not finish"

    @property
    def text(self) -> str:
        return self.output.text

    @property
    def record_path(self) -> Path:
        (folder,) = (self.root / ".shannon" / "runs").iterdir()
        return folder / "record.jsonl"

    @property
    def entries(self):
        return read_record(self.record_path).entries

    def pauses(self):
        return [e for e in self.entries if e.kind.value == "pause"]


def pausing_writer() -> pfakes.WriterScript:
    """The first question is rejected, the second accepted, which brings the pause."""
    return pfakes.WriterScript(rulings=[pfakes.reject(), pfakes.accept(["T4"], "On induction")])


def pausing_reader() -> pfakes.ReaderScript:
    return pfakes.ReaderScript(questions=["Who founded the company?", QUESTION, "Is it heavy?"])


# ====================================================================== the pause, three ways


def test_continue_at_the_pause_goes_on_asking_the_reader(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    assert h.wait_for_question() == PAUSE == HARNESS_PAUSE_QUESTION.format(x=1)
    assert h.session.prompt_label == "? "
    h.session.handle("continue")
    h.finish()
    (pause,) = h.pauses()
    assert (pause.actor.value, pause.data) == (
        "human",
        {"x": 1, "attended": True, "choice": "continue"},
    )
    assert h.entries[0].data["attended"] is True
    # The Reader was consulted again after the pause: three questions in all.
    assert h.reader_script.asked.count("question") > 2
    assert "Pause at 1 accepted questions: the person chose continue." in h.text
    assert (h.root / "final.md").is_file()
    assert h.session.question is None and h.session.writing.exit_code == 0
    replay(h.record_path)


def test_wrap_up_at_the_pause_stops_asking_the_reader_and_writes_what_remains(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    h.session.handle("wrap up")
    h.finish()
    (pause,) = h.pauses()
    assert pause.actor.value == "human" and pause.data["choice"] == "wrap_up"
    # The Reader was asked two questions, then not again.
    assert h.reader_script.asked.count("question") == 2
    assert "Pause at 1 accepted questions: the person chose wrap up." in h.text
    assert h.session.writing.exit_code == 0
    assert (h.root / "final.md").is_file()


def test_stop_at_the_pause_ends_the_run_and_keeps_the_draft(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    h.session.handle("stop")
    h.finish()
    (pause,) = h.pauses()
    assert pause.data["choice"] == "stop"
    kinds = [e.kind.value for e in h.entries]
    assert "handover" not in kinds and kinds[-1] == "run_end"
    assert h.entries[-1].data["outcome"] == "partial" and h.entries[-1].data["reason"] == "stopped"
    assert h.session.writing.exit_code == 1
    assert (h.root / "final.md").read_text(encoding="utf-8").count("Paragraph ") == 1


def test_an_answer_that_is_not_one_of_the_three_is_asked_again(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    h.session.handle("maybe")
    deadline = time.monotonic() + 20
    while h.text.count(PAUSE) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "Please answer continue, wrap up or stop." in h.text
    assert h.text.count(PAUSE) == 2
    h.session.handle("s")  # the short form
    h.finish()
    assert h.pauses()[0].data["choice"] == "stop"


def test_cancelling_the_question_is_wrap_up(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    h.session.cancel()  # Ctrl-C at the question: the question only, not the run
    h.finish()
    (pause,) = h.pauses()
    assert (pause.actor.value, pause.data) == (
        "controller",
        {"x": 1, "attended": True, "choice": None},
    )
    assert NO_PAUSE_ANSWER in h.text
    assert h.reader_script.asked.count("question") == 2
    assert h.session.writing.exit_code == 0 and (h.root / "final.md").is_file()


def test_other_input_while_the_run_waits_for_the_answer(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    h.session.handle("/status")  # a command does not answer it: the question is shown again
    assert h.text.count(PAUSE) == 2 and h.session.question is not None
    h.session.handle("continue")
    h.finish()
    assert h.pauses()[0].data["choice"] == "continue"
    h.session.handle("/type")  # once the run ends, input is taken as before
    assert "Writing type: persuasive" in h.text


def test_ctrl_c_with_no_question_waiting_cancels_the_run_and_keeps_the_record(tmp_path):
    writer = pfakes.WriterScript(rulings=[pfakes.reject()] * 5)
    h = Harness(tmp_path, writer, pfakes.ReaderScript(questions=["a?", "b?", "c?"]))
    writer.on_segment = lambda n: h.session.cancel()  # Ctrl-C while the first segment is written
    h.run()
    h.finish()
    assert h.session.question is None
    entries = h.entries
    assert entries[-1].kind.value == "run_end" and entries[-1].data["reason"] == "stopped"
    assert h.session.state_label == "Ready"
    replay(h.record_path)


# ====================================================================== what is shown


def test_before_the_run_the_harness_says_what_is_fixed_and_what_the_writer_chooses(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    before_run = h.text[: h.text.index("Setup:")]
    assert "The project " in before_run and "25 truths, 3 benefits and 2 personas" in before_run
    assert "Fixed for this run: length" in before_run
    assert (
        "Left open: the persona: the Writer will choose it and say why; the benefit: the Writer "
        "will choose it and say why; the starting truth: it will be drawn at random."
    ) in before_run
    assert "You will be asked at every 1 accepted questions" in before_run
    h.session.handle("stop")
    h.finish()


def test_what_is_given_is_shown_as_fixed(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.session.handle("/type persuasive")
    h.session.type_options = {"persona": "induction-cook", "benefit": "B1", "starting_truth": "T7"}
    h.session.handle("/run")
    h.wait_for_question()
    assert (
        "Fixed for this run: persona induction-cook, benefit B1, starting truth T7, length"
    ) in h.text
    assert "all fixed" in h.text or "starting truth are all fixed" in h.text
    h.session.handle("stop")
    h.finish()


def test_progress_arrives_as_it_happens(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    text = h.text
    assert "Negotiation, attempt 1" in text and "the Reader said yes" in text
    assert "Question q1 \u201cWho founded the company?\u201d: ruled reject." in text
    assert f"Question q2 \u201c{QUESTION}\u201d: ruled accept. 2 asked, 1 accepted so far." in text
    assert "Segment 1 written" in text
    h.session.handle("wrap up")
    h.finish()
    assert "The Reader's verdict on the draft: yes." in h.text
    assert "The Reader's verdict on the final text: yes." in h.text


def test_the_status_line_shows_the_states_of_figure_two_in_order(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.run()
    h.wait_for_question()
    assert h.stages[-1] == "Paused"
    assert h.session.state_label == "Paused"
    assert h.session.status_line().endswith("| Paused")
    h.session.handle("continue")
    h.finish()
    stages = [s for i, s in enumerate(h.stages) if s and (i == 0 or s != h.stages[i - 1])]
    assert stages == [
        "Setup",
        "Thesis negotiation",
        "Truth negotiation",
        "Writing",
        "Paused",
        "Writing",
        "Ending",
        "Editing",
        "Final verdict",
    ]
    assert any("| Truth negotiation" in line for line in h.status_lines)
    # After the run the status line goes back to a state of the harness.
    assert h.session.stage is None and h.session.state_label == "Delivered"


def test_the_stage_is_the_state_the_record_replays_to(tmp_path):
    """One source of truth: each time the stage changes, it is the one of the phase that
    replaying the record up to that entry gives."""
    root = pfakes.copy_example(tmp_path / "cast-iron", "pause_every = 1")
    changes: list[tuple[int, str]] = []

    def on_stage(stage: str) -> None:
        lines = [p.read_text(encoding="utf-8").count("\n") for p in root.rglob("record.jsonl")]
        changes.append((lines[0] if lines else 0, stage))

    result = run_persuasive(
        root,
        load_settings(project_dir=root),
        make_components=pfakes.factory(
            pfakes.writer(pausing_writer()), pfakes.reader(pausing_reader())
        ),
        on_stage=on_stage,
        seed=7,
    )
    steps = replay(result.record_path)
    handover = next(
        e.seq for e in read_record(result.record_path).entries if e.kind.value == "handover"
    )
    checked = 0
    for count, stage in changes:
        if 0 < count < handover:
            assert stage == stage_of(steps.after(count).phase), (count, stage)
            checked += 1
    assert checked >= 6
    assert [stage for _, stage in changes][-2:] == ["Editing", "Final verdict"]


# ====================================================================== the other commands


def test_the_commands_of_the_outlined_type_say_so_and_point_to_run(tmp_path):
    h = Harness(tmp_path)
    h.session.handle("/type persuasive")
    for command in ("brief", "plan", "draft", "edit", "final"):
        before = len(h.output.events)
        h.session.handle(f"/{command}")
        lines = [e[1] for e in h.output.events[before:]]
        assert lines == [
            f"/{command} belongs to the outlined type, and the writing type here is persuasive. "
            "Type /run to write with persuasive, or /type outlined to switch to it."
        ]
    assert not (h.root / ".shannon").exists()
    h.session.handle("a short piece about pans")  # plain text would start the outlined interview
    assert "Describing a piece in plain words belongs to the outlined type" in h.text
    assert h.session.question is None


def test_the_project_default_type_applies_too(tmp_path):
    h = Harness(tmp_path)  # the example's project.toml says type = "persuasive"
    h.session.handle("/plan")
    assert "/plan belongs to the outlined type" in h.text


def test_report_shows_the_report_of_the_last_run(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    h.session.handle("/report")
    assert "no report" in h.text.lower() or "There is no" in h.text
    h.run()
    h.wait_for_question()
    h.session.handle("wrap up")
    h.finish()
    h.session.handle("/report")
    assert h.text.endswith((h.root / "report.md").read_text(encoding="utf-8").rstrip("\n"))
    assert "persuasive" in (h.root / "report.md").read_text(encoding="utf-8").lower()


def test_an_outlined_session_is_as_before(tmp_path):
    session = Session(tmp_path / "essay", output=RecordingOutput())
    session.handle("/type")
    assert "Writing type: outlined (the default)" in session.output.text
    session.handle("/brief")
    assert "belongs to the outlined type" not in session.output.text
    session.handle("/plan")
    assert "belongs to the outlined type" not in session.output.text
    assert session.stage is None and session.state_label == "Ready"
    assert session.status_line().endswith("| Ready")


def test_without_a_thread_nobody_can_be_asked_so_the_run_wraps_up(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader(), threaded=False)
    h.run()  # the work runs inside handle, so a question could never be answered
    assert h.session.question is None
    (pause,) = h.pauses()
    assert pause.data["choice"] is None and h.session.writing.exit_code == 0


def test_revising_is_shown_while_a_revision_pass_rewrites(tmp_path, monkeypatch):
    def revise_the_first_segment(script, given):
        first = given["segments"][0]
        rewrite = {
            "part": first["part"],
            "text": "A rewritten paragraph.",
            "truths": first["truths"],
        }
        return {"rewrites": [rewrite], "unanswerable": []}

    monkeypatch.setitem(pfakes._REPLIES, "revision", revise_the_first_segment)
    reader = pausing_reader()
    reader.verdicts[:] = [ReaderVerdict.no("I want it shorter.")]
    h = Harness(tmp_path, pausing_writer(), reader)
    h.run()
    h.wait_for_question()
    h.session.handle("wrap up")
    h.finish()
    stages = [s for i, s in enumerate(h.stages) if s and (i == 0 or s != h.stages[i - 1])]
    assert stages[-4:] == ["Ending", "Revising", "Editing", "Final verdict"]
    assert [e.data["cause"] for e in h.entries if e.kind.value == "rewrite"] == ["revision"]


def test_every_phase_of_the_state_has_its_name():
    """Figure 2's states, by name: Revising is a phase only while a revision pass rewrites."""
    names = {
        Phase.SETUP: "Setup",
        Phase.THESIS_NEGOTIATION: "Thesis negotiation",
        Phase.TRUTH_NEGOTIATION: "Truth negotiation",
        Phase.WRITING: "Writing",
        Phase.PAUSED: "Paused",
        Phase.ENDING: "Ending",
        Phase.REVISING: "Revising",
        Phase.HANDED_OVER: "Editing",
        Phase.STOPPED: "Stopped",
    }
    assert set(names) == set(Phase)
    for phase, name in names.items():
        assert stage_of(phase) == name
    assert stage_of(None) == "Setup"
    assert stage_of(Phase.HANDED_OVER, final_verdict_asked=True) == "Final verdict"
    assert all(name in STAGES for name in names.values() if name != "Stopped")


# ====================================================================== through the screen


def drive_screen(h: Harness, *chunks: str) -> int:
    """Run the real prompt on keystrokes: each chunk after the first is sent 0.3 s after the one
    before, so that it arrives once the run has asked its question."""
    import threading

    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from shannon_writer.tui.app import Harness as Screen

    with create_pipe_input() as pipe:
        pipe.send_text(chunks[0])

        def send_rest():
            for chunk in chunks[1:]:
                time.sleep(0.3)
                pipe.send_text(chunk)

        sender = threading.Thread(target=send_rest, daemon=True)
        sender.start()
        code = Screen(h.session, input=pipe, output=DummyOutput()).run()
        sender.join(timeout=5)
    return code


def test_the_screen_reads_the_answer_to_the_pause_while_the_run_waits(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    assert drive_screen(h, "/type persuasive\r/run\r", "stop\r", "/quit\r") == 0
    assert PAUSE in h.text
    assert h.pauses()[0].data["choice"] == "stop" and h.pauses()[0].actor.value == "human"
    assert h.session.finished
    assert h.session.writing.exit_code == 1


def test_ctrl_c_at_the_question_on_the_screen_wraps_up_and_the_run_goes_on(tmp_path):
    h = Harness(tmp_path, pausing_writer(), pausing_reader())
    assert drive_screen(h, "/type persuasive\r/run\r", "\x03", "/quit\r") == 0
    (pause,) = h.pauses()
    assert pause.actor.value == "controller" and pause.data["choice"] is None
    assert NO_PAUSE_ANSWER in h.text
    assert h.session.writing.exit_code == 0 and (h.root / "final.md").is_file()
