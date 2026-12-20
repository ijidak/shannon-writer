"""Tests for the project corpus: loading, problems, completeness, version and the commands."""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest

from shannon_writer.cli import main
from shannon_writer.projects import (
    DEFAULT_MIN_TRUTHS,
    ProjectContent,
    check_complete,
    load_project,
)
from shannon_writer.tui.output import RecordingOutput
from shannon_writer.tui.session import Session

PROJECT_TOML = """\
name = "Kettle shop"
type = "persuasive"

[defaults]
persona = "commuter"
benefit = "B1"
starting_truth = "T2"
length = 6

[persuasive]
starts = 2
"""

TRUTHS = """\
Notes for me: these are the claims I can prove.

- T1: The kettle boils a litre in under three minutes.
  Source: the shop's own test
- T2: The lid is held on by a hinge,
  so it cannot be lost.
- T3: The cord is one metre long.
  Source: the box

A closing note that is not an item.
"""

BENEFITS = """\
- B1: A hot drink without the wait.
- B2: One less thing to replace.
"""

PERSONA = """\
# Early-morning commuter

Priya leaves before six. She doubts any claim with no number in it.
"""


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def folder(tmp_path) -> Path:
    root = tmp_path / "kettle-shop"
    write(root, "project.toml", PROJECT_TOML)
    write(root, "truths.md", TRUTHS)
    write(root, "benefits.md", BENEFITS)
    write(root, "personas/commuter.md", PERSONA)
    return root


def problems_of(folder: Path, type_name: str = "persuasive", min_truths: int = 3) -> list[str]:
    return check_complete(load_project(folder), type_name, min_truths)


def snapshot(folder: Path) -> dict[str, tuple[bytes | None, int]]:
    """Every file and folder under ``folder`` with its bytes and modification time."""
    result: dict[str, tuple[bytes | None, int]] = {}
    for path in sorted(folder.rglob("*")):
        key = str(path.relative_to(folder))
        result[key] = (
            path.read_bytes() if path.is_file() else None,
            path.stat().st_mtime_ns,
        )
    return result


# Loading a complete project -----------------------------------------------------------------


def test_a_complete_project_loads_with_everything_in_it(folder):
    content = load_project(folder)
    assert content.name == "Kettle shop"
    assert content.type == "persuasive"
    assert content.defaults.persona == "commuter"
    assert content.defaults.benefit == "B1"
    assert content.defaults.starting_truth == "T2"
    assert content.defaults.length == 6
    assert dict(content.persuasive) == {"starts": 2}
    assert [t.id for t in content.truths] == ["T1", "T2", "T3"]
    assert content.truths[0].statement == "The kettle boils a litre in under three minutes."
    assert content.truths[0].source == "the shop's own test"
    assert content.truths[1].statement == "The lid is held on by a hinge, so it cannot be lost."
    assert content.truths[1].source is None
    assert [b.id for b in content.benefits] == ["B1", "B2"]
    (persona,) = content.personas
    assert (persona.id, persona.name) == ("commuter", "Early-morning commuter")
    assert persona.soul_document == PERSONA
    assert content.problems == ()
    assert content.root == folder.resolve()
    assert problems_of(folder) == []


def test_the_name_falls_back_to_the_folder_name_without_a_project_toml(folder):
    (folder / "project.toml").unlink()
    content = load_project(folder)
    assert content.name == "kettle-shop"
    assert content.type is None
    assert content.defaults.persona is None


def test_notes_before_the_first_item_and_after_the_items_are_ignored(folder):
    content = load_project(folder)
    assert all("Notes for me" not in t.statement for t in content.truths)
    assert all("closing note" not in t.statement for t in content.truths)


def test_html_comments_and_code_fences_hide_items(tmp_path):
    write(tmp_path, "benefits.md", "<!--\n- B9: hidden\n-->\n```\n- B8: fenced\n```\n- B1: real\n")
    content = load_project(tmp_path)
    assert [b.id for b in content.benefits] == ["B1"]
    assert content.problems == ()


