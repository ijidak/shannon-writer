"""Feed keystrokes to the real prompt and check what the harness does."""

import io
import threading
import time

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console

import e2e_fakes as fakes
from shannon_writer.tui.app import EXIT_HINT, Harness, ProjectHistory
from shannon_writer.tui.output import RecordingOutput, RichOutput
from shannon_writer.tui.session import BUSY, STOPPING, Session
from shannon_writer.tui.writing import APPROVE_QUESTION, INTERVIEW_INTRO

UP = "\x1b[A"
CTRL_C = "\x03"
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"


@pytest.fixture
def session(tmp_path):
    return Session(tmp_path, output=RecordingOutput())


def drive(session, *chunks, **options):
    """Run the harness on the given keystrokes.

    Each chunk after the first is sent 0.2 s after the one before, from another thread, for
    keys that depend on work prompt_toolkit does in the background (loading history,
    computing completions).
    """
    with create_pipe_input() as pipe:
        pipe.send_text(chunks[0])

        def send_rest():
            for chunk in chunks[1:]:
                time.sleep(0.2)
                pipe.send_text(chunk)

        sender = threading.Thread(target=send_rest, daemon=True)
        sender.start()
        code = Harness(session, input=pipe, output=DummyOutput(), **options).run()
        sender.join(timeout=5)
    return code


def writes(session):
    return [e[1] for e in session.output.events if e[0] == "write"]


def test_help_then_quit(session):
    assert drive(session, "/help\r/quit\r") == 0
    assert session.finished
    assert session.output.tables()[0][1] == "Commands"
    assert writes(session)[2] == "Describe what you want written, or type /help"


def test_plain_text_starts_the_interview(session):
    drive(session, "an essay about tides\r/quit\r")
    assert INTERVIEW_INTRO in writes(session)
    assert any(line.startswith("Question 1 of 7") for line in writes(session))
    assert session.finished


def test_the_prompt_changes_while_a_question_waits(session):
    assert session.prompt_label == "> "
    session.ask("Really?", lambda s, text: None)
    assert session.prompt_label == "? "


def test_an_empty_line_answers_a_waiting_question(session):
    got = []
    session.registry.attach("plan", lambda s, args: s.ask("Go on?", lambda _s, t: got.append(t)))
    drive(session, "/plan\r\r/quit\r")
    assert got == [""]


def test_long_work_runs_off_the_input_thread_and_the_screen_waits(tmp_path):
    session = Session(tmp_path, output=RecordingOutput(), threaded=True)
    threads = []

    def work():
        threads.append(threading.current_thread())
        time.sleep(0.3)
        session.output.write("work done")

    session.registry.attach("run", lambda s, args: s.start_work(work))
    drive(session, "/run\r/quit\r")
    assert threads and threads[0] is not threading.main_thread()
    assert writes(session)[-1] == "work done"  # /quit was read only after the work ended
    assert session.finished


def test_a_whole_piece_through_the_screen(tmp_path):
    """Keystrokes in, final.md out: the run works in another thread and the screen waits."""
    fakes.full_brief().save_toml(tmp_path / "brief.toml")
    session = Session(
        tmp_path, output=RecordingOutput(), threaded=True, components_factory=fakes.factory()
    )
    assert drive(session, "/run\r", "yes\r", "/status\r/quit\r") == 0
    lines = writes(session)
    assert APPROVE_QUESTION in lines
    assert any(line.startswith("Converged: ") for line in lines)
    assert (tmp_path / "final.md").read_text(encoding="utf-8").startswith("# Keeping basil alive")
    assert (tmp_path / "report.md").exists()
    assert dict(session.output.tables()[-1][3])["Final text"] == "final.md, converged"
    assert session.writing.components is None  # closed when the screen exited


