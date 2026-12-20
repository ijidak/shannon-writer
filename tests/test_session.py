"""Drive the harness Session through every command without a terminal."""

from datetime import datetime

import pytest

from shannon_writer import __version__
from shannon_writer.tui.commands import BUILTIN_COMMANDS, NOT_BUILT, CommandRegistry
from shannon_writer.tui.output import RecordingOutput
from shannon_writer.tui.project import Project
from shannon_writer.tui.session import (
    HINT,
    NOT_SET,
    ModelNames,
    RunState,
    Session,
)
from shannon_writer.tui.writing import INTERVIEW_INTRO

ALL_COMMANDS = [name for name, _ in BUILTIN_COMMANDS]


@pytest.fixture
def session(tmp_path):
    return Session(tmp_path / "my-essay", output=RecordingOutput())


def test_the_command_list_is_the_planned_one():
    assert ALL_COMMANDS == [
        "help",
        "new",
        "brief",
        "plan",
        "draft",
        "edit",
        "final",
        "run",
        "type",
        "status",
        "report",
        "project",
        "config",
        "model",
        "clear",
        "quit",
    ]


def test_banner_has_name_version_folder_and_hint(session):
    banner = "\n".join(session.banner())
    assert f"Shannon Writer {__version__}" in banner
    assert str(session.project.root) in banner
    assert HINT == "Describe what you want written, or type /help"
    assert HINT in banner


def test_help_lists_every_command_with_a_description(session):
    session.handle("/help")
    (table,) = session.output.tables()
    rows = table[3]
    assert [row[0] for row in rows] == [f"/{name}" for name in ALL_COMMANDS]
    assert all(row[1].strip() for row in rows)


def test_every_command_is_built(session):
    assert [c.name for c in session.registry if not c.built] == []


def test_a_command_without_a_handler_says_so(session):
    session.registry.add("later", "Something for later")
    session.handle("/later")
    assert session.output.text == NOT_BUILT
    assert not session.finished


def test_status_shows_project_models_and_state(session):
    session.handle("/status")
    (table,) = session.output.tables()
    values = dict((row[0], row[1]) for row in table[3])
    assert "my-essay" in values["Project"]
    assert values["Primary writer"] == NOT_SET
    assert values["Scorer"] == NOT_SET
    assert values["State"] == "Ready"


def test_clear_clears_the_screen(session):
    session.handle("/clear")
    assert session.output.events == [("clear",)]


def test_quit_finishes_the_session(session):
    session.handle("/quit")
    assert session.finished


def test_text_goes_to_the_text_handler_which_starts_the_interview(session):
    session.handle("I want an essay about tides")
    assert session.output.text.startswith(INTERVIEW_INTRO)
    assert session.question is not None


def test_text_handler_can_be_replaced_and_gets_the_whole_paste(tmp_path):
    seen = []
    s = Session(tmp_path, text_handler=lambda sess, text: seen.append(text))
    s.handle("line one\nline two")
    assert seen == ["line one\nline two"]


def test_unknown_command_points_at_help(session):
    session.handle("/frobnicate")
    assert "Unknown command /frobnicate" in session.output.text
    assert "/help" in session.output.text


def test_blank_input_does_nothing(session):
    session.handle("   ")
    assert session.output.events == []


def test_commands_ignore_case_and_pass_arguments(session):
    got = []
    session.registry.attach("model", lambda s, args: got.append(args))
    session.handle("/MODEL  scorer  tiny-model ")
    assert got == ["scorer  tiny-model"]


def test_attach_gives_a_command_its_behaviour(session):
    session.registry.attach("plan", lambda s, args: s.output.write("planning"))
    session.handle("/plan")
    assert session.output.text == "planning"
    with pytest.raises(KeyError):
        session.registry.attach("nope", lambda s, a: None)


def test_registry_rejects_duplicates():
    registry = CommandRegistry()
    registry.add("x", "a command")
    with pytest.raises(ValueError):
        registry.add("x", "again")


def test_status_line_before_and_after_models_are_supplied(tmp_path):
    s = Session(tmp_path / "piece")
    assert s.status_line() == "piece | writers: not set | scorer: not set | Ready"
    s.models = ModelNames(primary="big-writer", secondary="other-writer", scorer="small-scorer")
    s.set_state(RunState.MEASURING)
    assert s.status_line() == (
        "piece | writers: big-writer + other-writer | scorer: small-scorer | Measuring"
    )


def test_states_are_those_of_figure_3_plus_ready():
    assert [s.value for s in RunState] == [
        "Ready",
        "Planning",
        "Drafting",
        "Measuring",
        "Reshuffling",
        "Finalizing",
        "Delivered",
        "Rejected",
    ]


def test_cancel_sets_the_flag_and_the_next_input_clears_it(session):
    session.cancel()
    assert session.cancel_requested.is_set()
    assert session.output.text == "Cancelled."
    session.handle("/status")
    assert not session.cancel_requested.is_set()


def test_output_events_for_stream_and_progress(session):
    out = session.output
    assert out.stream(iter(["Hel", "lo"])) == "Hello"
    with out.progress("Scoring", total=3) as line:
        line.update(advance=1)
        line.update(advance=2, label="Scored")
    assert out.events == [
        ("stream", "Hello"),
        ("progress", "Scoring", 3),
        ("progress-update", 1, None),
        ("progress-update", 2, "Scored"),
        ("progress-end", "Scoring"),
    ]


def test_project_layout(tmp_path):
    p = Project.at(tmp_path)
    assert p.brief_path == tmp_path.resolve() / "brief.toml"
    assert p.final_path.name == "final.md"
    assert p.report_path.name == "report.md"
    assert p.state_dir == tmp_path.resolve() / ".shannon"
    assert p.runs_dir == p.state_dir / "runs"
    assert not p.state_dir.exists()  # nothing is written until it is needed


def test_new_run_dir_is_dated_and_never_reused(tmp_path):
    p = Project.at(tmp_path)
    when = datetime(2026, 12, 6, 14, 30, 5)
    first = p.new_run_dir(when)
    second = p.new_run_dir(when)
    assert first == p.runs_dir / "2026-12-06_14-30-05"
    assert second == p.runs_dir / "2026-12-06_14-30-05-2"
    assert first.is_dir() and second.is_dir()