def test_a_persona_without_structure_is_accepted(tmp_path):
    write(tmp_path, "personas/plain.md", "# Plain\n\njust a sentence.\n")
    write(tmp_path, "personas/tabular.md", "# Tabular\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    content = load_project(tmp_path)
    assert [p.id for p in content.personas] == ["plain", "tabular"]
    assert content.problems == ()


def test_only_md_files_in_personas_count(tmp_path):
    write(tmp_path, "personas/a.md", "# A\n\nsoul\n")
    write(tmp_path, "personas/b.md.example", "# B\n\nsoul\n")
    write(tmp_path, "personas/.hidden.md", "# H\n\nsoul\n")
    write(tmp_path, "personas/notes.txt", "x")
    assert [p.id for p in load_project(tmp_path).personas] == ["a"]


def test_loading_a_missing_folder_raises(tmp_path):
    with pytest.raises(NotADirectoryError):
        load_project(tmp_path / "nowhere")


# The kinds of problem -----------------------------------------------------------------------


def test_a_missing_identifier_names_the_file_and_line(folder):
    write(folder, "truths.md", "- T1: one\n- no identifier here\n- T2: two\n- T3: three\n")
    assert problems_of(folder) == [
        "truths.md:2: this truth has no identifier (write it as '- T1: the statement')"
    ]


def test_a_repeated_identifier_names_the_file_and_both_lines(folder):
    write(folder, "benefits.md", "- B1: one\n- B1: again\n")
    lines = problems_of(folder)
    assert lines == ["benefits.md:2: the identifier B1 is already used by the benefit on line 1"]


def test_an_invalid_identifier_is_named(folder):
    write(folder, "truths.md", "- T_1: one\n- T2: two\n- T3: three\n- T4: four\n")
    (line,) = problems_of(folder)
    assert line.startswith("truths.md:1: 'T_1' is not a valid identifier")


def test_an_item_with_no_statement(folder):
    write(folder, "truths.md", "- T1:\n- T2: two\n- T3: three\n- T4: four\n")
    assert problems_of(folder) == ["truths.md:1: T1 has no statement"]


def test_line_numbers_count_lines_hidden_by_comments(tmp_path):
    write(tmp_path, "truths.md", "<!--\nhidden\n-->\n- T1: one\n- T1: two\n")
    (problem,) = load_project(tmp_path).problems
    assert (problem.file, problem.line) == ("truths.md", 5)


def test_too_few_truths(folder):
    write(folder, "truths.md", "- T1: one\n- T2: two\n")
    assert problems_of(folder) == [
        "truths.md: 2 truths found, and a persuasive run needs at least 3"
    ]
    assert problems_of(folder, min_truths=2) == []
    assert DEFAULT_MIN_TRUTHS == 3


def test_no_benefit(folder):
    (folder / "benefits.md").unlink()
    first, second = problems_of(folder)
    assert first.startswith("benefits.md: no benefit found")
    assert "the file is missing" in first
    assert "defaults.benefit is 'B1'" in second


def test_no_persona(folder):
    (folder / "personas" / "commuter.md").unlink()
    lines = problems_of(folder)
    assert len(lines) == 2  # no persona, and the default names the persona that is gone
    assert lines[0].startswith("personas/: no persona found")
    assert "defaults.persona is 'commuter'" in lines[1]


def test_an_empty_soul_document(folder):
    write(folder, "personas/blank.md", "  \n\n")
    assert problems_of(folder) == ["personas/blank.md: the soul document is empty"]


def test_a_persona_without_a_heading(folder):
    write(folder, "personas/nameless.md", "No heading here, only text.\n")
    (line,) = problems_of(folder)
    assert line.startswith("personas/nameless.md: has no '# Name' heading")


def test_a_persona_file_name_that_is_not_an_identifier(folder):
    write(folder, "personas/Priya Q.md", "# Priya\n\ntext\n")
    (line,) = problems_of(folder)
    assert line.startswith("personas/Priya Q.md: 'Priya Q' is not a valid identifier")


def test_each_default_must_name_an_item_that_exists(folder):
    write(
        folder,
        "project.toml",
        '[defaults]\npersona = "nobody"\nbenefit = "B9"\nstarting_truth = "T9"\nlength = 6\n',
    )
    lines = problems_of(folder)
    assert len(lines) == 3
    assert "defaults.persona is 'nobody'" in lines[0] and "(commuter)" in lines[0]
    assert "defaults.benefit is 'B9'" in lines[1] and "(B1, B2)" in lines[1]
    assert "defaults.starting_truth is 'T9'" in lines[2] and "(T1, T2, T3)" in lines[2]
    assert all(line.startswith("project.toml: ") for line in lines)


@pytest.mark.parametrize("length", [0, -3])
def test_length_must_be_at_least_one(folder, length):
    write(folder, "project.toml", f"[defaults]\nlength = {length}\n")
    assert problems_of(folder) == [
        f"project.toml: defaults.length is {length}, and it must be at least 1"
    ]


def test_bad_toml_and_bad_values_are_reported(folder):
    write(folder, "project.toml", "name = \n")
    (line,) = problems_of(folder)
    assert line.startswith("project.toml: is not valid TOML")

    write(folder, "project.toml", 'name = 3\n[defaults]\nlength = "six"\ncolour = "red"\n')
    lines = problems_of(folder)
    assert "project.toml: name must be a non-empty string" in lines
    assert "project.toml: defaults.length must be a whole number" in lines
    assert any("unknown key 'colour'" in line for line in lines)


def test_a_file_that_is_not_utf8(folder):
    (folder / "truths.md").write_bytes(b"- T1: caf\xe9\n")
    lines = problems_of(folder)
    assert lines[0] == "truths.md: is not valid UTF-8 text"


def test_every_problem_is_reported_not_only_the_first(folder):
    write(folder, "truths.md", "- T1: one\n- T1: two\n- no id\n")
    write(folder, "benefits.md", "")
    lines = problems_of(folder)
    assert len(lines) >= 4
    assert lines[0].startswith("truths.md:2")
    assert lines[1].startswith("truths.md:3")


def test_an_empty_folder_says_what_is_missing(tmp_path):
    lines = problems_of(tmp_path)
    assert len(lines) == 3
    assert lines[0].startswith("truths.md: 0 truths found")
    assert lines[1].startswith("benefits.md: no benefit found")
    assert lines[2].startswith("personas/: no persona found")


def test_the_outlined_type_needs_no_project(tmp_path):
    assert problems_of(tmp_path, "outlined") == []


def test_an_unknown_type_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no completeness check for the type 'poem'"):
        problems_of(tmp_path, "poem")


# The version --------------------------------------------------------------------------------


def test_the_version_is_twelve_hex_characters_and_stable(folder):
    version = load_project(folder).version
    assert re.fullmatch(r"[0-9a-f]{12}", version)
    assert load_project(folder).version == version


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        ("truths.md", "under three minutes", "under four minutes"),
        ("truths.md", "Source: the box", "Source: the catalogue"),
        ("truths.md", "  Source: the box\n", ""),
        ("truths.md", "- T3: The cord is one metre long.\n  Source: the box\n", ""),
        ("benefits.md", "without the wait", "with no wait"),
        ("benefits.md", "- B2: One less thing to replace.\n", ""),
        ("personas/commuter.md", "leaves before six", "leaves before seven"),
        ("personas/commuter.md", "# Early-morning commuter", "# Late commuter"),
        ("project.toml", 'name = "Kettle shop"', 'name = "Kettle store"'),
        ("project.toml", "length = 6", "length = 7"),
        ("project.toml", "starts = 2", "starts = 3"),
        ("project.toml", 'type = "persuasive"\n', ""),
    ],
)
def test_the_version_changes_when_any_item_changes(folder, file, old, new):
    before = load_project(folder).version
    path = folder / file
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")
    assert load_project(folder).version != before


