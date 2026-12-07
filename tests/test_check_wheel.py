"""scripts/check_wheel.py catches a wheel that leaves out a prompt file or the shannon command."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_wheel", ROOT / "scripts" / "check_wheel.py")
check_wheel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_wheel)

PROMPTS = [
    f"shannon_writer/{folder}/{path.name}"
    for folder in check_wheel.PROMPT_FOLDERS
    for path in (ROOT / "src" / "shannon_writer" / folder).iterdir()
]
ENTRY = "shannon_writer-0.0.0.dist-info/entry_points.txt"


ENTRY_POINTS = "[console_scripts]\nshannon = shannon_writer.cli:main\n"


def make_wheel(tmp_path, *, leave_out=(), entry=ENTRY_POINTS):
    wheel = tmp_path / "shannon_writer-0.0.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name in PROMPTS:
            if name not in leave_out:
                archive.writestr(name, "x")
        if entry is not None:
            archive.writestr(ENTRY, entry)
    return wheel


def test_the_source_tree_has_prompts_to_check():
    assert len(PROMPTS) >= 13
    assert any(name.endswith("scoring.toml") for name in PROMPTS)
    assert any(name.endswith("planner-outline.md") for name in PROMPTS)


def test_a_complete_wheel_passes(tmp_path):
    assert check_wheel.problems(make_wheel(tmp_path)) == []
    assert check_wheel.main(["check_wheel.py", str(make_wheel(tmp_path))]) == 0


def test_a_wheel_missing_a_prompt_fails_and_names_it(tmp_path):
    leave_out = [PROMPTS[0]]
    found = check_wheel.problems(make_wheel(tmp_path, leave_out=leave_out))
    assert found == [f"missing from the wheel: {PROMPTS[0]}"]
    wheel = tmp_path / "shannon_writer-0.0.0-py3-none-any.whl"
    assert check_wheel.main(["check_wheel.py", str(wheel)]) == 1


def test_a_wheel_without_the_command_fails(tmp_path):
    assert check_wheel.problems(make_wheel(tmp_path, entry=None))
    assert check_wheel.problems(make_wheel(tmp_path, entry="[console_scripts]\nother = x:y\n"))