def test_ctrl_c_while_work_runs_asks_it_to_stop_and_the_screen_keeps_waiting(tmp_path):
    session = Session(tmp_path, output=RecordingOutput(), threaded=True)

    def work():
        assert session.cancel_requested.wait(10)  # runs until it is asked to stop
        session.output.write("stopped cleanly")

    session.registry.attach("run", lambda s, args: s.start_work(work))
    wait, interrupted = session.wait, []

    def wait_with_one_ctrl_c(timeout=None):
        if not interrupted:
            interrupted.append(True)
            raise KeyboardInterrupt  # what Ctrl-C does to the thread that is waiting
        return wait(timeout)

    session.wait = wait_with_one_ctrl_c
    assert drive(session, "/run\r/quit\r") == 0
    assert writes(session)[-2:] == [STOPPING, "stopped cleanly"]
    assert session.finished


def test_input_while_work_runs_is_refused_and_cancel_asks_it_to_stop(tmp_path):
    session = Session(tmp_path, output=RecordingOutput(), threaded=True)
    release = threading.Event()
    session.start_work(release.wait)
    assert session.busy
    session.handle("/status")
    assert writes(session) == [BUSY]
    session.cancel()
    session.cancel()  # said once
    assert writes(session) == [BUSY, STOPPING]
    assert session.cancel_requested.is_set()
    release.set()
    assert session.wait(5)
    assert not session.busy


def test_a_bug_in_threaded_work_is_reported_not_lost(tmp_path):
    session = Session(tmp_path, output=RecordingOutput(), threaded=True)

    def broken():
        raise RuntimeError("boom")

    session.start_work(broken)
    assert session.wait(5)
    assert "Something went wrong" in writes(session)[-1]
    assert "RuntimeError: boom" in writes(session)[-1]


def test_up_arrow_recalls_history(session):
    drive(session, "/status\r", UP, "\r/quit\r")
    assert len(session.output.tables()) == 2


def test_tab_completes_a_slash_command(session):
    drive(session, "/he", "\t", "\r/quit\r")
    assert session.output.tables()[0][1] == "Commands"


def test_pasted_lines_arrive_as_one_input(tmp_path):
    seen = []
    s = Session(tmp_path, output=RecordingOutput(), text_handler=lambda _, t: seen.append(t))
    drive(s, f"{PASTE_START}first line\nsecond line{PASTE_END}\r/quit\r")
    assert seen == ["first line\nsecond line"]


def test_ctrl_c_twice_on_an_empty_prompt_exits(session):
    assert drive(session, CTRL_C + CTRL_C) == 0
    assert EXIT_HINT in writes(session)


def test_ctrl_c_once_then_typing_does_not_exit(session):
    drive(session, f"{CTRL_C}/status\r{CTRL_C}/quit\r")
    assert len(session.output.tables()) == 1
    assert session.finished


def test_ctrl_c_clears_a_line_with_text(session):
    drive(session, f"/status{CTRL_C}/quit\r")
    assert session.output.tables() == []
    assert EXIT_HINT not in writes(session)


def test_ctrl_c_cancels_a_running_command(session):
    def slow(s, args):
        raise KeyboardInterrupt  # what Ctrl-C does while a command runs

    session.registry.attach("run", slow)
    drive(session, "/run\r/quit\r")
    assert writes(session)[-1] == "Cancelled."
    assert session.finished


def test_ctrl_d_exits(session):
    assert drive(session, "\x04") == 0


def test_history_file_is_created_only_when_used(tmp_path):
    s = Session(tmp_path, output=RecordingOutput())
    history = ProjectHistory(str(s.project.history_path))
    assert not s.project.state_dir.exists()
    drive(s, "/quit\r", history=history)
    assert "/quit" in s.project.history_path.read_text()


def test_rich_output_draws_text_tables_streams_and_progress():
    buffer = io.StringIO()
    out = RichOutput(Console(file=buffer, width=80, force_terminal=False))
    out.write("plain [not markup]")
    out.stream(["str", "eamed"])
    out.table(["A", "B"], [("1", "2")], title="T")
    with out.progress("Scoring", total=2) as line:
        line.update(advance=2, label="Done")
    text = buffer.getvalue()
    assert "plain [not markup]" in text
    assert "streamed" in text
    assert "T" in text and "1" in text and "2" in text
