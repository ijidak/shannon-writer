"""Writing types (companion specification WT-1 to WT-7, ADR 0021): the registry, how a run's type
is chosen, ``shannon types``, ``shannon run --type`` and ``/type`` with ``/run`` in a Session.

A made-up type, ``echo``, is registered for these tests and taken out again afterwards. No model
is called: ``echo`` asks none, and the outlined runs use the fake models of ``e2e_fakes``.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

import e2e_fakes as fakes
from shannon_writer.cli import main
from shannon_writer.core.controller import RunRecord
from shannon_writer.core.record import Outcome
from shannon_writer.runner import assemble
from shannon_writer.tui.output import RecordingOutput
from shannon_writer.tui.session import Session
from shannon_writer.tui.writing import APPROVE_QUESTION
from shannon_writer.writing_types import (
    BUILTIN_TYPES,
    DEFAULT_TYPE,
    NOT_VALID_TOML,
    REGISTRY,
    TYPE_NOT_A_STRING,
    RunContext,
    TypeChoiceError,
    TypeRegistry,
    TypeSource,
    UnknownTypeError,
    WritingType,
    choose_type,
    project_default_type,
    register,
)
from shannon_writer.writing_types.outlined import WRITING_TYPE as OUTLINED

FIXTURES = Path(__file__).parent / "fixtures"


class Echo:
    """A made-up type. It records what its run function was given and ends as ``outcome``."""

    def __init__(self, outcome: Outcome = Outcome.PARTIAL, in_background: bool = True) -> None:
        self.outcome = outcome
        self.in_background = in_background
        self.contexts: list[RunContext] = []
        self.settings: list[object] = []
        self.threads: list[str] = []

    def run(self, context: RunContext) -> Outcome | None:
        self.contexts.append(context)

        def work() -> Outcome:
            self.threads.append(threading.current_thread().name)
            self.settings.append(context.settings())
            context.output.write(f"Echo ran in {context.project.root.name}.")
            return self.outcome

        if self.in_background:
            context.start_work(work)
            return None
        return work()

    def add_options(self, options) -> None:
        options.add_argument("--echo-word", metavar="WORD", default=None, help="a word to echo")
        options.add_argument("--echo-loud", action="store_true", help="echo it loudly")

    def writing_type(self) -> WritingType:
        return WritingType(
            name="echo",
            description="Echo the project back, for the tests",
            requires="nothing at all",
            run=self.run,
            add_options=self.add_options,
        )


@pytest.fixture
def echo():
    made = Echo()
    register(made.writing_type())
    try:
        yield made
    finally:
        REGISTRY.remove("echo")


def writes(session: Session) -> list[str]:
    return [event[1] for event in session.output.events if event[0] == "write"]


def project_toml(folder: Path, text: str) -> Path:
    path = folder / "project.toml"
    path.write_text(text, encoding="utf-8")
    return path


# ====================================================================== the registry


def test_outlined_is_built_in_and_first():
    assert REGISTRY.names()[0] == DEFAULT_TYPE == "outlined"
    assert REGISTRY.get("outlined") is OUTLINED
    assert REGISTRY.get("  Outlined ") is OUTLINED  # case and spaces do not matter
    assert OUTLINED.description and OUTLINED.requires


def test_register_adds_a_type_and_refuses_a_name_twice(echo):
    assert REGISTRY.names()[-1] == "echo"
    assert "echo" in REGISTRY
    with pytest.raises(ValueError, match="already registered"):
        register(echo.writing_type())
    with pytest.raises(ValueError, match="lower case"):
        WritingType(name="Not A Name", description="", requires="", run=echo.run)


def test_built_in_types_come_first_even_when_another_was_added_before_they_loaded():
    registry = TypeRegistry(BUILTIN_TYPES)
    registry.add(Echo().writing_type())
    assert registry.names() == ["outlined", "persuasive", "echo"]
    assert registry.remove("echo") is not None and registry.remove("echo") is None


def test_an_unknown_type_is_an_error_that_lists_the_types(echo):
    with pytest.raises(UnknownTypeError) as error:
        REGISTRY.get("sonnet")
    message = str(error.value)
    assert "no writing type called 'sonnet'" in message
    assert "The types are: outlined, persuasive, echo." in message
    assert "shannon types" in message


# ====================================================================== choosing the type


def test_the_type_is_given_else_project_toml_else_outlined(tmp_path, echo):
    choice = choose_type(REGISTRY, tmp_path)
    assert (choice.name, choice.source) == ("outlined", TypeSource.DEFAULT)
    assert choice.describe() == "outlined (the default)"

    project_toml(tmp_path, 'name = "Basil"\n')  # a project.toml without the key
    assert choose_type(REGISTRY, tmp_path).source is TypeSource.DEFAULT

    project_toml(tmp_path, 'name = "Basil"\ntype = "echo"\n\n[defaults]\npersona = "p1"\n')
    choice = choose_type(REGISTRY, tmp_path)
    assert (choice.name, choice.source) == ("echo", TypeSource.PROJECT)
    assert choice.describe() == "echo (from project.toml)"

    choice = choose_type(REGISTRY, tmp_path, "outlined", "--type")
    assert (choice.name, choice.source) == ("outlined", TypeSource.GIVEN)
    assert choice.describe() == "outlined (chosen with --type)"


def test_only_the_type_key_of_project_toml_is_read(tmp_path):
    project_toml(tmp_path, 'type = "outlined"\nname = 3\n[persuasive]\nwhatever = [1, "x"]\n')
    assert project_default_type(tmp_path) == "outlined"
    assert project_default_type(tmp_path / "elsewhere") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('type = "sonnet"\n', "project.toml names the writing type 'sonnet', which does not"),
        ("type = 3\n", "project.toml: type must be a non-empty string"),
        ("type = \n", "project.toml: is not valid TOML"),
    ],
)
def test_a_bad_project_toml_type_is_an_error(tmp_path, text, expected):
    project_toml(tmp_path, text)
    with pytest.raises(TypeChoiceError, match=expected):
        choose_type(REGISTRY, tmp_path)
    # A type given when the run starts does not need project.toml's.
    assert choose_type(REGISTRY, tmp_path, "outlined").name == "outlined"


# ====================================================================== shannon types


def test_shannon_types_lists_each_type_with_what_it_needs(capsys, echo):
    assert main(["types"]) == 0
    out = capsys.readouterr().out
    assert f"outlined    {OUTLINED.description}." in out
    assert f"Needs {OUTLINED.requires}." in out
    assert "echo        Echo the project back, for the tests." in out
    assert "persuasive  A Writer and a simulated Reader" in out
    assert "Needs nothing at all." in out
    assert "--type NAME" in out and "/type NAME" in out and "project.toml" in out


def test_shannon_types_has_help(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["types", "--help"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    assert "usage: shannon types" in out and "project.toml" in out


# ====================================================================== shannon run --type


def test_shannon_run_help_shows_the_type_option_and_each_types_options(capsys, echo):
    with pytest.raises(SystemExit):
        main(["run", "--help"])
    out = capsys.readouterr().out
    assert "--type NAME" in out and "shannon types" in out
    assert "options for --type echo:" in out
    assert "--echo-word WORD" in out and "--echo-loud" in out


def test_shannon_run_runs_a_made_up_type(tmp_path, capsys, echo):
    code = main(["run", "--project", str(tmp_path), "--type", "echo", "--echo-word", "hi"])
    out = capsys.readouterr().out
    assert code == 1, out  # Partial
    assert "Writing type: echo (chosen with --type)" in out
    assert f"Echo ran in {tmp_path.name}." in out
    assert "Brief:" not in out and "There is no brief" not in out  # outlined's inputs only

    (context,) = echo.contexts
    assert context.writing_type.name == "echo"
    assert dict(context.options) == {"echo_word": "hi", "echo_loud": False}
    assert context.project.root == tmp_path.resolve()
    assert isinstance(context.cancel, threading.Event)
    assert context.session.type_choice.name == "echo"
    assert echo.threads == ["shannon-work"]  # long work runs in its own thread
    assert len(echo.settings) == 1  # the settings, loaded when it asked
    assert not (tmp_path / ".shannon").exists()  # outlined's run folder was not made


def test_shannon_run_takes_the_type_from_project_toml(tmp_path, capsys, echo):
    project_toml(tmp_path, 'type = "echo"\n')
    echo.outcome = Outcome.CONVERGED
    assert main(["run", "--project", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Writing type: echo (from project.toml)" in out
    assert len(echo.contexts) == 1


def test_shannon_run_refuses_an_unknown_type_before_anything_else(tmp_path, capsys, echo):
    assert main(["run", "--project", str(tmp_path), "--type", "sonnet"]) == 2
    out = capsys.readouterr().out
    assert (
        "There is no writing type called 'sonnet'. The types are: outlined, persuasive, echo."
        in out
    )
    assert "There is no brief" not in out
    assert not (tmp_path / ".shannon").exists()
    assert echo.contexts == []


def test_shannon_run_refuses_an_option_of_another_type(tmp_path, capsys, echo):
    fakes.full_brief().save_toml(tmp_path / "brief.toml")
    assert main(["run", "--project", str(tmp_path), "--echo-loud", "--yes"]) == 2
    out = capsys.readouterr().out
    assert "--echo-loud is an option of --type echo" in out
    assert "outlined (the default)" in out
    assert not (tmp_path / ".shannon").exists()


def test_shannon_run_outlined_by_name_is_the_run_it_always_was(tmp_path, monkeypatch, capsys):
    fakes.full_brief().save_toml(tmp_path / "brief.toml")
    monkeypatch.setattr(assemble, "build_components", fakes.factory())
    assert main(["run", "--project", str(tmp_path), "--type", "outlined", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Writing type: outlined (chosen with --type)" in out
    assert f"Brief: {tmp_path / 'brief.toml'}" in out
    assert "Converged" in out
    (run_dir,) = (tmp_path / ".shannon" / "runs").iterdir()
    assert json.loads((run_dir / "run.json").read_text("utf-8"))["type"] == "outlined"
    assert main(["check", str(run_dir)]) == 0


def test_shannon_run_without_a_type_prints_no_type_line(tmp_path, monkeypatch, capsys):
    fakes.full_brief().save_toml(tmp_path / "brief.toml")
    monkeypatch.setattr(assemble, "build_components", fakes.factory())
    assert main(["run", "--project", str(tmp_path), "--yes"]) == 0
    assert "Writing type:" not in capsys.readouterr().out  # the output is as it always was


# ====================================================================== /type and /run


def make_session(folder: Path, writer=None) -> Session:
    return Session(folder, output=RecordingOutput(), components_factory=fakes.factory(writer))


def test_type_shows_the_type_and_the_choices(tmp_path, echo):
    session = make_session(tmp_path)
    session.handle("/type")
    lines = writes(session)
    assert lines[0] == f"Writing type: outlined (the default). {OUTLINED.description}."
    assert lines[1] == f"It needs {OUTLINED.requires}."
    assert lines[2] == "The types are: outlined, persuasive, echo. /type NAME chooses one."

    project_toml(tmp_path, 'type = "echo"\n')
    session.handle("/type")
    assert writes(session)[3].startswith("Writing type: echo (from project.toml). Echo")


def test_type_and_run_run_a_made_up_type_in_a_session(tmp_path, echo):
    echo.in_background = False
    echo.outcome = Outcome.BOUNDED
    session = make_session(tmp_path)
    session.handle("/type echo")
    assert writes(session)[-1] == (
        "The writing type is now echo for this session. The next /run uses it."
    )
    session.handle("/type")
    assert writes(session)[-3].startswith("Writing type: echo (chosen with /type).")
    session.handle("/status")
    (table,) = session.output.tables()
    assert dict((row[0], row[1]) for row in table[3])["Writing type"] == (
        "echo (chosen with /type)"
    )

    session.handle("/run")
    assert writes(session)[-1] == f"Echo ran in {tmp_path.name}."
    (context,) = echo.contexts
    assert context.session is session and dict(context.options) == {}
    assert session.writing.exit_code == 0  # Bounded

    session.handle("/type outlined")
    session.handle("/run")  # back to the outlined run: there is no brief here
    assert len(echo.contexts) == 1
    assert "There is no brief yet." in writes(session)[-1]


def test_an_unknown_type_in_the_session_is_an_error_that_lists_the_types(tmp_path, echo):
    session = make_session(tmp_path)
    session.handle("/type sonnet")
    assert writes(session)[-1].startswith("There is no writing type called 'sonnet'.")
    assert session.type_choice is None  # unchanged

    project_toml(tmp_path, 'type = "sonnet"\n')
    session.handle("/run")
    assert "names the writing type 'sonnet', which does not exist" in writes(session)[-1]
    assert session.writing.exit_code == 2
    assert echo.contexts == []


def test_the_type_is_fixed_before_any_model_is_asked(tmp_path):
    """A project.toml that names no type that exists stops /run before the first request."""
    fakes.full_brief().save_toml(tmp_path / "brief.toml")
    project_toml(tmp_path, 'type = "sonnet"\n')
    writer = fakes.piece_writer()
    session = make_session(tmp_path, writer)
    session.handle("/run")
    assert writer.calls == []
    assert not (tmp_path / ".shannon").exists()


def test_an_outlined_run_in_a_session_records_its_type(tmp_path):
    fakes.full_brief().save_toml(tmp_path / "brief.toml")
    writer = fakes.piece_writer()
    session = make_session(tmp_path, writer)
    session.handle("/type outlined")
    session.handle("/run")
    assert writes(session)[-1] == APPROVE_QUESTION
    session.handle("yes")
    assert session.writing.exit_code == 0
    (run_dir,) = (tmp_path / ".shannon" / "runs").iterdir()
    record = RunRecord.load(run_dir)
    assert record.journal["type"] == "outlined" == record.writing_type
    assert list(record.journal)[:3] == ["format", "type", "status"]


def test_a_record_without_a_type_reads_as_outlined():
    record = RunRecord.load(FIXTURES / "reorder-margin-run")
    assert "type" not in record.journal
    assert record.writing_type == "outlined"
    assert main(["check", str(FIXTURES / "reorder-margin-run")]) == 0


# ====================================================================== one list of types


def test_persuasive_is_registered_and_rejects_an_incomplete_project_before_any_request(
    tmp_path, monkeypatch, capsys
):
    writer = fakes.piece_writer()
    session = make_session(tmp_path, writer)
    session.handle("/type persuasive")
    session.handle("/run")
    assert session.wait(20)
    lines = writes(session)
    assert any("is not complete for --type persuasive" in line for line in lines)
    assert "Rejected: no text was produced." in lines
    assert session.writing.exit_code == 2
    assert writer.calls == []

    def build(settings, cache_path, **options):
        return fakes.components(writer)

    monkeypatch.setattr(assemble, "build_components", build)
    assert main(["run", "--project", str(tmp_path), "--type", "persuasive"]) == 2
    assert "truths.md: 0 truths found" in capsys.readouterr().out
    assert writer.calls == []


def test_project_toml_problems_are_worded_as_the_project_loader_words_them(tmp_path):
    from shannon_writer.projects.loader import load_project

    for text, words in (("type = \n", NOT_VALID_TOML), ("type = 3\n", TYPE_NOT_A_STRING)):
        project_toml(tmp_path, text)
        with pytest.raises(TypeChoiceError) as error:
            choose_type(REGISTRY, tmp_path)
        assert f"project.toml: {words}" in str(error.value)
        assert any(
            str(p).startswith(f"project.toml: {words}") for p in load_project(tmp_path).problems
        )


def test_project_check_takes_its_type_names_from_the_registry(tmp_path, capsys, echo):
    from shannon_writer.projects.check import check_complete
    from shannon_writer.projects.loader import load_project

    content = load_project(tmp_path)
    assert check_complete(content, "echo") == []  # registered, with no completeness check
    with pytest.raises(UnknownTypeError, match="The types are: outlined, persuasive, echo."):
        check_complete(content, "poem")
    assert main(["project", "check", "--project", str(tmp_path), "--type", "poem"]) == 2
    out = capsys.readouterr().out
    assert "Error: There is no writing type called 'poem'. The types are: outlined" in out
    assert main(["project", "check", "--project", str(tmp_path), "--type", "echo"]) == 0