def test_a_new_item_or_persona_changes_the_version(folder):
    before = load_project(folder).version
    write(folder, "personas/second.md", "# Second\n\ntext\n")
    after_persona = load_project(folder).version
    assert after_persona != before
    (folder / "truths.md").write_text(TRUTHS + "- T4: A fourth.\n", encoding="utf-8")
    assert load_project(folder).version != after_persona


def test_the_version_does_not_change_when_only_notes_change(folder):
    before = load_project(folder).version
    write(
        folder,
        "truths.md",
        "Completely different notes, a new paragraph.\n\n" + TRUTHS.split("\n", 2)[2]
        + "\nAnother closing note.\n\n<!-- a comment -->\n",
    )
    write(folder, "benefits.md", "# Benefits\n\nSome notes.\n\n" + BENEFITS + "\nMore notes.\n")
    assert load_project(folder).version == before


def test_extra_whitespace_in_a_statement_is_not_a_change(folder):
    before = load_project(folder).version
    text = (folder / "benefits.md").read_text(encoding="utf-8")
    (folder / "benefits.md").write_text(text.replace("A hot drink", "A  hot   drink  "))
    assert load_project(folder).version == before


# The snapshot -------------------------------------------------------------------------------


def test_the_content_cannot_be_changed_after_loading(folder):
    content = load_project(folder)
    with pytest.raises(dataclasses.FrozenInstanceError):
        content.name = "other"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        content.truths[0].statement = "other"  # type: ignore[misc]
    with pytest.raises(TypeError):
        content.persuasive["starts"] = 9  # type: ignore[index]
    with pytest.raises(AttributeError):
        content.truths.append(content.truths[0])  # type: ignore[attr-defined]


