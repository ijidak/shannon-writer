"""Tests for the command surface of the ``shannon`` program."""

import importlib

import pytest

from shannon_writer import __version__
from shannon_writer.cli import COMMANDS, main

COMMAND_NAMES = [name for name, _ in COMMANDS]


def test_command_list_matches_the_plan():
    assert COMMAND_NAMES == [
        "setup",
        "doctor",
        "config",
        "run",
        "types",
        "check",
        "project",
        "record",
    ]


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert "usage: shannon" in out
    assert "interactive harness" in out
    for name in COMMAND_NAMES:
        assert name in out


def test_version_prints_the_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"shannon {__version__}"


@pytest.mark.parametrize("name", COMMAND_NAMES)
def test_each_command_has_help(name, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([name, "--help"])
    assert exit_info.value.code == 0
    assert f"usage: shannon {name}" in capsys.readouterr().out


# Every command is built: see test_config_commands.py, test_setup_wizard.py, test_doctor.py,
# test_check_command.py, test_persuasive_record_command.py and test_end_to_end.py. A command
# listed before its code exists would print "Not built yet." and exit with code 2.
BUILT = {"config", "setup", "doctor", "check", "run", "project", "types", "record"}


def test_every_command_is_built():
    assert set(COMMAND_NAMES) == BUILT


def test_bare_shannon_prints_help_when_not_interactive(capsys):
    # Under pytest the output is captured, so it is not a terminal.
    assert main([]) == 0
    assert "usage: shannon" in capsys.readouterr().out


def test_unknown_command_is_a_usage_error():
    with pytest.raises(SystemExit) as exit_info:
        main(["nonsense"])
    assert exit_info.value.code == 2


@pytest.mark.parametrize(
    "sub", ["core", "models", "modes", "config", "tui", "check", "runner"]
)
def test_subpackages_import_and_have_a_docstring(sub):
    module = importlib.import_module(f"shannon_writer.{sub}")
    assert module.__doc__ and module.__doc__.strip()
