"""install.sh: it picks uv, then pipx, checks Python, installs nothing else, and says what to do.

The script is run with a PATH that holds only stand-in programs, so the real uv, pipx and
Python are never touched and nothing is installed.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "install.sh"
SH = shutil.which("sh") or "/bin/sh"
DEFAULT_SOURCE = "git+https://github.com/ijidak/shannon-writer"
DONE = "Installed. Run `shannon setup` next."

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="a shell script")


def stand_in(folder: Path, name: str, *, exit_code: int = 0) -> Path:
    """A program that writes its arguments to a log file and exits."""
    path = folder / name
    path.write_text(
        f'#!/bin/sh\nprintf \'%s\\n\' "{name} $*" >> "{folder}/calls.log"\nexit {exit_code}\n',
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def python_stand_in(folder: Path, *, new_enough: bool) -> None:
    # install.sh asks `python3 -c '...sys.version_info >= (3, 11)...'`: exit 0 means yes.
    stand_in(folder, "python3", exit_code=0 if new_enough else 1)


def run_script(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [SH, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env={"PATH": str(folder), "HOME": str(folder)},
        timeout=30,
    )


def calls(folder: Path) -> list[str]:
    """What the stand-ins were asked to do, minus the Python version probes."""
    log = folder / "calls.log"
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [line for line in lines if not line.startswith("python3 ")]


def test_the_script_is_valid_shell_and_executable():
    assert os.access(SCRIPT, os.X_OK)
    assert subprocess.run([SH, "-n", str(SCRIPT)]).returncode == 0
    assert SCRIPT.read_text(encoding="utf-8").startswith("#!/bin/sh\n")


def test_it_stops_on_errors_and_runs_nothing_dangerous():
    lines = [
        line.strip()
        for line in SCRIPT.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "set -eu" in lines
    # No command line fetches and runs another script, asks for a key, or uses elevated rights.
    code = "\n".join(lines)
    assert not re.search(r"^\s*sudo\b", code, re.MULTILINE)
    assert "curl" not in code and "wget" not in code and "| sh" not in code
    assert "read " not in code and "API_KEY" not in code


def test_help_explains_the_script_and_exits_zero(tmp_path):
    result = run_script(tmp_path, "--help")
    assert result.returncode == 0
    for word in ("uv", "pipx", "3.11", "--use", "--source", "--dry-run", "shannon setup"):
        assert word in result.stdout
    assert calls(tmp_path) == []
    assert run_script(tmp_path, "-h").stdout == result.stdout


def test_an_unknown_option_is_refused(tmp_path):
    result = run_script(tmp_path, "--frobnicate")
    assert result.returncode == 2
    assert "--help" in result.stderr
    assert run_script(tmp_path, "--use", "conda").returncode == 2
    assert run_script(tmp_path, "--use").returncode == 2


def test_it_prefers_uv_and_installs_from_github(tmp_path):
    stand_in(tmp_path, "uv")
    stand_in(tmp_path, "pipx")
    stand_in(tmp_path, "shannon")
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path)
    assert result.returncode == 0, result.stderr
    assert calls(tmp_path) == [f"uv tool install --force {DEFAULT_SOURCE}"]
    assert result.stdout.rstrip().endswith(DONE)


def test_it_uses_pipx_when_there_is_no_uv(tmp_path):
    stand_in(tmp_path, "pipx")
    stand_in(tmp_path, "shannon")
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path)
    assert result.returncode == 0, result.stderr
    assert calls(tmp_path) == [f"pipx install --force --python {tmp_path}/python3 {DEFAULT_SOURCE}"]
    assert result.stdout.rstrip().endswith(DONE)


def test_use_picks_the_tool_even_when_the_other_is_there(tmp_path):
    stand_in(tmp_path, "uv")
    stand_in(tmp_path, "pipx")
    stand_in(tmp_path, "shannon")
    python_stand_in(tmp_path, new_enough=True)
    assert run_script(tmp_path, "--use", "pipx").returncode == 0
    assert calls(tmp_path)[0].startswith("pipx install")


def test_use_a_tool_that_is_missing_says_how_to_get_it(tmp_path):
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path, "--use", "uv")
    assert result.returncode == 1
    assert "docs.astral.sh/uv" in result.stderr
    assert calls(tmp_path) == []


def test_source_replaces_the_github_address(tmp_path):
    stand_in(tmp_path, "uv")
    stand_in(tmp_path, "shannon")
    python_stand_in(tmp_path, new_enough=True)
    assert run_script(tmp_path, "--source", "/some/checkout").returncode == 0
    assert calls(tmp_path) == ["uv tool install --force /some/checkout"]


def test_with_neither_tool_it_installs_nothing_and_says_where_to_get_one(tmp_path):
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path)
    assert result.returncode == 1
    assert "docs.astral.sh/uv" in result.stderr and "pipx.pypa.io" in result.stderr
    assert "Installed." not in result.stdout
    assert calls(tmp_path) == []


def test_pipx_with_an_old_python_stops(tmp_path):
    stand_in(tmp_path, "pipx")
    python_stand_in(tmp_path, new_enough=False)
    result = run_script(tmp_path)
    assert result.returncode == 1
    assert "3.11" in result.stderr
    assert calls(tmp_path) == []


def test_uv_with_no_suitable_python_goes_on_because_uv_fetches_one(tmp_path):
    stand_in(tmp_path, "uv")
    stand_in(tmp_path, "shannon")
    python_stand_in(tmp_path, new_enough=False)
    result = run_script(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "uv will fetch" in result.stdout
    assert calls(tmp_path) == [f"uv tool install --force {DEFAULT_SOURCE}"]


def test_a_failed_install_is_not_reported_as_installed(tmp_path):
    stand_in(tmp_path, "uv", exit_code=1)
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path)
    assert result.returncode == 1
    assert "Installed." not in result.stdout


def test_when_shannon_is_not_on_the_path_it_says_so_before_the_last_line(tmp_path):
    stand_in(tmp_path, "uv")
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path)
    assert result.returncode == 0
    assert "uv tool update-shell" in result.stdout
    assert result.stdout.rstrip().endswith(DONE)


def test_dry_run_runs_nothing(tmp_path):
    stand_in(tmp_path, "uv")
    python_stand_in(tmp_path, new_enough=True)
    result = run_script(tmp_path, "--dry-run")
    assert result.returncode == 0
    assert "Would run: uv tool install --force" in result.stdout
    assert "Installed." not in result.stdout
    assert calls(tmp_path) == []
