"""Feed keystrokes to the real prompt and check what the harness does."""

import io
import threading
import time

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from shannon_writer.tui.app import EXIT_HINT, Harness, ProjectHistory
from shannon_writer.tui.output import RecordingOutput, RichOutput
from shannon_writer.tui.session import PLANNING_NOT_BUILT, Session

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


def test_plain_text_goes_to_the_text_handler(session):
    drive(session, "an essay about tides\r/quit\r")
    assert PLANNING_NOT_BUILT in writes(session)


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