def test_a_later_edit_does_not_change_a_loaded_snapshot(folder):
    content = load_project(folder)
    version = content.version
    as_dict = content.to_dict()
    write(folder, "truths.md", "- T1: something else entirely\n")
    (folder / "personas" / "commuter.md").unlink()
    assert content.version == version
    assert content.to_dict() == as_dict
    assert content.truths[0].statement.startswith("The kettle boils")


def test_to_dict_holds_the_whole_snapshot_as_json(folder):
    content = load_project(folder)
    data = content.to_dict()
    assert json.loads(json.dumps(data)) == data
    assert data["name"] == "Kettle shop"
    assert data["version"] == content.version
    assert data["type"] == "persuasive"
    assert data["defaults"] == {
        "persona": "commuter",
        "benefit": "B1",
        "starting_truth": "T2",
        "length": 6,
    }
    assert data["persuasive"] == {"starts": 2}
    assert data["truths"][0] == {
        "id": "T1",
        "statement": "The kettle boils a litre in under three minutes.",
        "source": "the shop's own test",
    }
    assert data["benefits"][1] == {"id": "B2", "statement": "One less thing to replace."}
    assert data["personas"] == [
        {"id": "commuter", "name": "Early-morning commuter", "soul_document": PERSONA}
    ]


def test_content_can_be_built_without_files():
    content = ProjectContent(name="x")
    assert content.truths == () and content.version
    assert check_complete(content, "persuasive")  # incomplete


# Loading never writes -----------------------------------------------------------------------


def test_loading_and_checking_never_write(folder):
    write(folder, "truths.md", "- T1: one\n- T1: two\n")  # with problems too
    before = snapshot(folder)
    content = load_project(folder)
    check_complete(content, "persuasive")
    content.to_dict()
    assert snapshot(folder) == before


