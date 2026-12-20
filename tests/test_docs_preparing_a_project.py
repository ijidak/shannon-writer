"""The page for agents (docs/preparing-a-project.md) shows the four files of a small project.

These tests write those files to a folder and load them with the program, so that the formats
the page teaches cannot drift from the formats the program reads. Each file is a fenced block
marked by a line ``<!-- file: NAME -->`` just before its fence. Nothing here calls a model.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from shannon_writer.projects import check_complete, load_project
from shannon_writer.projects.starter import PERSONA_EXAMPLE_FILE

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "preparing-a-project.md"
BLOCK = re.compile(r"<!-- file: (?P<name>[^ ]+) -->\n```[a-z]*\n(?P<body>.*?)\n```", re.DOTALL)


@pytest.fixture(scope="module")
def page() -> str:
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture()
def example(page: str, tmp_path: Path) -> Path:
    for match in BLOCK.finditer(page):
        path = tmp_path / match["name"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(match["body"] + "\n", encoding="utf-8")
    return tmp_path


def test_the_page_shows_all_four_files(page: str) -> None:
    names = [match["name"] for match in BLOCK.finditer(page)]
    assert names == ["project.toml", "truths.md", "benefits.md", "personas/early-commuter.md"]


def test_the_example_is_a_complete_project(example: Path) -> None:
    content = load_project(example)
    assert list(content.problems) == []
    assert list(check_complete(content, "persuasive")) == []
    assert content.name == "Fenwick kettle shop (made up)"
    assert [truth.id for truth in content.truths] == ["T1", "T2", "T3", "T4", "T5"]
    assert content.truths[0].source == "the shop's own timing, March 2026"
    assert not content.truths[1].source
    assert [benefit.id for benefit in content.benefits] == ["B1", "B2"]
    assert [(p.id, p.name) for p in content.personas] == [
        ("early-commuter", "Early-morning commuter")
    ]


def test_the_questions_are_numbered_without_a_break(page: str) -> None:
    numbers = [int(n) for n in re.findall(r"^- \*\*Q(\d+)\. ", page, flags=re.MULTILINE)]
    assert numbers == list(range(1, 20))


def test_every_question_the_example_report_names_exists(page: str) -> None:
    report = page.split("## A small example", 1)[1]
    assert {int(n) for n in re.findall(r"\bQ(\d+)\b", report)} <= set(range(1, 20))


def test_the_page_names_the_starter_file_and_is_linked(page: str) -> None:
    assert PERSONA_EXAMPLE_FILE in page
    for other in ("docs/README.md", "docs/projects.md", "docs/persuasive-writing.md", "README.md"):
        assert "preparing-a-project.md" in (ROOT / other).read_text(encoding="utf-8"), other