def test_loading_an_empty_folder_creates_nothing(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    load_project(empty)
    assert list(empty.iterdir()) == []


def test_check_and_show_never_write(folder, capsys):
    before = snapshot(folder)
    main(["project", "check", "--project", str(folder)])
    main(["project", "show", "--project", str(folder)])
    assert snapshot(folder) == before
    assert not (folder / ".shannon").exists()


# The commands -------------------------------------------------------------------------------


def test_check_on_an_empty_folder_says_what_is_missing_and_exits_2(tmp_path, capsys):
    assert main(["project", "check", "--project", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    assert "truths.md: 0 truths found" in out
    assert "benefits.md: no benefit found" in out
    assert "personas/: no persona found" in out
    assert "not complete for the type persuasive" in out


def test_check_on_a_complete_project_exits_0(folder, capsys):
    assert main(["project", "check", "--project", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "is complete for the type persuasive" in out
    assert load_project(folder).version in out


def test_check_defaults_to_the_projects_type_and_type_overrides_it(tmp_path, capsys):
    write(tmp_path, "project.toml", 'type = "outlined"\n')
    assert main(["project", "check", "--project", str(tmp_path)]) == 0
    assert main(["project", "check", "--project", str(tmp_path), "--type", "persuasive"]) == 2
    capsys.readouterr()


def test_check_min_truths(folder, capsys):
    assert main(["project", "check", "--project", str(folder), "--min-truths", "4"]) == 2
    assert "needs at least 4" in capsys.readouterr().out


def test_check_a_folder_that_does_not_exist_exits_2(tmp_path, capsys):
    assert main(["project", "check", "--project", str(tmp_path / "nowhere")]) == 2
    assert "is not a folder" in capsys.readouterr().out


def test_check_uses_the_current_folder_by_default(folder, monkeypatch, capsys):
    monkeypatch.chdir(folder)
    assert main(["project", "check"]) == 0
    capsys.readouterr()


def test_show_prints_the_name_version_counts_and_items(folder, capsys):
    assert main(["project", "show", "--project", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "Project: Kettle shop" in out
    assert f"Version: {load_project(folder).version}" in out
    assert "Truths: 3" in out and "Benefits: 2" in out and "Personas: 1" in out
    assert "T1: The kettle boils a litre in under three minutes. (source: the shop's" in out
    assert "B2: One less thing to replace." in out
    assert "commuter: Early-morning commuter (" in out
    assert "persona = commuter" in out and "starts = 2" in out


def test_show_lists_problems_in_the_files(folder, capsys):
    write(folder, "benefits.md", "- B1: one\n- B1: two\n")
    assert main(["project", "show", "--project", str(folder)]) == 0
    assert "benefits.md:2: the identifier B1 is already used" in capsys.readouterr().out


def test_init_writes_starter_files_that_check_then_reports_as_incomplete(tmp_path, capsys):
    target = tmp_path / "new-project"
    assert main(["project", "init", "--project", str(target)]) == 0
    out = capsys.readouterr().out
    for name in ("project.toml", "truths.md", "benefits.md", "personas/example-reader.md.example"):
        assert (target / name).is_file()
        assert f"created  {name}" in out
    content = load_project(target)
    assert content.name == "new-project"
    assert content.problems == ()
    assert (content.truths, content.benefits, content.personas) == ((), (), ())
    assert main(["project", "check", "--project", str(target)]) == 2


def test_init_never_overwrites_a_file_that_exists(folder, capsys):
    before = {p: (folder / p).read_bytes() for p in ("project.toml", "truths.md", "benefits.md")}
    assert main(["project", "init", "--project", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "kept     project.toml" in out and "created  personas/example-reader.md.example" in out
    for name, data in before.items():
        assert (folder / name).read_bytes() == data
    assert main(["project", "init", "--project", str(folder)]) == 0
    assert "nothing was written" in capsys.readouterr().out
    assert load_project(folder).version  # still loads


def test_the_starter_examples_work_when_uncommented(tmp_path):
    main(["project", "init", "--project", str(tmp_path)])
    truths = (tmp_path / "truths.md").read_text(encoding="utf-8")
    uncommented = truths.replace("<!--\n", "").replace("-->\n", "")
    (tmp_path / "truths.md").write_text(uncommented, encoding="utf-8")
    (tmp_path / "personas" / "example-reader.md.example").rename(
        tmp_path / "personas" / "example-reader.md"
    )
    content = load_project(tmp_path)
    assert content.problems == ()
    assert [t.id for t in content.truths] == ["T1"]
    assert content.truths[0].source == "the shop's own test, March 2026"
    assert content.personas[0].name == "Early-morning commuter"


@pytest.mark.parametrize("action", ["check", "show", "init"])
def test_each_project_action_has_help(action, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["project", action, "--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert f"usage: shannon project {action}" in out
    assert "--project" in out


def test_project_without_an_action_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["project"])
    assert exit_info.value.code == 2


# In the harness -----------------------------------------------------------------------------


def test_slash_project_shows_the_same_as_project_show(folder, capsys):
    session = Session(folder, output=RecordingOutput())
    session.handle("/project")
    shown = session.output.text
    main(["project", "show", "--project", str(folder)])
    cli = capsys.readouterr().out
    assert shown.strip() == cli.strip()


def test_slash_project_in_an_empty_folder_shows_zero_counts(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    session = Session(empty, output=RecordingOutput())
    session.handle("/project")
    assert "Truths: 0" in session.output.text
    assert list(empty.iterdir()) == []
